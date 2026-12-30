"""Game controllers seen by the console, read from sysfs, and the one a player presses a button on.

A controller is an evdev node with a south face button (BTN_SOUTH). Each player's game instance later sees only its own
nodes (``/dev/input/eventN``, the ``jsN`` sibling and the ``hidraw`` nodes are hidden from the others)."""
from __future__ import annotations

import ctypes
import errno
import fcntl
import os
import re
import select
import struct
import time
from pathlib import Path

SYS_INPUT = Path('/sys/class/input')
BTN_SOUTH = 0x130
BTN_EAST = 0x131
BTN_START = 0x13b
EV_KEY = 0x01
STEAM_VIRTUAL = '28de:11ff'          # Steam Input's virtual pads
NOT_CONTROLLERS = ('2e8a:00c0',)     # boards SDL takes for a pad (Raspberry Pi Pico)
_EVENT = struct.Struct('llHHi')      # struct input_event on 64-bit Linux
# Force feedback (linux/input.h): the rumble effect a player feels when SplitDeck asks « which controller is this? ».
EV_FF = 0x15
FF_RUMBLE = 0x50
RUMBLE_MS = 400
RUMBLE_STRENGTH = 0xC000
# struct ff_effect: type, id, direction, trigger (button, interval), replay (length, delay), then the effect union, which
# holds a pointer (ff_periodic_effect.custom_data) and so is aligned on it: 48 bytes on 64-bit, 44 on 32-bit.
_POINTER = ctypes.sizeof(ctypes.c_void_p)
_FF_HEAD = struct.Struct('HhHHHHH')
_FF_UNION_AT = (_FF_HEAD.size + _POINTER - 1) // _POINTER * _POINTER
_FF_SIZE = _FF_UNION_AT + (32 if _POINTER == 8 else 28)
EVIOCSFF = (1 << 30) | (_FF_SIZE << 16) | (ord('E') << 8) | 0x80
EVIOCRMFF = (1 << 30) | (struct.calcsize('i') << 16) | (ord('E') << 8) | 0x81
RUMBLE_UNSUPPORTED = 'Vibration non prise en charge par cette manette'
RUMBLE_DENIED = 'Manette inaccessible pour la vibration'


def _read(path: Path) -> str:
    try: return path.read_text(encoding='utf-8', errors='replace').strip()
    except OSError: return ''


def _key_bits(device: Path, kind: str = 'key') -> int:
    words = _read(device / 'capabilities' / kind).split()
    try: return int(''.join(word.rjust(16, '0') for word in words), 16) if words else 0
    except ValueError: return 0


def list_controllers(root: Path = SYS_INPUT, dev: Path = Path('/dev/input')) -> list[dict]:
    """Every controller, in a stable order (Steam's virtual pads after the physical ones)."""
    out = []
    try: nodes = sorted(root.glob('event*'), key=lambda path: int(re.sub(r'\D', '', path.name) or 0))
    except OSError: return []
    for node in nodes[:256]:
        device = node / 'device'
        ident = (_read(device / 'id/vendor') + ':' + _read(device / 'id/product')).lower()
        if ident in NOT_CONTROLLERS or not (_key_bits(device) >> BTN_SOUTH) & 1:
            continue
        siblings = []
        try: siblings = sorted(path.name for path in device.iterdir() if re.fullmatch(r'js\d+', path.name))
        except OSError: pass
        hidraw = []
        try:
            parent = (device / 'device').resolve()
            hid_dir = parent / 'hidraw'
            if hid_dir.is_dir(): hidraw = sorted(path.name for path in hid_dir.iterdir() if re.fullmatch(r'hidraw\d+', path.name))
        except OSError: pass
        out.append({
            'id': node.name,
            'event': str(dev / node.name),
            'js': [str(dev / name) for name in siblings],
            'hidraw': [str(Path('/dev') / name) for name in hidraw],
            'name': _read(device / 'name')[:80] or node.name,
            'ident': ident,
            'uniq': _read(device / 'uniq')[:40],
            'phys': _read(device / 'phys')[:80],
            'steam_virtual': ident == STEAM_VIRTUAL,
            # The kernel says the pad takes a rumble effect (capabilities/ff); virtual pads usually do not.
            'rumble': bool((_key_bits(device, 'ff') >> FF_RUMBLE) & 1),
        })
    out.sort(key=lambda row: (row['steam_virtual'], int(re.sub(r'\D', '', row['id']) or 0)))
    return out


