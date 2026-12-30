"""Short text typed with the controller alone, into the player's own game window (27 December 2026, School Labyrinth).

A guest joined School Labyrinth by typing the host's numeric room code in a text field. In a session there is no on-screen
keyboard (Steam's keyboard does not reach the nested displays), so a player with only a controller was stuck there. The
same happens with every game that asks for a room code, an address or a name.

**Text entry mode**, for every player of every session (one thread per player, started by the runner):

- hold Back (Select, View) and press Y: the mode starts; the same combination leaves it without Enter;
- D-pad up/down: the character in progress changes within its group (digits, A–Z, a–z, then ``. - _ : / @`` and space);
  it is shown in the game's own field (BackSpace, then the new character), no overlay;
- LB/RB: previous/next group; D-pad right or A: keep the character and go to the next one;
- D-pad left or B: erase (the character in progress, otherwise the one before it);
- X: Tab (next field), Y: Shift+Tab (previous field), without the mouse;
- Start: Enter, and the mode ends.

Up/down stay inside one group so that a numeric field never receives a letter: a refused letter followed by BackSpace would
erase a digit already typed.

**The game must not also react to the D-pad.** The thread reads the player's controller node (the one the sandbox gives
that game) and takes it exclusively (``EVIOCGRAB``) while the mode is on: the game, and a controller translation
(``input_mapper.py``) when the handler has one, receive nothing from that controller during the mode. The grab is taken
only once every button is released and the D-pad and sticks are at rest, and given back the same way: the game sees the
release of Back and Y before the mode, and never sees the presses made during it, so no button stays down in it. With a
translation, ``input_mapper.py`` swallows the combination itself (Back's key deferred, Back + Y sends neither key). A game
reading its controller natively still sees those first presses (nothing can hold an event already sent). A game reading its
controller through ``hidraw`` is not held by the grab; the log says when the grab could not be taken.

**Only this player's display.** The keys are typed with ``xdotool`` in the X display of this player's game (the nested
Xwayland of its gamescope, found under the player's process as in ``console_typer``), never another one.

Bounded and robust: a controller lost ends the mode (its grab ends with the closed node) and the same controller is taken
back when it returns; the session's end, the game's end or two minutes without a press end it too. Each change of mode is
written to the session log, never the text typed. Off for a game whose handler sets ``"splitdeck_text_entry": false``.
"""
from __future__ import annotations

import errno
import os
import re
import select
import struct
import subprocess
import threading
import time
from pathlib import Path

if __package__:
    from . import console_typer
else:
    import console_typer

