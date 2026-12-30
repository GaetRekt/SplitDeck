"""Steam emulator per player (gbe_fork, the maintained Goldberg Steam Emulator, LGPL-3.0), for games that only play
together through Steam (lobbies, P2P): each instance gets its own emulated Steam account, and the instances find each
other on the local network as if each player had their own Steam.

SplitDeck does not ship it: on the player's request it downloads one pinned upstream release from GitHub, checks the
SHA-256 the release publishes, and keeps only the client libraries it needs. How each instance uses it (PartyDeck's way):
- native game: the player's HOME holds ``.steam/sdk64`` and ``.steam/sdk32``, pointing at gbe's ``steamclient.so``; the
  game's own ``libsteam_api.so`` loads it there instead of Steam's;
- Windows game under Proton: a copy of gbe's ``steamclient*.dll`` is mounted on ``Program Files (x86)/Steam`` of the
  player's prefix, and Proton gets a Steam path without ``legacycompat`` so it does not copy its own over it;
- ``GseSavePath``: the player's settings (``settings/configs.user.ini``: account name; gbe generates and keeps the Steam id).
"""
from __future__ import annotations

import hashlib
import json
import configparser
import io
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import threading
import urllib.request
from itertools import islice
from pathlib import Path

try:
    from . import tls
except ImportError:  # loaded as a plain module by the runner
    import tls

RELEASE = 'release-2026_09_27'
UPSTREAM = 'https://github.com/Detanup01/gbe_fork'
BASE = f'{UPSTREAM}/releases/download/{RELEASE}/'
ARCHIVES = {
    'linux': ('emu-linux-release.tar.bz2', 'f3e08366fb8052e55d9ca29ef5bb1f80afb66d59e96879e5900aac8a6d86c7b9', 84712346),
    'windows': ('emu-win-release-vs22.7z', '300186c34f49a9ea75b33ce2af299267cc1dad0225cf45e81a229578d4e11c85', 13455496),
}
# installed path → (archive, member)
FILES = {
    'linux64/steamclient.so': ('linux', 'release/regular/x64/steamclient.so'),
    'linux32/steamclient.so': ('linux', 'release/regular/x86/steamclient.so'),
    'win/steamclient.dll': ('windows', 'release/steamclient_experimental/steamclient.dll'),
    'win/steamclient64.dll': ('windows', 'release/steamclient_experimental/steamclient64.dll'),
    'win/GameOverlayRenderer.dll': ('windows', 'release/steamclient_experimental/GameOverlayRenderer.dll'),
    'win/GameOverlayRenderer64.dll': ('windows', 'release/steamclient_experimental/GameOverlayRenderer64.dll'),
}
API_FILES = {
    'api64/steam_api64.dll': ('windows', 'release/regular/x64/steam_api64.dll'),
    'api32/steam_api.dll': ('windows', 'release/regular/x86/steam_api.dll'),
    # Native games whose own libsteam_api.so looks for a running Steam (Killing Floor).
    'api64/libsteam_api.so': ('linux', 'release/regular/x64/libsteam_api.so'),
    'api32/libsteam_api.so': ('linux', 'release/regular/x86/libsteam_api.so'),
}
EXPERIMENTAL_API_FILES = {
    'experimental/api64/steam_api64.dll': ('windows', 'release/experimental/x64/steam_api64.dll'),
    'experimental/api32/steam_api.dll': ('windows', 'release/experimental/x86/steam_api.dll'),
}
# gbe_fork's 24-byte auth ticket (dll/auth.cpp, getTicketData): written whatever the game's buffer size, and accepted
# by every gbe_fork instance's BeginAuthSession (« standard ticket », the Steam id at offset 12).
LEGACY_TICKET_INI = '[main::general]\nnew_app_ticket=0\ngc_token=0\n'
# 27/12/2026 (Dungeon Done OF): stats the game sets without definitions are kept (splitdeck_steam_unknown_stats).
UNKNOWN_STATS_INI = '[main::stats]\nallow_unknown_stats=1\n'
PROGRESS: dict = {'state': 'idle', 'done': 0, 'total': 0, 'error': ''}
_INSTALL_LOCK = threading.Lock()


