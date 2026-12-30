"""Opt-in, session-only Steam API mounts from the verified emulator installation."""
import re
from pathlib import Path

from . import file_overrides

LIBRARIES = {'steam_api64.dll': 'api64/steam_api64.dll', 'steam_api.dll': 'api32/steam_api.dll'}
NATIVE = 'libsteam_api.so'  # 32 or 64 bits like the game's own library (ELF class)


def _source(emulator: Path, target: Path, name: str, variant: str) -> Path:
    if name != NATIVE:
        return emulator / (('experimental/' if variant == 'experimental' else '') + LIBRARIES[name])
    try:
        with open(target, 'rb') as stream: head = stream.read(5)
    except OSError: head = b''
    if head[:4] != b'\x7fELF' or head[4:5] not in (b'\x01', b'\x02'):
        raise ValueError(f'API Steam du jeu illisible : {target.name}')
    return emulator / ('api32' if head[4:5] == b'\x01' else 'api64') / NATIVE


STEAMSTUB_NOTICE = ('Exécutable protégé par SteamStub : l’API Steam isolée échoue souvent '
                   '(« Application load error 3:0000065432 ») ; essayer la recette avec le client Steam partagé')


def steamstub(exe: Path) -> bool:
    """True when the Windows executable carries SteamStub's ``.bind`` section (the DRM wrapper that asks the
    Steam client to validate the launch). Its « Application load error 3:0000065432 » stopped ASKA, Drug Dealer
    Simulator 2 and Remnant: From the Ashes with the isolated API."""
    try:
        with open(exe, 'rb') as stream: head = stream.read(65536)
    except OSError: return False
    if head[:2] != b'MZ' or len(head) < 64: return False
    pe = int.from_bytes(head[60:64], 'little')
    if pe <= 0 or head[pe:pe + 4] != b'PE\0\0' or len(head) < pe + 24: return False
    count = int.from_bytes(head[pe + 6:pe + 8], 'little')
    table = pe + 24 + int.from_bytes(head[pe + 20:pe + 22], 'little')
    for index in range(min(count, 96)):
        name = head[table + 40 * index:table + 40 * index + 8]
        if len(name) < 8: break
        if name.rstrip(b'\0') == b'.bind': return True
    return False


def parse(value):
    if not isinstance(value, list) or len(value) > 8:
        raise ValueError('API Steam : liste de huit chemins maximum attendue')
    if any(not isinstance(name, str) for name in value) or len(set(value)) != len(value):
        raise ValueError('API Steam : chemins distincts attendus')
    for name in value:
        file_overrides.parse({name: '__splitdeck_api_source__'})
        if Path(name).name.lower() not in LIBRARIES and Path(name).name != NATIVE:
            raise ValueError('API Steam : steam_api.dll, steam_api64.dll ou libsteam_api.so attendu')
    return list(value)


def parse_interface_source(value):
    """An optional original library when the mounted API is a wrapper without SDK metadata."""
    if value is None: return ''
    if not isinstance(value, str): raise ValueError('Source des interfaces Steam : chemin relatif attendu')
    file_overrides.parse({value: '__splitdeck_interfaces_source__'})
    return value


def parse_variant(value):
    if value not in ('regular', 'experimental'):
        raise ValueError('API Steam : variante regular ou experimental attendue')
    return value


def interface_source(root: Path, handler):
    relative = handler.get('steam_interfaces_source', '')
    if not relative:
        paths = handler.get('steam_api_paths', [])
        return root / paths[0] if paths else None
    parse_interface_source(relative)
    current = root
    for part in ('', *relative.split('/')):
        if part: current /= part
        if current.is_symlink(): raise ValueError('Source des interfaces Steam : lien symbolique interdit')
    if not current.is_file() or current.stat().st_size > 32 * 1024 * 1024:
        raise ValueError('Source des interfaces Steam absente ou supérieure à 32 Mio')
    return current


