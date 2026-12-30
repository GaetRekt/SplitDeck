"""Video memory during a session (22/12/2026).

Two instances of Pioneers of Pagonia (D3D12 through vkd3d, default settings) filled 7.8 of the 8 GB of an NVIDIA
card on the test machine; Steam's own interface (steamwebhelper) then crashed in the NVIDIA driver and restarted, the games went
on, and nothing told the automatic setup that the card was full. The runner now samples the card's use while the
players' games run, keeps the peak in session.json (``vram_peak``) and writes one line to the session log the first
time the card is almost full; the automatic setup reads that peak after a failed attempt (autoprofile.with_vram_peak).

Sources, cheapest first: amdgpu's sysfs (``mem_info_vram_used``/``mem_info_vram_total``, bytes), else ``nvidia-smi``
started without waiting for it (its answer is read on a later tick, a run longer than ``SMI_TIMEOUT`` is killed).
Nothing found, nothing recorded: every read error is silent."""
from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

SYSFS_ROOT = Path('/sys/class/drm')
# Share of the card from which the session log says it is almost full, and the automatic setup counts it. 94 % and
# not 95 %: the Pagonia session peaked at 7 773 of 8 192 MiB (94.9 %) when Steam's interface crashed.
FULL_RATIO = 0.94
SYSFS_INTERVAL = 5.0
SMI_INTERVAL = 10.0
SMI_TIMEOUT = 3.0
SMI_COMMAND = ['nvidia-smi', '--query-gpu=memory.used,memory.total', '--format=csv,noheader,nounits']
MIB = 1024 * 1024
# A card under 1 GiB is an integrated one's small carve-out, not the players' card.
MIN_TOTAL_MIB = 1024


def sysfs_cards(root: Path = SYSFS_ROOT) -> list[tuple[int, int]]:
    """(used, total) in MiB for each card whose driver publishes both values; unreadable cards are left out."""
    cards = []
    try: devices = sorted(root.glob('card*/device'))
    except OSError: return cards
    for device in devices:
        try:
            used = int((device / 'mem_info_vram_used').read_text().strip()) // MIB
            total = int((device / 'mem_info_vram_total').read_text().strip()) // MIB
        except (OSError, ValueError): continue
        if total > 0: cards.append((used, total))
    return cards


def parse_nvidia_smi(output: str) -> list[tuple[int, int]]:
    """``nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader,nounits``: one « used, total » line in
    MiB per card. Lines that are not two numbers ([N/A], errors) are left out."""
    cards = []
    for line in str(output or '').splitlines():
        parts = [part.strip() for part in line.split(',')]
        if len(parts) != 2 or not all(part.isdigit() for part in parts): continue
        used, total = int(parts[0]), int(parts[1])
        if total > 0: cards.append((used, total))
    return cards


def main_card(cards: list[tuple[int, int]]) -> tuple[int, int] | None:
    """The players' card: the largest one, if it holds at least ``MIN_TOTAL_MIB``."""
    cards = [card for card in cards if card[1] >= MIN_TOTAL_MIB]
    return max(cards, key=lambda card: card[1]) if cards else None


def total_mib(root: Path = SYSFS_ROOT, run=subprocess.run, which=shutil.which) -> int | None:
    """The card's size in MiB, read once and blocking (autoprofile's ``@low`` budget): sysfs, else ``nvidia-smi``."""
    card = main_card(sysfs_cards(root))
    if card is None and which(SMI_COMMAND[0]):
        try: card = main_card(parse_nvidia_smi(run(SMI_COMMAND, capture_output=True, text=True, timeout=SMI_TIMEOUT).stdout))
        except (OSError, ValueError, subprocess.SubprocessError): card = None
    return card[1] if card else None


def is_full(peak, ratio: float = FULL_RATIO) -> bool:
    """Whether a recorded ``vram_peak`` ({used_mib, total_mib}) reached ``ratio`` of the card."""
    try:
        used, total = int(peak['used_mib']), int(peak['total_mib'])
    except (TypeError, KeyError, ValueError): return False
    return total > 0 and used >= ratio * total


