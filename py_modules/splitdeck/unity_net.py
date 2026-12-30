"""A Unity game's network stack, read from its files before a session (12 December 2026).

Mono builds ship their assemblies as files (``<exe>_Data/Managed/*.dll``): their names tell the stack. IL2CPP builds
compile them into ``GameAssembly.dll`` and keep the names in ``<exe>_Data/il2cpp_data/Metadata/global-metadata.dat``:
the assembly images (``Mirror.dll``, ``Facepunch.Steamworks.Win64.dll``…), namespaces and type names in its string
table, and the code's string literals (``-ip``, ``-port``, ``+connect_lobby``) in its literal table.

The metadata format is read for versions 24 to 31 (header: ``offset, size`` per section, literals as
``(length, data index)`` pairs) and 38 to 39, Unity 6 (``offset, size, count`` per section, literals as data offsets).
Inspected (``w06/lits.py``): Happy's Humble Burger Cult (6000.0, PurrNet, Heathen,
``+connect_lobby``), Dirty Business (6000.3, FishNet), Deep Dish Dungeon (6000.3, Netcode, ``-ip``/``-port``).

Reading is bounded (file size, section sizes, literal count) and never follows a link; anything that does not look
like IL2CPP metadata gives ``None``. Nothing in the game folder is written or executed."""
from __future__ import annotations

import re
import struct
from pathlib import Path

MAGIC = 0xFAB11BAF
VERSIONS = range(24, 40)
METADATA_MAX = 160 << 20
SECTION_MAX = 64 << 20
LITERALS_MAX = 2_000_000
LITERAL_KEEP = 64
ASSEMBLY_MAX = 64 << 20

# Multiplayer frameworks by their assembly image (exact names are rarer than words such as « Mirror », which a game may
# use for a class of its own).
FRAMEWORK_IMAGES = {
    'mirror.dll': 'mirror', 'fishnet.runtime.dll': 'fishnet', 'unity.netcode.runtime.dll': 'netcode',
    'purrnet.dll': 'purrnet', 'unityengine.networking.dll': 'unet',
}
FRAMEWORK_NAMES = {'FishNet.Managing': 'fishnet', 'Unity.Netcode': 'netcode', 'PurrNet': 'purrnet', 'kcp2k': 'mirror'}
# Transports that carry the framework through the Steam API (the emulator's ground).
STEAM_TRANSPORTS = ('FizzySteamworks', 'FizzyFacepunch', 'FishySteamworks', 'FishyFacepunch', 'SteamTransport',
                    'FacepunchTransport', 'SteamNetworkingSocketsTransport')
# Steam libraries. Heathen and Facepunch handle « join a friend » (GameLobbyJoinRequested_t) once Steam is up; Heathen's
# command line join runs in Awake, before Steam starts (Happy's Humble Burger Cult, Player.log, 10 December 2026).
STEAM_LIB_NAMES = {'Heathen.SteamworksIntegration': 'heathen', 'HeathenEngineering': 'heathen'}
STEAM_LIB_IMAGES = (('facepunch.steamworks', 'facepunch'), ('heathen', 'heathen'),
                    ('com.rlabrecque.steamworks.net', 'steamworks.net'), ('steamworks.net', 'steamworks.net'))
# Command line literals worth naming (Deep Dish Dungeon: « -ip », « -port »).
CLI_LITERALS = ('-ip', '-port', '-connect', '-host', '-server', '+connect_lobby')
# The game's own code (Mono): a « join a friend » handler. Library assemblies (Steamworks.NET, Facepunch) name every
# callback and are not read for it.
FRIEND_TOKENS = (b'GameLobbyJoinRequested', b'GameRichPresenceJoinRequested')
HEATHEN_TOKENS = (b'Heathen.SteamworksIntegration', b'HeathenEngineering')


def _section(head: bytes, at: int, size: int, file_size: int) -> tuple[int, int] | None:
    offset, length = struct.unpack_from('<II', head, at)
    if length > size or offset + length > file_size: return None
    return offset, length


