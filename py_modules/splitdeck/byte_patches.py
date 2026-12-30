"""A few bytes of a game file changed for the session only (``splitdeck_byte_patches``, 25 December 2026).

Knockout Party (Online-Fix 16092020, Photon Bolt 1.2.10) keeps ``photonUsePunch`` on in the ``BoltRuntimeSettings`` of its
``resources.assets``. Bolt's hole punching first asks three STUN servers written into the library; none of them answers
any more, and the puncher then goes idle without reporting a failure: the guest stays in « DirectPending » until the
20 s room join timeout, and the Photon relay, tried only after a punch failure, never runs. With the flag at 0 the guest
goes straight to the relay and joins. Bolt reads the setting from that asset only (no argument, file or environment).

One patched copy per game file and patch set is written under SplitDeck's data folder and mounted read-only over the
original, inside each player's sandbox only. The game's file is never written. The original must have the expected
SHA-256 and the expected bytes at each offset, so that another edition is refused instead of being damaged."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

MAX_FILES = 4
MAX_PATCHES = 16
MAX_BYTES = 64
MAX_SIZE = 2 << 30
FOLDER = 'byte-patches'
HEX = re.compile(r'(?:[0-9a-f]{2})+')
SHA256 = re.compile(r'[0-9a-f]{64}')
ERROR = ('splitdeck_byte_patches : {"fichier": {"sha256": "…", "patches": [{"offset": n, "from": "hex", "to": "hex"}]}} '
         'attendu (4 fichiers, 16 modifications de 64 octets au plus)')


def _path_ok(path) -> bool:
    return (isinstance(path, str) and bool(path) and len(path) <= 400 and '\0' not in path and '\\' not in path
            and ':' not in path and not Path(path).is_absolute() and all(part not in ('', '.', '..') for part in path.split('/')))


def parse(value) -> dict:
    if value is None: return {}
    if not isinstance(value, dict) or len(value) > MAX_FILES: raise ValueError(ERROR)
    out = {}
    for path, spec in value.items():
        if not _path_ok(path) or not isinstance(spec, dict) or set(spec) != {'sha256', 'patches'}: raise ValueError(ERROR)
        digest, patches = spec['sha256'], spec['patches']
        if not isinstance(digest, str) or not SHA256.fullmatch(digest): raise ValueError(ERROR)
        if not isinstance(patches, list) or not 1 <= len(patches) <= MAX_PATCHES: raise ValueError(ERROR)
        parsed, spans = [], []
        for patch in patches:
            if not isinstance(patch, dict) or set(patch) != {'offset', 'from', 'to'}: raise ValueError(ERROR)
            offset, old, new = patch['offset'], patch['from'], patch['to']
            if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset < MAX_SIZE: raise ValueError(ERROR)
            if not all(isinstance(item, str) and HEX.fullmatch(item) for item in (old, new)): raise ValueError(ERROR)
            if len(old) != len(new) or len(old) // 2 > MAX_BYTES or old == new: raise ValueError(ERROR)
            span = (offset, offset + len(old) // 2)
            if any(span[0] < end and start < span[1] for start, end in spans):
                raise ValueError('splitdeck_byte_patches : modifications qui se chevauchent')
            spans.append(span)
            parsed.append({'offset': offset, 'from': old, 'to': new})
        out[path] = {'sha256': digest, 'patches': parsed}
    return out


def _target(root: Path, relative: str) -> Path:
    path = Path(root).resolve(strict=True)
    for part in relative.split('/'):
        path = path / part
        if path.is_symlink(): raise ValueError(f'splitdeck_byte_patches : lien symbolique interdit ({relative})')
    if not path.is_file() or path.stat().st_size > MAX_SIZE:
        raise ValueError(f'splitdeck_byte_patches : fichier du jeu introuvable ou supérieur à 2 Gio : {relative}')
    return path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''): digest.update(block)
    return digest.hexdigest()


def _key(relative: str, spec: dict) -> str:
    return hashlib.sha256(json.dumps([relative, spec], sort_keys=True).encode('utf-8')).hexdigest()[:16]


def prepare(data_dir: Path, root: Path, value) -> list[tuple[str, str]]:
    """(patched copy, game file) to mount read-only. A copy is reused while the game file keeps its size and date."""
    result = []
    for relative, spec in parse(value).items():
        source = _target(root, relative)
        folder = Path(data_dir) / FOLDER / _key(relative, spec)
        copy, stamp = folder / source.name, folder / 'source.json'
        state = source.stat()
        current = {'path': str(source), 'size': state.st_size, 'mtime_ns': state.st_mtime_ns}
        try:
            fresh = copy.is_file() and not copy.is_symlink() and json.loads(stamp.read_text(encoding='utf-8')) == current
        except (OSError, ValueError):
            fresh = False
        if not fresh:
            if _sha256(source) != spec['sha256']:
                raise ValueError(f'splitdeck_byte_patches : {relative} ne correspond pas à l’édition attendue (SHA-256 différent)')
            data = bytearray(source.read_bytes())
            for patch in spec['patches']:
                old, new = bytes.fromhex(patch['from']), bytes.fromhex(patch['to'])
                start = patch['offset']
                if bytes(data[start:start + len(old)]) != old:
                    raise ValueError(f'splitdeck_byte_patches : octets inattendus à {start} dans {relative}')
                data[start:start + len(new)] = new
            if folder.is_symlink(): raise ValueError('splitdeck_byte_patches : lien symbolique interdit')
            folder.mkdir(parents=True, exist_ok=True)
            temporary = folder / f'.{source.name}.tmp'
            try:
                temporary.write_bytes(bytes(data))
                os.replace(temporary, copy)
            finally:
                temporary.unlink(missing_ok=True)
            stamp.write_text(json.dumps(current), encoding='utf-8')
        result.append((str(copy), str(source.resolve())))
    return result
