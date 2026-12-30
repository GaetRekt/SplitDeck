"""Console commands typed into a player's game (20 December 2026, Ground Branch).

Some Unreal games only host or join from their console: Ground Branch ignores a map on its command line and in
``-ExecCmds`` (its menu loads afterwards), « Create Server » does nothing under the Steam emulator and its server browser
stays empty. A player types ``open Arena?listen`` to host and ``open steam.<host Steam64 id>`` to join. This module types
those lines for each player, in that player's own X display (the nested Xwayland of its gamescope), with ``xdotool``:

1. the display is read from the environment of the game's processes, under the player's process;
2. once a visible window exists there (``window``, a case-insensitive name fragment), ``delay`` seconds more for the menu;
3. ``key`` opens the console, each command is typed, then Enter;
4. a host with a ``udp_port`` check types again every ``retry`` seconds (``tries`` at most) until its game process holds
   that UDP port (Steam's query port once a listen server runs); then the guests start, each after its own ``delay``.

Nothing is typed into any other display, nothing runs when ``xdotool`` is missing (the profile's notes keep the steps),
and every wait is bounded. ``spec`` (from the handler's ``splitdeck_console``, per slot):
``{'key': 'grave', 'window': 'ground branch', 'delay': 90, 'commands': [...], 'role': 'host'|'guest',
'udp_port': 27015, 'retry': 30, 'tries': 4, 'close': False, 'click': [x, y]}`` (``close``: press the key once more after
the lines, for a console that stays open; ``click``: click that point of the game window before each line, for a console
whose input field needs it)."""
from __future__ import annotations

import os
import re
import subprocess
import threading
import time
from pathlib import Path

KEYS = ('grave', 'asciitilde', 'F1', 'F2', 'Insert', 'Home', 'twosuperior')
LINE = re.compile(r'^[\x20-\x7e]{1,200}$')
WINDOW = re.compile(r'^[\x20-\x7e]{1,80}$')
FIND_TIMEOUT = 300.0
STEP = 2.0


def parse(raw) -> dict | None:
    """``splitdeck_console``: {key, window, host: {delay, commands, udp_port?, retry?, tries?}, guest: {delay, commands}}."""
    if raw is None: return None
    if not isinstance(raw, dict): raise ValueError('splitdeck_console : objet attendu')
    key = raw.get('key', 'grave')
    if key not in KEYS: raise ValueError('splitdeck_console : touche de console inconnue')
    window = raw.get('window', '')
    if not isinstance(window, str) or (window and not WINDOW.match(window)): raise ValueError('splitdeck_console : window invalide')
    close = raw.get('close', False)
    if type(close) is not bool: raise ValueError('splitdeck_console : close doit être vrai ou faux')
    click = raw.get('click')
    if click is not None and (not isinstance(click, list) or len(click) != 2
                              or not all(type(v) is int and 0 <= v <= 4096 for v in click)):
        raise ValueError('splitdeck_console : click [x, y] attendu')
    out = {'key': key, 'window': window, 'close': close, 'click': click}
    for role in ('host', 'guest'):
        part = raw.get(role)
        if part is None: continue
        if not isinstance(part, dict): raise ValueError(f'splitdeck_console : {role} invalide')
        commands = part.get('commands')
        if not isinstance(commands, list) or not 1 <= len(commands) <= 4 or not all(isinstance(c, str) and LINE.match(c) for c in commands):
            raise ValueError(f'splitdeck_console : {role}.commands, une à quatre lignes imprimables attendues')
        delay = part.get('delay', 60)
        if type(delay) is not int or not 0 <= delay <= 600: raise ValueError(f'splitdeck_console : {role}.delay entre 0 et 600 s')
        row = {'commands': list(commands), 'delay': delay}
        if role == 'host':
            port = part.get('udp_port')
            if port is not None and (type(port) is not int or not 1 <= port <= 65535): raise ValueError('splitdeck_console : host.udp_port invalide')
            retry, tries = part.get('retry', 30), part.get('tries', 4)
            if type(retry) is not int or not 5 <= retry <= 300 or type(tries) is not int or not 1 <= tries <= 10:
                raise ValueError('splitdeck_console : host.retry (5–300 s) et host.tries (1–10) attendus')
            row.update(udp_port=port, retry=retry, tries=tries)
        out[role] = row
    if 'host' not in out and 'guest' not in out: raise ValueError('splitdeck_console : host ou guest attendu')
    return out


