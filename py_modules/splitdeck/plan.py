"""A split-screen session, written once by the plugin and run by the Steam shortcut (runner.py).

Each player gets: a cell of the screen, a gamescope window sized to it, a bubblewrap sandbox that only shows that
player's controller nodes, and a profile of their own (HOME, or a Wine prefix for a Windows game)."""
from __future__ import annotations

import json
import os
import hashlib
import re
import shlex
import shutil
import time
from pathlib import Path

from . import prefix_components  # 12/12/2026: old games (DirectPlay)
from . import layouts, steamemu, profile_saves, file_overrides, steam_api, prefix_setup, community, eosr, photon, services, netiso, unity_dialog, ini_values, hosts, byte_patches, galaxy_lan
from . import anticheat, game_overlay, single_instance
from . import editions  # 30/12/2026: the profile's edition against the installed one (SpeedRunners)
from . import image  # 13/12/2026: the players' picture choice
from . import playfab  # 13/12/2026: local PlayFab
from . import registry  # 13/12/2026: an installer's registry values
from . import console_typer  # 20/12/2026: console lines typed in the game
from . import eosr_control  # 29/12/2026: guests join player 1's lobby through EOS Reimagined's control broker
from . import vram_watch  # 26/12/2026: the render budget of automatic profiles, read on this machine
from . import devices  # 30/12/2026: each player's controller found again when the shortcut replays this plan
from .handlers import NATIVE_ENGINES, steam_libraries, substitute

SCHEMA = 'splitdeck.session.v1'
# 26/12/2026: $SPLITDECKDIR, the plugin's own scripts (brokeprotocol_server.py…). « $HANDLERDIR/../.. » only reached them
# from a bundled handler's folder and broke once the handler was copied to the user's handlers.
SPLITDECK_DIR = str(Path(__file__).resolve().parent)


def card_mib() -> int | None:
    """This machine's video memory in MiB (vram_watch), None when nothing reads it."""
    return vram_watch.total_mib()


SAFE_NAME = re.compile(r'[^\w-]+')
# Wine's « msgbox » channel writes the text of every Windows message box to the player's log, Proton's own default
# (« -all ») otherwise kept: a box that stays open keeps the game « running », only its text tells the failure apart
# (How to Fish, 9 December 2026: « Failed to load original steamclient. Error code: 126 »). Read by autoprofile.judge.
# 19/12/2026: also the loader's errors (« err+module »): « import_dll Library X.dll (…) not found » names the library a
# game that left at once lacked (autoprofile.IMPORT_DLL). Still only when neither the handler nor PROTON_LOG sets WINEDEBUG.
WINE_MESSAGE_BOXES = '-all,+msgbox,err+module'
# How long a guest waits for the host's Steam lobby before its game starts without joining (lobby_join.py).
LOBBY_WAIT = 900


def lobby_join_mode(connect: bool, invite: bool) -> str:
    """How lobby_join.py brings a guest into the host's Steam lobby: ``connect`` (``+connect_lobby``), ``invite`` (the
    host's invitation handed to the guest's emulator), both, or '' for neither."""
    return 'connect+invite' if connect and invite else 'connect' if connect else 'invite' if invite else ''


def arguments(text: str, values: dict) -> list[str]:
    """Handler quotes define arguments; expanded paths never get parsed as syntax."""
    return [substitute(arg, values) for arg in shlex.split(text)]


def profile_name(name: str, slot: int) -> str:
    clean = SAFE_NAME.sub('_', str(name or '')).strip('_')[:32]
    return clean or f'Joueur{slot + 1}'


# The names the page gives the players, in Steam's language: « Joueur 1 », “Player 1”.
PLACE_NAME = re.compile(r'(Joueur|Player)[ _]([1-4])')
TWO_FOLDERS = 'Deux dossiers de sauvegardes existent pour la même place (« Joueur » et « Player ») : celui de la langue actuelle de Steam est utilisé, l’autre reste intact'


def _used(folder: Path) -> bool:
    try: return any(folder.iterdir())
    except OSError: return False


def keep_profiles(players: list[dict], profiles: Path) -> tuple[list[dict], list[str]]:
    """The players, under the name their saves were made with. A profile's folder comes from the player's name, and the
    page's names follow Steam's language: once it changed, every game started again from nothing. The whole name is kept,
    not only the folder: accounts and some saves carry it too. When both folders exist the current language's is used, as
    before, and nothing is moved or merged: only the player knows which one matters."""
    kept, both = [], False
    for player in players:
        match = PLACE_NAME.fullmatch(str(player.get('name') or ''))
        if match:
            own = f'{match[1]}_{match[2]}'
            other = f"{'Player' if match[1] == 'Joueur' else 'Joueur'}_{match[2]}"
            if _used(profiles / other):
                if _used(profiles / own): both = True
                else: player = {**player, 'name': other.replace('_', ' ')}
        kept.append(player)
    return kept, [TWO_FOLDERS] if both else []


SDL_SYSTEM = ('/usr/lib/x86_64-linux-gnu/libSDL2-2.0.so.0', '/usr/lib64/libSDL2-2.0.so.0', '/usr/lib/libSDL2-2.0.so.0', '/usr/lib/libSDL2.so')
SDL_RUNTIME = ('ubuntu12_32/steam-runtime/usr/lib/x86_64-linux-gnu/libSDL2-2.0.so.0', 'ubuntu12_32/steam-runtime/lib/x86_64-linux-gnu/libSDL2-2.0.so.0')


def _overlay_lower(base: Path, real: Path) -> str:
    """The game folder as the overlay's lower layer. fuse-overlayfs and overlayfs split their options on ',' and ':'
    (« Warhammer 40,000 Dawn of War - Soulstorm », 9 December 2026): such a folder is reached through a link beside the
    copy. The link is relative, so that it also resolves inside bubblewrap while it mounts the kernel's overlayfs."""
    if not any(char in str(real) for char in ':,'): return str(real)
    link = base / 'lower'
    target = os.path.relpath(real, base)
    base.mkdir(parents=True, exist_ok=True)
    if not (link.is_symlink() and os.readlink(link) == target):
        if link.is_symlink() or link.exists(): link.unlink()
        link.symlink_to(target)
    return str(link)


def game_overlay_dirs(profile: Path, root: Path, handler: dict, backend: str = 'fuse') -> dict:
    """Where one player's copy of the game folder lives: the overlay reads the game (and the handler's overlay/
    folder above it) and writes every change in this profile only. One copy per game folder and per method: the two
    methods do not mark deleted files the same way."""
    key = hashlib.sha256(str(root.resolve()).encode()).hexdigest()[:16]
    base = profile / 'game-overlay' / key
    lower = [_overlay_lower(base, root.resolve())]
    if handler.get('handler_overlay'): lower.insert(0, handler['handler_overlay'])
    prefix = 'kernel-' if backend == 'kernel' else ''
    return {'backend': backend, 'lower': lower, 'upper': str(base / f'{prefix}upper'), 'work': str(base / f'{prefix}work'),
            'mount': str(base / 'game')}