def validate_build_id(value):
    if value is not None and (type(value) is not int or not 1 <= value <= 2147483647):
        raise ValueError('Build Steam invalide : entier positif 32 bits attendu')
    return value


def build_mount(profile: Path, appid: int) -> tuple[str, str]:
    if type(appid) is not int or appid <= 0:
        raise ValueError('Identifiant Steam invalide pour le build')
    return (str(profile / 'steam-runtime' / str(appid) / 'branches.json'),
            str(profile / 'steam-app/steam_settings/branches.json'))


def prepare_build(profile: Path, appid: int, build_id: int):
    validate_build_id(build_id)
    if build_id is None: raise ValueError('Build Steam manquant')
    source, target = map(Path, build_mount(profile, appid))
    for path in (source, target):
        current = profile
        if current.is_symlink(): raise ValueError('Build Steam : lien symbolique interdit')
        for part in path.relative_to(profile).parts:
            current /= part
            if current.is_symlink(): raise ValueError('Build Steam : lien symbolique interdit')
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with target.open('x', encoding='utf-8'): pass
    except FileExistsError: pass
    if not target.is_file(): raise ValueError('Configuration du build illisible')
    # The pinned emulator reads this app-local list. Mount it only for this
    # session; preserve any existing branch file byte for byte on the host.
    content = [{'name': 'public', 'description': '', 'protected': False,
                'build_id': build_id, 'time_updated': 0}]
    source.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=source.parent, delete=False) as out:
            temporary = Path(out.name)
            json.dump(content, out)
        os.replace(temporary, source)
    finally:
        if temporary is not None: temporary.unlink(missing_ok=True)


def steam_input_directory(path: Path) -> Path:
    """The selected handler's Steam Input action sets. GBE enables Steam Input when it loads action maps."""
    if path.is_symlink() or path.parent.is_symlink() or not path.is_dir():
        raise ValueError('Steam Input : dossier steam-input du handler manquant ou lien symbolique')
    files = list(islice(path.iterdir(), 9))
    if not 1 <= len(files) <= 8 or len({file.name.casefold() for file in files}) != len(files):
        raise ValueError('Steam Input : un à huit fichiers de jeux d’actions distincts attendus')
    for file in files:
        if (not re.fullmatch(r'[A-Za-z0-9_-]{1,64}\.txt', file.name) or file.is_symlink()
                or not file.is_file() or not 1 <= file.stat().st_size <= 8192):
            raise ValueError('Steam Input : fichier de jeu d’actions invalide (nom.txt, 8 Kio maximum)')
    return path


def steam_input_mount(profile: Path, source: Path) -> tuple[str, str]:
    return str(source), str(profile / 'steam-app/steam_settings/controller')


def prepare_steam_input(profile: Path, source: Path):
    steam_input_directory(source)
    target = Path(steam_input_mount(profile, source)[1])
    for path in (profile, profile / 'steam-app', target.parent, target):
        if path.is_symlink() or (path.exists() and not path.is_dir()):
            raise ValueError('Steam Input : dossier de montage du profil invalide')
    # Only the empty mount point is created if absent. Existing controller files stay in the profile unchanged.
    target.mkdir(parents=True, exist_ok=True)


def connectivity_mount(profile: Path, appid: int) -> tuple[str, str]:
    return _settings_mount(profile, appid, 'configs.main.ini')


def overlay_mount(profile: Path, appid: int) -> tuple[str, str]:
    return _settings_mount(profile, appid, 'configs.overlay.ini')


def _settings_mount(profile: Path, appid: int, filename: str) -> tuple[str, str]:
    """Session-only configuration; never edit the profile's original settings."""
    if type(appid) is not int or appid <= 0:
        raise ValueError('Identifiant Steam invalide pour la configuration réseau')
    return (str(profile / 'steam-runtime' / str(appid) / filename), str(profile / 'steam/settings' / filename))


def prepare_connectivity(profile: Path, appid: int):
    _prepare_settings(profile, connectivity_mount(profile, appid), 'main::connectivity', 'disable_lan_only')