def for_slot(spec: dict | None, slot: int, substitute) -> dict | None:
    """The part of ``spec`` for this player, commands expanded (``substitute``: the handler's variables, $HOST_STEAMID)."""
    if not spec: return None
    role = 'host' if slot == 0 else 'guest'
    part = spec.get(role)
    if not part: return None
    return {'key': spec['key'], 'window': spec.get('window', ''), 'close': spec.get('close', False), 'click': spec.get('click'),
            'role': role, **part,
            'commands': [substitute(line) for line in part['commands']]}


def descendants(pid: int, proc: Path = Path('/proc')) -> list[int]:
    """Every process under ``pid`` (bounded walk of /proc)."""
    parents: dict[int, list[int]] = {}
    try: names = os.listdir(proc)
    except OSError: return []
    for name in names[:20000]:
        if not name.isdigit(): continue
        try: stat = (proc / name / 'stat').read_text(errors='replace')
        except OSError: continue
        try: parent = int(stat.rsplit(')', 1)[1].split()[1])
        except (IndexError, ValueError): continue
        parents.setdefault(parent, []).append(int(name))
    out, queue = [], [pid]
    while queue and len(out) < 4000:
        for child in parents.get(queue.pop(), []):
            out.append(child); queue.append(child)
    return out


def display_of(pid: int, own: str, proc: Path = Path('/proc')) -> str:
    """The X display a process under ``pid`` was given (``DISPLAY``), other than the runner's own; '' when none yet."""
    for child in descendants(pid, proc):
        try: env = (proc / str(child) / 'environ').read_bytes().split(b'\0')
        except OSError: continue
        for item in env:
            if item.startswith(b'DISPLAY='):
                value = item[8:].decode('ascii', 'replace')
                if re.fullmatch(r':\d{1,3}', value) and value != own: return value
    return ''


def holds_udp_port(pid: int, port: int, proc: Path = Path('/proc')) -> bool:
    """A process under ``pid`` has a UDP socket bound to ``port`` (any address, IPv4 or IPv6)."""
    inodes = set()
    for line in (_read(proc / 'net' / 'udp') + _read(proc / 'net' / 'udp6')).splitlines()[1:]:
        fields = line.split()
        if len(fields) > 9 and fields[1].rsplit(':', 1)[-1].upper() == f'{port:04X}': inodes.add(fields[9])
    if not inodes: return False
    for child in [pid, *descendants(pid, proc)]:
        try: fds = os.listdir(proc / str(child) / 'fd')
        except OSError: continue
        for fd in fds[:4096]:
            try: target = os.readlink(proc / str(child) / 'fd' / fd)
            except OSError: continue
            if target.startswith('socket:[') and target[8:-1] in inodes: return True
    return False


def _read(path: Path) -> str:
    try: return path.read_text(errors='replace')
    except OSError: return ''