GROUPS = ('0123456789', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz', '.-_:/@ ')
GROUP_NAMES = ('chiffres', 'majuscules', 'minuscules', 'symboles')

EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
SYN_DROPPED = 3
BTN_A, BTN_B, BTN_X, BTN_Y, BTN_LB, BTN_RB, BTN_BACK, BTN_START = 304, 305, 307, 308, 310, 311, 314, 315
# Some drivers (hid-steam) report the D-pad as buttons, most as the hat axes 16/17.
DPAD_BUTTONS = {544: 'up', 545: 'down', 546: 'left', 547: 'right'}
HAT_X, HAT_Y = 16, 17
STICKS, TRIGGERS = (0, 1, 3, 4), (2, 5)

EVENT = struct.Struct('llHHi')
# _IOW('E', 0x90, int): exclusive use of an input device; ``_IOC(READ, 'E', 0x18, 96)``: its current keys.
EVIOCGRAB = (1 << 30) | (4 << 16) | (ord('E') << 8) | 0x90
KEY_BYTES = 96
EVIOCGKEY = (2 << 30) | (KEY_BYTES << 16) | (ord('E') << 8) | 0x18
EVIOCGABS = 0x80184540

OFF, ARMING, ON, DISARMING = 'off', 'arming', 'on', 'disarming'
# The grab waits this long at most for the controller to be at rest (a button stuck down must not keep the mode away).
SETTLE = 3.0
# Without a press for this long, the mode ends on its own: a player who forgot it gets the controller back in the game.
IDLE_EXIT = 120.0
WAIT_IDLE, WAIT_SETTLE = 0.5, 0.1
XDOTOOL_TIMEOUT = 5.0
NODE = re.compile(r'/dev/input/event\d+')


def at_rest(held, hats: dict, axes: dict, limits: dict) -> bool:
    """No button down, D-pad centred, sticks near their centre and triggers near their low end."""
    if held or any(hats.values()): return False
    for code, value in axes.items():
        if code not in limits: continue
        low, high = limits[code]
        if high <= low: continue
        position = (value - low) / (high - low)
        if code in STICKS and abs(position - .5) > .2: return False
        if code in TRIGGERS and position > .25: return False
    return True


class TextEntry:
    """The mode for one player. ``driver``: ``prepare() -> str`` (the display, '' when none), ``grab(bool) -> bool``,
    ``key(name)``, ``type(char)``, ``log(text)``. Feed it every controller event; call ``tick`` when nothing comes."""

    def __init__(self, driver, player: int, clock=time.monotonic, settle: float = SETTLE, idle_exit: float = IDLE_EXIT):
        self.driver, self.player, self.clock = driver, player, clock
        self.settle, self.idle_exit = settle, idle_exit
        self.state = OFF
        self.held: set[int] = set()
        self.hats = {HAT_X: 0, HAT_Y: 0}
        self.axes: dict[int, int] = {}
        self.limits: dict[int, tuple[int, int]] = {}
        self.grabbed = False
        self.since = 0.0
        self.last_press = 0.0
        self.ending = ''
        self.display = ''
        self._reset_text()

    def _reset_text(self):
        self.group, self.index, self.pending = 0, None, False

    @property
    def capturing(self) -> bool:
        return self.state != OFF

    def wait(self) -> float:
        """How long the reader may wait for the next event."""
        return WAIT_SETTLE if self.state in (ARMING, DISARMING) else WAIT_IDLE

    # ---- controller events
    def event(self, kind: int, code: int, value: int):
        if kind == EV_KEY:
            if value == 2: return             # autorepeat
            if value:
                if code in self.held: return
                self.held.add(code)
                self._press(DPAD_BUTTONS.get(code, code))
            else: self.held.discard(code)
        elif kind == EV_ABS:
            if code in self.hats:
                old, self.hats[code] = self.hats[code], value
                if value and value != old:
                    self._press(('left' if value < 0 else 'right') if code == HAT_X else ('up' if value < 0 else 'down'))
            else: self.axes[code] = value
        self.tick()

    def resync(self, held: set[int]):
        """The keys read again after events were lost (``SYN_DROPPED``)."""
        self.held = set(held)

    def tick(self):
        now = self.clock()
        if self.state == ARMING and (self._rest() or now - self.since >= self.settle):
            self.grabbed = bool(self.driver.grab(True))
            self.state, self.last_press = ON, now
            self.driver.log(f'saisie de texte du joueur {self.player} : activée ({self.display})'
                            + ('' if self.grabbed else ' · sans exclusivité, le jeu voit aussi la manette'))
        elif self.state == ON and now - self.last_press >= self.idle_exit:
            self._leave(f'désactivée après {int(self.idle_exit // 60)} min sans appui')
        elif self.state == DISARMING and (self._rest() or now - self.since >= self.settle):
            self._release()
            self.state = OFF
            self.driver.log(f'saisie de texte du joueur {self.player} : {self.ending}')

    def lost(self):
        """The controller went away: its grab ended with its node."""
        was = self.state
        self.state, self.grabbed = OFF, False
        self.held.clear(); self.hats = {HAT_X: 0, HAT_Y: 0}; self.axes.clear()
        if was != OFF: self.driver.log(f'saisie de texte du joueur {self.player} : manette perdue, mode fermé')

    def stop(self):
        """The session or the game ends: the controller is given back."""
        if self.state != OFF:
            self._release()
            self.state = OFF
            self.driver.log(f'saisie de texte du joueur {self.player} : fermée avec la session')

    # ---- internals
    def _rest(self) -> bool:
        return at_rest(self.held, self.hats, self.axes, self.limits)

    def _release(self):
        if self.grabbed:
            self.driver.grab(False)
            self.grabbed = False

    def _leave(self, ending: str):
        self.state, self.since, self.ending = DISARMING, self.clock(), ending
        self.tick()

    def _press(self, button):
        if button == BTN_Y and BTN_BACK in self.held:
            if self.state == OFF: self._arm()
            elif self.state == ON: self._leave('désactivée')
            return
        if self.state != ON: return
        self.last_press = self.clock()
        if button in ('up', 'down'):
            size = len(GROUPS[self.group])
            step = 1 if button == 'up' else -1
            base = self.index if self.index is not None else (-1 if step > 0 else 0)
            self._show(self.group, (base + step) % size)
        elif button in (BTN_LB, BTN_RB):
            self._show((self.group + (1 if button == BTN_RB else -1)) % len(GROUPS), 0)
        elif button in ('right', BTN_A):
            self.pending = False
        elif button in ('left', BTN_B):
            self.driver.key('BackSpace')
            self.pending = False
        elif button == BTN_X:
            self.pending = False
            self.driver.key('Tab')
        elif button == BTN_Y:
            self.pending = False
            self.driver.key('shift+Tab')
        elif button == BTN_START:
            self.pending = False
            self.driver.key('Return')
            self._leave('validée (Entrée) et désactivée')

    def _arm(self):
        self.display = self.driver.prepare()
        if not self.display:
            self.driver.log(f'saisie de texte du joueur {self.player} : fenêtre du jeu introuvable, mode non activé')
            return
        self._reset_text()
        self.state, self.since = ARMING, self.clock()
        self.tick()

    def _show(self, group: int, index: int):
        if self.pending: self.driver.key('BackSpace')
        self.driver.type(GROUPS[group][index])
        self.group, self.index, self.pending = group, index, True


class Xdotool:
    """Keys typed in one X display only."""

    def __init__(self, path: str, display: str, run=subprocess.run):
        self.path, self.display, self.runner = path, display, run

    def _x(self, *args: str) -> bool:
        try:
            done = self.runner([self.path, *args], env={**os.environ, 'DISPLAY': self.display},
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=XDOTOOL_TIMEOUT)
        except (OSError, subprocess.SubprocessError): return False
        return getattr(done, 'returncode', 0) == 0

    def key(self, name: str) -> bool: return self._x('key', '--delay', '40', name)
    def type(self, char: str) -> bool: return self._x('type', '--delay', '40', '--', char)


class Watcher:
    """One player's controller, read during the session. ``run`` blocks (call it in a thread)."""

    def __init__(self, node: str, pid: int, player: int, log, done, xdotool: str, *, proc: Path = Path('/proc'),
                 own: str | None = None, run=subprocess.run, opener=None, ioctl=None, clock=time.monotonic,
                 pause=None):
        import fcntl
        self.node, self.pid, self.player, self.log_line, self.done = node, pid, player, log, done
        self.xdotool, self.proc, self.runner = xdotool, proc, run
        self.own = os.environ.get('DISPLAY', '') if own is None else own
        self.opener = opener or (lambda path: os.open(path, os.O_RDONLY | os.O_NONBLOCK))
        self.ioctl = ioctl or fcntl.ioctl
        self.closing = threading.Event()
        self.pause = pause or self.closing.wait
        self.fd: int | None = None
        self.keys: Xdotool | None = None
        self.entry = TextEntry(self, player, clock=clock)

    # ---- driver of TextEntry
    def prepare(self) -> str:
        display = console_typer.display_of(self.pid, self.own, self.proc)
        self.keys = Xdotool(self.xdotool, display, self.runner) if display else None
        return display

    def grab(self, on: bool) -> bool:
        if self.fd is None: return False
        try:
            self.ioctl(self.fd, EVIOCGRAB, 1 if on else 0)
            return True
        except OSError: return False

    def key(self, name: str):
        if self.keys: self.keys.key(name)

    def type(self, char: str):
        if self.keys: self.keys.type(char)

    def log(self, text: str): self.log_line(text)

    # ---- reading
    def _finished(self) -> bool:
        return self.closing.is_set() or bool(self.done())

    def limits(self, fd: int) -> dict:
        found = {}
        for code in (*STICKS, *TRIGGERS):
            buf = bytearray(24)
            try: self.ioctl(fd, EVIOCGABS + code, buf)
            except OSError: continue
            value, low, high, *_ = struct.unpack('6i', buf)
            found[code] = (low, high)
            self.entry.axes[code] = value
        return found

    def keys_down(self, fd: int) -> set[int]:
        bits = bytearray(KEY_BYTES)
        try: self.ioctl(fd, EVIOCGKEY, bits)
        except OSError: return set()
        return {code for code in range(KEY_BYTES * 8) if bits[code // 8] >> (code % 8) & 1}

    def pump(self, fd: int) -> bool:
        """Read until the session or game ends (False) or the controller is lost (True)."""
        dropping = False
        while not self._finished():
            try: ready, _, _ = select.select([fd], [], [], self.entry.wait())
            except (OSError, ValueError): return True
            if ready:
                try: data = os.read(fd, EVENT.size * 64)
                except OSError as error:
                    if error.errno in (errno.ENODEV, errno.EIO, errno.EBADF): return True
                    if error.errno == errno.EAGAIN: continue
                    raise
                if not data or len(data) % EVENT.size: return True
                for offset in range(0, len(data), EVENT.size):
                    _, _, kind, code, value = EVENT.unpack_from(data, offset)
                    if kind == EV_SYN:
                        if code == SYN_DROPPED: dropping = True
                        elif dropping:
                            dropping = False
                            self.entry.resync(self.keys_down(fd))
                        continue
                    if not dropping: self.entry.event(kind, code, value)
            self.entry.tick()
        return False

    def run(self) -> None:
        if __package__:
            from . import input_mapper
        else:
            import input_mapper
        node = self.node
        wanted = input_mapper.identity(node)
        try:
            while not self._finished():
                try: self.fd = self.opener(node)
                except OSError as error:
                    self.log_line(f'saisie de texte du joueur {self.player} : manette illisible ({error.strerror or error})')
                    return
                self.entry.limits = self.limits(self.fd)
                lost = self.pump(self.fd)
                if lost: self.entry.lost()
                else: self.entry.stop()
                self._close()
                if not lost or not wanted: return
                # The same controller is taken back when it returns (input_mapper's rules).
                known = input_mapper.event_nodes() - {os.path.basename(node)}
                node = ''
                while not node and not self._finished():
                    self.pause(1.0)
                    node = input_mapper.find_node(wanted, known=known) or ''
        finally:
            if self.fd is not None:
                self.entry.stop()
                self._close()

    def _close(self):
        if self.fd is None: return
        try: os.close(self.fd)   # also ends a grab still held
        except OSError: pass
        self.fd = None

    def stop(self):
        self.closing.set()


def start(rows, log, stopped, which=None) -> list[tuple[Watcher, threading.Thread]]:
    """One watcher per player whose row allows the mode. ``rows``: (enabled, node, pid, player number, alive())."""
    rows = [row for row in rows if row[0] and isinstance(row[1], str) and NODE.fullmatch(row[1])]
    if not rows: return []
    import shutil
    xdotool = (which or shutil.which)('xdotool')
    if not xdotool:
        log('saisie de texte à la manette indisponible (xdotool absent)')
        return []
    started = []
    for _, node, pid, player, alive in rows:
        watcher = Watcher(node, pid, player, log, lambda alive=alive: stopped() or not alive(), xdotool)
        thread = threading.Thread(target=watcher.run, name=f'text-entry-{player}', daemon=True)
        thread.start()
        started.append((watcher, thread))
    return started


def stop(started, timeout: float = 2.0) -> None:
    """Every watcher stopped, each grab given back; bounded wait."""
    for watcher, _ in started or (): watcher.stop()
    end = time.monotonic() + timeout
    for _, thread in started or ():
        thread.join(max(0.0, end - time.monotonic()))
