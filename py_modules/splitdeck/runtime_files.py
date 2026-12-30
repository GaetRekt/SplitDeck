"""Display sockets and lock files a session leaves behind, and the Game Mode services it can upset (30/12/2026).

Facts seen on a console after a session (Decky 4.0.0, Game Mode): the nested ``kwin_wayland`` had taken the default
socket name ``$XDG_RUNTIME_DIR/wayland-0`` and left it, with its ``.lock``, nobody listening. libwayland clients connect
to ``wayland-0`` when ``WAYLAND_DISPLAY`` is unset, and Flatpak gives an app with ``sockets=fallback-x11;wayland`` that
socket instead of X11 when it exists: RetroArch (Flatpak) closed in two seconds, code 0, at every launch, until the
socket was removed by hand. The players' gamescopes (``gamescope-N``, ``gamescope-N-ei``), Xwayland (``/tmp/.XN-lock``,
``/tmp/.X11-unix/XN``) and KWin's ``kwin-xwayland-eis-socket.*.lock`` were also left after gamescope aborted at stop.

What this module does:

* KWin gets an explicit, session-specific socket name (``splitdeck-<pid>``) when the installed KWin accepts
  ``--socket``: the default names that Game Mode apps fall back to are never taken.
* The names present before KWin starts are recorded in the session state; at the end of the session, at the next
  session start and when the plugin loads, the new ones that no live process serves or locks are removed. A socket is
  live when it is bound in ``/proc/net/unix`` or accepts a connection; a libwayland/libei lock is live while its
  ``flock`` is held; an X lock is live while the PID it names exists. Anything uncertain is kept.
"""
from __future__ import annotations

import errno
import fcntl
import os
import re
import socket
import stat
import subprocess
from pathlib import Path

KWIN_SOCKET_PREFIX = 'splitdeck-'
# Names a session's compositors can create in $XDG_RUNTIME_DIR, with or without their ``.lock``.
RUNTIME_NAME = re.compile(r'^(?:wayland-\d+|splitdeck-\d+|gamescope-\d+(?:-ei)?|kwin-xwayland-eis-socket\.[\w.-]+?)(?:\.lock)?$')
# Xwayland's lock in /tmp, its socket in /tmp/.X11-unix, and KWin's EIS lock if it is made in /tmp.
TMP_NAME = re.compile(r'^(?:\.X\d+-lock|kwin-xwayland-eis-socket\.[\w.-]+)$')
X_SOCKET = re.compile(r'^X\d+$')
DEFAULT_WAYLAND = re.compile(r'^wayland-\d+(?:\.lock)?$')
MANGOAPP_UNIT = 'gamescope-mangoapp.service'
# 30/12/2026, mangoapp: gamescope sends its frame times to mangoapp through a System V message queue whose key is
# ``ftok("mangoapp", 65)`` (gamescope src/mangoapp.cpp, read on 30/12/2026). ``ftok`` takes a path relative to the
# current directory and fails (-1) when no file « mangoapp » is there: every gamescope and mangoapp started from a
# directory without that file share the key -1, so the players' gamescopes, started from the plugin folder, wrote to
# the queue that Game Mode's mangoapp reads. A player gamescope started from a directory holding an empty file
# « mangoapp » gets a key of its own. FACT: the shared key, from the code. HYPOTHESIS, not reproduced: that the
# players' frame messages (other PIDs, other timings) are what made gamescope-mangoapp crash six times at a first
# session start (test console, 30/12/2026). The game itself does not depend on the directory: bubblewrap sets its own.
MANGOAPP_QUEUE_DIR = 'mangoapp-queue'


def runtime_dir(env=None) -> Path:
    env = os.environ if env is None else env
    return Path(env.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}')


def kwin_socket_name(pid: int) -> str:
    return f'{KWIN_SOCKET_PREFIX}{int(pid)}'


def kwin_accepts_socket(run=subprocess.run, env=None) -> bool:
    """True when ``kwin_wayland --help`` lists ``--socket`` (KWin 5 and 6 do; checked rather than assumed)."""
    try:
        result = run(['kwin_wayland', '--help'], capture_output=True, text=True, timeout=10, env=env)
    except Exception:  # any failure keeps KWin's default behaviour
        return False
    return '--socket' in f'{result.stdout or ""}{result.stderr or ""}'


def mangoapp_queue_dir(data_dir: Path) -> Path | None:
    """The directory the players' gamescopes start from: it holds an empty file « mangoapp » (see MANGOAPP_QUEUE_DIR)."""
    folder = Path(data_dir) / MANGOAPP_QUEUE_DIR
    try:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'mangoapp').touch(exist_ok=True)
        return folder
    except OSError:
        return None


def snapshot(runtime: Path, tmp: Path = Path('/tmp')) -> list[str]:
    """The session-related names that exist now (absolute paths)."""
    found = []
    for folder, pattern in ((Path(runtime), RUNTIME_NAME), (Path(tmp), TMP_NAME), (Path(tmp) / '.X11-unix', X_SOCKET)):
        try:
            found += [str(folder / name) for name in os.listdir(folder) if pattern.match(name)]
        except OSError:
            pass
    return sorted(found)


def record(runtime: Path, kwin_socket: str = '', tmp: Path = Path('/tmp')) -> dict:
    """What the session state keeps before KWin starts."""
    return {'dir': str(runtime), 'tmp': str(tmp), 'before': snapshot(runtime, tmp), 'kwin_socket': kwin_socket,
            'cleaned': False}