def validate(handler):
    paths = parse(handler.get('steam_api_paths', []))
    variant = parse_variant(handler.get('steam_api_variant', 'regular'))
    allow_missing = handler.get('steam_api_allow_missing', False)
    if type(allow_missing) is not bool:
        raise ValueError('splitdeck_steam_api_allow_missing doit être un booléen')
    if allow_missing and (not paths or not handler.get('windows') or not handler.get('game_overlay')):
        raise ValueError('API Steam manquante : chemins Windows explicites et copie du jeu par joueur requis')
    if variant == 'experimental' and (not paths or not handler.get('windows')):
        raise ValueError('API Steam expérimentale : chemins Windows explicites requis')
    if handler.get('steam_interfaces_source'):
        parse_interface_source(handler['steam_interfaces_source'])
        if not paths: raise ValueError('Source des interfaces Steam : API explicite requise')
    native = [name for name in paths if Path(name).name == NATIVE]
    if native and handler.get('windows'): raise ValueError('API Steam Linux réservée aux jeux natifs')
    if len(native) != len(paths) and paths and not handler.get('windows'): raise ValueError('API Steam Windows réservée aux jeux Windows')
    if paths and (not handler.get('use_goldberg')
                  or handler.get('share_steam_client') or handler.get('native_split')
                  or handler.get('profile_workdir') is not None
                  or handler.get('game_null_paths')):
        raise ValueError('API Steam : nécessite des instances Windows isolées, sans substitutions concurrentes')
    overrides = file_overrides.parse(handler.get('file_overrides', {}))
    for name in paths:
        api = Path(name.casefold())
        # A substitution must neither hide an API mount nor consume a file
        # whose contents depend on whether that API has already been mounted.
        for relative in (*overrides, *overrides.values()):
            other = Path(relative.casefold())
            if api == other or api in other.parents or other in api.parents:
                raise ValueError('API Steam : conflit avec une substitution de fichier')
        for directory in handler.get('profile_dirs', []):
            saves = Path(directory.casefold())
            if api == saves or saves in api.parents or api in saves.parents:
                raise ValueError('API Steam : conflit avec un dossier de sauvegarde isolé')
    return paths


def _reject_symlinks(base: Path, path: Path):
    current = base
    if current.is_symlink(): raise ValueError('API Steam : lien symbolique interdit')
    for part in path.relative_to(base).parts:
        current /= part
        if current.is_symlink(): raise ValueError('API Steam : lien symbolique interdit')


def mounts(root: Path, emulator: Path, paths, variant='regular', *, missing_layers=()):
    parse_variant(variant)
    result = []
    for relative in parse(paths):
        target = root / relative
        name = Path(relative).name if Path(relative).name == NATIVE else Path(relative).name.lower()
        if variant == 'experimental' and name == NATIVE:
            raise ValueError('API Steam expérimentale réservée aux jeux Windows')
        source = _source(emulator, target, name, variant)
        _reject_symlinks(emulator, source)
        if not source.is_file():
            raise ValueError('API Steam absente : compléter l’installation de l’émulateur Steam')
        _reject_symlinks(root, target)
        if not target.is_file():
            # bwrap creates its destination under the player's game overlay. Never let it do that in the original.
            if not missing_layers or name == NATIVE or target.exists() or not target.parent.is_dir():
                raise ValueError(f'API Steam absente du jeu : {relative}')
            for layer in missing_layers:
                _reject_symlinks(layer, layer / relative)
        result.append((str(source), str(target)))
        # A repack may ship the emulator's own settings beside the library it replaces (Half-Life, RuTracker, 20/12/2026:
        # steam_settings/configs.user.ini with account_name=Goldberg). The emulator reads that folder before the player's
        # own settings, so every player got that name: the file is hidden, and each player's configs.user.ini applies.
        user = target.parent / 'steam_settings' / 'configs.user.ini'
        try: _reject_symlinks(root, user)
        except ValueError: continue   # a link is never followed; the player then keeps the repack's name
        if user.is_file(): result.append(('/dev/null', str(user)))
    return result


def launch_data(exe: Path, levels: int = 4):
    """Online-Fix packages may ship ``launch_data.of`` next to the game folder: one line, the executable the fix
    expects (Windows path, relative to that file) and its arguments. Soulmask refused « Direct launch is not allowed »
    without them; Warhammer: Vermintide 2 names its own launcher there. Returns (relative exe, arguments) or None."""
    folder = Path(exe).parent
    for _ in range(levels):
        file = folder / 'launch_data.of'
        try:
            if file.is_file() and not file.is_symlink() and file.stat().st_size <= 4096:
                text = file.read_bytes().decode('utf-8', 'replace').replace('\0', '').strip().splitlines()
                line = text[0].strip() if text else ''
                match = re.match(r'^(.+?\.(?:exe|bat|cmd))(?:\s+(.*))?$', line, re.I)
                if match: return match.group(1).replace('\\', '/'), (match.group(2) or '').strip()
                return None
        except OSError:
            return None
        if folder.parent == folder: break
        folder = folder.parent
    return None