def sdl_library(kind: str, steam_root: str) -> str:
    """PartyDeck's sdl2_override: replace the SDL2 a native game bundles (SDL_DYNAMIC_API) by the system's or Steam
    runtime's, for old builds that ignore the hints isolating each player's pad."""
    candidates = SDL_SYSTEM if kind == 'Sys' else tuple(str(Path(steam_root) / item) for item in SDL_RUNTIME)
    found = next((path for path in candidates if Path(path).is_file()), '')
    if not found: raise ValueError('SDL2 de remplacement introuvable (' + ('système' if kind == 'Sys' else 'runtime Steam') + ')')
    return found


def _bwrap(controller: dict, others: list[dict], game_root: Path, null_paths: list[str], mounts=(), shared=(), workdir: Path | None = None, readonly=(), hide_controller=False, private_tmp=False, game_view=None) -> list[str]:
    """Expose this player's input nodes, or none when translation supplies input.
    Hidden players' hidraw nodes point to /dev/null as well."""
    args = ['bwrap', '--dev-bind', '/', '/', '--die-with-parent', '--tmpfs', '/dev/input']
    # PartyDeck gives every instance its own /tmp: lock files and sockets there no longer collide.
    if private_tmp: args += ['--tmpfs', '/tmp']
    # PartyDeck's per-player game folder: this player's overlay takes the game folder's place, so the executable, the
    # isolated Steam API and every substitution below keep their usual paths and apply on top of it.
    if game_view: args += game_overlay.bwrap_args(game_view, str(game_root))
    for pad in ([] if hide_controller else [controller, *shared]):
        for node in [pad['event'], *pad.get('js', [])]:
            args += ['--dev-bind', node, node]
    for other in [*others, *([controller] if hide_controller else [])]:
        for node in other.get('hidraw', []):
            if hide_controller or node not in controller.get('hidraw', []): args += ['--dev-bind', '/dev/null', node]
    for relative in null_paths:
        target = game_root / relative
        if target.is_dir(): args += ['--tmpfs', str(target)]
        elif target.exists(): args += ['--ro-bind', '/dev/null', str(target)]
    for source, target in mounts:
        args += ['--bind', source, target]
    for source, target in readonly:
        args += ['--ro-bind', source, target]
    args += ['--chdir', str(workdir if workdir is not None else game_root)]
    return args


# The Steam client's launchers. Steel Storm's Steam DRM wrapper found no Steam in the player's
# sandbox; Proton's steam-runtime-steam-remote then ran /usr/bin/steam, which installed a whole client (3.8 GB) in the
# player's HOME before the game quit. In a player's sandbox they are /dev/null: nothing starts.
STEAM_LAUNCHERS = ('/usr/bin/steam', '/usr/games/steam', '/usr/lib/steam/steam', '/usr/lib/steam/bin_steam.sh')


def steam_launcher_blocks(candidates=STEAM_LAUNCHERS) -> list[tuple[str, str]]:
    """Read-only /dev/null over each Steam launcher present (links resolved, each file once)."""
    seen = []
    for path in candidates:
        if not os.path.lexists(path): continue
        real = os.path.realpath(path)
        if os.path.isfile(real) and real not in seen: seen.append(real)
    return [('/dev/null', path) for path in seen]


def lan_address() -> str:
    """The console's IPv4 address on its network (the route to a documentation address; nothing is sent)."""
    import socket
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(('192.0.2.1', 9))
        address = probe.getsockname()[0]
    except OSError:
        address = ''
    finally:
        probe.close()
    if not address or address.startswith('127.') or address == '0.0.0.0':
        raise ValueError('Adresse réseau de la console introuvable : ce jeu se rejoint par le réseau local')
    return address


def _account(name, slot: int) -> str:
    """The emulated Steam account name: the player's name on one line."""
    text = ' '.join(str(name or '').split())[:32]
    return text or f'Joueur {slot + 1}'


def _prefix_version(text: str):
    match = re.search(r'(\d+)\.(\d+)(?:-(\d+))?', text or '')
    return tuple(int(part or 0) for part in match.groups()) if match else None


def proton_prefix_version(proton: str) -> str:
    """The prefix version a Proton writes (``CURRENT_PREFIX_VERSION`` of its ``proton`` script)."""
    try:
        text = (Path(proton) / 'proton').read_text(encoding='utf-8', errors='replace')
    except OSError:
        return ''
    match = re.search(r'^CURRENT_PREFIX_VERSION\s*=\s*"([^"]+)"', text, re.M)
    return match.group(1) if match else ''


def prefix_dir(profile: Path, proton: str) -> Path:
    """UMU-Proton 10 refuses a prefix that Proton 11 has upgraded (PAYDAY: The Heist).
    The player keeps ``pfx`` unless the game's Proton is older than the one that last upgraded it; such a game gets its
    own ``pfx-<Proton>``, seeded once with the player's Windows user data. Newer Protons upgrade ``pfx`` as before."""
    legacy = profile / 'pfx'
    try:
        current = (legacy / 'version').read_text(encoding='utf-8', errors='replace').strip()
    except OSError:
        return legacy
    wanted, have = _prefix_version(proton_prefix_version(proton)), _prefix_version(current)
    if not proton or wanted is None or have is None or wanted >= have: return legacy
    return profile / ('pfx-' + re.sub(r'[^A-Za-z0-9._-]', '_', Path(proton).name)[:64])


def with_dll_override(overrides: str, item: str) -> str:
    """``overrides`` (a WINEDLLOVERRIDES list) with ``item`` appended, unless that library is already named."""
    name = item.partition('=')[0].casefold()
    parts = [part for part in overrides.split(';') if part]
    if any(part.partition('=')[0].casefold() == name for part in parts): return ';'.join(parts)
    return ';'.join([*parts, item])


