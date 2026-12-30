"""Keys of a game's INI file changed for the session only (``splitdeck_ini_values``, 9 December 2026).

PEAK FitGirl 1.61.b ships a ``PEAK.ini`` whose ``[Photon] OfflineMode=default`` means true: the game stays in Photon's
offline mode and never asks the local Photon server for anything. Each player gets a copy of the game's file in their
profile with only the named keys changed, mounted read-only over the original inside their sandbox. The rest of the file
(banner before the first section, comments, line endings, key spelling) is kept byte for byte; the game's file is never
written. A configparser round trip would refuse such a banner and drop the comments."""
from __future__ import annotations

import hashlib
import os
import re
import tempfile
from pathlib import Path

MAX_FILES = 8
MAX_KEYS = 16
MAX_BYTES = 1 << 20
FOLDER = 'ini-values'
NAME = re.compile(r'[A-Za-z0-9_. \-]{1,64}')
ERROR = ('splitdeck_ini_values : fichier, section puis clé et chaîne ou objet {"remove": ["valeur"]} '
         'attendus (8 fichiers, 16 clés)')


def _value(text) -> bool:
    return isinstance(text, str) and len(text) <= 256 and not any(char in text for char in '\r\n\0')


def parse(value) -> dict:
    if value is None: return {}
    if not isinstance(value, dict) or len(value) > MAX_FILES: raise ValueError(ERROR)
    out = {}
    for path, sections in value.items():
        if (not isinstance(path, str) or not path or len(path) > 400 or '\0' in path or '\\' in path or ':' in path
                or Path(path).is_absolute() or any(part in ('', '.', '..') for part in path.split('/'))):
            raise ValueError(ERROR)
        if not isinstance(sections, dict) or not sections: raise ValueError(ERROR)
        count = 0
        parsed_sections = {}
        for section, keys in sections.items():
            if not isinstance(section, str) or not NAME.fullmatch(section) or not isinstance(keys, dict) or not keys:
                raise ValueError(ERROR)
            parsed_keys = {}
            for key, setting in keys.items():
                count += 1
                if not isinstance(key, str) or not NAME.fullmatch(key):
                    raise ValueError(ERROR)
                if _value(setting):
                    parsed_keys[key] = setting
                    continue
                if not isinstance(setting, dict) or set(setting) != {'remove'}:
                    raise ValueError(ERROR)
                removed = setting['remove']
                if not isinstance(removed, list) or not 1 <= len(removed) <= MAX_KEYS:
                    raise ValueError(ERROR)
                if not all(_value(item) and item.strip() for item in removed):
                    raise ValueError(ERROR)
                parsed_keys[key] = {'remove': list(removed)}
            parsed_sections[section] = parsed_keys
        if count > MAX_KEYS: raise ValueError(ERROR)
        out[path] = parsed_sections
    return out


def _header(line: str):
    match = re.fullmatch(r'\s*\[([^\]]*)\]\s*', line)
    return match.group(1).strip().casefold() if match else None


def apply(text: str, values: dict) -> str:
    """``text`` with each ``[section] key=value`` set: replaced where the key is, added at the end of its section, or
    in a new section at the end of the file. A removal drops only the matching entries of a repeated key.
    Sections, keys and the values selected for removal match without case; comment lines are left alone."""
    newline = '\r\n' if '\r\n' in text else '\n'
    lines = text.splitlines(keepends=True)
    for section, keys in values.items():
        wanted = section.strip().casefold()
        for key, value in keys.items():
            removed = {item.strip().casefold() for item in value['remove']} if isinstance(value, dict) else None
            current, last, done = None, None, False
            for index, line in enumerate(lines):
                body = line.rstrip('\r\n')
                head = _header(body)
                if head is not None:
                    current = head
                    if current == wanted: last = index
                    continue
                if current != wanted: continue
                match = re.match(r'(\s*)([^;#=\s][^=]*?)(\s*)=', body)
                matches = match and match.group(2).strip().casefold() == key.casefold()
                if removed is not None:
                    if matches and body[match.end():].strip().casefold() in removed:
                        lines[index] = ''
                    continue
                if body.strip(): last = index
                if matches:
                    lines[index] = f'{match.group(1)}{match.group(2)}{match.group(3)}={value}{line[len(body):]}'
                    done = True
            if done or removed is not None: continue
            if last is None:
                if lines and not lines[-1].endswith(('\n', '\r')): lines[-1] += newline
                if lines and lines[-1].strip(): lines.append(newline)
                lines += [f'[{section}]{newline}', f'{key}={value}{newline}']
            else:
                if not lines[last].endswith(('\n', '\r')): lines[last] += newline
                lines.insert(last + 1, f'{key}={value}{newline}')
    return ''.join(lines)


def session_file(profile: Path, relative: str) -> Path:
    digest = hashlib.sha256(relative.encode('utf-8')).hexdigest()[:12]
    return Path(profile) / FOLDER / f'{digest}-{Path(relative).name}'


def _target(root: Path, relative: str) -> Path:
    path = Path(root).resolve(strict=True)
    for part in relative.split('/'):
        path = path / part
        if path.is_symlink(): raise ValueError(f'splitdeck_ini_values : lien symbolique interdit ({relative})')
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError(f'splitdeck_ini_values : fichier du jeu introuvable ou supérieur à 1 Mio : {relative}')
    return path


def mounts(root: Path, profile: Path, value) -> list[tuple[str, str]]:
    """(session copy in the player's profile, game file): read-only, inside this player's sandbox only."""
    return [(str(session_file(profile, relative)), str(_target(root, relative))) for relative in parse(value)]


def prepare(root: Path, profile: Path, value):
    """Writes each player's copy from the game's current file; the game's file is only read."""
    for relative, sections in parse(value).items():
        data = _target(root, relative).read_bytes()
        bom = data.startswith(b'\xef\xbb\xbf')
        text = data[3 if bom else 0:].decode('utf-8', errors='surrogateescape')
        out = (b'\xef\xbb\xbf' if bom else b'') + apply(text, sections).encode('utf-8', errors='surrogateescape')
        target = session_file(profile, relative)
        if target.parent.is_symlink() or target.is_symlink():
            raise ValueError('splitdeck_ini_values : lien symbolique interdit dans le profil')
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(out)
            os.replace(temporary, target)
        finally:
            if temporary is not None: temporary.unlink(missing_ok=True)
