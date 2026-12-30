"""Registry values a game's installer writes, put in each player's own Proton prefix (handler ``splitdeck_registry``),
13 December 2026.

Earth 2160 GOG 1.3.8 (gog-48), installed by GameDeck from its Inno installer, showed « Game isn't properly installed.
Please reinstall program. » at once: GameDeck unpacks the installer's files but its ``[Registry]`` section never reaches
a prefix, and SplitDeck's prefixes are new anyway. The executable (32-bit) opens ``HKLM\\Software\\Reality Pump\\Earth2160``
and reads ``FileSystem\\DataPath`` (REG_SZ, HKCU first, then HKLM); without it, the message and the end. The installer's
uninstall log (``unins000.dat``) lists the keys it made: ``FileSystem``, ``Graphics``, ``Installer``, ``Interface``,
``Network`` and ``SerialKey`` under that key.

A handler lists the values; each runs once per player prefix through Wine's ``regedit`` (a ``.reg`` file written into
the prefix's ``windows/temp``), before the game. ``$GAMEDIR`` becomes the game folder's Windows path (``Z:\\…``). The
prefix keeps a marker named after the file's fingerprint: a changed list, another game folder or a recreated prefix
writes the values again.

32-bit games in a 64-bit prefix: Windows, and Wine, redirect a 32-bit program's ``HKLM\\Software\\X`` to
``HKLM\\Software\\Wow6432Node\\X``. ``proton run regedit`` is the 64-bit regedit, which writes the 64-bit view; so a value
under ``HKLM\\Software`` is written under both names when the prefix has ``syswow64``, and the game reads it whatever its
bitness. ``HKCU\\Software`` is shared by both views and written once."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

MAX = 32
VALUE_MAX = 1024
KEY_MAX = 255
ROOTS = {'HKEY_LOCAL_MACHINE': 'HKEY_LOCAL_MACHINE', 'HKLM': 'HKEY_LOCAL_MACHINE',
         'HKEY_CURRENT_USER': 'HKEY_CURRENT_USER', 'HKCU': 'HKEY_CURRENT_USER'}
WOW = 'Wow6432Node'
# Keys Wine, Proton or Windows itself depend on (DLL overrides, file associations, services, policies, startup programs):
# a handler writes a game's own settings, never these.
RESERVED = ('wine', 'microsoft', 'classes', 'policies', 'valve', 'clients', 'registeredapplications')
_CONTROL = re.compile(r'[\x00-\x1f\x7f]')
_GAMEDIR = re.compile(r'\$GAMEDIR(?![A-Za-z0-9_])')
REG_FILE = 'windows/temp/splitdeck-registry.reg'
HEADER = 'Windows Registry Editor Version 5.00'
ERROR = 'splitdeck_registry : '


def _key(value) -> str:
    """``HKEY_LOCAL_MACHINE\\Software\\Vendor\\Game`` in canonical form; refused outside ``Software\\`` and on reserved keys."""
    if not isinstance(value, str) or not value or len(value) > KEY_MAX or _CONTROL.search(value) or any(c in value for c in '[]"/'):
        raise ValueError(ERROR + 'clé « HKEY_LOCAL_MACHINE\\Software\\… » ou « HKEY_CURRENT_USER\\Software\\… » attendue')
    parts = value.split('\\')
    root = ROOTS.get(parts[0].upper())
    if root is None:
        raise ValueError(ERROR + 'seules les racines HKEY_LOCAL_MACHINE et HKEY_CURRENT_USER sont acceptées')
    rest = parts[1:]
    if any(part.strip() != part or part in ('', '.', '..') for part in rest) or not rest or rest[0].casefold() != 'software':
        raise ValueError(ERROR + 'clé sous Software\\ attendue')
    own = rest[1:]
    if own and own[0].casefold() == WOW.casefold():
        if root != 'HKEY_LOCAL_MACHINE': raise ValueError(ERROR + 'Wow6432Node seulement sous HKEY_LOCAL_MACHINE')
        own = own[1:]
    if not own:
        raise ValueError(ERROR + 'clé du jeu attendue sous Software\\ (éditeur, jeu…)')
    if own[0].casefold() in RESERVED:
        raise ValueError(ERROR + f'clé réservée à Wine ou à Windows (Software\\{own[0]})')
    return '\\'.join([root, 'Software', *rest[1:]])


def parse(value) -> list[dict]:
    if value in (None, []): return []
    if not isinstance(value, list) or len(value) > MAX:
        raise ValueError(ERROR + f'liste de {MAX} valeurs au plus attendue')
    out, seen = [], set()
    for item in value:
        if not isinstance(item, dict) or set(item) - {'key', 'name', 'value'} or 'key' not in item or 'value' not in item:
            raise ValueError(ERROR + '{"key": clé, "name": nom, "value": texte ou entier} attendu')
        key, name, data = _key(item['key']), item.get('name', ''), item['value']
        if not isinstance(name, str) or len(name) > KEY_MAX or _CONTROL.search(name):
            raise ValueError(ERROR + 'nom de valeur invalide ("" pour la valeur par défaut)')
        if type(data) is int:
            if not 0 <= data <= 0xFFFFFFFF: raise ValueError(ERROR + 'entier DWORD entre 0 et 4294967295 attendu')
        elif not isinstance(data, str) or len(data) > VALUE_MAX or _CONTROL.search(data):
            raise ValueError(ERROR + f'texte d’une ligne ({VALUE_MAX} caractères au plus) ou entier attendu')
        ident = (key.casefold(), name.casefold())
        if ident in seen: raise ValueError(ERROR + f'valeur en double ({key}\\{name or "@"})')
        seen.add(ident)
        out.append({'key': key, 'name': name, 'value': data})
    return out


def windows_path(path) -> str:
    """A Linux folder as Wine sees it through its ``Z:`` drive."""
    text = str(path).rstrip('/') or '/'
    if not text.startswith('/') or any(c in text for c in ('\\', '\n', '\r', '\0')):
        raise ValueError(ERROR + 'dossier du jeu incompatible avec un chemin Windows')
    return 'Z:' + text.replace('/', '\\')


def expand(entries: list[dict], game_root) -> list[dict]:
    """``$GAMEDIR`` in text values becomes the game folder's Windows path."""
    folder = windows_path(game_root) if any(isinstance(e['value'], str) and _GAMEDIR.search(e['value']) for e in entries) else ''
    return [{**entry, 'value': _GAMEDIR.sub(lambda _: folder, entry['value'])} if isinstance(entry['value'], str) else dict(entry)
            for entry in entries]


