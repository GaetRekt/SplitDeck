"""Unity's « Force Single Instance » turned off for a session, the game folder untouched.

Unity writes that player setting into ``<Game>_Data/boot.config`` as a line ``single-instance=``. A second copy of the
game then quits at once: « Player is already running / Loading in SingleInstance mode » (Across the Obelisk, native
Linux 1.7.6.3). Without the line both started; a copy without it is mounted read-only over
the file in each player's sandbox.

Windows games under Proton are already apart: each player has a Wine prefix of their own, hence a wineserver of their
own, and named mutexes (``CreateMutex``) or window lookups (``FindWindow``) only see that player's game. Removing the
line there changes nothing else."""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

MAX_BYTES = 64 * 1024
LINE = re.compile(rb'^[ \t]*single-instance[ \t]*(?:=|$)')
NOTICE = ('Unity « instance unique » (boot.config) : désactivée pour la session par une copie sans la ligne '
          'single-instance, le jeu n’est pas modifié')


def boot_config(root: Path, exe: Path) -> Path | None:
    """The executable's ``boot.config`` when it asks for a single instance (a regular file of the game, 64 KiB at most)."""
    path = exe.parent / f'{exe.stem}_Data' / 'boot.config'
    try:
        if path.is_symlink() or path.parent.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES: return None
        if not path.resolve().is_relative_to(root.resolve()): return None
        data = path.read_bytes()
    except OSError:
        return None
    return path if any(LINE.match(line) for line in data.splitlines()) else None


def filtered(data: bytes) -> bytes:
    """``boot.config`` without its single-instance line; the other lines and their line endings are kept."""
    return b''.join(line for line in data.splitlines(keepends=True) if not LINE.match(line))


def prepare(data_dir: Path, root: Path, exe: Path, replaced=()) -> tuple[str, str] | None:
    """(copy, game file) to mount read-only, or None. ``replaced``: files the handler already substitutes itself."""
    path = boot_config(root, exe)
    if path is None: return None
    try:
        if path.relative_to(root).as_posix() in set(replaced): return None
    except ValueError:
        return None
    target = path.resolve()
    folder = data_dir / 'single-instance' / hashlib.sha256(str(target).encode()).hexdigest()[:16]
    folder.mkdir(parents=True, exist_ok=True)
    copy = folder / 'boot.config'
    temporary = folder / '.boot.config.tmp'
    temporary.write_bytes(filtered(path.read_bytes()))
    os.replace(temporary, copy)
    return str(copy), str(target)
