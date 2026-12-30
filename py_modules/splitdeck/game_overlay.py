"""One player's own copy of the game folder (PartyDeck's fuse-overlayfs mount, partydeck/partydeck launch.rs).

The game folder stays read-only underneath; everything the game writes there (settings next to the executable, saves,
an emulator's local save folder) lands in this player's profile. The copy costs only what the game changes.

Two ways to build it (9 December 2026):

- ``fuse``: fuse-overlayfs, mounted by the runner before the players start and unmounted at the end (since 0.3.169);
- ``kernel``: the kernel's overlayfs, mounted by bubblewrap itself in the player's sandbox (``--overlay``, bubblewrap
  0.8 or later, Linux 5.11 or later in a user namespace). Nothing is mounted outside the sandbox, so nothing stays
  mounted after a crash. Ubuntu 26.04 ( bubblewrap 0.11.1, Linux 7.0, AppArmor's ``bwrap`` profile) mounts it.

A symlink copy of the folder is not offered: a game that rewrites a file in place would follow the link and write the
shared original."""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

# Room the player's changes may take, checked before each session (a game that rewrites a large file copies all of it).
MIN_FREE = 1024 ** 3
FUSE_MISSING = 'fuse-overlayfs est introuvable : installez-le pour la copie du jeu par joueur'
KERNEL_MISSING = 'Copie du jeu par joueur : bubblewrap ne monte pas l’overlayfs du noyau ici (bubblewrap 0.8 et Linux 5.11 requis)'
NO_METHOD = 'Copie du jeu par joueur : ni fuse-overlayfs ni bubblewrap avec overlayfs ; installer fuse-overlayfs'


def _mounted(path: Path, mountinfo: str = '/proc/self/mountinfo') -> bool:
    target = str(path)
    try:
        with open(mountinfo, encoding='utf-8') as lines:
            return any(line.split()[4].replace('\\040', ' ') == target for line in lines if len(line.split()) > 4)
    except OSError:
        return False


def _check(path: str):
    # fuse-overlayfs and overlayfs separate layers with ':' and options with ','.
    if ':' in path or ',' in path or '\n' in path:
        raise ValueError(f'Copie du jeu par joueur : chemin non pris en charge (« : » ou « , ») : {path}')


def kernel_supported(bwrap: str | None = None, runner=subprocess.run) -> bool:
    """Whether bubblewrap can mount the kernel's overlayfs in the sandbox: its options list ``--overlay-src``, and it is
    not installed setuid (bubblewrap then refuses the overlay options)."""
    tool = bwrap or shutil.which('bwrap')
    if not tool: return False
    try:
        if os.stat(tool).st_mode & stat.S_ISUID: return False
        result = runner([tool, '--help'], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return '--overlay-src' in (result.stdout or '') + (result.stderr or '')


def backend(mode) -> str:
    """``fuse`` or ``kernel`` for the handler's ``splitdeck_game_overlay`` (``true``: fuse-overlayfs when installed, the
    method verified in a game since 0.3.169, else the kernel's overlayfs)."""
    fuse = bool(shutil.which('fuse-overlayfs'))
    if mode == 'fuse':
        if not fuse: raise ValueError(FUSE_MISSING)
        return 'fuse'
    if mode == 'kernel':
        if not kernel_supported(): raise ValueError(KERNEL_MISSING)
        return 'kernel'
    if fuse: return 'fuse'
    if kernel_supported(): return 'kernel'
    raise ValueError(NO_METHOD)


def bwrap_args(overlay: dict, game_root: str) -> list[str]:
    """The sandbox options that put this copy in place of the game folder. bubblewrap stacks the last ``--overlay-src``
    on top, fuse-overlayfs the first ``lowerdir``: ``lower`` keeps fuse-overlayfs' order (handler overlay first)."""
    if overlay.get('backend') == 'kernel':
        sources = [item for layer in reversed(overlay['lower']) for item in ('--overlay-src', layer)]
        return [*sources, '--overlay', overlay['upper'], overlay['work'], game_root]
    return ['--bind', overlay['mount'], game_root]


def _free(path: Path) -> int:
    while not path.exists() and path != path.parent: path = path.parent
    return shutil.disk_usage(path).free


def _room(overlay: dict):
    free = _free(Path(overlay['upper']))
    if free < MIN_FREE:
        raise ValueError(f'Copie du jeu par joueur impossible : {free / 1024 ** 3:.1f} Gio libres, '
                         f'{MIN_FREE // 1024 ** 3} Gio requis pour les modifications du joueur')


def _reset(work: Path):
    """overlayfs leaves ``work/work`` with no permission; it is emptied before each mount."""
    if work.is_dir() and not work.is_symlink():
        for folder, dirs, _ in os.walk(work):
            for name in dirs:
                try: os.chmod(os.path.join(folder, name), 0o700)
                except OSError: pass
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)


def unmount(path: Path, runner=subprocess.run):
    if not _mounted(path): return
    tool = shutil.which('fusermount3') or shutil.which('fusermount')
    if tool: runner([tool, '-u', '-z', str(path)], check=False, capture_output=True, timeout=30)
    else: runner(['umount', '-l', str(path)], check=False, capture_output=True, timeout=30)


def mount(overlay: dict, runner=subprocess.run) -> Path:
    for path in [*overlay['lower'], overlay['upper'], overlay['work'], overlay['mount']]: _check(path)
    if overlay.get('backend') == 'kernel':
        # bubblewrap mounts it when the player starts: only the layers are prepared here.
        Path(overlay['upper']).mkdir(parents=True, exist_ok=True)
        _room(overlay)
        _reset(Path(overlay['work']))
        return Path(overlay['upper'])
    tool = shutil.which('fuse-overlayfs')
    if not tool: raise ValueError(FUSE_MISSING)
    target = Path(overlay['mount'])
    # A session that did not end cleanly first: a dead fuse-overlayfs leaves its mount point unreadable (ENOTCONN), and
    # creating the folders below would fail on it at every launch. ``unmount`` reads mountinfo, never the mount itself.
    unmount(target, runner)
    _room(overlay)
    for name in ('upper', 'work', 'mount'):
        Path(overlay[name]).mkdir(parents=True, exist_ok=True)
    options = f"lowerdir={':'.join(overlay['lower'])},upperdir={overlay['upper']},workdir={overlay['work']}"
    result = runner([tool, '-o', options, str(target)], capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        raise ValueError('Copie du jeu par joueur impossible : ' + (result.stderr or result.stdout or 'fuse-overlayfs').strip()[:200])
    return target


def changed_bytes(upper: Path, limit: int = 20000) -> int:
    """What a player's copy holds (bytes of regular files in its upper layer, at most ``limit`` files counted)."""
    total = 0
    for folder, _, files in os.walk(upper):
        for name in files:
            try:
                info = os.lstat(os.path.join(folder, name))
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode): total += info.st_size
            limit -= 1
            if limit <= 0: return total
    return total


def unmount_all(rows: list, runner=subprocess.run):
    for row in rows:
        overlay = row.get('game_overlay')
        if overlay and overlay.get('backend') != 'kernel':
            try: unmount(Path(overlay['mount']), runner)
            except (OSError, subprocess.SubprocessError): pass