EOS_AUTH_NOTICE = ('Édition Online-Fix liée à un compte Epic (EOSAuthWrapper) : le jeu attend une connexion Epic '
                   'et, à deux sur la même console, reste en général bloqué ou ne trouve pas la partie de l’hôte')


def eos_auth(exe: Path, levels: int = 4) -> bool:
    """True when the Online-Fix package routes the game through Epic Online Services sign-in: an ``OnlineFix.ini``
    with an ``[EOSAuthWrapper]`` section, or the ``EOSAuthLauncher`` files. Dead Island 2, Orcs Must Die! Deathtrap,
    63 Days and Ready or Not waited silently on api.epicgames.dev; Escape the Backrooms answered « Room not found! »;
    33 Immortals asked for an Epic account outright (December 2026)."""
    folder = Path(exe).parent
    for _ in range(levels):
        try:
            if (folder / 'OnlineFixEOSAuthLauncher.ini').is_file() or (folder / 'EOSAuthLauncher.exe').is_file():
                return True
            # The Epic Games Store edition with Online-Fix's launcher (Tropico 5, 9 December 2026): an EpicGameName in
            # OnlineFixLauncher.ini, the game's manifest beside it and no Steam library at all.
            launcher = folder / 'OnlineFixLauncher.ini'
            if launcher.is_file() and not launcher.is_symlink() and launcher.stat().st_size <= 65536:
                if re.search(r'^\s*EpicGameName\s*=\s*\S', launcher.read_bytes().decode('utf-8', 'replace'), re.I | re.M):
                    return True
            ini = folder / 'OnlineFix.ini'
            if ini.is_file() and not ini.is_symlink() and ini.stat().st_size <= 65536:
                return bool(re.search(r'^\s*\[EOSAuthWrapper\]', ini.read_bytes().decode('utf-8', 'replace'), re.I | re.M))
        except OSError:
            return False
        if folder.parent == folder: break
        folder = folder.parent
    return False


def eos_device_id(exe: Path, levels: int = 4) -> bool:
    """12/12/2026 (Nomad Drive OF): ``[EOSAuthWrapper]`` with ``DeviceIdAuth=true`` in ``OnlineFix.ini``. EOS Connect
    by device ID is anonymous, one identity per device (here per player's prefix): no Epic account is asked, unlike the
    wrapper with profile, friends and presence (63 Days). Only the first ``OnlineFix.ini`` above the executable counts,
    as in ``eos_auth``."""
    folder = Path(exe).parent
    for _ in range(levels):
        ini = folder / 'OnlineFix.ini'
        try:
            if ini.is_file() and not ini.is_symlink() and ini.stat().st_size <= 65536:
                section = ''
                for line in ini.read_bytes().decode('utf-8', 'replace').splitlines():
                    head = re.fullmatch(r'\s*\[([^\]]*)\]\s*', line)
                    if head: section = head.group(1).strip().casefold()
                    elif section == 'eosauthwrapper' and re.fullmatch(r'\s*DeviceIdAuth\s*=\s*(?:true|1)\s*', line, re.I):
                        return True
                return False
        except OSError:
            return False
        if folder.parent == folder: break
        folder = folder.parent
    return False


def launch_data_notice(exe: Path, args: str):
    found = launch_data(exe)
    if not found: return None
    wanted, wanted_args = found
    missing = [word for word in wanted_args.split() if word not in (args or '').split()]
    if not Path(exe).as_posix().lower().endswith(wanted.lower()) or missing:
        return ('Le paquet indique un lancement par « ' + wanted + (' ' + wanted_args if wanted_args else '') + ' » (launch_data.of)'
                + (' ; arguments absents du handler : ' + ' '.join(missing) if missing else '') + '.')
    return None
