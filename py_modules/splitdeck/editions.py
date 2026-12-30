"""A profile's executable checked against the edition really installed in the game folder.

30/12/2026 (SpeedRunners, console report): Steam had installed the Linux edition (``SpeedRunners.bin.x86_64``,
``lib64/libsteam_api.so``) and the profile started ``SpeedRunners.exe`` under Proton. That ``.exe`` is the game's .NET
assembly, present in both editions: the game opened, could not reach Steam (« There was a problem initializing Steam »)
and the session stayed « running ». The session is now refused before anything starts, with the reason.

An edition is taken as Linux when a native launcher with the executable's own name sits next to it
(``<name>.bin.x86_64``, ``<name>.x86_64``, ``<name>.bin.x86``, ``<name>.x86`` or ``<name>``, an ELF file) and either
the ``.exe`` is a .NET assembly (FNA and MonoGame Linux ports ship it) or the folder holds Steam's Linux library and no
Windows one. Only read, nothing is changed; no other profile is ever chosen in its place."""
from __future__ import annotations

import struct
from pathlib import Path

LINUX_SUFFIXES = ('.bin.x86_64', '.x86_64', '.bin.x86', '.x86', '')
STEAM_WINDOWS = ('steam_api.dll', 'steam_api64.dll')
STEAM_LINUX = ('libsteam_api.so', 'lib64/libsteam_api.so', 'lib/libsteam_api.so', 'lib32/libsteam_api.so')
MISSING = 'Fichier du jeu introuvable dans son dossier : '


def linux_message(linux: str, exe: str) -> str:
    return (f'Édition Linux installée ({linux}) : ce profil de jeu lance l’édition Windows ({exe}) sous Proton. '
            'Pour l’installer, choisir Proton dans Steam › Propriétés › Compatibilité.')


def _head(path: Path, size: int) -> bytes:
    try:
        with open(path, 'rb') as file: return file.read(size)
    except OSError:
        return b''


def _elf(path: Path) -> bool:
    return path.is_file() and _head(path, 4) == b'\x7fELF'


def managed_pe(path: Path) -> bool:
    """A .NET assembly: a PE file whose CLR runtime header (data directory 14) is set."""
    head = _head(path, 4096)
    if len(head) < 0x40 or head[:2] != b'MZ': return False
    offset = struct.unpack_from('<I', head, 0x3c)[0]
    if offset + 24 > len(head) or head[offset:offset + 4] != b'PE\0\0': return False
    optional = offset + 24
    if optional + 2 > len(head): return False
    magic = struct.unpack_from('<H', head, optional)[0]
    count_at, dirs_at = {0x10b: (92, 96), 0x20b: (108, 112)}.get(magic, (0, 0))
    if not dirs_at or optional + dirs_at + 15 * 8 > len(head): return False
    if struct.unpack_from('<I', head, optional + count_at)[0] < 15: return False
    rva, size = struct.unpack_from('<II', head, optional + dirs_at + 14 * 8)
    return bool(rva and size)


def linux_launcher(folder: Path, stem: str) -> str:
    """The native launcher with the executable's own name in ``folder``, else ''."""
    for suffix in LINUX_SUFFIXES:
        if _elf(folder / (stem + suffix)): return stem + suffix
    return ''


def check(game: dict) -> dict:
    """``{'error': reason, 'linux': launcher}`` when the profile's executable cannot start from the installed folder,
    else ``{}``. Nothing is said when the game folder itself is unknown (« non installé » covers it)."""
    executable, root = str(game.get('exec') or ''), str(game.get('game_root') or '')
    if not executable or not root: return {}
    folder = Path(root)
    if not folder.is_dir(): return {}
    exe = folder / executable
    windows = executable.lower().endswith('.exe')
    linux = linux_launcher(exe.parent, exe.name[:-4]) if windows else ''
    shown = (Path(executable).parent / linux).as_posix() if linux else ''
    if not exe.is_file():
        return {'error': linux_message(shown, executable), 'linux': shown} if linux else {'error': MISSING + executable, 'linux': ''}
    if not linux: return {}
    near = exe.parent
    steam_linux = any((near / name).is_file() for name in STEAM_LINUX) and not any((near / name).is_file() for name in STEAM_WINDOWS)
    if managed_pe(exe) or steam_linux:
        return {'error': linux_message(shown, executable), 'linux': shown}
    return {}