class Typer:
    """One player's console lines. ``run`` blocks (call it in a thread); ``hosted`` is set once the host's server runs."""

    def __init__(self, spec: dict, pid: int, log, hosted: threading.Event, stopped=lambda: False,
                 xdotool: str = 'xdotool', run=subprocess.run, sleep=time.sleep, clock=time.monotonic,
                 proc: Path = Path('/proc'), own: str | None = None):
        self.spec, self.pid, self.log, self.hosted, self.stopped = spec, pid, log, hosted, stopped
        self.xdotool, self.runner, self.pause, self.clock, self.proc = xdotool, run, sleep, clock, proc
        self.own = os.environ.get('DISPLAY', '') if own is None else own

    def _x(self, display: str, *args: str) -> str:
        try:
            done = self.runner([self.xdotool, *args], env={**os.environ, 'DISPLAY': display}, capture_output=True, text=True, timeout=20)
            return done.stdout or ''
        except (OSError, subprocess.SubprocessError): return ''

    def _wait(self, seconds: float) -> bool:
        end = self.clock() + seconds
        while self.clock() < end:
            if self.stopped(): return False
            self.pause(min(STEP, max(0.0, end - self.clock())))
        return not self.stopped()

    def _find(self) -> str:
        end = self.clock() + FIND_TIMEOUT
        while self.clock() < end and not self.stopped():
            display = display_of(self.pid, self.own, self.proc)
            if display and self._x(display, 'search', '--onlyvisible', '--name', self.spec.get('window') or '.').strip():
                return display
            self.pause(STEP)
        return ''

    def type_lines(self, display: str):
        self._x(display, 'mousemove', '400', '300')
        # A console that stays open after Enter (``close``: Jedi Academy, Half-Life, Medal of Honor) is opened once for every
        # line and closed after them; one that closes on Enter (Unreal) is opened again for each line.
        stays_open = bool(self.spec.get('close'))
        for index, line in enumerate(self.spec['commands']):
            if index == 0 or not stays_open:
                self._x(display, 'key', self.spec['key'])
                self.pause(1.5)
            # 20/12/2026 (Medal of Honor: Allied Assault): a console drawn as a window types only once its field is clicked.
            if self.spec.get('click'):
                self._x(display, 'mousemove', *map(str, self.spec['click']))
                self._x(display, 'click', '1')
                self.pause(0.3)
            self._x(display, 'type', '--delay', '60', line)
            self.pause(0.5)
            self._x(display, 'key', 'Return')
            self.pause(2.0)
        if stays_open: self._x(display, 'key', self.spec['key'])

    def run(self) -> bool:
        role = self.spec.get('role')
        if role == 'guest' and not self._hosted_or_stopped(): return False
        display = self._find()
        if not display:
            self.log(f"console du joueur {'1' if role == 'host' else 'invité'} : fenêtre du jeu introuvable, rien tapé")
            if role == 'host': self.hosted.set()
            return False
        if not self._wait(self.spec.get('delay', 60)): return False
        port, tries = self.spec.get('udp_port'), self.spec.get('tries', 1) if role == 'host' else 1
        for attempt in range(1, tries + 1):
            self.type_lines(display)
            self.log(f"console ({role}, {display}) : {' ; '.join(self.spec['commands'])}" + (f' · essai {attempt}' if attempt > 1 else ''))
            if role != 'host' or not port: break
            if self._until_port(port, self.spec.get('retry', 30)):
                self.log(f'console : serveur de l’hôte prêt (UDP {port})')
                break
        if role == 'host': self.hosted.set()
        return True

    def _hosted_or_stopped(self) -> bool:
        end = self.clock() + FIND_TIMEOUT + 600
        while not self.hosted.is_set():
            if self.stopped() or self.clock() >= end: return False
            self.pause(STEP)
        return True

    def _until_port(self, port: int, seconds: float) -> bool:
        end = self.clock() + seconds
        while self.clock() < end and not self.stopped():
            if holds_udp_port(self.pid, port, self.proc): return True
            self.pause(STEP)
        return False


def start(rows: list[tuple[dict, int]], log, stopped, which=None) -> list[threading.Thread]:
    """One thread per player with console lines; [] when there are none or ``xdotool`` is missing (said once)."""
    rows = [(spec, pid) for spec, pid in rows if spec]
    if not rows: return []
    import shutil
    xdotool = (which or shutil.which)('xdotool')
    if not xdotool:
        log('console : xdotool absent, commandes à taper à la main (notes du jeu)')
        return []
    hosted = threading.Event()
    if not any(spec.get('role') == 'host' for spec, _ in rows): hosted.set()
    threads = []
    for spec, pid in rows:
        typer = Typer(spec, pid, log, hosted, stopped=stopped, xdotool=xdotool)
        thread = threading.Thread(target=typer.run, name=f'console-{spec.get("role")}', daemon=True)
        thread.start(); threads.append(thread)
    return threads
