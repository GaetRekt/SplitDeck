"""The players' picture choices (13 December 2026): the resolution each game renders at and how gamescope fits that
picture into the player's cell. Chosen once for every game (« réglage général ») and, if wished, per game (per handler
id); kept in ``image-settings.json`` in SplitDeck's data folder.

Since 0.3.316 automatic profiles render at the cell's own size (1280×400 per player top/bottom on an 800-line screen);
several games refuse that size or crash (Just Another Night Shift, Sudden Strike 4, World in Conflict) and work at
1280×720. The players pick the trade-off themselves: a higher resolution costs power, twice with two games at once.

19 December 2026: each window (each player's seat, 1 to 4) may have its own resolution and scaling, over the game's or
the general choice (``players``: ``[{'resolution', 'scaling'}, …]``, '' follows), both in the general setting and per
game; 540 p and 900 p join the steps. A file without ``players`` reads as before."""
from __future__ import annotations

import json
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path

from . import layouts

SETTINGS_FILE = 'image-settings.json'
# ``auto``: the game's profile decides (its fixed render size, else the cell); ``case``: the cell; 540, 720, 900 and 1080:
# at least that height (540 and 720 within the screen, 900 and 1080 possibly beyond).
RESOLUTIONS = ('auto', 'case', '540', '720', '900', '1080')
HEIGHTS = {'540': 540, '720': 720, '900': 900, '1080': 1080}
# The heights that never exceed the screen; the others may, up to their own 16:9 size (chosen knowingly, heavier).
WITHIN_SCREEN = ('540', '720')
# Seats that may have their own picture (plan.build accepts 1 to 4 players).
SEATS = 4
# ``auto``: the profile's own choice (``splitdeck_gamescope_stretch``), else gamescope's default. ``stretch`` fills the
# window without cutting anything (the picture may be distorted), ``fit`` keeps the proportions (black bars), ``fill``
# fills by cutting the edges.
SCALINGS = ('auto', 'fit', 'stretch', 'fill')
# Per game, '' follows the general setting.
FOLLOW = ''
RESOLUTION_LABELS = {'auto': 'Selon le jeu', 'case': 'Taille de la case', '540': '540 p minimum', '720': '720 p minimum',
                     '900': '900 p minimum', '1080': '1080 p minimum'}
SCALING_LABELS = {'auto': 'par défaut', 'fit': 'proportions gardées', 'stretch': 'étiré', 'fill': 'rempli et rogné'}
# The scalers of gamescope 3.16 (``-S, --scaler``), when its help cannot be read.
KNOWN_SCALERS = ('auto', 'integer', 'fit', 'fill', 'stretch')
ASPECT_MIN, ASPECT_MAX = 4 / 3, 16 / 9


def _even(value: float) -> int:
    return max(2, int(round(value / 2)) * 2)


def clean(value, allowed: tuple[str, ...], default: str) -> str:
    text = str(value if value is not None else '').strip()
    return text if text in allowed else default


def clean_players(rows) -> list[dict]:
    """Per-window overrides, one per seat ('' follows); ``[]`` when none has a value (the settings then keep their
    pre-19/12 shape)."""
    rows = rows if isinstance(rows, list) else []
    players = []
    for slot in range(SEATS):
        row = rows[slot] if slot < len(rows) and isinstance(rows[slot], dict) else {}
        players.append({'resolution': clean(row.get('resolution'), RESOLUTIONS, FOLLOW),
                        'scaling': clean(row.get('scaling'), SCALINGS, FOLLOW)})
    return players if any(row['resolution'] or row['scaling'] for row in players) else []


def _with_players(entry: dict, rows) -> dict:
    players = clean_players(rows)
    if players: entry['players'] = players
    else: entry.pop('players', None)
    return entry