def mib_text(value: int) -> str:
    """7773 → « 7 773 » (French grouping)."""
    return f'{int(value):,}'.replace(',', ' ')


def full_line(used: int, total: int) -> str:
    return f'mémoire vidéo presque pleine : {mib_text(used)} / {mib_text(total)} Mio'


class VramWatch:
    """Ticked once a second by the runner's wait loop; never waits on anything. ``tick`` returns
    ``(peak, line)``: the new peak to record when it rose (None otherwise), the log line once when the card is almost
    full (None otherwise)."""

    def __init__(self, root: Path = SYSFS_ROOT, which=shutil.which, popen=subprocess.Popen, clock=time.monotonic,
                 interval: float = SYSFS_INTERVAL, smi_interval: float = SMI_INTERVAL, smi_timeout: float = SMI_TIMEOUT):
        self.root, self.popen, self.clock = root, popen, clock
        self.interval, self.smi_interval, self.smi_timeout = interval, smi_interval, smi_timeout
        self.smi = bool(which(SMI_COMMAND[0]))
        self.sysfs = True
        self.child = None
        self.child_started = 0.0
        self.next_sample = 0.0
        self.peak: dict | None = None
        self.recorded: dict | None = None
        self.warned = False
        # 24/12/2026: the latest sample, read by the runner when an instance exits (session.json ``instance_ends``).
        self.last: dict | None = None

    def _sysfs(self):
        if not self.sysfs: return None
        card = main_card(sysfs_cards(self.root))
        # No card publishes the values on this machine: not looked for again this session.
        if card is None: self.sysfs = False
        return card

    def _smi(self, now: float):
        """The answer of a run started earlier, if it is done; starts the next run when it is due."""
        card = None
        if self.child is not None:
            code = self.child.poll()
            if code is None and now - self.child_started < self.smi_timeout: return None
            if code is None:
                try: self.child.kill(); self.child.wait(timeout=1)
                except (OSError, subprocess.SubprocessError): pass
            else:
                try: card = main_card(parse_nvidia_smi(self.child.stdout.read() if code == 0 else ''))
                except (OSError, ValueError, AttributeError): card = None
            try: self.child.stdout.close()
            except (OSError, AttributeError): pass
            self.child = None
        return card

    def tick(self):
        now = self.clock()
        card = self._smi(now) if self.child is not None else None
        if card is None and now >= self.next_sample:
            card = self._sysfs()
            if card is not None:
                self.next_sample = now + self.interval
            elif self.smi and self.child is None:
                try:
                    self.child = self.popen(SMI_COMMAND, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
                    self.child_started = now
                except (OSError, ValueError, subprocess.SubprocessError):
                    self.smi = False
                self.next_sample = now + self.smi_interval
        if card is None: return None, None
        return self._sample(*card)

    def _sample(self, used: int, total: int):
        self.last = {'used_mib': used, 'total_mib': total}
        if self.peak is None or used / total > self.peak['used_mib'] / self.peak['total_mib']:
            self.peak = {'used_mib': used, 'total_mib': total}
        record = None
        # session.json is rewritten when the peak rose by 64 MiB at least, or reached the threshold.
        if self.recorded is None or self.peak['used_mib'] - self.recorded['used_mib'] >= 64 \
                or (is_full(self.peak) and not is_full(self.recorded)):
            record = self.recorded = dict(self.peak)
        line = None
        if not self.warned and is_full({'used_mib': used, 'total_mib': total}):
            self.warned = True
            line = full_line(used, total)
        return record, line

    def close(self):
        if self.child is not None:
            try: self.child.kill(); self.child.wait(timeout=1)
            except (OSError, subprocess.SubprocessError): pass
            try: self.child.stdout.close()
            except (OSError, AttributeError): pass
            self.child = None