# ---- 30/12/2026: the « Jeu à deux » Steam shortcut replays the last plan, whose node paths (eventN, jsN, hidrawN)
# are the numbers Linux gave the controllers that day. After a restart or a re-plug they change; each player's pad is
# found again by what does not change: its serial (uniq), its port (phys), else its model in the original order.
IDENTITY_KEYS = ('ident', 'name', 'uniq', 'phys')


def identity(row: dict) -> dict:
    """What the plan keeps of a player's controller: its nodes and what names it across a renumbering."""
    return {'event': str(row.get('event') or ''), 'js': [str(item) for item in row.get('js') or []],
            'hidraw': [str(item) for item in row.get('hidraw') or []],
            **{key: str(row.get(key) or '') for key in IDENTITY_KEYS}}


def _number(path: str) -> int:
    return int(re.sub(r'\D', '', os.path.basename(path)) or 0)


def resolve(stored: list, current: list[dict], exists=os.path.exists) -> list:
    """The current controller of each stored one (same order), None when it cannot be found. ``stored`` items come from
    ``identity``; an item without ``ident`` and ``name`` (a plan from before 0.3.327) keeps its node while it exists.
    Order: the same node still showing the same pad, the same serial, the same port and model, then the same model,
    identical pads taken in the order of their original numbers."""
    found: list = [None] * len(stored)
    taken: set = set()
    by_event = {row['event']: row for row in current}

    def claim(index, row):
        found[index] = row
        taken.add(row['event'])

    def free(row): return row['event'] not in taken

    def same_model(want, row): return (row.get('ident') or '', row.get('name') or '') == (want['ident'], want['name'])

    known = [index for index, want in enumerate(stored) if want.get('ident') or want.get('name')]
    for index, want in enumerate(stored):
        if index in known: continue
        row = by_event.get(want.get('event'))
        if row is not None and free(row): claim(index, row)
        elif row is None and want.get('event') and exists(want['event']) and want['event'] not in taken:
            claim(index, dict(want))  # not listed (no view of sysfs): kept as prepared, as before
    for index in known:
        want = stored[index]
        row = by_event.get(want.get('event'))
        if row is not None and free(row) and all((row.get(key) or '') == want.get(key, '') for key in IDENTITY_KEYS):
            claim(index, row)
    for index in known:
        want = stored[index]
        if found[index] is None and want.get('uniq'):
            row = next((row for row in current if free(row) and (row.get('uniq') or '') == want['uniq']), None)
            if row is not None: claim(index, row)
    for index in known:
        want = stored[index]
        if found[index] is None and not want.get('uniq') and want.get('phys'):
            row = next((row for row in current if free(row) and same_model(want, row)
                        and (row.get('phys') or '') == want['phys']), None)
            if row is not None: claim(index, row)
    for index in sorted((index for index in known if found[index] is None and not stored[index].get('uniq')),
                        key=lambda index: _number(stored[index].get('event') or '')):
        row = next((row for row in current if free(row) and same_model(stored[index], row)), None)
        if row is not None: claim(index, row)
    return found


# 25/12/2026: with Steam open, one press on a real pad also arrives from its Steam Input copy (28de:11ff), either first.
# After a press on a virtual pad, the real pad's own press is awaited this long and preferred.
REAL_PAD_WAIT = 0.09


def is_virtual(path: str, root: Path = SYS_INPUT) -> bool:
    """Whether the evdev node ``path`` is one of Steam's virtual pads (read from sysfs)."""
    device = root / os.path.basename(path) / 'device'
    return (_read(device / 'id/vendor') + ':' + _read(device / 'id/product')).lower() == STEAM_VIRTUAL


# 25/12/2026: how often a wait looks at its cancellation (B on the page while « En attente d’un appui sur A… »).
CANCEL_POLL = 0.1