def candidates(saved: dict) -> list[str]:
    """Names that appeared since ``saved`` was taken. The default ``wayland-N`` names are only SplitDeck's when KWin
    could not be given its own name; never otherwise."""
    if not isinstance(saved, dict) or not isinstance(saved.get('dir'), str): return []
    before = set(saved.get('before') or [])
    named = bool(saved.get('kwin_socket'))
    found = []
    for path in snapshot(Path(saved['dir']), Path(saved.get('tmp') or '/tmp')):
        if path in before: continue
        if named and DEFAULT_WAYLAND.match(os.path.basename(path)): continue
        found.append(path)
    return found


def listening_paths(table: Path = Path('/proc/net/unix')) -> set[str]:
    """Paths bound by a live AF_UNIX socket in this network namespace."""
    paths = set()
    try:
        for line in table.read_text(encoding='utf-8', errors='replace').splitlines()[1:]:
            fields = line.split(None, 7)
            if len(fields) == 8 and fields[7].startswith('/'): paths.add(fields[7])
    except OSError:
        pass
    return paths


def socket_alive(path: str, listening: set[str] | None = None) -> bool:
    """False only when nobody serves the socket: not bound in /proc/net/unix and the connection is refused."""
    if listening is not None and path in listening: return True
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    probe.settimeout(.5)
    try:
        probe.connect(path)
        return True
    except (ConnectionRefusedError, FileNotFoundError):
        return False
    except OSError:
        return True  # permission, timeout, anything unclear: keep it
    finally:
        probe.close()


def _x_lock_alive(path: str) -> bool:
    try:
        pid = int(Path(path).read_text(encoding='ascii', errors='replace').strip() or 0)
    except (OSError, ValueError):
        return True
    if pid <= 0: return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except OSError:
        return True


def _x_number(name: str) -> str | None:
    match = re.match(r'^(?:\.X(\d+)-lock|X(\d+))$', name)
    return (match.group(1) or match.group(2)) if match else None


def _remove_if_unlocked(path: str) -> bool:
    """Removes a libwayland/libei lock file while holding its flock; False when a live process holds it."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return False
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            if error.errno in (errno.EWOULDBLOCK, errno.EAGAIN): return False
            raise
        os.unlink(path)
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


def _lock_held(path: str) -> bool:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    except OSError:
        return True
    finally:
        os.close(fd)


def clear_stale(paths, table: Path = Path('/proc/net/unix')) -> list[str]:
    """Removes the given sockets and locks that nothing live uses; returns what was removed. Never follows a link,
    never removes a directory, a file of another user, or anything whose state is unclear."""
    listening = listening_paths(table)
    removed = []
    entries = []
    for path in sorted(set(paths)):
        try: info = os.lstat(path)
        except OSError: continue
        if info.st_uid != os.getuid(): continue
        entries.append((path, info))
    # Sockets first: a lock goes only once its socket is gone.
    for path, info in entries:
        if not stat.S_ISSOCK(info.st_mode): continue
        name, folder = os.path.basename(path), os.path.dirname(path)
        number = _x_number(name) if folder.endswith('/.X11-unix') else None
        if number is not None:
            lock = os.path.join(os.path.dirname(folder), f'.X{number}-lock')
            if os.path.exists(lock) and _x_lock_alive(lock): continue
        elif _lock_held(path + '.lock'):
            continue
        if socket_alive(path, listening): continue
        try:
            os.unlink(path)
            removed.append(path)
        except OSError:
            pass
    for path, info in entries:
        if not stat.S_ISREG(info.st_mode): continue
        name = os.path.basename(path)
        number = _x_number(name)
        if number is not None:  # /tmp/.XN-lock: Xwayland writes its PID in it
            x_socket = os.path.join(os.path.dirname(path), '.X11-unix', f'X{number}')
            if _x_lock_alive(path) or os.path.exists(x_socket) and socket_alive(x_socket, listening): continue
            try:
                os.unlink(path)
                removed.append(path)
            except OSError:
                pass
            continue
        if not name.endswith('.lock'): continue
        companion = path[:-len('.lock')]
        if os.path.lexists(companion) and (not stat.S_ISSOCK(os.lstat(companion).st_mode) or socket_alive(companion, listening)):
            continue
        if _remove_if_unlocked(path): removed.append(path)
    return removed


def clear_session(saved: dict, table: Path = Path('/proc/net/unix')) -> list[str]:
    return clear_stale(candidates(saved), table)


def restart_failed_mangoapp(log=None, run=subprocess.run, unit: str = MANGOAPP_UNIT) -> bool:
    """Steam's performance overlay (user unit ``gamescope-mangoapp.service``) gave up after six crashes in eight seconds
    at a first session start (``start-limit-hit``, test console 30/12/2026) and stayed off until a reboot; ``reset-failed``
    then ``start`` by hand brought it back. Done here once, after the session, only when the unit is ``failed``.
    Best effort: True when it was restarted."""
    def call(*args):
        return run(['systemctl', '--user', *args, unit], capture_output=True, text=True, timeout=10)
    try:
        state = (call('is-failed').stdout or '').strip()
    except Exception:  # no systemctl, no user manager: nothing to do
        return False
    if state != 'failed': return False
    try:
        call('reset-failed')
        started = call('start')
    except (OSError, subprocess.SubprocessError) as error:
        if log: log(f'affichage des performances de Steam ({unit}) arrêté, relance impossible : {error}')
        return False
    ok = started.returncode == 0
    if log:
        log(f'affichage des performances de Steam ({unit}) trouvé arrêté : '
            + ('relancé' if ok else f'relance refusée ({started.returncode}) {(started.stderr or "").strip()[:200]}'))
    return ok