def prepare_overlay(profile: Path, appid: int):
    _prepare_settings(profile, overlay_mount(profile, appid), 'overlay::general', 'enable_experimental_overlay')


def _prepare_settings(profile: Path, mount: tuple[str, str], section: str, key: str):
    source, target = map(Path, mount)
    for path in (source, target):
        current = profile
        if current.is_symlink(): raise ValueError('Configuration réseau : lien symbolique interdit')
        for part in path.relative_to(profile).parts:
            current /= part
            if current.is_symlink(): raise ValueError('Configuration réseau : lien symbolique interdit')
    target.parent.mkdir(parents=True, exist_ok=True)
    # The mount point is a harmless empty file on first use. Existing content is kept byte for byte.
    try:
        with target.open('x', encoding='utf-8'): pass
    except FileExistsError: pass
    if not target.is_file() or target.stat().st_size > 65536:
        raise ValueError('Configuration réseau illisible ou trop volumineuse')
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read_string(target.read_text(encoding='utf-8-sig'))
    except (UnicodeError, configparser.Error) as error:
        raise ValueError('Configuration réseau INI invalide') from error
    if not parser.has_section(section): parser.add_section(section)
    parser.set(section, key, '1')
    content = io.StringIO()
    parser.write(content)
    source.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=source.parent, delete=False) as out:
            temporary = Path(out.name)
            out.write(content.getvalue())
        os.replace(temporary, source)
    finally:
        if temporary is not None: temporary.unlink(missing_ok=True)


def root(home: Path) -> Path:
    return home / '.local/share/splitdeck/steam-emulator' / RELEASE


def status(home: Path) -> dict:
    base = root(home)
    installed = all((base / name).is_file() for name in FILES)
    return {'installed': installed, 'regular_api_ready': all((base / name).is_file() for name in API_FILES),
            'experimental_api_ready': all((base / name).is_file() for name in EXPERIMENTAL_API_FILES),
            'release': RELEASE, 'path': str(base) if installed else '', 'upstream': UPSTREAM,
            'license': 'LGPL-3.0', 'download_bytes': sum(size for _, _, size in ARCHIVES.values()),
            'needs_7z': not shutil.which('7z'), 'progress': dict(PROGRESS)}


def _download(url: str, target: Path, sha256: str, size: int, opener=None):
    opener = opener or tls.urlopen
    digest = hashlib.sha256()
    with opener(url, timeout=60) as response, open(target, 'wb') as out:
        while True:
            chunk = response.read(1 << 20)
            if not chunk: break
            digest.update(chunk); out.write(chunk)
            PROGRESS['done'] += len(chunk)
            if target.stat().st_size > size * 2: raise ValueError('Téléchargement plus gros qu’annoncé')
    if digest.hexdigest() != sha256: raise ValueError(f'Empreinte inattendue pour {target.name}')


def _extract_linux(archive: Path, members: dict[str, str], stage: Path):
    with tarfile.open(archive) as tar:
        for name, member in members.items():
            info = tar.getmember(member)
            if not info.isfile(): raise ValueError(f'{member} absent de l’archive')
            data = tar.extractfile(info).read()
            (stage / name).parent.mkdir(parents=True, exist_ok=True)
            (stage / name).write_bytes(data)


def _extract_windows(archive: Path, members: dict[str, str], stage: Path, sevenzip: str):
    with tempfile.TemporaryDirectory(dir=stage) as temporary:
        result = subprocess.run([sevenzip, 'x', '-y', f'-o{temporary}', str(archive), *members.values()],
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=300)
        if result.returncode != 0:
            # 25/12/2026: 7-Zip's own last line (disk full, damaged archive), not only its exit code.
            said = [line.strip() for line in result.stderr.decode('utf-8', 'replace').splitlines() if line.strip()]
            raise ValueError(f'7z en échec ({result.returncode})' + (f' : {said[-1][:120]}' if said else ''))
        for name, member in members.items():
            source = Path(temporary) / member
            if not source.is_file(): raise ValueError(f'{member} absent de l’archive')
            (stage / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, stage / name)


