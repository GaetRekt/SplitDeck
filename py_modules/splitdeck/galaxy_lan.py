"""UniverseLAN (MIT, github.com/grasmanek94/UniverseLAN): a GOG Galaxy library that plays over the local network,
without a GOG account or the Galaxy client, through a small server of its own.

GOG editions whose multiplayer goes through Galaxy stopped at « Could not establish a connection to GOG » or
« FAILURE_REASON_GALAXY_SERVICE_NOT_AVAILABLE » (Gordian Quest, Sniper Elite V2, Sudden Strike 4). With
``splitdeck_galaxy_lan``, SplitDeck reads the version of the game's own Galaxy library (its SHA-1 in UniverseLAN's
table, or the file version), downloads the UniverseLAN release built for exactly that SDK version from upstream at a
pinned build (nothing is bundled), checks its fingerprint, and mounts its library read-only over the game's for one
session. Each player's Wine prefix gets its own UniverseLAN configuration (name, Galaxy ID, server address) in
``AppData/Local/UniverseLAN/<rootGameId>``, where UniverseLAN looks when the game folder holds none: the game is not
modified. The session starts UniverseLAN's server under Wine, without a window (galaxy_lan_server.py).

First verified (28 December 2026): Core Keeper GOG 1.2.1.3, SDK 1.152.11. Both players passed Galaxy's sign-in, the
guest joined the host's world with its Game ID, and both played in the same world."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import shutil
import struct
import tempfile
import threading
import zipfile
from pathlib import Path

try:
    from . import file_overrides, tls
except ImportError:  # loaded as a plain module by the runner
    import file_overrides
    import tls

UPSTREAM = 'https://github.com/grasmanek94/UniverseLAN'
TABLE = json.loads((Path(__file__).resolve().parent / 'galaxy_lan_813.json').read_text(encoding='utf-8'))
BUILD = TABLE['build']
ASSET_MAX_BYTES = 8 << 20
PORT = 19486
LIBRARIES = ('Galaxy.dll', 'Galaxy64.dll', 'REDGalaxy.dll', 'REDGalaxy64.dll')
SERVER = 'UniverseLANServer64.exe'
SESSION_DIR = 'universelan'
APPDATA = 'AppData/Local/UniverseLAN'
_LOCK = threading.Lock()


def root(home: Path) -> Path:
    return Path(home) / '.local/share/splitdeck/universelan' / BUILD


def release_dir(home: Path, sdk: str) -> Path:
    return root(home) / sdk


def server_prefix(home: Path) -> Path:
    """One Wine prefix for the server on this console (630 MB, created on the first session)."""
    return Path(home) / '.local/share/splitdeck/universelan/server-prefix'


def status(home: Path, sdk: str = '') -> dict:
    installed = bool(sdk) and all((release_dir(home, sdk) / name).is_file() for name in ('Galaxy.dll', 'Galaxy64.dll', SERVER))
    return {'installed': installed, 'build': BUILD, 'sdk': sdk, 'upstream': UPSTREAM, 'license': 'MIT',
            'path': str(release_dir(home, sdk)) if installed else ''}


def parse(value):
    """``splitdeck_galaxy_lan``: the game's own Galaxy libraries, relative to the game folder."""
    if value is None: return []
    if not isinstance(value, list) or not 1 <= len(value) <= 4 or len(set(value)) != len(value):
        raise ValueError('splitdeck_galaxy_lan : liste de un à quatre chemins distincts attendue')
    for name in value:
        if not isinstance(name, str): raise ValueError('splitdeck_galaxy_lan : chemin relatif attendu')
        file_overrides.parse({name: '__splitdeck_galaxy_source__'})
        if Path(name).name.casefold() not in {library.casefold() for library in LIBRARIES}:
            raise ValueError('splitdeck_galaxy_lan : Galaxy.dll, Galaxy64.dll, REDGalaxy.dll ou REDGalaxy64.dll attendu')
    return list(value)


def _game_file(game_root: Path, relative: str) -> Path:
    target = Path(game_root)
    for part in relative.split('/'):
        target = target / part
        if target.is_symlink(): raise ValueError('splitdeck_galaxy_lan : lien symbolique interdit')
    if not target.is_file(): raise ValueError(f'Bibliothèque Galaxy absente du jeu : {relative}')
    return target