def wait_for_press(paths: list[str], timeout: float = 10.0, buttons=(BTN_SOUTH, BTN_START), opener=os.open,
                   virtual=None, cancel=None) -> str | None:
    """The controller on which a player pressed A (or Start) first, within ``timeout`` seconds; None otherwise. A press
    seen first on a Steam virtual pad waits ``REAL_PAD_WAIT`` for the same press on a real pad, which is preferred. A
    controller that goes away while waiting is dropped (it used to keep select() awake: a whole core until the end).
    ``cancel`` (a threading.Event): once set, the wait ends within ``CANCEL_POLL`` seconds with None."""
    virtual = virtual or is_virtual
    fds = {}
    try:
        for path in paths[:16]:
            try: fds[opener(path, os.O_RDONLY | os.O_NONBLOCK)] = path
            except OSError: continue
        deadline = time.monotonic() + max(0.5, min(float(timeout), 60.0))
        pressed = None
        while fds:
            if cancel is not None and cancel.is_set(): return None
            left = deadline - time.monotonic()
            if left <= 0: return pressed
            ready, _, _ = select.select(list(fds), [], [], left if cancel is None else min(left, CANCEL_POLL))
            for fd in ready:
                try:
                    data = os.read(fd, _EVENT.size * 64)
                except BlockingIOError:
                    continue
                except OSError:
                    data = b''
                if not data:
                    # Unplugged (ENODEV) or closed: never ready-and-empty again.
                    fds.pop(fd)
                    try: os.close(fd)
                    except OSError: pass
                    continue
                for offset in range(0, len(data) - _EVENT.size + 1, _EVENT.size):
                    _, _, kind, code, value = _EVENT.unpack_from(data, offset)
                    if kind == EV_KEY and code in buttons and value == 1:
                        if not virtual(fds[fd]): return fds[fd]
                        if pressed is None:
                            pressed = fds[fd]
                            deadline = min(deadline, time.monotonic() + REAL_PAD_WAIT)
                        break
        return pressed
    finally:
        for fd in fds:
            try: os.close(fd)
            except OSError: pass


def rumble_effect(duration_ms: int = RUMBLE_MS, strength: int = RUMBLE_STRENGTH) -> bytearray:
    """A new (id -1) FF_RUMBLE ``struct ff_effect``, both motors at ``strength`` for ``duration_ms``."""
    data = bytearray(_FF_SIZE)
    _FF_HEAD.pack_into(data, 0, FF_RUMBLE, -1, 0, 0, 0, int(duration_ms), 0)
    struct.pack_into('HH', data, _FF_UNION_AT, int(strength), int(strength))
    return data


def upload_effect(fd: int, effect: bytearray) -> int:
    """EVIOCSFF: the kernel writes the effect's id back into ``effect``."""
    fcntl.ioctl(fd, EVIOCSFF, effect, True)
    return _FF_HEAD.unpack_from(effect, 0)[1]


def erase_effect(fd: int, effect_id: int) -> None:
    fcntl.ioctl(fd, EVIOCRMFF, effect_id)


def rumble(path: str, duration_ms: int = RUMBLE_MS, opener=os.open, sleep=time.sleep) -> dict:
    """Makes one controller vibrate briefly so that the player holding it recognises it. Plays, waits, stops and erases
    the effect; {'ok': False, 'error': ...} when the controller cannot vibrate or cannot be opened."""
    duration_ms = max(50, min(int(duration_ms), 2000))
    try: fd = opener(path, os.O_RDWR | os.O_NONBLOCK)
    except PermissionError: return {'ok': False, 'error': RUMBLE_DENIED}
    except OSError: return {'ok': False, 'error': RUMBLE_UNSUPPORTED}
    effect_id = None
    try:
        effect_id = upload_effect(fd, rumble_effect(duration_ms))
        os.write(fd, _EVENT.pack(0, 0, EV_FF, effect_id, 1))
        sleep(duration_ms / 1000)
        os.write(fd, _EVENT.pack(0, 0, EV_FF, effect_id, 0))
        return {'ok': True}
    except OSError as error:
        return {'ok': False, 'error': RUMBLE_DENIED if error.errno in (errno.EACCES, errno.EPERM) else RUMBLE_UNSUPPORTED}
    finally:
        if effect_id is not None:
            try: erase_effect(fd, effect_id)
            except OSError: pass
        try: os.close(fd)
        except OSError: pass
