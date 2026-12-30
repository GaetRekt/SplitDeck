"""Game locations from explicit selections and the GameDeck library."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path


def with_game_deck(games: list[dict], library: list | None) -> list[dict]:
    """Resolve bundled handlers against a unique, exact installation from GameDeck.get_library."""
    if not isinstance(library, list) or not library or len(library) > 5000:
        return games
    by_game: dict[tuple[int, str], set[Path]] = {}
    launchers: dict[int, set[tuple[Path, Path]]] = {}
    for row in library:
        if not isinstance(row, dict):
            continue
        appid = row.get('store_appid')
        raw_root, raw_exe = row.get('install_dir'), row.get('executable')
        if type(appid) is not int or not 0 < appid < 2 ** 31:
            continue
        if not all(isinstance(value, str) and 0 < len(value) <= 4096 and '\0' not in value
                   for value in (raw_root, raw_exe)):
            continue
        root, exe = Path(raw_root), Path(raw_exe)
        if not root.is_absolute() or '..' in exe.parts or '..' in root.parts or root not in exe.parents:
            continue
        if _contains_executable(root, exe):
            by_game.setdefault((appid, exe.relative_to(root).as_posix()), set()).add(root)
            launchers.setdefault(appid, set()).add((root, exe))
    result = []
    for game in games:
        appid, executable = game.get('steam_appid'), game.get('exec')
        roots = by_game.get((appid, executable), set())
        launcher = game.get('gamedeck_executable')
        if launcher and executable:
            roots = roots | {root for root in by_game.get((appid, launcher), set())
                             if _contains_executable(root, root / executable)}
        if not roots and executable and UNREAL_SHIPPING in executable.casefold():
            # 26/12/2026 (Spanky!, Eggstraction, Underward): GameDeck records the root launcher (« Spanky/Spanky.exe »),
            # the profile the engine below it; any launcher of the same App ID whose folder holds that engine binds it.
            roots = {root for root, exe in launchers.get(appid, set())
                     if exe.suffix.casefold() == '.exe' and _contains_executable(root, root / executable)
                     and exe.parent in (root / executable).parents}
        if (game.get('source') == 'splitdeck' and not game.get('error') and not game.get('path_gameroot')
                and not game.get('installation_bound') and not game.get('installed') and roots and len(roots) == 1):
            game = dict(game, game_root=str(next(iter(roots))), installed=True, installation_detected=True)
        result.append(game)
    return result


UNREAL_SHIPPING = '/binaries/win64/'


def _contains_executable(root: Path, path: Path) -> bool:
    try:
        return path.is_file() and path.resolve().is_relative_to(root.resolve())
    except (OSError, RuntimeError):
        return False


def wrapper_candidates(games: list[dict], library: list) -> list[dict]:
    """Inspect the observed GameDeck YSI layout, without executing or parsing its start script."""
    if not isinstance(library, list) or len(library) > 5000:
        raise ValueError('Bibliothèque de jeux invalide ou trop grande')
    executables = {game['exec'] for game in games if game.get('exec') and not game.get('error')}
    out, seen = [], set()
    for row in library:
        if not isinstance(row, dict): continue
        raw_root, raw_exe = row.get('install_dir'), row.get('executable')
        if not all(isinstance(value, str) and 0 < len(value) <= 4096 and '\0' not in value
                   for value in (raw_root, raw_exe)): continue
        root, launcher = Path(raw_root), Path(raw_exe)
        if not root.is_absolute() or not launcher.is_absolute() or '..' in root.parts or '..' in launcher.parts: continue
        # Exact layout observed on VM; no arbitrary prefix scan or title-based guess.
        if launcher != root / 'start': continue
        try:
            if not launcher.is_file() or not launcher.resolve().is_relative_to(root.resolve()): continue
            for relative in sorted(executables):
                path = root / 'game/prefix/drive_c/game' / relative
                if path in seen or not path.is_file() or not path.resolve().is_relative_to(root.resolve()): continue
                seen.add(path)
                out.append({'title': str(row.get('title') or '')[:200], 'executable': str(path)})
        except (OSError, RuntimeError):
            continue
    return out


def read(data_dir: Path) -> dict:
    path = data_dir / 'installations.json'
    if not path.exists(): return {}
    try:
        if path.stat().st_size > 256 * 1024: raise ValueError()
        value = json.loads(path.read_text())
        if value.get('schema') != 1 or not isinstance(value.get('games'), dict): raise ValueError()
        return value['games']
    except (OSError, ValueError, AttributeError) as error:
        raise ValueError('Emplacements des jeux illisibles ; restaurer installations.json.bak') from error


def _write(path: Path, value: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)


def bind(data_dir: Path, handler: dict, executable: str):
    if not isinstance(executable, str) or len(executable) > 4096 or '\0' in executable:
        raise ValueError('Chemin d’exécutable invalide')
    rows = read(data_dir)
    if executable:
        path = Path(executable)
        relative = Path(handler['exec'])
        if not path.is_absolute() or '..' in path.parts or not path.is_file():
            raise ValueError('Exécutable installé introuvable')
        if tuple(path.parts[-len(relative.parts):]) != relative.parts:
            raise ValueError('Exécutable différent de celui du handler')
        root = path.parents[len(relative.parts) - 1]
        rows[handler['id']] = {'name': handler['name'], 'exec': handler['exec'], 'root': str(root)}
    else:
        rows.pop(handler['id'], None)
    path = data_dir / 'installations.json'
    payload = json.dumps({'schema': 1, 'games': rows}, ensure_ascii=False, indent=2).encode()
    if len(payload) > 256 * 1024: raise ValueError('Trop d’installations enregistrées')
    if path.exists(): _write(path.with_suffix('.json.bak'), path.read_bytes())
    _write(path, payload)


def apply(handler: dict, rows: dict) -> dict:
    """A missing chosen installation stays missing, never silently falls back to another copy."""
    if handler['id'] not in rows: return handler
    row = rows[handler['id']]
    out = dict(handler, installation_bound=True, installed=False, game_root='')
    if not isinstance(row, dict) or row.get('exec') != handler['exec'] or row.get('name') != handler['name']:
        out['installation_error'] = 'Le handler a changé : choisir à nouveau l’installation'
        return out
    root = Path(str(row.get('root') or ''))
    if not root.is_absolute() or '..' in root.parts: return out
    out['game_root'] = str(root)
    out['installed'] = (root / handler['exec']).is_file()
    return out