def pe_info(data: bytes) -> tuple[bool, str]:
    """(64-bit, « major.minor.build ») from a PE file's header and VS_FIXEDFILEINFO; version '' when absent."""
    if data[:2] != b'MZ' or len(data) < 64: raise ValueError('Bibliothèque Galaxy : fichier PE attendu')
    offset = struct.unpack_from('<I', data, 0x3c)[0]
    if data[offset:offset + 4] != b'PE\0\0': raise ValueError('Bibliothèque Galaxy : fichier PE attendu')
    wide = struct.unpack_from('<H', data, offset + 4)[0] == 0x8664
    found = data.find(struct.pack('<I', 0xFEEF04BD))
    if found < 0 or found + 16 > len(data): return wide, ''
    most, least = struct.unpack_from('<II', data, found + 8)
    return wide, f'{most >> 16}.{most & 0xffff}.{least >> 16}'


def library_info(game_root: Path, relative: str) -> dict:
    """The SDK version of one of the game's Galaxy libraries: UniverseLAN's SHA-1 table first, then the file version."""
    data = _game_file(game_root, relative).read_bytes()
    wide, version = pe_info(data)
    sdk = TABLE['dlls'].get(hashlib.sha1(data).hexdigest())
    if not sdk and version in TABLE['assets']: sdk = version
    if not sdk:
        raise ValueError(f'Version du SDK Galaxy non prise en charge par UniverseLAN : {version or "inconnue"} ({relative})')
    return {'path': relative, 'sdk': sdk, 'wide': wide}


def libraries(game_root: Path, paths) -> list[dict]:
    found = [library_info(game_root, relative) for relative in parse(paths)]
    if len({item['sdk'] for item in found}) > 1: raise ValueError('splitdeck_galaxy_lan : versions du SDK Galaxy différentes')
    return found


def install(home: Path, sdk: str, opener=None) -> dict:
    if not _LOCK.acquire(blocking=False):
        return {'ok': False, 'error': 'Installation d’UniverseLAN déjà en cours'}
    try:
        return _install(Path(home), sdk, opener)
    finally:
        _LOCK.release()


def _install(home: Path, sdk: str, opener=None) -> dict:
    if sdk not in TABLE['assets']: return {'ok': False, 'error': f'UniverseLAN : SDK Galaxy {sdk} non pris en charge'}
    if status(home, sdk)['installed']: return {'ok': True, 'already': True, **status(home, sdk)}
    opener = opener or tls.urlopen
    final = release_dir(home, sdk)
    final.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.install-', dir=final.parent))
    asset = f'UniverseLAN-{sdk}-Build-{BUILD}-x64_x86.zip'
    try:
        data = bytearray()
        with opener(f'{UPSTREAM}/releases/download/{BUILD}/{asset}', timeout=120) as response:
            while True:
                chunk = response.read(1 << 16)
                if not chunk: break
                data += chunk
                if len(data) > ASSET_MAX_BYTES: raise ValueError('Téléchargement plus gros qu’annoncé')
        if hashlib.sha256(data).hexdigest() != TABLE['assets'][sdk]: raise ValueError(f'Empreinte inattendue pour {asset}')
        files = stage / 'files'
        files.mkdir()
        with zipfile.ZipFile(io.BytesIO(bytes(data))) as archive:
            names = {info.filename: info for info in archive.infolist()}
            for name in ('Galaxy.dll', 'Galaxy64.dll', SERVER):
                info = names.get(name)
                if info is None or info.file_size > ASSET_MAX_BYTES: raise ValueError(f'{name} absent de {asset}')
                (files / name).write_bytes(archive.read(info))
        (files / 'SOURCE.txt').write_text(f'UniverseLAN build {BUILD} (commit {TABLE["commit"]}), Galaxy SDK {sdk}\n{UPSTREAM}\n'
                                          f'MIT — sources: {UPSTREAM}\n{asset} sha256 {TABLE["assets"][sdk]}\n', encoding='utf-8')
        if final.exists(): shutil.rmtree(final)
        os.replace(files, final)
        return {'ok': True, **status(home, sdk)}
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        return {'ok': False, 'error': f'Installation d’UniverseLAN impossible : {str(error)[:160]}'}
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def mounts(game_root: Path, home: Path, found: list[dict]) -> list[tuple[str, str]]:
    """(UniverseLAN library, game library) read-only binds; the 32- or 64-bit build follows the game's own file."""
    result = []
    for item in found:
        source = release_dir(home, item['sdk']) / ('Galaxy64.dll' if item['wide'] else 'Galaxy.dll')
        if not source.is_file() or source.is_symlink(): raise ValueError('UniverseLAN non installé')
        result.append((str(source), str(_game_file(game_root, item['path']))))
    return result