def build(handler: dict, players: list[dict], layout: str, screen: tuple[int, int], data_dir: Path, home: Path,
          proton: str = '', steam_root: str = '', now: float | None = None, guest_of: dict | None = None,
          steam_emulator: str = '', language: str = 'english', image_choice: dict | None = None,
          scalers=image.KNOWN_SCALERS) -> dict:
    """The session plan. ``players``: [{'name', 'controller': devices row}] in seat order. ``guest_of``
    (``{'address', 'port'}``, checked by the caller): the players join a friend's server instead of starting one.
    ``image_choice`` (``{'resolution', 'scaling'[, 'players']}``, image.py): the players' picture choice; ``auto`` for
    both keeps the profile's own render size and scaling; ``players`` (19/12/2026): one window's own values over the
    shared ones ('' follows). ``scalers``: what the installed gamescope accepts after ``-S``."""
    image_choice = image_choice or {}
    count = len(players)
    if not 1 <= count <= 4: raise ValueError('De 1 à 4 joueurs')
    if count > handler.get('max_players', 4): raise ValueError('Trop de joueurs pour ce jeu')
    if not guest_of and count < handler.get('min_players', 1): raise ValueError('Pas assez de joueurs pour ce jeu')
    native = bool(handler.get('native_split'))
    if native and guest_of: raise ValueError('Jonction distante non qualifiée pour le mode natif')
    if not native and layouts.LAYOUTS.get(layout, (0,))[0] != count: raise ValueError('La disposition ne correspond pas au nombre de joueurs')
    events = [player['controller']['event'] for player in players]
    if len(set(events)) != len(events): raise ValueError('Une manette est affectée à deux joueurs')
    root = Path(handler.get('game_root') or '')
    exe = root / handler['exec']
    edition = editions.check(handler)
    if edition: raise ValueError(edition['error'])
    if not handler.get('installed') or not exe.is_file(): raise ValueError('Jeu non installé à l’emplacement du handler')
    try:
        workdir = (root / handler.get('workdir', '.')).resolve()
    except (OSError, RuntimeError) as error:
        raise ValueError('Dossier de travail illisible') from error
    if not workdir.is_relative_to(root.resolve()) or not workdir.is_dir():
        raise ValueError('Dossier de travail absent ou hors du jeu')
    if handler.get('windows') and not proton: raise ValueError('Proton introuvable pour un jeu Windows')
    community.validate(handler)
    # EasyAntiCheat and BattlEye need their official service, which no SplitDeck session has (anticheat.py), unless the
    # publisher enabled them for Proton: Proton's runtime then plays that part, launcher included.
    cheat = anticheat.detect(root, exe) if handler.get('windows') and not handler.get('community_launcher') else None
    cheat_env = anticheat.runtime_env(cheat, steam_libraries(home), data_dir, handler.get('anticheat_runtime', 'auto')) \
        if handler.get('windows') and not handler.get('community_launcher') else {}
    if cheat and cheat['launcher'] and not cheat['online_fix'] and not cheat_env:
        raise ValueError(anticheat.launcher_message(cheat))
    players, saves_notices = keep_profiles(players, data_dir / 'profiles')
    seat_profiles = [profile_name(p.get('name'), i) for i, p in enumerate(players[:1] if native else players)]
    if len(set(seat_profiles)) != len(seat_profiles) and not handler.get('community_launcher'):
        # One folder per player: two seats on the same HOME and Proton prefix corrupt each other's saves.
        raise ValueError('Deux joueurs auraient le même profil : choisir des noms distincts')
    community_root = None
    if handler.get('community_launcher'):
        names = [profile_name(p.get('name'), i) for i, p in enumerate(players)]
        if len(set(names)) != count:
            raise ValueError('Chaque joueur Plutonium doit avoir un nom de profil distinct')
        community_root, exe = community.resolve(handler, home, root)
        workdir = community_root
    native_engine = handler.get('native_engine')
    if native_engine:
        exe = next((path for path in NATIVE_ENGINES.get(native_engine, ())
                    if path.is_file() and os.access(path, os.X_OK)), None)
        if exe is None:
            raise ValueError(f'Moteur natif non installé : {native_engine}')
    profile_root = community_root or root
    profile_dirs = ['storage'] if community_root else handler.get('profile_dirs', [])
    java = shutil.which('java') if handler.get('java_heap_mb') is not None else None
    if handler.get('java_heap_mb') is not None and not java:
        raise ValueError('Java introuvable : installer le runtime requis par ce jeu')
    goldberg = bool(handler.get('use_goldberg'))
    api_paths = steam_api.validate(handler)
    eos_paths = eosr.parse(handler.get('eos_paths'))
    if eos_paths and not handler.get('windows'): raise ValueError('Émulateur EOS réservé aux jeux Windows')
    if eos_paths and not eosr.status(home)['installed']: raise ValueError('Émulateur EOS non installé')
    # 28/12/2026: GOG Galaxy multiplayer through UniverseLAN (galaxy_lan.py), the version read from the game's library.
    galaxy = galaxy_lan.libraries(root, handler['galaxy_lan']) if handler.get('galaxy_lan') else []
    galaxy_sdk = galaxy[0]['sdk'] if galaxy else ''
    if galaxy and not handler.get('windows'): raise ValueError('UniverseLAN réservé aux jeux Windows')
    if galaxy and not galaxy_lan.status(home, galaxy_sdk)['installed']: raise ValueError('UniverseLAN non installé')
    galaxy_game = galaxy_lan.game_id(root) if galaxy else ''
    galaxy_machine = galaxy_lan.machine_id() if galaxy else ''
    photon_server = bool(handler.get('photon_server'))
    if photon_server:
        # The local Photon server runs on this console: a guest of a remote console would reach no Photon at all.
        if guest_of: raise ValueError('Serveur Photon local : jonction depuis une autre console pas encore prise en charge')
        if not photon.status(home)['installed']: raise ValueError('Serveur Photon local non installé')
    interface_source = steam_api.interface_source(root, handler)
    listed_interfaces = steamemu.interfaces(interface_source) if interface_source is not None else ''
    steam_items = steamemu.items_text(root, handler['steam_items']) if handler.get('steam_items') else ''
    if handler.get('steam_interfaces_source') and not listed_interfaces:
        raise ValueError('La source choisie ne contient aucune interface Steam reconnue')
    allow_internet = handler.get('steam_allow_internet', False)
    steam_overlay = handler.get('steam_overlay', False)
    steam_input = handler.get('steam_input')
    if type(steam_overlay) is not bool or (steam_overlay and (not goldberg or not handler.get('windows'))):
        raise ValueError('Overlay local incompatible avec ce jeu')
    if type(allow_internet) is not bool or (allow_internet and (not goldberg or not handler.get('windows'))):
        raise ValueError('Configuration réseau étendue incompatible avec ce jeu')
    if steam_input and (not goldberg or not handler.get('windows') or native or handler.get('input_map_only')):
        raise ValueError('Steam Input : émulateur Steam Windows et manettes isolées requis')
    steam_build_id = steamemu.validate_build_id(handler.get('steam_build_id'))
    if steam_build_id is not None and not goldberg:
        raise ValueError('Build Steam incompatible avec ce jeu')
    share_steam = bool(handler.get('share_steam_client'))
    if share_steam and goldberg: raise ValueError('Client Steam partagé incompatible avec use_goldberg')
    notices = [steam_api.STEAMSTUB_NOTICE] if goldberg and handler.get('windows') and steam_api.steamstub(exe) else []
    notices += saves_notices
    # Not with EOS Reimagined: the handler then replaces the Epic library and the warning would be false (8/12/2026).
    # Nor for an EOS sign-in by device ID (Nomad Drive OF, 12/12/2026): anonymous, no Epic account.
    if handler.get('windows') and not eos_paths and steam_api.eos_auth(exe) and not steam_api.eos_device_id(exe):
        notices.append(steam_api.EOS_AUTH_NOTICE)
    launch_hint = steam_api.launch_data_notice(exe, handler.get('args') or '') if handler.get('windows') else None
    if launch_hint: notices.append(launch_hint)
    # Network layers besides Steam (8/12/2026): Photon, PlayFab, Unity Services, GDK; and what SplitDeck offers for them.
    if handler.get('windows'):
        # 28/12/2026 (Aragami GOG): with UniverseLAN there is no Steam ticket, so the Photon cloud notice about the
        # Steam emulator does not apply (its two players met on the publisher's Photon cloud).
        notices += [text for text in services.notices(root, exe, photon_server)
                    if not (galaxy and text == services.NOTICES['photon'])]
    # An edition that forces Photon's offline mode in its own INI (PEAK FitGirl): the local server would get no request.
    if handler.get('windows'): notices += services.offline_notices(root, photon_server, handler.get('ini_values'))
    if cheat_env: notices.append(anticheat.RUNTIME_NOTICE)
    elif cheat: notices.append(anticheat.NOTICE)
    # Unity's « Force Single Instance » (boot.config): the second player's game would quit. A copy without it is
    # mounted read-only over the file, unless the handler replaces that file itself.
    replaced = {*(handler.get('file_overrides') or {}), *(handler.get('ini_values') or {}), *(handler.get('byte_patches') or {})}
    patched = byte_patches.prepare(data_dir, root, handler.get('byte_patches')) if handler.get('byte_patches') else []
    single = single_instance.prepare(data_dir, root, exe, replaced) if not community_root else None
    if single: notices.append(single_instance.NOTICE)
    overlay_backend = game_overlay.backend(handler['game_overlay']) if handler.get('game_overlay') else ''
    # Automatic profile (autoprofile.py): the variant this session tries, so that the log says what to keep or report.
    auto = handler.get('auto') if isinstance(handler.get('auto'), dict) else None
    if auto: notices.insert(0, f"Réglage automatique : {str(auto.get('label') or '')[:120]} (confiance {str(auto.get('level') or '')[:16]})")
    # Unity's resolution dialog, or another launch dialog (unity_dialog.py): the program that answers it, written once
    # per kind of dialog in SplitDeck's data.
    dialog_spec = None if handler.get('unity_dialog') else handler.get('launch_dialog')
    unity_helper = (unity_dialog.write(data_dir / unity_dialog.file_name(dialog_spec), dialog_spec)
                    if (handler.get('unity_dialog') or dialog_spec is not None) and handler.get('windows')
                    and not community_root else None)
    client_home = (home / '.steam').resolve() if share_steam else None
    if client_home is not None and not client_home.is_dir():
        raise ValueError('Dossier du client Steam introuvable')
    if goldberg and not handler.get('steam_appid'): raise ValueError('Émulateur Steam demandé sans identifiant Steam du jeu (steam_appid)')
    if goldberg and not steam_emulator: raise ValueError('Émulateur Steam non installé : utiliser « Installer l’émulateur Steam »')
    # Guests started into the host's Steam lobby (lobby_join.py): the emulator's Linux API searches for it first.
    join_lobby = bool(handler.get('steam_join_lobby'))
    if join_lobby and not goldberg: raise ValueError('Jonction au salon Steam de l’hôte réservée à un jeu avec émulateur Steam')
    # Or, for games that join a friend only from Steam's friend list, the host's lobby invitation handed to the guest's
    # emulator once its game runs (lobby_join.py --invite): the same search for the lobby comes first.
    lobby_invite = bool(handler.get('steam_lobby_invite'))
    if lobby_invite and not goldberg: raise ValueError('Invitation au salon Steam de l’hôte réservée à un jeu avec émulateur Steam')
    lobby_mode = lobby_join_mode(join_lobby, lobby_invite)
    lobby_library = Path(steam_emulator) / steamemu.LOBBY_PROBE_LIBRARY if lobby_mode else None
    if lobby_library is not None and not lobby_library.is_file():
        raise ValueError('Jonction au salon Steam de l’hôte : réinstaller l’émulateur Steam')
    # UniverseLAN's server is the session's: a friend's console joins it on its port (DeckLink).
    join = handler.get('join') or ({'protocol': 'udp', 'port': galaxy_lan.PORT} if galaxy else None)
    if guest_of and not join: raise ValueError('Ce jeu ne se rejoint pas à distance')
    server_host = guest_of['address'] if guest_of else lan_address() if handler.get('join_lan') else '127.0.0.1'
    network = None
    if handler.get('isolated_network') and not native:
        # Each player's game gets its own network namespace and address (netiso.py). Player 1's game, when it hosts,
        # is also reachable on the console's addresses at the join port, for DeckLink and the local network.
        hosted = bool(join) and bool(handler.get('host_args')) and not guest_of
        network = netiso.session(data_dir, home, count, [(join['protocol'], join['port'], 0)] if hosted else [])
        if handler.get('playfab'):
            # 13/12/2026: PlayFab answered in the players' network (playfab.py); its DNS becomes theirs.
            network['playfab'] = playfab.session(network, home, [p['name'] for p in players][:count], handler['playfab'])
            notices.append(playfab.NOTICE)
        netiso.write_resolv(network)
        if handler.get('host_args') and not guest_of: server_host = network['players'][0]
        # A server of the session runs on the console: its loopback is the gateway's address for the players.
        elif server_host == '127.0.0.1': server_host = network['gateway']
    # Names answered in each sandbox (hosts.py): the local Photon server's, then the handler's own. « console » is where
    # the session's servers run (Luxon included), « host » the first player's game; a DeckLink guest sends both to the
    # host console. In a player's own network, the console's loopback is the gateway.
    console_address = guest_of['address'] if guest_of else network['gateway'] if network else hosts.LOOPBACK
    host_address = guest_of['address'] if guest_of else network['players'][0] if network else hosts.LOOPBACK
    names = {**({name: 'console' for name in photon.NAME_SERVERS} if photon_server else {}), **(handler.get('hosts') or {})}
    host_lines = hosts.resolve(names, console_address, host_address) if names else []
    if host_lines: hosts.write(data_dir, host_lines)
    # Luxon's configuration for this session: it advertises the address the players reach it on (photon.py).
    photon_dir = photon.write_session_config(data_dir, console_address) if photon_server else None
    server_port = int(guest_of['port']) if guest_of else join['port'] if join else ''
    width, height = int(screen[0]), int(screen[1])
    if native: layout = '1'
    rects = layouts.cells(layout, width, height)
    # 26/12/2026: automatic profiles only (image.render_size), from this machine's card and the players' count.
    budget = image.pixel_budget(card_mib(), 1 if native else count) if str(handler.get('version') or '').startswith('auto-') else 0
    instances = []
    host_steam_id = 0
    for slot, player in enumerate(players[:1] if native else players):
        instance_host = handler['local_hosts'][slot] if handler.get('local_hosts') and not guest_of else server_host
        address_host = f'[{instance_host}]' if ':' in instance_host else instance_host
        instance_address = f'{address_host}:{server_port}' if server_port else instance_host
        cell = rects[slot]
        # The players' choice (image.py), this window's own where it has one; ``auto``: a fixed size wins, otherwise the
        # cell's own size under the handler's ceiling (automatic profiles).
        resolution, chosen_scaling = image.for_slot(image_choice, slot)
        scaling = image.scaling_mode(chosen_scaling, handler, scalers)
        render_w, render_h = image.render_size(cell, handler, resolution, (width, height), budget)
        profile = data_dir / 'profiles' / profile_name(player.get('name'), slot)
        # 20/12/2026 (Ground Branch): $HOST_STEAMID, player 1's emulated Steam64 id, for a guest that joins with
        # ``steam.<id>`` (Unreal's SteamNetDriver has no IP port to aim at).
        if slot == 0 and (join_lobby or handler.get('use_goldberg')): host_steam_id = steamemu.expected_steam_id(profile)
        prefix = prefix_dir(profile, proton) if handler.get('windows') else profile / 'pfx'
        legacy_users = profile / 'pfx/pfx/drive_c/users/steamuser'
        prefix_seed = (str(legacy_users) if prefix != profile / 'pfx' and not (prefix / 'version').exists()
                       and legacy_users.is_dir() and not legacy_users.is_symlink() else '')
        instance_workdir = (profile_saves.workdir(root, profile)
                            if handler.get('profile_workdir') is not None else workdir)
        values = {'PROFILE': profile_name(player.get('name'), slot), 'PROFILEDIR': str(profile), 'WIDTH': render_w, 'HEIGHT': render_h,
                  'RESOLUTION': f'{render_w}x{render_h}', 'INSTANCECOUNT': count, 'INSTANCENUM': slot + 1,
                  'GAMEDIR': str(root), 'HOSTHOME': str(home), 'HANDLERDIR': handler.get('folder', ''), 'SPLITDECKDIR': SPLITDECK_DIR, 'SERVER': instance_address,
                  'SERVER_HOST': instance_host, 'SERVER_PORT': server_port, 'HOST_STEAMID': host_steam_id or ''}
        env = {
            'HOME': str(profile / 'home'), 'XDG_CONFIG_HOME': str(profile / 'home/.config'),
            'XDG_DATA_HOME': str(profile / 'home/.local/share'), 'XDG_CACHE_HOME': str(profile / 'home/.cache'),
            # One Mesa shader cache for every player: the second instance reuses what the first compiled.
            'MESA_SHADER_CACHE_DIR': str(data_dir / 'shader-cache'),
            'SDL_JOYSTICK_HIDAPI': '0', 'ENABLE_GAMESCOPE_WSI': '0',
            # Each game only sees its own pad: its events count even when another player's window has the focus.
            'SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS': '1',
            'SPLITDECK_PLAYER': str(slot + 1), 'SPLITDECK_PLAYERS': str(count),
            # 8/12/2026, ENDLESS Dungeon: a game opening a web page (here Epic's sign-in) made xdg-open start a text
            # browser in a terminal, and an xterm with a shell appeared in each player's screen. No browser in a session.
            'BROWSER': 'true',
        }
        # Native SDL renders into this instance's Xwayland. Windows SDL under Proton must
        # choose its own driver: forcing x11 makes FNA/SDL3 fail before the title screen.
        if not handler.get('windows'): env['SDL_VIDEODRIVER'] = 'x11'
        if any(p['controller'].get('steam_virtual') for p in (players if native else [player])): env['SDL_GAMECONTROLLER_ALLOW_STEAM_VIRTUAL_GAMEPAD'] = '1'
        # Each player's sound stream is named after the seat in the mixer (pactl list sink-inputs); a native split-screen
        # game has a single stream for all. A handler's own PULSE_PROP wins.
        if not native: env['PULSE_PROP'] = f"application.name='Joueur {slot + 1}'"
        for item in shlex.split(handler.get('env') or ''):
            key, _, value = item.partition('=')
            env[key] = substitute(value, values)
        if eos_paths: eosr.environment(env, values['PROFILE'])
        # Read by lobby_join.py in the guest's command (steam_lobby_invite_after, 12 December 2026).
        if lobby_invite and handler.get('steam_lobby_invite_after') and slot > 0:
            env['SPLITDECK_INVITE_AFTER'] = str(int(handler['steam_lobby_invite_after']))
        hosting = bool(handler.get('host_args')) and slot == 0 and not guest_of
        game_args = arguments(handler['host_args'] if hosting else handler.get('args') or '', values)
        if community_root:
            game_args = community.arguments(root, values['PROFILE'], slot, count, game_args,
                                            launcher=handler['community_launcher'])
        # Proton starts the program, which starts the game by its Windows name with the same arguments.
        game = [*unity_dialog.command(unity_helper, exe), *game_args] if unity_helper else [str(exe), *game_args]
        if java:
            game = [java, f"-Xmx{handler['java_heap_mb']}m", f"-Duser.home={profile / 'home'}", '-jar', *game]
        if handler.get('windows'):
            env.update({'STEAM_COMPAT_DATA_PATH': str(prefix), 'STEAM_COMPAT_CLIENT_INSTALL_PATH': steam_root or str(home / '.local/share/Steam'),
                        'PROTON_ENABLE_HIDRAW': '1'})
            # Read by Wine's loader itself, whatever the Proton build; a handler's own value wins.
            for key, value in cheat_env.items(): env.setdefault(key, value)
            # A handler's own WINEDEBUG, or Proton's log (PROTON_LOG sets its channels only when none is given), wins.
            if 'WINEDEBUG' not in env and 'PROTON_LOG' not in env: env['WINEDEBUG'] = WINE_MESSAGE_BOXES
            # PartyDeck's ps_xinput (default on): a PlayStation pad read through hidraw is an XInput pad for the game.
            if handler.get('ps_xinput', True): env['PROTON_SONY_HIDRAW_XINPUT'] = '1'
            # GE11 disables lsteamclient when UMU_ID exists and UMU_USE_STEAM != 1.
            # UMU10 uses the opposite switch: preserve that already-tested recipe.
            if share_steam and re.match(r'^GE-Proton11(?:-|$)', Path(proton).name):
                env['UMU_USE_STEAM'] = '1'
            # 13/12/2026: Microsoft's D3DX9 that SplitDeck put in the player's prefix (splitdeck_prefix_components), native
            # for this game only: the prefix serves all the player's games (Age of Empires III's HLSL shaders).
            for name in prefix_components.d3dx9_names(handler.get('prefix_components')):
                env['WINEDLLOVERRIDES'] = with_dll_override(env.get('WINEDLLOVERRIDES', ''), f'{name}=n,b')
            if handler.get('steam_window'):
                # Proton's steam.exe starts the game and keeps the hidden « Steam » window the real client has, which
                # older Online-Fix loaders look for; umu.exe has none (« Steam is not launched. », Men of War: Assault
                # Squad 2, 9 December 2026). lsteamclient stays off, as umu.exe had it: the emulator remains the only Steam.
                env['UMU_USE_STEAM'] = '1'
                env['WINEDLLOVERRIDES'] = with_dll_override(env.get('WINEDLLOVERRIDES', ''), 'lsteamclient=d')
            game = ['python3', str(Path(proton) / 'proton'), 'run', *game]
            if handler.get('fps_limit') is not None:
                game = ['python3', str(Path(__file__).with_name('fps_limit.py')), str(handler['fps_limit']), '--', *game]
        elif handler.get('sdl2_override', 'No') != 'No':
            env['SDL_DYNAMIC_API'] = sdl_library(handler['sdl2_override'], steam_root or str(home / '.local/share/Steam'))
        if handler.get('keep_window'):
            xmessage = shutil.which('xmessage')
            if not xmessage: raise ValueError('Ce handler nécessite xmessage pour la transition du lanceur')
            game = ['python3', str(Path(__file__).with_name('keep_window.py')), xmessage, *game]
        # 27/12/2026: text typed with this player's controller (pad_text_entry.py). Not in the built-in split screen (one
        # window for every pad), nor with the « waw » translation, whose Back types a console line.
        text_entry = handler.get('text_entry', True) is not False and not native and handler.get('input_map') != 'waw'
        mapper = []
        native_t5_host = (handler.get('community_launcher') == 'plutonium-t5sp'
                          and handler.get('input_map') == 'waw' and slot == 0)
        if handler.get('input_map') and not native_t5_host:
            if native: raise ValueError('Conversion manette incompatible avec le mode natif')
            mapper = ['python3', str(Path(__file__).with_name('input_mapper.py')),
                      player['controller']['event'], handler['input_map'], '--']
            # The translation swallows the mode's Back + Y combination (input_mapper.py); it removes this variable.
            if text_entry: env['SPLITDECK_TEXT_ENTRY'] = '1'
            # Mouse look recentring at the display edge (input_mapper.Recenter), on unless the handler turns it off.
            if handler.get('look_recenter') is False: env['SPLITDECK_LOOK_RECENTER'] = '0'
            if not handler.get('input_map_only'):
                game = [*mapper, *game]
                mapper = []
        emulated = steamemu.player_setup(Path(steam_emulator), profile, _account(player.get('name'), slot), int(handler['steam_appid']),
                                         bool(handler.get('windows')), language, prefix=prefix) if goldberg else None
        if emulated:
            env.update(emulated['env'])
            listed = listed_interfaces
            interfaces_file = str(profile / 'steam-app/steam_settings/steam_interfaces.txt')
            if listed: emulated['files'][interfaces_file] = listed
            # The profile serves every game: another game's list would answer this one (The Darkness II, 9/12/2026).
            else: emulated.setdefault('absent', []).append(interfaces_file)
            # An empty list accepts an invitation from anyone: the guests' emulators join the host without a gesture.
            # The host never auto-accepts, and a file left by an earlier session is removed when the key is off.
            accept = str(profile / 'steam-app/steam_settings/auto_accept_invite.txt')
            # The invitation SplitDeck hands a guest's emulator (steam_lobby_invite) is accepted the same way: with
            # gbe_fork's overlay on, it would otherwise wait for a click on « Join » in the overlay.
            if (handler.get('steam_auto_accept_invite') or lobby_invite) and slot > 0: emulated['files'][accept] = ''
            else: emulated.setdefault('absent', []).append(accept)
            # The host's emulator answers the game's invite dialog by sending the invitation to the other players
            # (gbe_fork reads the singular name); guests never send, and a stale file is removed when the key is off.
            send = str(profile / 'steam-app/steam_settings/auto_send_invite.txt')
            if handler.get('steam_auto_send_invite') and slot == 0: emulated['files'][send] = ''
            else: emulated.setdefault('absent', []).append(send)
            # gbe_fork's legacy auth ticket (« @auth »): the game-local settings, read before the profile's own
            # configs.main.ini; a file left by an earlier session is removed when the key is off.
            ticket = str(profile / 'steam-app/steam_settings/configs.main.ini')
            # 27/12/2026: unknown stats accepted in the same file (splitdeck_steam_unknown_stats, Dungeon Done).
            game_ini = ((steamemu.LEGACY_TICKET_INI if handler.get('steam_legacy_ticket') else '')
                        + (steamemu.UNKNOWN_STATS_INI if handler.get('steam_unknown_stats') else ''))
            if game_ini: emulated['files'][ticket] = game_ini
            else: emulated.setdefault('absent', []).append(ticket)
            # With a network per player, the emulator also sends its discovery to the other players' addresses.
            items = str(profile / 'steam-app/steam_settings/items.json')
            if steam_items: emulated['files'][items] = steam_items
            else: emulated.setdefault('absent', []).append(items)
            # The items each player owns (gbe_fork's default inventory), from the same definitions.
            owned = str(profile / 'steam-app/steam_settings/default_items.json')
            owned_text = steamemu.default_items_text(steam_items) if steam_items and handler.get('steam_owned_items') else ''
            if owned_text: emulated['files'][owned] = owned_text
            else: emulated.setdefault('absent', []).append(owned)
            broadcast = str(profile / 'steam-app/steam_settings/custom_broadcasts.txt')
            if network: emulated['files'][broadcast] = netiso.broadcasts(network, slot)
            else: emulated.setdefault('absent', []).append(broadcast)
        others = [] if native else [other['controller'] for index, other in enumerate(players) if index != slot]
        save_mounts = profile_saves.mounts(profile_root, profile, profile_dirs)
        overrides = file_overrides.mounts(root, handler.get('file_overrides', {}))
        ini_mounts = ini_values.mounts(root, profile, handler.get('ini_values'))
        game_copy = game_overlay_dirs(profile, root, handler, overlay_backend) if overlay_backend else None
        # With a per-player copy, the handler's overlay/ folder is one more read-only layer (new files allowed).
        handler_overlay = [] if game_copy else file_overrides.overlay_mounts(root, handler.get('handler_overlay') or '')
        if api_paths:
            missing_layers = []
            if game_copy and handler.get('steam_api_allow_missing'):
                missing_layers = [Path(game_copy['upper'])]
                if handler.get('handler_overlay'): missing_layers.append(Path(handler['handler_overlay']))
            overrides += steam_api.mounts(root, Path(steam_emulator), api_paths, handler.get('steam_api_variant', 'regular'),
                                          missing_layers=missing_layers)
        overrides += eosr.mounts(root, home, eos_paths) if eos_paths else []
        overrides += galaxy_lan.mounts(root, home, galaxy) if galaxy else []
        overrides += hosts.mounts(data_dir) if host_lines else []
        overrides += playfab.mounts(network['playfab']) if network and network.get('playfab') else []
        overrides += ini_mounts
        overrides += patched
        if single: overrides.append(single)
        connectivity = [steamemu.connectivity_mount(profile, handler['steam_appid'])] if allow_internet else []
        overlay_mounts = [steamemu.overlay_mount(profile, handler['steam_appid'])] if steam_overlay else []
        build_mounts = [steamemu.build_mount(profile, handler['steam_appid'])] if steam_build_id is not None else []
        input_mounts = [steamemu.steam_input_mount(profile, Path(steam_input))] if steam_input else []
        sandbox = _bwrap(player['controller'], others, root, handler.get('game_null_paths', []),
                         [*(emulated['mounts'] if emulated else ()), *save_mounts,
                          *(netiso.binds(bool(handler.get('private_tmp'))) if network else [])],
                         shared=[p['controller'] for p in players[1:]] if native else [], workdir=instance_workdir,
                         readonly=[*([(str(client_home), str(profile / 'home/.steam'))] if share_steam else steam_launcher_blocks()), *overrides, *connectivity, *overlay_mounts, *build_mounts, *input_mounts, *handler_overlay,
                                   *(netiso.readonly(network) if network else [])],
                         hide_controller=bool(handler.get('input_map_only')), private_tmp=bool(handler.get('private_tmp')),
                         game_view=game_copy)
        # With mapping-only input, the translator stays in this player's X
        # server and opens just their assigned node. The game gets an empty
        # input directory. No grab and no nested namespace are required.
        # The sandbox starts in this player's network namespace, joined just before bwrap (netiso.enter).
        sandbox = [*mapper, *(netiso.prefix(network, slot) if network else []), *sandbox]
        # The real Steam's overlay is preloaded into everything the shortcut starts; an emulated Steam must not get it.
        # Steam gives what it starts a list of pads to ignore (every pad Steam Input drives, the Xbox 360 one included),
        # so that games use Steam's virtual pad. The sandbox already shows each game only its own pad: with that list,
        # SDL ignored it and the player could not move.
        # Steam also asks SDL to open its on-screen keyboard (steam://open/keyboard) when a game starts text input. In
        # the player's sandbox HOME there is no Steam: the URL ran `steam`, which installed a whole new client (3 GB) in
        # each profile (World of Padman). That keyboard cannot target one player's window anyway.
        unset = ['-u', 'WAYLAND_DISPLAY', '-u', 'GAMESCOPE_WAYLAND_DISPLAY',
                 *(['-u', 'SDL_VIDEODRIVER'] if handler.get('windows') else []),
                 *(['-u', 'LD_PRELOAD'] if emulated else []),
                 '-u', 'SDL_GAMECONTROLLER_IGNORE_DEVICES', '-u', 'SDL_GAMECONTROLLER_IGNORE_DEVICES_EXCEPT',
                 '-u', 'SDL_ENABLE_STEAM_SCREEN_KEYBOARD']
        # A guest of this console waits for the host's lobby, then its game starts with « +connect_lobby <id> ». Not for
        # the guests of another console (DeckLink): the host's emulator is not on their network.
        lobby_wait = (['python3', str(Path(__file__).with_name('lobby_join.py')), str(lobby_library),
                       str(int(handler['steam_appid'])), str(host_steam_id), str(LOBBY_WAIT),
                       *([] if lobby_mode == 'connect' else [lobby_mode]), '--']
                      if lobby_mode and slot > 0 and not guest_of else [])
        command = ['gamescope', '-b', '-W', str(cell['width']), '-H', str(cell['height']), '-w', str(render_w), '-h', str(render_h),
                   *(['-r', str(handler['fps_limit']), '--framerate-limit', str(handler['fps_limit'])]
                     if handler.get('fps_limit') is not None else []),
                   *image.scaler_args(scaling),
                   '--', 'env', *unset, *[f'{key}={value}' for key, value in env.items()], *sandbox, *lobby_wait, *game]
        # The first run and the prefix's installers start without waiting for a lobby.
        launch = command[:len(command) - len(game) - len(lobby_wait)]
        first_run = []
        if handler.get('first_run_args'):
            first_run = launch + game[:len(game) - len(game_args)] + arguments(handler['first_run_args'], values)
        setup = (prefix_setup.commands(handler['prefix_setup'], root, proton, launch)
                 if handler.get('prefix_setup') and handler.get('windows') else [])
        # 20/12/2026 (Ground Branch): console lines this player's game gets typed (host or guest), variables expanded.
        console = console_typer.for_slot(handler.get('console'), slot, lambda line, v=values: substitute(line, v)) if not guest_of else None
        # 29/12/2026 (Everwind): what the runner needs to join this guest to player 1's EOS lobby (eosr_control.py).
        eosr_join = (eosr_control.for_slot(handler.get('eosr_auto_join'), slot, env.get('EOSR_DISPLAY_NAME', ''),
                                           prefix / 'pfx/drive_c/users/steamuser')
                     if eos_paths and not guest_of and not native else None)
        instances.append({'slot': slot, 'name': str(player.get('name') or f'Joueur {slot + 1}')[:32], 'console': console,
                          'eosr_join': eosr_join,
                          'text_entry': text_entry,
                          'controller': player['controller']['event'], 'controller_name': player['controller'].get('name', ''),
                          'cell': cell, 'render': [render_w, render_h],
                          'image': {'resolution': resolution, 'scaling': scaling,
                                    'log': image.log_line(slot, (render_w, render_h), cell, resolution, scaling)},
                          'profile': str(profile),
                          'profile_game_root': str(profile_root), 'profile_dirs': profile_dirs,
                          'file_overrides': handler.get('file_overrides', {}),
                          'ini_values': {'root': str(root), 'values': handler.get('ini_values') or {}, 'mounts': ini_mounts} if ini_mounts else None,
                          'steam_internet_appid': handler['steam_appid'] if allow_internet else None,
                          'steam_overlay_appid': handler['steam_appid'] if steam_overlay else None,
                          'steam_build': {'appid': handler['steam_appid'], 'build_id': steam_build_id} if steam_build_id is not None else None,
                          'steam_input': steam_input,
                          'profile_workdir': handler.get('profile_workdir'),
                          'profile_config_append': handler.get('profile_config_append', {}),
                          # 12/12/2026: $SERVER_HOST and $SERVER_PORT too (Descent's DOSBox guest config wrote 10.77.0.11 by hand).
                          'proton_defaults': {name: substitute(text, {'PROFILE': values['PROFILE'], 'INSTANCENUM': slot + 1, 'WIDTH': render_w, 'HEIGHT': render_h,
                                                                      'SERVER_HOST': instance_host, 'SERVER_PORT': server_port})
                                              for name, text in handler.get('proton_defaults', {}).items()},
                          'game_overlay': game_copy,
                          'windata_dirs': list(handler.get('windata_dirs') or []) if handler.get('windows') else [],
                          'profile_copies': [(source, str(profile / 'home' if kind == 'home' else prefix / 'pfx/drive_c/users/steamuser'))
                                             for kind, source in sorted((handler.get('profile_copy_dirs') or {}).items())],
                          'profile_defaults': {name: substitute(text, {'PROFILE': values['PROFILE'], 'WIDTH': render_w, 'HEIGHT': render_h})
                                               for name, text in handler.get('profile_defaults', {}).items()},
                          'dirs': [str(profile / 'home/.config'), str(profile / 'home/.local/share'), str(prefix) if handler.get('windows') else '',
                                   *(emulated['dirs'] if emulated else [])],
                          'files': emulated['files'] if emulated else {}, 'links': emulated['links'] if emulated else {},
                          'absent_files': emulated.get('absent', []) if emulated else [],
                          'initial_files': emulated['initial_files'] if emulated else {},
                          'steam_language': emulated.get('language', '') if emulated else '',
                          'prefix': str(prefix), 'prefix_seed': prefix_seed,
                          'copies': emulated['copies'] if emulated else {}, 'steam_emulator': bool(emulated), 'windows': bool(handler.get('windows')),
                          **({'directplay_exit_exe': exe.name} if handler.get('directplay_exit') and not share_steam else {}),
                          'waits_for_host_lobby': bool(lobby_wait),
                          'first_run': first_run, 'first_run_marker': str(profile / f".splitdeck-first-run-{handler.get('id', '')}") if first_run else '',
                          'prefix_setup': setup, 'prefix_setup_marker': str(profile / prefix_setup.marker_name(handler.get('id', ''), handler['prefix_setup'])) if setup else '',
                          'command': command})
        # ---- 12/12/2026: old games. A default naming the session's server changes with the session (another subnet, a
        # DeckLink join): written again each time. Components SplitDeck puts in the prefix (DirectPlay), and the
        # edition's files for the player's HOME (Soldier of Fortune Gold's CD key).
        refreshed = sorted(name for name, text in handler.get('proton_defaults', {}).items()
                           if re.search(r'\$SERVER_(?:HOST|PORT)(?![A-Z0-9_])', text))
        refreshed = sorted({*refreshed, *(handler.get('proton_defaults_readonly') or [])})
        if refreshed: instances[-1]['proton_defaults_refresh'] = refreshed
        if handler.get('proton_defaults_readonly'):
            instances[-1]['proton_defaults_readonly'] = list(handler['proton_defaults_readonly'])
        if galaxy:
            # Rewritten each session (the server's address changes with the session) and left read-only.
            own = galaxy_lan.player_files(galaxy_sdk, galaxy_game, instances[-1]['name'],
                                          galaxy_lan.player_id(values['PROFILE'], galaxy_machine), server_host)
            instances[-1]['proton_defaults'] = {**instances[-1]['proton_defaults'], **own}
            for key in ('proton_defaults_refresh', 'proton_defaults_readonly'):
                instances[-1][key] = sorted({*instances[-1].get(key, []), *own})
        if handler.get('prefix_components') and handler.get('windows'):
            instances[-1]['prefix_components'] = {
                'names': list(handler['prefix_components']), 'source': str(prefix_components.files_dir(home)),
                'marker': str(prefix / prefix_components.marker_name(handler['prefix_components'])),
                **({'d3dx9_source': str(prefix_components.d3dx9_dir(home))}
                   if prefix_components.d3dx9_names(handler['prefix_components']) else {}),
                **prefix_components.commands(proton, launch)}
        if handler.get('registry') and handler.get('windows'):
            # 13/12/2026: the installer's registry values (Earth 2160 GOG), $GAMEDIR as the game folder's Windows path.
            instances[-1]['registry'] = {'entries': registry.expand(handler['registry'], root),
                                         **registry.commands(proton, launch)}
        if handler.get('profile_seed'):
            instances[-1]['profile_seed'] = {'root': str(root), 'home': str(profile / 'home'), 'entries': dict(handler['profile_seed'])}
        # ---- end of the 12/12/2026 block
    server, server_files, server_cwd = [], {}, ''
    if handler.get('server') and not guest_of:
        # $STEAM_EMULATOR and $SERVERHOME let a server load the emulator's Steam API too (Killing Floor's server crashed on the
        # first client's Steam login with its own library and no Steam).
        server_home = data_dir / 'server-home'
        server = arguments(handler['server'], {'GAMEDIR': str(root), 'HANDLERDIR': handler.get('folder', ''), 'SPLITDECKDIR': SPLITDECK_DIR, 'INSTANCECOUNT': count,
                                               'STEAM_EMULATOR': steam_emulator or '', 'SERVERHOME': str(server_home), 'PROTON': proton or ''})
        if goldberg and steam_emulator and '$STEAM_EMULATOR' in handler['server']:
            server_files[str(server_home / 'steam-app/steam_appid.txt')] = f"{int(handler['steam_appid'])}\n"
            listed = listed_interfaces
            if listed: server_files[str(server_home / 'steam-app/steam_settings/steam_interfaces.txt')] = listed
    if photon_server:
        server, server_cwd = photon.server_command(home), str(photon_dir)
    if galaxy and not guest_of:
        server_cwd = str(data_dir / galaxy_lan.SESSION_DIR)
        server = galaxy_lan.server_command(home, galaxy_sdk, proton)
        server_files.update(galaxy_lan.server_files(Path(server_cwd), galaxy_sdk))
    return {'schema': SCHEMA, 'created': now if now is not None else time.time(), 'game': handler['name'], 'handler': handler.get('id', ''),
            'layout': layout, 'screen': [width, height], 'game_root': str(root), 'pause': handler.get('pause_between_starts', 0.5),
            # 30/12/2026: each player's controller nodes and identity, so that the Steam shortcut, which replays this
            # plan later, finds the pads again after a restart or a re-plug (runner.resolve_controllers).
            'controllers': [devices.identity(player['controller']) for player in players],
            'server': server, 'server_files': server_files, 'server_cwd': server_cwd, 'photon_server': photon_server, 'instances': instances, 'data_dir': str(data_dir), 'players': count, 'native_split': native,
            # What DeckLink may offer a friend: the port of the server this session starts, or the server it joined.
            'lan': {'protocol': join['protocol'], 'port': join['port'], 'steam_appid': handler.get('steam_appid') or 0} if join and (server or (handler.get('host_args') and not guest_of)) else None,
            'guest_of': {'address': guest_of['address'], 'port': int(guest_of['port'])} if guest_of else None,
            'auto': {'candidate': str(auto.get('candidate') or '')[:160]} if auto else None,
            'network': network,
            # 23/12/2026: text copied in one player's display offered in the others' (clipboard_relay.py).
            # 27/12/2026: only for a handler that asks for it (splitdeck_share_clipboard).
            'share_clipboard': handler.get('share_clipboard') is True,
            'notices': notices}


def write(plan: dict, data_dir: Path) -> Path:
    data_dir.mkdir(parents=True, exist_ok=True)
    target = data_dir / 'session-plan.json'
    temporary = data_dir / '.session-plan.json.tmp'
    temporary.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding='utf-8')
    os.chmod(temporary, 0o600)
    os.replace(temporary, target)
    return target
