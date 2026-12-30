"""``~/.local/share/splitdeck/qualified.json``: the games SplitDeck can play for two on this console, for GameDeck.

GameDeck reads it read-only (at most 256 KiB) and shows « Peut se jouer à deux avec SplitDeck » for a confirmed entry
(format agreed with GameDeck, 9 December 2026). An entry is confirmed when it comes from a bundled handler,
or from a setting the automatic profile kept after the players said they played together. Rewritten only when its
content changes. A handler that tells Steam it is Spacewar (480) is listed under the base game's App ID, read in its
installed files; it is left out when that id is unknown."""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import autoprofile
from .input_mapper import PROFILES as INPUT_PROFILES

NAME = 'qualified.json'
SPACEWAR = 480   # Steam's test app, used by many Online-Fix editions: it names no game of the store
WALK_DEPTH, WALK_LIMIT = 6, 6000
_REAL: dict[tuple, int] = {}


def real_appid(game: dict) -> int:
    """The store App ID of the base game behind a handler that tells Steam it is Spacewar (480): read in the installed
    game's files (``RealAppId`` of ``OnlineFix.ini``, then the emulator settings), bounded, cached while the folder does
    not change. 0 when the game is not installed or names no other id."""
    root = str(game.get('game_root') or '')
    if not game.get('installed') or not root or not game.get('exec'): return 0
    try:
        folder = Path(root)
        key = (root, str(game['exec']), folder.stat().st_mtime_ns)
    except OSError:
        return 0
    if key not in _REAL:
        try:
            exe = folder / str(game['exec'])
            files = autoprofile._walk(folder, WALK_DEPTH, WALK_LIMIT)
            appid, _ = autoprofile._appid(folder, exe, files, autoprofile._online_fix(folder, exe, files), {})
        except (OSError, ValueError):
            appid = 0
        _REAL[key] = appid if 0 < appid < 2 ** 31 and appid != SPACEWAR else 0
    return _REAL[key]
MAX_BYTES = 256 * 1024


def _pointer_driven(game: dict) -> bool:
    """A controller translation whose A button is the left click: the player steers a pointer (``generic``, the mouse
    games' profiles), which the « Prêt à deux » marker leaves out."""
    profile = game.get('input_map') or ''
    if not profile: return False
    return (INPUT_PROFILES.get(profile) or {}).get(0x130) == 'mouse1'


def tried_for_two(game: dict) -> bool:
    """« Essayé à deux sur cette console »: a bundled handler carrying its qualification note, or an automatic setting kept
    after the players said they played together, not steered as a pointer. Handlers written by the player or PartyDeck's,
    and unsaved automatic profiles, are not marked."""
    if game.get('error'): return False
    source = game.get('source')
    tried = (source == 'splitdeck' and bool(str(game.get('notes') or '').strip())) or source == 'auto'
    return tried and not _pointer_driven(game)


def ready_for_two(game: dict) -> bool:
    """« Prêt à deux » (0.3.316): a game tried for two on this console and played with the controller, no pointer.
    30/12/2026: a game whose profile says a mouse is needed (``splitdeck_needs_mouse``, Veloren) is tried, not ready."""
    return tried_for_two(game) and not game.get('needs_mouse')


def rows(games: list[dict]) -> list[dict]:
    out = []
    for game in games:
        appid = game.get('steam_appid')
        if game.get('error') or type(appid) is not int or not 0 < appid < 2 ** 31: continue
        if appid == SPACEWAR: appid = real_appid(game)
        if not appid: continue
        source = game.get('source')
        if source not in ('splitdeck', 'auto', 'player'): continue
        out.append({'store_appid': appid, 'install_dir': str(game.get('game_root') or '') if game.get('installed') else '',
                    'handler': str(game.get('id') or ''), 'source': source,
                    'confirmed': source in ('splitdeck', 'auto')})
    return sorted(out, key=lambda row: (row['store_appid'], row['handler']))


def write(home: Path, games: list[dict]) -> Path | None:
    target = Path(home) / '.local/share/splitdeck' / NAME
    entries = rows(games)
    text = json.dumps({'version': 1, 'games': entries}, indent=2, ensure_ascii=False) + '\n'
    while len(text.encode()) > MAX_BYTES and entries:
        entries = entries[:len(entries) * 9 // 10]
        text = json.dumps({'version': 1, 'games': entries}, indent=2, ensure_ascii=False) + '\n'
    try:
        if target.is_file() and target.read_text(encoding='utf-8') == text: return target
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix('.tmp')
        temporary.write_text(text, encoding='utf-8')
        os.replace(temporary, target)
        return target
    except OSError:
        return None