def game_id(game_root: Path) -> str:
    """The ``rootGameId`` of the edition's ``goggame-*.info`` (UniverseLAN's per-game folder), '' without one."""
    for info in sorted(Path(game_root).glob('goggame-*.info'))[:8]:
        try:
            data = json.loads(info.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError):
            continue
        value = str(data.get('rootGameId') or data.get('gameId') or '')
        if re.fullmatch(r'[0-9]{1,20}', value): return value
    return ''


def key(sdk: str) -> str:
    """The key client and server share. Not a secret: it only keeps other UniverseLAN setups out of SplitDeck's
    server, the same on every console so that a friend's console (DeckLink) can join."""
    return base64.b64encode(hashlib.sha512(f'universelan-session-key {sdk}'.encode()).digest()).decode()


def player_id(profile: str, machine: str) -> int:
    """A stable Galaxy ID per console and profile: two consoles' « Lea » differ, a profile keeps its own."""
    digest = hashlib.sha256(f'{machine}\0{profile}'.encode()).digest()
    return int.from_bytes(digest[:5], 'big') or 1


def machine_id(path: Path = Path('/etc/machine-id')) -> str:
    try:
        return path.read_text(encoding='ascii').strip()[:64]
    except (OSError, UnicodeDecodeError):
        return ''


def boot_text(sdk: str) -> str:
    return ('[Storage]\nGameDataPath = UniverseLANData\nServerDataPath = UniverseLANServerData\n\n'
            f'[Authentication]\nKey = {key(sdk)}\n\n'
            '[Tracing]\nCallTracing = 0\nUnhandledExceptionLogging = 0\nMiniDumpOnUnhandledException = 0\n\n'
            '[Networking]\nTimeout = 5000\n')


def client_text(name: str, galaxy_id: int, server: str) -> str:
    return ('[Settings]\nLanguage = english\nLanguageCode = en-US\nEnableAllDLC = 0\nSaveUnknownDLCIDs = 0\n'
            'SaveAchievementsAndStats = 1\nEnableConsole = 0\n\n'
            '[Storage]\nAllowFileSharingDownload = 1\nAllowFileSharingUpload = 0\n\n[Telemetry]\nStore = 0\n\n'
            f'[Client]\nServerAddress = {server}\nPort = {PORT}\n\n'
            f'[User]\nPersonaNameType = @Custom\nCustomPersonaName = {name}\n'
            'SuffixPersonaNameTypeResultWithCustomPersonaName = 0\n'
            f'GalaxyIDType = @Custom\nCustomGalaxyID = {galaxy_id}\nGalaxyIDOffset = 0\n'
            'Avatar = me.png\nSignedIn = 1\nAutoAcceptGameInvitations = 1\n')


def player_files(sdk: str, gog_id: str, name: str, galaxy_id: int, server: str) -> dict[str, str]:
    """The player's UniverseLAN files, relative to ``drive_c/users/steamuser`` of their prefix."""
    folder = f'{APPDATA}/{gog_id}' if gog_id else APPDATA
    clean = re.sub(r'[^A-Za-z0-9 _.-]', '', name)[:32] or 'Player'
    return {f'{folder}/UniverseLAN.ini': boot_text(sdk),
            f'{folder}/UniverseLANData/Config.ini': client_text(clean, galaxy_id, server)}


def server_files(folder: Path, sdk: str) -> dict[str, str]:
    """The server's configuration in its session folder (its working directory, read first by UniverseLAN)."""
    return {str(Path(folder) / 'UniverseLAN.ini'): boot_text(sdk),
            str(Path(folder) / 'UniverseLANServerData/Config.ini'):
                f'[Storage]\nAllowFileSharingDownload = 1\nAllowFileSharingUpload = 1\n\n'
                f'[Server]\nBindAddress = 0.0.0.0\nPort = {PORT}\nMaxConnections = 64\nMaxTickRate = 200\n'}


def server_command(home: Path, sdk: str, proton: str) -> list[str]:
    if not status(home, sdk)['installed']: raise ValueError('UniverseLAN non installé')
    if not proton: raise ValueError('UniverseLAN : Proton introuvable pour son serveur')
    return ['python3', str(Path(__file__).with_name('galaxy_lan_server.py')), str(release_dir(home, sdk) / SERVER),
            str(server_prefix(home)), str(proton)]
