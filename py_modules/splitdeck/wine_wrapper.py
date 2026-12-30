"""Games packaged in a portable Wine wrapper (Kron4ek's « Wine launch wrapper », « Wine standalone script » of
LinuxRuleZ editions): GameDeck lists their shell script as the executable, the Windows game sits inside. SplitDeck runs
that Windows executable with its own Proton, like any other Windows game (Abiotic Factor 1.5.0 and Independence War 2).

- « Wine launch wrapper »: ``game_info/game_info.txt``, third line the executable, its files under ``game_info/data``.
- « Wine standalone script »: ``export EXE="<name>.exe"`` in the script, the game under ``game/prefix/drive_c``."""
from __future__ import annotations

import re
from pathlib import Path

SIGNS = (b'Kron4ek', b'Wine standalone script', b'Wine launch wrapper')
HEAD_BYTES = 8192
SCRIPT_MAX = 256 * 1024
SEARCH_LIMIT = 4000
EXE_LINE = re.compile(r'^\s*(?:export\s+)?EXE="?([^"\n/\\]+\.exe)"?\s*$', re.I | re.M)
REASON = 'emballage Wine portable (script {script}) : jeu Windows « {exe} » lancé avec le Proton de la session'


def _is_wrapper(script: Path) -> bool:
    try:
        if script.is_symlink() or not script.is_file() or script.stat().st_size > SCRIPT_MAX: return False
        with open(script, 'rb') as stream: head = stream.read(HEAD_BYTES)
    except OSError:
        return False
    return head.startswith(b'#!') and any(sign in head for sign in SIGNS)


def _find(base: Path, name: str, root: Path) -> Path | None:
    """``name`` (case ignored) under ``base``, the shallowest first, never in Wine's own ``windows`` folder."""
    if not base.is_dir() or base.is_symlink(): return None
    wanted, seen = name.casefold(), 0
    level = [base]
    for _depth in range(6):
        following = []
        for folder in level:
            try: entries = sorted(folder.iterdir())
            except OSError: continue
            for entry in entries:
                seen += 1
                if seen > SEARCH_LIMIT: return None
                if entry.is_symlink(): continue
                if entry.is_file() and entry.name.casefold() == wanted:
                    try: resolved = entry.resolve()
                    except OSError: continue
                    if root in resolved.parents: return resolved
                elif entry.is_dir() and entry.name.casefold() not in ('windows', 'wine', 'winetricks_cache'):
                    following.append(entry)
        level = following
    return None


def inner_exe(root: Path, script: Path) -> Path | None:
    """The Windows executable a wrapper script starts, inside the game folder; None when ``script`` is not one."""
    root, script = Path(root), Path(script)
    if not _is_wrapper(script): return None
    folder = script.parent
    info = folder / 'game_info' / 'game_info.txt'
    try:
        lines = info.read_text(encoding='utf-8', errors='replace').splitlines() if info.is_file() and not info.is_symlink() else []
    except OSError:
        lines = []
    if len(lines) >= 3 and lines[2].strip().lower().endswith('.exe') and '/' not in lines[2] and '\\' not in lines[2]:
        found = _find(folder / 'game_info' / 'data', lines[2].strip(), root)
        if found: return found
    try: text = script.read_text(encoding='utf-8', errors='replace')
    except OSError: return None
    match = EXE_LINE.search(text)
    if match:
        for base in (folder / 'game' / 'prefix' / 'drive_c', folder / 'prefix' / 'drive_c'):
            found = _find(base, match.group(1), root)
            if found: return found
    return None