def install(home: Path, opener=None, sevenzip: str | None = None) -> dict:
    if not _INSTALL_LOCK.acquire(blocking=False):
        return {'ok': False, 'error': 'Une installation de l’émulateur Steam est déjà en cours'}
    try:
        return _install(home, opener, sevenzip)
    finally:
        _INSTALL_LOCK.release()


def _install(home: Path, opener=None, sevenzip: str | None = None) -> dict:
    """Downloads the pinned release, checks it, keeps the client libraries; nothing is replaced on failure."""
    sevenzip = sevenzip or shutil.which('7z') or ''
    if not sevenzip: return {'ok': False, 'error': '7z est nécessaire pour l’archive Windows de l’émulateur (paquet 7zip ou p7zip)'}
    final = root(home)
    current = status(home)
    if current['installed'] and current['regular_api_ready'] and current['experimental_api_ready']:
        return {'ok': True, 'already': True, **current}
    final.parent.mkdir(parents=True, exist_ok=True)
    PROGRESS.update(state='downloading', done=0, total=sum(size for _, _, size in ARCHIVES.values()), error='')
    stage = Path(tempfile.mkdtemp(prefix='.install-', dir=final.parent))
    try:
        for key, (asset, sha256, size) in ARCHIVES.items():
            archive = stage / asset
            _download(BASE + asset, archive, sha256, size, opener)
            members = {name: member for name, (source, member) in {**FILES, **API_FILES, **EXPERIMENTAL_API_FILES}.items() if source == key}
            PROGRESS['state'] = 'extracting'
            if key == 'linux': _extract_linux(archive, members, stage / 'files')
            else: _extract_windows(archive, members, stage / 'files', sevenzip)
            archive.unlink()
        files = stage / 'files'
        for name in ('linux64/steamclient.so', 'linux32/steamclient.so', 'api64/libsteam_api.so', 'api32/libsteam_api.so'): os.chmod(files / name, 0o755)
        (files / 'SOURCE.txt').write_text(f'gbe_fork {RELEASE}\n{UPSTREAM}\nLGPL-3.0 — sources: {UPSTREAM}\n'
                                          + ''.join(f'{asset} sha256 {sha}\n' for asset, sha, _ in ARCHIVES.values()), encoding='utf-8')
        # Preserve an existing client installation until the completed replacement is committed.
        backup = stage / 'previous'
        if final.exists(): os.replace(final, backup)
        try:
            os.replace(files, final)
        except OSError:
            if backup.exists(): os.replace(backup, final)
            raise
        PROGRESS.update(state='done')
        return {'ok': True, **status(home)}
    except (OSError, ValueError, KeyError, subprocess.SubprocessError, tarfile.TarError) as error:
        PROGRESS.update(state='error', error=str(error)[:200])
        return {'ok': False, 'error': f'Installation de l’émulateur Steam impossible : {str(error)[:160]}'}
    finally:
        # Keep recovery data if restoring the previous installation itself failed.
        if not ((stage / 'previous').exists() and not final.exists()):
            shutil.rmtree(stage, ignore_errors=True)


_INTERFACE = re.compile(rb'(?:Steam[A-Za-z]+|STEAM[A-Z_]+?_INTERFACE_V(?:ERSION)?_?)[0-9]{3}')
# gbe_fork reads each line of steam_interfaces.txt by substring and keeps the last match: « SteamNetworkingUtils003 »
# then becomes the version of the legacy SteamNetworking() accessor, which stops the game on « INTERFACE=
# SteamNetworkingUtils003 CALLER FN=Steam_Client::GetISteamNetworking() » (The Darkness II, 9 December 2026). These
# names are reached through the versioned accessors anyway, never through that list.
_MISREAD = re.compile(r'SteamNetworking(?:Utils|Sockets|Messages)')


