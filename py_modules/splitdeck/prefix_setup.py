"""Windows redistributables a Steam game installs once (its InstallScript.vdf: Visual C++, DirectX…), run once in each
player's own Proton prefix before that player's first start.

F.E.A.R. 3 (Steam 21100) left at once, code 0, in every player prefix — « mfc90.dll (which is
needed by F.E.A.R. 3.exe) not found ». Steam had run `redist/VCRedist/vcredist_x86.exe /q` in its own prefix when the
game was installed; SplitDeck's prefixes are new and had nothing. A handler names the programs, relative to the game,
with their arguments; they run through the same Proton, sandbox and display as the game. A failure is logged and the
game still starts; the profile is marked only when every program succeeded, so a later session tries again."""
from __future__ import annotations

import hashlib
import json
import shlex
from pathlib import Path

MAX = 4
# 1638: a newer version is already installed; 3010: done, a reboot would be needed (never under Proton). A Linux exit code
# keeps 8 bits: through Proton they arrive as 102 and 194.
OK_CODES = frozenset({0, 1638, 3010, 1638 & 0xFF, 3010 & 0xFF})


def parse(value) -> list[dict]:
    if value in (None, []):
        return []
    if not isinstance(value, list) or len(value) > MAX:
        raise ValueError(f'splitdeck_prefix_setup : liste de {MAX} programmes au plus attendue')
    out = []
    for item in value:
        if not isinstance(item, dict) or set(item) - {'exe', 'args'} or not isinstance(item.get('exe'), str):
            raise ValueError('splitdeck_prefix_setup : {"exe": chemin, "args": texte} attendu')
        exe, args = item['exe'], item.get('args', '')
        parts = exe.split('/')
        if (not exe or len(exe) > 300 or '\\' in exe or '\0' in exe or Path(exe).is_absolute()
                or any(part in ('', '.', '..') for part in parts) or not exe.lower().endswith(('.exe', '.msi'))):
            raise ValueError('splitdeck_prefix_setup : programme Windows relatif au jeu attendu')
        if not isinstance(args, str) or len(args) > 200 or '\0' in args:
            raise ValueError('splitdeck_prefix_setup : arguments invalides')
        shlex.split(args)
        out.append({'exe': exe, 'args': args})
    return out


def commands(entries: list[dict], root: Path, proton: str, base: list[str]) -> list[list[str]]:
    """``base`` is the player's command up to the game (gamescope, environment, sandbox)."""
    run = ['python3', str(Path(proton) / 'proton'), 'run']
    return [base + run + [str(Path(root) / entry['exe']), *shlex.split(entry['args'])] for entry in entries]


def succeeded(codes: list[int]) -> bool:
    return bool(codes) and all(code in OK_CODES for code in codes)


def marker_name(handler_id: str, entries: list[dict]) -> str:
    """Changes with the list: a handler that adds a program has it run in profiles that already ran the others."""
    digest = hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()[:10]
    return f'.splitdeck-prefix-setup-{handler_id}-{digest}'
