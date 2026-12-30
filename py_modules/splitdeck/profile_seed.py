"""Files an edition ships for the player's HOME, copied once into each player's private HOME (handler
``splitdeck_profile_seed``), 12 December 2026.

Soldier of Fortune Gold (Linux Loki 1.06a, GameDeck): both seats stopped at « Please Enter Your Personal CD Key ». The
package carries ``cd key/ReadMe`` (« copy the sof folder to ~/.loki ») and ``cd key/sof/`` with the key files, and
``sof-bin`` reads ``~/.loki/sof/<file>``; each seat's private HOME had no such folder. ``splitdeck_profile_defaults``
only writes text given in the handler: this copies the edition's own files, bytes as they are, without ever naming their
content in the handler or the session log.

``{"<target relative to the player's HOME>": "<file or folder relative to the game>"}``. Only regular files, no link
anywhere in the source, at most ``FILES`` files of ``FILE_MAX`` bytes each; a file the player already has is kept."""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

MAX = 8
FILES = 32
FILE_MAX = 64 << 10
REFUSED = 'Graine du profil refusée : '


def _relative(item, label: str) -> str:
    if (not isinstance(item, str) or not item or len(item) > 200 or '\0' in item or '\\' in item
            or Path(item).is_absolute() or any(part in ('', '.', '..') for part in item.split('/'))):
        raise ValueError(f'splitdeck_profile_seed : {label} relatif invalide')
    return item


def parse(value) -> dict[str, str]:
    if value in (None, {}): return {}
    if not isinstance(value, dict) or len(value) > MAX:
        raise ValueError(f'splitdeck_profile_seed : objet de {MAX} entrées au plus attendu')
    out = {}
    for target, source in value.items():
        out[_relative(target, 'chemin du HOME')] = _relative(source, 'chemin du jeu')
    targets = [Path(target) for target in out]
    if any(one != other and (one in other.parents) for one in targets for other in targets):
        raise ValueError('splitdeck_profile_seed : cibles imbriquées')
    return out


def _sources(root: Path, source: str) -> list[tuple[Path, Path]]:
    """(file, path relative to the source) for every file to copy; refuses links, special files and sizes."""
    origin = Path(root)
    for part in Path(source).parts:
        origin = origin / part
        if origin.is_symlink(): raise ValueError(REFUSED + f'lien dans {source}')
    if origin.is_file():
        found = [(origin, Path())]
    elif origin.is_dir():
        found = []
        for folder, dirs, names in os.walk(origin):
            for name in sorted(dirs):
                if (Path(folder) / name).is_symlink(): raise ValueError(REFUSED + f'lien dans {source}')
            for name in sorted(names):
                path = Path(folder) / name
                if path.is_symlink() or not path.is_file(): raise ValueError(REFUSED + f'lien ou fichier spécial dans {source}')
                found.append((path, path.relative_to(origin)))
                if len(found) > FILES: raise ValueError(REFUSED + f'plus de {FILES} fichiers dans {source}')
    else:
        raise ValueError(REFUSED + f'{source} absent du jeu')
    for path, _ in found:
        if path.stat().st_size > FILE_MAX: raise ValueError(REFUSED + f'fichier de plus de {FILE_MAX // 1024} Kio dans {source}')
    return found


def seed(root: Path, home: Path, value: dict) -> int:
    """Copies what is missing; returns the number of files written. Nothing is logged about the files' content."""
    written = 0
    home = Path(home)
    for target, source in parse(value).items():
        for path, relative in _sources(Path(root), source):
            destination = home / target / relative if relative.parts else home / target
            for part in [destination.parent, *destination.parent.parents]:
                if part == home.parent: break
                if part.is_symlink() or (part.exists() and not part.is_dir()): raise ValueError(REFUSED + 'lien dans le HOME')
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.is_symlink() or (destination.exists() and not destination.is_file()):
                raise ValueError(REFUSED + 'lien dans le HOME')
            if destination.exists(): continue
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(prefix='.splitdeck-seed-', dir=destination.parent, delete=False) as out:
                    temporary = Path(out.name)
                    with open(path, 'rb') as stream:
                        shutil.copyfileobj(stream, out)
                    out.flush()
                    os.fsync(out.fileno())
                os.chmod(temporary, 0o600)
                try:
                    os.link(temporary, destination)
                    written += 1
                except FileExistsError: pass
            finally:
                if temporary is not None: temporary.unlink(missing_ok=True)
    return written