def interfaces(api: Path) -> str:
    """The interface versions an original Steam API library carries, for the emulator's ``steam_interfaces.txt`` (what
    gbe_fork's generate_interfaces tool extracts). Killing Floor (2009) crashed in its stats without it: the emulator
    answered newer interfaces than the game asked for."""
    try:
        data = Path(api).read_bytes()
    except OSError:
        return ''
    names = {match.decode() for match in _INTERFACE.findall(data)}
    return ''.join(f'{name}\n' for name in sorted(names) if not _MISREAD.match(name))


STEAM64_BASE = 76561197960265728


def stable_steam_id(profile: Path) -> int:
    """A Steam64 id derived from the profile folder, the same at every session of this player."""
    digest = hashlib.sha256(str(Path(profile)).encode('utf-8')).digest()
    return STEAM64_BASE + 1 + int.from_bytes(digest[:4], 'big') % 0x7FFFFFFE


def profile_steam_id(profile: Path):
    """The Steam64 id this player's emulator uses (``configs.user.ini``), or None before it exists."""
    try:
        text = (Path(profile) / 'steam/settings/configs.user.ini').read_text(encoding='utf-8', errors='replace')
    except OSError:
        return None
    match = re.search(r'^\s*account_steamid\s*=\s*(\d{17})\s*$', text, re.M)
    return int(match.group(1)) if match else None


def expected_steam_id(profile: Path) -> int:
    """The Steam64 id this player's emulator will use at the next session: the one in ``configs.user.ini``, or for a new
    profile the one ``player_setup`` writes there; 0 when the file exists without one (gbe then chooses)."""
    known = profile_steam_id(profile)
    if known: return known
    return 0 if (Path(profile) / 'steam/settings/configs.user.ini').exists() else stable_steam_id(profile)


# The emulated Steam client a guest's lobby search loads (lobby_join.py): the 64-bit Linux API of the same release.
LOBBY_PROBE_LIBRARY = 'api64/libsteam_api.so'


LANGUAGE_RE = re.compile(r'^[a-z_]{2,24}$')


def steam_language(home: Path) -> str:
    """The language chosen in Steam (``~/.steam/registry.vdf``), in gbe's own naming (english, french…)."""
    try:
        text = (Path(home) / '.steam/registry.vdf').read_text(encoding='utf-8', errors='replace')
    except OSError:
        return 'english'
    match = re.search(r'"language"\s+"([^"]*)"', text)
    value = match.group(1).strip().casefold() if match else ''
    return value if LANGUAGE_RE.match(value) else 'english'


def sync_language(settings: Path, language: str) -> bool:
    """Keep ``language=`` of an existing profile in step with Steam; the profile's other keys stay untouched."""
    if not LANGUAGE_RE.match(language or '') or settings.is_symlink() or not settings.is_file(): return False
    text = settings.read_text(encoding='utf-8', errors='replace')
    if re.search(rf'^\s*language\s*=\s*{re.escape(language)}\s*$', text, re.M): return False
    if re.search(r'^\s*language\s*=.*$', text, re.M):
        text = re.sub(r'^\s*language\s*=.*$', f'language={language}', text, count=1, flags=re.M)
    elif re.search(r'^\s*\[user::general\]\s*$', text, re.M):
        text = re.sub(r'^(\s*\[user::general\]\s*)$', rf'\1\nlanguage={language}', text, count=1, flags=re.M)
    else:
        text = text.rstrip('\n') + f'\n[user::general]\nlanguage={language}\n'
    temporary = settings.with_name(settings.name + '.splitdeck-tmp')
    temporary.write_text(text, encoding='utf-8')
    os.replace(temporary, settings)
    return True


