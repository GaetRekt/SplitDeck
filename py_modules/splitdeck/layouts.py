"""Screen layouts: where each player's window goes, in pixels of the session screen."""
from __future__ import annotations

# id -> (players, label, cells as fractions x, y, w, h of the screen)
LAYOUTS = {
    '1': (1, 'Plein écran', [(0, 0, 1, 1)]),
    '2h': (2, 'Haut / bas', [(0, 0, 1, .5), (0, .5, 1, .5)]),
    '2v': (2, 'Gauche / droite', [(0, 0, .5, 1), (.5, 0, .5, 1)]),
    '3t': (3, 'Un en haut, deux en bas', [(0, 0, 1, .5), (0, .5, .5, .5), (.5, .5, .5, .5)]),
    '3l': (3, 'Un à gauche, deux à droite', [(0, 0, .5, 1), (.5, 0, .5, .5), (.5, .5, .5, .5)]),
    '3c': (3, 'Trois colonnes', [(0, 0, 1 / 3, 1), (1 / 3, 0, 1 / 3, 1), (2 / 3, 0, 1 / 3, 1)]),
    '4': (4, 'Quatre quarts', [(0, 0, .5, .5), (.5, 0, .5, .5), (0, .5, .5, .5), (.5, .5, .5, .5)]),
}
DEFAULT_FOR = {1: '1', 2: '2h', 3: '3t', 4: '4'}
MIN_HEIGHT = 360   # an instance smaller than this renders at this height (scaled down by its gamescope)


def layouts_for(players: int) -> list[dict]:
    return [{'id': key, 'label': value[1]} for key, value in LAYOUTS.items() if value[0] == players]


def cells(layout: str, width: int, height: int) -> list[dict]:
    """Integer rectangles that tile the screen exactly (no gap, no overlap)."""
    if layout not in LAYOUTS: raise ValueError('Disposition inconnue')
    width, height = max(320, int(width)), max(200, int(height))
    out = []
    for x, y, w, h in LAYOUTS[layout][2]:
        left, top = round(x * width), round(y * height)
        right, bottom = round((x + w) * width), round((y + h) * height)
        out.append({'x': left, 'y': top, 'width': right - left, 'height': bottom - top})
    return out


def render_size(cell: dict, minimum_height: int = MIN_HEIGHT) -> tuple[int, int]:
    """The resolution a game renders at in its cell: the cell itself, raised to a playable height when it is small,
    keeping its shape (its gamescope scales it down into the cell)."""
    width, height = int(cell['width']), int(cell['height'])
    if height >= minimum_height: return width, height
    scale = minimum_height / max(1, height)
    return int(round(width * scale / 2) * 2), minimum_height


def fit_within(size: tuple[int, int], maximum) -> tuple[int, int]:
    """``size`` scaled down, keeping its shape, so that it fits in ``maximum`` ([width, height]); unchanged when it fits
    already or when there is no maximum. Even dimensions, as ``render_size`` gives them."""
    width, height = int(size[0]), int(size[1])
    if not maximum: return width, height
    most_w, most_h = int(maximum[0]), int(maximum[1])
    if width <= most_w and height <= most_h: return width, height
    scale = min(most_w / max(1, width), most_h / max(1, height))
    return max(2, int(width * scale) // 2 * 2), max(2, int(height * scale) // 2 * 2)