def _quoted(text: str) -> str:
    return '"' + text.replace('\\', '\\\\').replace('"', '\\"') + '"'


def views(key: str, wow64: bool) -> list[str]:
    """The key, and its 32-bit view's name for ``HKLM\\Software`` in a 64-bit prefix."""
    parts = key.split('\\')
    if not wow64 or parts[0] != 'HKEY_LOCAL_MACHINE': return [key]
    if parts[2].casefold() == WOW.casefold(): return [key]
    return [key, '\\'.join([*parts[:2], WOW, *parts[2:]])]


def reg_text(entries: list[dict], wow64: bool) -> str:
    """A ``.reg`` file for Wine's regedit, values grouped by key in the handler's order. Written in UTF-16 (BOM) so
    that a game folder with accents keeps its name."""
    groups: dict[str, list[str]] = {}
    for entry in entries:
        name = '@' if entry['name'] == '' else _quoted(entry['name'])
        data = f"dword:{entry['value']:08x}" if type(entry['value']) is int else _quoted(entry['value'])
        for key in views(entry['key'], wow64):
            groups.setdefault(key, []).append(f'{name}={data}')
    return HEADER + '\r\n\r\n' + ''.join(f'[{key}]\r\n' + ''.join(line + '\r\n' for line in lines) + '\r\n'
                                         for key, lines in groups.items())


def marker_name(text: str) -> str:
    """In the Wine prefix itself (``pfx``): a recreated prefix has no marker and gets the values again."""
    return '.splitdeck-registry-' + hashlib.sha256(text.encode('utf-8')).hexdigest()[:12]


def wow64(pfx: Path) -> bool:
    return (Path(pfx) / 'drive_c/windows/syswow64').is_dir()


def needed(pfx: Path, entries: list[dict]) -> bool:
    """True until this exact file was imported into this prefix (unknown bitness before the prefix exists)."""
    pfx = Path(pfx)
    if not (pfx / 'system.reg').is_file(): return True
    return not (pfx / marker_name(reg_text(entries, wow64(pfx)))).is_file()


def commands(proton: str, base: list[str]) -> dict:
    """Proton runs in the player's sandbox: create the prefix, then import the file (``regedit /S``)."""
    run = ['python3', str(Path(proton) / 'proton'), 'run']
    return {'boot': base + run + ['wineboot', '-u'],
            'regedit': base + run + ['regedit', '/S', 'C:\\' + REG_FILE.replace('/', '\\')]}