def player_setup(emulator: Path, profile: Path, name: str, appid: int, windows: bool, language: str = 'english',
                 prefix: Path | None = None) -> dict:
    """What one player's instance needs: environment, files to write, links, copies and mounts (applied by the runner)."""
    save = profile / 'steam'
    env = {'GseSavePath': str(save), 'GseAppPath': str(profile / 'steam-app'), 'SteamAppUser': name, 'SteamUser': name,
           'SteamClientLaunch': '1', 'SteamEnv': '1', 'SteamAppId': str(appid), 'SteamGameId': str(appid), 'SteamOverlayGameId': str(appid)}
    # A Steam id chosen now, stable for this profile: a handler can then prepare a folder named after it before the
    # first launch (Len's Island crashed in its menu without « Steam/<id> »). Only written for a new profile; an
    # existing one keeps the id gbe generated.
    initial_files = {str(save / 'settings/configs.user.ini'):
                     f'[user::general]\naccount_name={name}\nlanguage={language}\naccount_steamid={stable_steam_id(profile)}\n'}
    files = {str(profile / 'steam-app/steam_appid.txt'): f'{appid}\n'}
    links = {str(profile / 'home/.steam/sdk64'): str(emulator / 'linux64'), str(profile / 'home/.steam/sdk32'): str(emulator / 'linux32')}
    copies, mounts = {}, []
    if windows:
        client = profile / 'steam-client'   # Proton's Steam path: no legacycompat, so it copies nothing over gbe
        links[str(client / 'linux64')] = str(emulator / 'linux64')
        links[str(client / 'linux32')] = str(emulator / 'linux32')
        env['STEAM_COMPAT_CLIENT_INSTALL_PATH'] = str(client)
        own = profile / 'steam-emulator-win'
        for item in ('steamclient.dll', 'steamclient64.dll', 'GameOverlayRenderer.dll', 'GameOverlayRenderer64.dll'):
            copies[str(own / item)] = str(emulator / 'win' / item)
        target = (prefix or profile / 'pfx') / 'pfx/drive_c/Program Files (x86)/Steam'
        mounts.append((str(own), str(target)))
    return {'env': env, 'files': files, 'initial_files': initial_files, 'language': language, 'links': links, 'copies': copies, 'mounts': mounts,
            'dirs': [str(save / 'settings'), str(profile / 'steam-app'), *[mount[1] for mount in mounts]]}


# Where Steam's client libraries are in a Proton prefix: the folder the emulator's copies are mounted on (player_setup).
STEAM_FOLDER = r'C:\Program Files (x86)\Steam'
# Wine's registry keys (user.reg) that tell a Steam API or a crack's loader where the running client is. Proton's wine.inf
# writes them once, and only Proton's lsteamclient writes them again; the emulated recipes keep it off.
REGISTRY_VALUES = {
    r'Software\\Valve\\Steam\\ActiveProcess': {'SteamClientDll': STEAM_FOLDER + r'\steamclient.dll',
                                                'SteamClientDll64': STEAM_FOLDER + r'\steamclient64.dll',
                                                'SteamPath': STEAM_FOLDER},
    r'Software\\Valve\\Steam': {'SteamPath': STEAM_FOLDER},
}
REGISTRY_MAX = 64 * 1024 * 1024


def _reg_string(text: str) -> str:
    return '"' + text.replace('\\', '\\\\').replace('"', '\\"') + '"'


def repair_registry(user_reg: Path) -> list[str]:
    """Points the prefix's Steam keys back at the emulated client; returns the names of the values changed.

    How to Fish OF 1.1.3 (9 December 2026): each player saw « Failed to load original steamclient. Error code: 126 ».
    The Online-Fix loader stands in for Steam's client library and loads the original one named by
    ``HKCU\\Software\\Valve\\Steam\\ActiveProcess``; in the profiles of both players another edition's loader had left
    ``SteamClientDll64`` on ``C:\\Program Files\\Steam\\steamclient64.dll`` and ``SteamPath`` on its own game folder, gone
    since. With the emulator's libraries mounted on ``C:\\Program Files (x86)\\Steam``, the keys must name that folder.
    Only values found in their section are changed, the rest of the file is kept byte for byte; a missing file (new
    prefix: Proton writes the defaults), a link or an oversized file is left alone. Run before the prefix's Wine starts."""
    path = Path(user_reg)
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > REGISTRY_MAX: return []
        data = path.read_bytes()
    except OSError:
        return []
    text = data.decode('latin-1')  # Wine escapes anything outside ASCII: latin-1 keeps every byte as it is
    lines = text.splitlines(keepends=True)
    changed, section = [], None
    wanted = {name.casefold(): (name, values) for name, values in REGISTRY_VALUES.items()}
    for index, line in enumerate(lines):
        body = line.rstrip('\r\n')
        header = re.match(r'\[(.+?)\](?:\s+\d+)?\s*$', body)
        if header:
            section = wanted.get(header.group(1).casefold())
            continue
        if section is None: continue
        value = re.match(r'"((?:[^"\\]|\\.)*)"=', body)
        if not value: continue
        name = next((key for key in section[1] if key.casefold() == value.group(1).casefold()), None)
        if name is None: continue
        replacement = f'"{value.group(1)}"={_reg_string(section[1][name])}'
        if body != replacement:
            lines[index] = replacement + line[len(body):]
            changed.append(f'{section[0]}\\{name}'.replace('\\\\', '\\'))
    if not changed: return []
    temporary = path.with_name(path.name + '.splitdeck-tmp')
    try:
        temporary.write_bytes(''.join(lines).encode('latin-1'))
        os.chmod(temporary, path.stat().st_mode & 0o777)
        os.replace(temporary, path)
    except OSError:
        temporary.unlink(missing_ok=True)
        return []
    return changed