def read_metadata(path) -> dict | None:
    """``{'version', 'names', 'literals'}`` of an IL2CPP ``global-metadata.dat``, or None. ``names``: the string table
    (images, namespaces, types, members); ``literals``: the code's literals of at most 64 characters, case folded."""
    path = Path(path)
    try:
        if path.is_symlink() or not path.is_file(): return None
        size = path.stat().st_size
        if not 64 <= size <= METADATA_MAX: return None
        with open(path, 'rb') as stream:
            head = stream.read(64)
            magic, version = struct.unpack_from('<Ii', head)
            if magic != MAGIC or version not in VERSIONS: return None
            if version >= 38:
                table = _section(head, 8, SECTION_MAX, size)
                data = _section(head, 20, SECTION_MAX, size)
                strings = _section(head, 32, SECTION_MAX, size)
            else:
                table = _section(head, 8, SECTION_MAX, size)
                data = _section(head, 16, SECTION_MAX, size)
                strings = _section(head, 24, SECTION_MAX, size)
            if not (table and data and strings): return None
            stream.seek(strings[0]); raw = stream.read(strings[1])
            names = {item.decode('utf-8', 'replace') for item in raw.split(b'\0') if item}
            stream.seek(table[0]); index = stream.read(table[1])
            stream.seek(data[0]); blob = stream.read(data[1])
    except (OSError, struct.error):
        return None
    literals: set[str] = set()
    if version >= 38:
        count = min(len(index) // 4, LITERALS_MAX)
        offsets = struct.unpack_from(f'<{count}I', index) if count else ()
        for number, start in enumerate(offsets):
            end = offsets[number + 1] if number + 1 < count else len(blob)
            if start <= end <= len(blob) and end - start <= LITERAL_KEEP:
                literals.add(blob[start:end].decode('utf-8', 'replace').casefold())
    else:
        count = min(len(index) // 8, LITERALS_MAX)
        for number in range(count):
            length, start = struct.unpack_from('<Ii', index, number * 8)
            if 0 <= start and length <= LITERAL_KEEP and start + length <= len(blob):
                literals.add(blob[start:start + length].decode('utf-8', 'replace').casefold())
    return {'version': version, 'names': names, 'literals': literals}


def _assembly_tokens(path: Path, tokens: tuple) -> set[bytes]:
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > ASSEMBLY_MAX: return set()
        data = path.read_bytes()
    except OSError:
        return set()
    return {token for token in tokens if token in data}


def stack(images: set[str], names: set[str] = frozenset(), literals: set[str] = frozenset()) -> dict:
    """The stack named by assembly images (file names, any case), string table names and literals."""
    images = {image.casefold() for image in images}
    frameworks = {FRAMEWORK_IMAGES[image] for image in images if image in FRAMEWORK_IMAGES}
    frameworks |= {kind for name, kind in FRAMEWORK_NAMES.items() if name in names}
    libraries = {kind for name, kind in STEAM_LIB_NAMES.items() if name in names}
    for image in images:
        for prefix, kind in STEAM_LIB_IMAGES:
            if image.startswith(prefix) and image.endswith('.dll'):
                libraries.add(kind)
                break
    if 'CSteamID' in names and 'SteamAPI' in names: libraries.add('steamworks.net')
    transport = any(name in names or f'{name.casefold()}.dll' in images for name in STEAM_TRANSPORTS)
    return {'frameworks': sorted(frameworks), 'steam_libs': sorted(libraries), 'steam_transport': transport,
            'cli': [item for item in CLI_LITERALS if item in literals]}


def detect(root, files: list[str], exe_rel: str, backend: str) -> dict:
    """``stack`` of a Unity game plus ``friend_join`` ('code' when the game's own Mono code handles
    GameLobbyJoinRequested_t or GameRichPresenceJoinRequested_t, '' otherwise) and ``source``."""
    root = Path(root)
    exe = Path(exe_rel)
    data = (exe.parent / f'{exe.stem}_Data').as_posix().casefold()
    data = data[2:] if data.startswith('./') else data
    managed = data + '/managed/'
    out = {'frameworks': [], 'steam_libs': [], 'steam_transport': False, 'cli': [], 'friend_join': '', 'source': ''}
    if backend == 'il2cpp':
        meta = next((path for path in files if path.casefold() == data + '/il2cpp_data/metadata/global-metadata.dat'), '')
        found = read_metadata(root / meta) if meta else None
        if found is None: return out
        names = found['names']
        images = {name for name in names if name.casefold().endswith('.dll')}
        return dict(out, **stack(images, names, found['literals']), source=meta)
    in_managed = [path for path in files if path.casefold().startswith(managed) and path.casefold().endswith('.dll')]
    if not in_managed: return out
    images = {Path(path).name for path in in_managed}
    # The game's own assemblies: Assembly-CSharp*.dll and one named after the executable (Rail Route's RailRoute.dll).
    stem = re.sub(r'[^a-z0-9]', '', exe.stem.casefold())
    own = [path for path in in_managed if Path(path).name.casefold().startswith('assembly-csharp')
           or (stem and re.sub(r'[^a-z0-9]', '', Path(path).stem.casefold()) == stem)][:4]
    found: set[bytes] = set()
    for path in own: found |= _assembly_tokens(root / path, FRIEND_TOKENS + HEATHEN_TOKENS)
    names = {token.decode() for token in found if token in HEATHEN_TOKENS}
    result = dict(out, **stack(images, names), source=managed.rstrip('/'))
    if found & set(FRIEND_TOKENS): result['friend_join'] = 'code'
    return result
