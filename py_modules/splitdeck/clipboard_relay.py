"""A clipboard shared by the players' displays (23 December 2026, Pizza House Simulator).

Each player's game runs in its own X display (the nested Xwayland of its gamescope), so each has its own CLIPBOARD
selection. A host that copies an invitation code (Pizza House Simulator: a key copies it) leaves it in its own display,
and the guest's « Join Game » field cannot paste it. During a session this module reads every player's CLIPBOARD once a
second and, when one changes, offers the new text in the other players' displays, where Ctrl+V pastes it.

- Only short text is relayed: valid UTF-8, 256 bytes at most, no control character (one final line break is dropped).
- Nothing is typed into any window: the text is only offered as the other displays' clipboard.
- A text written by the relay is remembered for each display, so it never comes back as a new copy (no loop).
- The tool is ``xclip`` (``xsel`` when only that one is installed). Without either, one log line and nothing else.
- Every call is bounded (2 s per read), the thread is a daemon and stops with the session, and the processes that
  hold a relayed text are ended when the session stops (they also end with their display's X server).
- The log names the player and the length, never the text.
- Off by default (27 December 2026): only a handler with ``"splitdeck_share_clipboard": true`` starts it, a game whose
  guest pastes a code the host copied. The automatic setup turns it on with its ``@clip`` variant only."""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
from pathlib import Path

if __package__:
    from . import console_typer
else:
    import console_typer

MAX_BYTES = 256
POLL = 1.0
READ_TIMEOUT = 2.0
UNAVAILABLE = 'presse-papiers partagé indisponible (xclip ou xsel absent)'
# The read prints the text on stdout; the write reads it on stdin, then holds the selection in the foreground until
# another program takes it (or the display closes), so the relay can end it.
TOOLS = {
    'xclip': {'read': ['-selection', 'clipboard', '-o', '-t', 'UTF8_STRING'],
              'write': ['-selection', 'clipboard', '-i', '-quiet']},
    'xsel': {'read': ['--clipboard', '--output'],
             'write': ['--clipboard', '--input', '--nodetach']},
}


def clean(raw: bytes | None) -> str | None:
    """The text to relay, or None: empty, longer than ``MAX_BYTES``, not UTF-8 or holding a control character."""
    if not raw: return None
    if raw.endswith(b'\r\n'): raw = raw[:-2]
    elif raw.endswith(b'\n'): raw = raw[:-1]
    if not raw or len(raw) > MAX_BYTES: return None
    try: text = raw.decode('utf-8')
    except UnicodeDecodeError: return None
    if any(ord(c) < 0x20 or 0x7f <= ord(c) < 0xa0 for c in text): return None
    return text


def find_tool(which=shutil.which) -> tuple[str, str] | None:
    """(name, path) of the first tool installed, or None."""
    for name in TOOLS:
        path = which(name)
        if path: return name, path
    return None


class Relay:
    """The players' clipboards. ``run`` blocks (call it in a thread); ``stop`` ends it and the held selections."""

    def __init__(self, pids: list[int], log, stopped=lambda: False, tool: tuple[str, str] = ('xclip', 'xclip'),
                 run=subprocess.run, popen=subprocess.Popen, sleep=None, proc: Path = Path('/proc'),
                 own: str | None = None, poll: float = POLL):
        self.pids, self.log, self.stopped = list(pids), log, stopped
        self.name, self.path = tool
        self.runner, self.popen, self.proc, self.poll = run, popen, proc, poll
        self.own = os.environ.get('DISPLAY', '') if own is None else own
        self.displays: dict[int, str] = {}      # player index -> display
        self.seen: dict[str, str | None] = {}   # display -> last text read there or written there by the relay
        self.owners: dict[str, subprocess.Popen] = {}
        self.shared: str | None = None
        self.lock = threading.Lock()
        self.closed = threading.Event()
        # The default pause ends as soon as the relay is stopped.
        self.pause = sleep or self.closed.wait

    def _env(self, display: str) -> dict:
        return {**os.environ, 'DISPLAY': display}

    def read(self, display: str) -> str | None:
        try:
            done = self.runner([self.path, *TOOLS[self.name]['read']], env=self._env(display), stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=READ_TIMEOUT)
        except (OSError, subprocess.SubprocessError): return None
        if getattr(done, 'returncode', 0) != 0: return None
        return clean(done.stdout)

    def write(self, display: str, text: str) -> bool:
        with self.lock:
            if self.closed.is_set(): return False
            self._end(self.owners.pop(display, None))
            try:
                child = self.popen([self.path, *TOOLS[self.name]['write']], env=self._env(display), stdin=subprocess.PIPE,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError: return False
            self.owners[display] = child
        try:
            child.stdin.write(text.encode('utf-8'))
            child.stdin.close()
        except (OSError, ValueError): return False
        return True

    @staticmethod
    def _end(child) -> None:
        if child is None or child.poll() is not None: return
        try:
            child.terminate()
            child.wait(timeout=.5)
        except subprocess.TimeoutExpired:
            try: child.kill(); child.wait(timeout=.5)
            except (OSError, subprocess.SubprocessError): pass
        except OSError: pass

    def discover(self) -> None:
        for index, pid in enumerate(self.pids):
            if index in self.displays: continue
            display = console_typer.display_of(pid, self.own, self.proc)
            if not display or display in self.displays.values(): continue
            self.displays[index] = display
            # Each display is new with the session: a text already there was copied during it, and is relayed by
            # ``tick``. A player whose display appears after a relay gets the shared text instead.
            self.seen[display] = None
            if self.shared is not None and self.write(display, self.shared):
                self.seen[display] = self.shared

    def tick(self) -> None:
        self.discover()
        for index, display in list(self.displays.items()):
            if self.stopped() or self.closed.is_set(): return
            text = self.read(display)
            previous, self.seen[display] = self.seen.get(display), text
            if text is None or text == previous: continue
            self.shared = text
            sent = 0
            for other in self.displays.values():
                if other == display or self.seen.get(other) == text: continue
                if self.write(other, text):
                    self.seen[other] = text
                    sent += 1
            if sent:
                self.log(f'presse-papiers du joueur {index + 1} partagé avec {sent} autre(s) joueur(s) '
                         f"({len(text.encode('utf-8'))} octets)")

    def run(self) -> None:
        while not self.stopped() and not self.closed.is_set():
            try: self.tick()
            except Exception as error:  # never an error that stops the session: say it once and end the relay
                self.log(f'presse-papiers partagé arrêté : {type(error).__name__}')
                return
            self.pause(self.poll)

    def stop(self) -> None:
        with self.lock:
            self.closed.set()
            owners, self.owners = list(self.owners.values()), {}
        for child in owners: self._end(child)


def start(pids: list[int], log, stopped, enabled: bool = False, which=None) -> tuple[Relay | None, threading.Thread | None]:
    """The relay's thread for a session of two players or more; (None, None) when off or without a tool (said once)."""
    if not enabled or len(pids) < 2: return None, None
    tool = find_tool(which or shutil.which)
    if not tool:
        log(UNAVAILABLE)
        return None, None
    relay = Relay(pids, log, stopped, tool)
    thread = threading.Thread(target=relay.run, name='clipboard-relay', daemon=True)
    thread.start()
    return relay, thread


def stop(relay: Relay | None, thread: threading.Thread | None, timeout: float = 3.0) -> None:
    """Bounded: the thread gets ``timeout`` seconds (a read lasts 2 s at most), then the held selections end."""
    if relay is None: return
    relay.closed.set()
    if thread is not None: thread.join(timeout)
    relay.stop()