# 25/12/2026 (Dice Kingdoms OF): a game that waits for SteamInventory's result before opening its lobby needs item
# definitions in the emulator; Online-Fix ships them as « inventory.json », gbe_fork reads them as steam_settings/items.json.
ITEMS_MAX = 4 << 20
ITEMS_ERROR = 'splitdeck_steam_items : chemin relatif d’un fichier JSON du jeu attendu'


def parse_items(value):
    """``splitdeck_steam_items``: the game file holding the Steam item definitions, relative to the game folder."""
    if value in (None, ''): return ''
    if not isinstance(value, str) or not value.casefold().endswith('.json'): raise ValueError(ITEMS_ERROR)
    from . import file_overrides
    try: file_overrides.parse({value: '__splitdeck_items__'})
    except ValueError: raise ValueError(ITEMS_ERROR) from None
    return value


def items_text(root: Path, relative: str) -> str:
    """The definitions as gbe_fork reads them: a JSON object keyed by item definition id."""
    path = Path(root).resolve(strict=True)
    for part in relative.split('/'):
        path = path / part
        if path.is_symlink(): raise ValueError(f'{ITEMS_ERROR} (lien symbolique)')
    if not path.is_file() or path.stat().st_size > ITEMS_MAX:
        raise ValueError(f'splitdeck_steam_items : fichier introuvable ou trop grand : {relative}')
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict) or not data: raise ValueError(f'splitdeck_steam_items : objet JSON attendu dans {relative}')
    # Online-Fix adds « item_definition_ids » and « items_count » beside the definitions; gbe_fork turns every key into an
    # item id and the process died on those two (Dice Kingdoms, 25/12/2026): only numbered definitions are kept.
    kept = {key: value for key, value in data.items() if str(key).isdigit() and isinstance(value, dict)}
    if not kept: raise ValueError(f'splitdeck_steam_items : aucune définition numérotée dans {relative}')
    return json.dumps(kept, ensure_ascii=False)


# 26/12/2026 (Dice Kingdoms OF): definitions alone leave the player's inventory empty. The game unlocks its
# civilizations from owned items and gets the first one (Europe) from a « manual » promo bundle, which gbe_fork never
# grants (RequestEligiblePromoItemDefinitionsIDs answers 0, AddPromoItem adds nothing): the host had no civilization.
# gbe_fork hands them out from steam_settings/default_items.json, read while the player's save has no items.json of its
# own; the handler asks for it with splitdeck_steam_owned_items. Checked with the edition's loader kept: Create
# opened the lobby with the items, froze without them.
OWNED_TYPES = {'item'}   # bundles, generators and tag tools are granted through other items, never owned as such


def default_items_text(items: str) -> str:
    """One of each ownable definition, keyed by an instance id equal to the definition (gbe_fork's format)."""
    owned = {key: {'definition': int(key), 'quantity': 1} for key, value in json.loads(items).items()
             if str(value.get('type', '')).casefold() in OWNED_TYPES}
    return json.dumps(owned) if owned else ''