def load(data_dir: Path) -> dict:
    """``{'general': {'resolution', 'scaling'[, 'players']}, 'games': {id: {'resolution', 'scaling'[, 'players']}}}``,
    unknown values dropped; ``players`` (per-window overrides) only when one has a value."""
    try: raw = json.loads((data_dir / SETTINGS_FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError): raw = {}
    raw = raw if isinstance(raw, dict) else {}
    general = raw.get('general') if isinstance(raw.get('general'), dict) else {}
    games = {}
    for key, row in (raw.get('games') if isinstance(raw.get('games'), dict) else {}).items():
        if not isinstance(row, dict): continue
        entry = _with_players({'resolution': clean(row.get('resolution'), RESOLUTIONS, FOLLOW),
                               'scaling': clean(row.get('scaling'), SCALINGS, FOLLOW)}, row.get('players'))
        if entry['resolution'] or entry['scaling'] or entry.get('players'): games[str(key)[:160]] = entry
    return {'general': _with_players({'resolution': clean(general.get('resolution'), RESOLUTIONS, 'auto'),
                                      'scaling': clean(general.get('scaling'), SCALINGS, 'auto')}, general.get('players')),
            'games': games}


def save(data_dir: Path, settings: dict) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    target = data_dir / SETTINGS_FILE
    temporary = data_dir / f'.{SETTINGS_FILE}.tmp'
    temporary.write_text(json.dumps(settings, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(temporary, target)


def _store(settings: dict, game_id: str, entry: dict) -> None:
    if not game_id:
        settings['general'] = entry
    elif entry['resolution'] or entry['scaling'] or entry.get('players'):
        settings['games'][str(game_id)[:160]] = entry
    else:
        settings['games'].pop(str(game_id)[:160], None)


def choose(data_dir: Path, game_id: str, resolution: str, scaling: str) -> dict:
    """Stores a choice: the general one when ``game_id`` is empty, else this game's ('' follows the general one). The
    per-window overrides already stored there are kept."""
    settings = load(data_dir)
    default = FOLLOW if game_id else 'auto'
    current = settings['games'].get(str(game_id)[:160], {}) if game_id else settings['general']
    _store(settings, game_id, _with_players({'resolution': clean(resolution, RESOLUTIONS, default),
                                             'scaling': clean(scaling, SCALINGS, default)}, current.get('players')))
    save(data_dir, settings)
    return settings


def choose_player(data_dir: Path, game_id: str, slot: int, resolution: str, scaling: str) -> dict:
    """Stores one window's override (seat ``slot``, from 0): in the general setting when ``game_id`` is empty, else in
    this game's; '' for both follows the shared choice again."""
    slot = int(slot)
    if not 0 <= slot < SEATS: raise ValueError('Joueur inconnu')
    settings = load(data_dir)
    current = dict(settings['games'].get(str(game_id)[:160], {'resolution': FOLLOW, 'scaling': FOLLOW})
                   if game_id else settings['general'])
    players = current.get('players') or [{'resolution': FOLLOW, 'scaling': FOLLOW} for _ in range(SEATS)]
    players = [dict(row) for row in players]
    players[slot] = {'resolution': clean(resolution, RESOLUTIONS, FOLLOW), 'scaling': clean(scaling, SCALINGS, FOLLOW)}
    _store(settings, game_id, _with_players(current, players))
    save(data_dir, settings)
    return settings


def _merge_players(first, second) -> list[dict]:
    """Per seat and per value, the first list's override, else the second's."""
    first, second = clean_players(first), clean_players(second)
    if not first and not second: return []
    empty = {'resolution': FOLLOW, 'scaling': FOLLOW}
    rows = []
    for slot in range(SEATS):
        a = first[slot] if first else empty
        b = second[slot] if second else empty
        rows.append({'resolution': a['resolution'] or b['resolution'], 'scaling': a['scaling'] or b['scaling']})
    return clean_players(rows)


def effective(settings: dict, game_id: str = '') -> dict:
    """The choice that applies to a game: its own where it has one, else the general one. ``players`` (only when a
    window has an override): per seat, the game's override, else the general one ('' follows the shared choice)."""
    own = settings.get('games', {}).get(str(game_id or ''), {}) if game_id else {}
    general = settings.get('general', {})
    return _with_players({'resolution': clean(own.get('resolution') or general.get('resolution'), RESOLUTIONS, 'auto'),
                          'scaling': clean(own.get('scaling') or general.get('scaling'), SCALINGS, 'auto')},
                         _merge_players(own.get('players'), general.get('players')))


def resolve(data_dir: Path, game_id: str, requested: dict | None) -> dict:
    """The choice for a session: what the page sent (each value may be '' to take the stored one), else the stored one;
    per window, the page's ``players`` overrides, else the stored ones."""
    stored = effective(load(data_dir), game_id)
    requested = requested if isinstance(requested, dict) else {}
    return _with_players({'resolution': clean(requested.get('resolution'), RESOLUTIONS, stored['resolution']),
                          'scaling': clean(requested.get('scaling'), SCALINGS, stored['scaling'])},
                         _merge_players(requested.get('players'), stored.get('players')))


def for_slot(choice: dict | None, slot: int) -> tuple[str, str]:
    """The resolution and scaling of one window: its own override, else the session's shared choice."""
    choice = choice if isinstance(choice, dict) else {}
    players = clean_players(choice.get('players'))
    own = players[slot] if players and 0 <= slot < SEATS else {}
    return (clean(own.get('resolution') or choice.get('resolution'), RESOLUTIONS, 'auto'),
            clean(own.get('scaling') or choice.get('scaling'), SCALINGS, 'auto'))


def render_size(cell: dict, handler: dict, resolution: str = 'auto', screen: tuple[int, int] | None = None,
                budget: int = 0) -> tuple[int, int]:
    """The resolution a player's game renders at.

    ``auto``: the profile's fixed size if any, else the cell under the profile's ceiling (the behaviour since 0.3.316).
    ``case``: the cell (raised to a playable height, the profile's minimum included). ``540`` / ``720`` / ``900`` /
    ``1080``: at least that height, the width from the cell's shape held between 4:3 and 16:9 (a 1280×400 cell renders
    at 1280×720, not 2304×720); 540 and 720 never go beyond the screen's own size, 900 and 1080 may, up to their own
    16:9 size (chosen knowingly, they are the heaviest)."""
    floor = max(layouts.MIN_HEIGHT, int(handler.get('min_height') or 0))
    if resolution == 'case':
        return layouts.render_size(cell, floor)
    if resolution in HEIGHTS:
        target = HEIGHTS[resolution]
        cell_w, cell_h = int(cell['width']), int(cell['height'])
        height = max(cell_h, target, floor)
        aspect = min(ASPECT_MAX, max(ASPECT_MIN, cell_w / max(1, cell_h)))
        size = (_even(height * aspect), _even(height))
        if screen:
            ceiling = (int(screen[0]), int(screen[1])) if resolution in WITHIN_SCREEN else \
                (max(int(screen[0]), _even(target * ASPECT_MAX)), max(int(screen[1]), target))
            size = layouts.fit_within(size, ceiling)
        return size
    fixed = handler.get('render_size')
    if fixed: return int(fixed[0]), int(fixed[1])
    size = layouts.render_size(cell, floor)
    if not str(handler.get('version') or '').startswith('auto-'):
        size = layouts.fit_within(size, handler.get('render_max'))
        if handler.get('min_height') and size[1] < floor:
            # 26/12/2026 (Behind The Backrooms): the ceiling cut a 1280×400 cell's shape to 1920×600 under a 720 need.
            size = (_even(floor * min(ASPECT_MAX, max(ASPECT_MIN, size[0] / max(1, size[1])))), _even(floor))
        return size
    # 26/12/2026: an automatic profile states the game's need (``min_height``); the size comes from this machine's cell,
    # ceiling and video memory. A cell raised to that height keeps a shape between 4:3 and 16:9, as the « 720 » choice
    # does: a 1280×400 cell renders at 960×540 for 540, not 1728×540.
    aspect = min(ASPECT_MAX, max(ASPECT_MIN, int(cell['width']) / max(1, int(cell['height']))))
    if floor > int(cell['height']): size = (_even(floor * aspect), _even(floor))
    size = layouts.fit_within(size, handler.get('render_max'))
    if size[1] < floor:
        # The ceiling cut a wide cell below the need (a 2560×720 cell under 1920×1080 gave 1920×540): the need wins.
        size = (_even(floor * min(ASPECT_MAX, max(ASPECT_MIN, size[0] / max(1, size[1])))), _even(floor))
    if budget and size[0] * size[1] > budget:
        # Fewer pixels for a card shared by several players (pixel_budget), never under the need.
        scale = (budget / (size[0] * size[1])) ** 0.5
        height = max(floor, _even(size[1] * scale))
        size = (_even(height * size[0] / size[1]), height)
    return size


# 26/12/2026: video memory per player (the card's total less what the desktop, Steam and the compositors keep, shared by
# the players) → the pixels an automatic profile's game renders at most. Read on the machine that runs the session
# (plan.build, vram_watch), never written into a profile. Up to 1.5 GiB per player: 1280×720; up to 3 GiB: 1920×1080;
# more, or a card nothing reads: no budget.
VRAM_RESERVE_MIB = 1400
PIXEL_BUDGETS = ((1536, 1280 * 720), (3072, 1920 * 1080))


def pixel_budget(vram_mib: int | None, players: int) -> int:
    if not vram_mib: return 0
    each = (int(vram_mib) - VRAM_RESERVE_MIB) / max(1, int(players))
    return next((pixels for most, pixels in PIXEL_BUDGETS if each <= most), 0)


def parse_scalers(help_text: str) -> tuple[str, ...]:
    """The scalers listed by ``gamescope --help`` on its ``-S, --scaler`` line:
    ``  -S, --scaler                   upscaler type (auto, integer, fit, fill, stretch)``."""
    for line in str(help_text or '').splitlines():
        if re.search(r'(?:^|\s)(?:-S\b|--scaler\b)', line):
            found = re.search(r'\(([^)]*)\)', line)
            if found:
                names = tuple(name.strip() for name in found.group(1).split(',') if re.fullmatch(r'[a-z]+', name.strip()))
                if names: return names
    return ()


@lru_cache(maxsize=1)
def gamescope_scalers() -> tuple[str, ...]:
    """The scalers of the installed gamescope, from its help; gamescope 3.16's list when the help says nothing."""
    try:
        done = subprocess.run(['gamescope', '--help'], capture_output=True, text=True, timeout=5)
        return parse_scalers((done.stdout or '') + '\n' + (done.stderr or '')) or KNOWN_SCALERS
    except (OSError, subprocess.SubprocessError):
        return KNOWN_SCALERS


def scaling_mode(scaling: str, handler: dict, scalers=KNOWN_SCALERS) -> str:
    """The mode that applies: the profile's stretch for ``auto``; ``fill`` falls back to ``fit`` on a gamescope without it."""
    if scaling == 'auto': return 'stretch' if handler.get('gamescope_stretch') else 'auto'
    if scaling not in scalers: return 'fit'
    return scaling


def scaler_args(mode: str) -> list[str]:
    """gamescope's arguments for a mode from ``scaling_mode``."""
    if mode in ('stretch', 'fill'): return ['--force-composition', '-S', mode]
    if mode == 'fit': return ['-S', 'fit']
    return []


def log_line(slot: int, render: list | tuple, cell: dict, resolution: str, mode: str) -> str:
    """The session log's line about one player's picture, in French."""
    return (f"joueur {slot + 1} : image {int(render[0])}x{int(render[1])} dans une case {int(cell['width'])}x{int(cell['height'])}"
            f" (résolution : {RESOLUTION_LABELS.get(resolution, resolution)} ; affichage : {SCALING_LABELS.get(mode, mode)})")


def shown_area(render: tuple[int, int], cell: dict, stretched: bool = False) -> int:
    """The pixels of the screen a player's picture covers: ``render`` fitted into ``cell`` keeping its proportions (the
    whole cell when it is stretched)."""
    cell_w, cell_h = int(cell['width']), int(cell['height'])
    if stretched: return cell_w * cell_h
    scale = min(cell_w / max(1, int(render[0])), cell_h / max(1, int(render[1])))
    return int(render[0] * scale) * int(render[1] * scale)


def preferred_layout(players: int, handler: dict | None, width: int, height: int) -> str:
    """30/12/2026 (Veloren, console report: its fixed 960×600 used 45 % of the width top/bottom): for two players, the
    layout whose pictures cover the most of the screen with the game's own size, else the usual default. A game that
    renders at its cell's size covers it whole in either layout: the usual default stays."""
    default = layouts.DEFAULT_FOR.get(int(players), '')
    if int(players) != 2 or not handler or int(width) <= 0 or int(height) <= 0: return default
    stretched = bool(handler.get('gamescope_stretch'))
    best, best_area = default, -1
    for key in [default] + [key for key, value in layouts.LAYOUTS.items() if value[0] == 2 and key != default]:
        area = sum(shown_area(render_size(cell, handler, 'auto', (int(width), int(height))), cell, stretched)
                   for cell in layouts.cells(key, int(width), int(height)))
        # A clear gain only (2 %): rounding never moves the players away from the usual layout.
        if area > best_area * 1.02: best, best_area = key, area
    return best
