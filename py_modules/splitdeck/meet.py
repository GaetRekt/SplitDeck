"""Host and join on the command line, per engine, for the automatic profile (10 December 2026).

Some games start fine with the automatic setup, but the players never meet: their multiplayer menus do not answer the
pads (DirectInput menus of SWAT 4 or S.T.A.L.K.E.R.), or the guest's list stays empty. Several engines can host and join a
game from their command line, as the shipped Source and idTech handlers already do (``splitdeck_host_args`` for player 1,
``$SERVER`` for the others). ``detect`` recognises those engines from file names only and returns what a candidate needs:

- **X-Ray** (S.T.A.L.K.E.R.: Shadow of Chernobyl, Clear Sky, Call of Pripyat): ``fsgame.ltx`` and ``bin/xrEngine.exe`` (or
  ``bin/XR_3DA.exe``). Player 1 runs ``-start server(map/mode/...) client(localhost/...)``, the others
  ``-start client(<address>/port=5445/name=...)``. The engine itself is started, not the launcher (``Stalker-COP.exe``
  returned at once on the test machine), with ``-r2`` (the default renderer was refused there).
- **SWAT 4** (Unreal Engine 2.5): ``Content/System/Swat4.exe`` or ``ContentExpansion/System/Swat4X.exe``. Unreal 2 opens a
  listen server from a map URL (``SP-FairfaxResidence?listen``) and joins from an address URL (``<address>:10480``);
  ``SwatGUIState.ini`` gets the co-op LAN mode and ``Swat4.ini`` a window, for the session only (``splitdeck_ini_values``).
- **Source**: ``<mod>/gameinfo.txt``, maps in ``<mod>/maps``, the game beside it. ``+sv_lan 1 +map <map>`` for player 1,
  ``+connect`` for the others through the console's LAN address (Source keeps 127.0.0.1 for itself), as the shipped
  Counter-Strike: Source and Insurgency handlers do.

Nothing is executed or written; only names and two small text files are read. A recipe here is a hypothesis until a
session confirms it: the candidates built from it come before the plain LAN one, which stays as the fallback."""
from __future__ import annotations

import re
from pathlib import PurePosixPath

XRAY_PORT = 5445        # X-Ray's server port (portsv), UDP
SWAT_PORT = 10480       # SWAT 4's join port, UDP
SOURCE_PORT = 27015     # Source's server port, UDP
SWAT_MAP = 'SP-FairfaxResidence'   # first co-op mission, in both SWAT 4 and The Stetchkov Syndicate
# Maps a Source game's host opens first when it has them; otherwise the first map that is not a menu background.
SOURCE_MAPS = ('de_dust2', 'cs_office', 'gm_construct', 'dm_lockdown', 'ctf_2fort', 'cp_dustbowl', 'dod_anzio',
               'embassy_coop', 'c1m1_hotel', 'c5m1_waterfront', 'l4d_hospital01_apartment')
SOURCE_SKIP = re.compile(r'^(background|credits|test|devtest|sdk_|intro|menu|tutorial|training|ep\d_|d\d_)', re.I)
XRAY_ENGINES = ('bin/xrengine.exe', 'bin/xr_3da.exe')
SMALL = 65536


def _lower(files: list[str]) -> dict[str, str]:
    return {path.casefold(): path for path in files}


def _folder(path: str) -> str:
    parent = str(PurePosixPath(path).parent)
    return '' if parent == '.' else parent


def _join(folder: str, name: str) -> str:
    return f'{folder}/{name}' if folder else name


def _read(root, relative: str) -> str:
    try:
        path = root / relative
        if path.is_symlink() or not path.is_file() or path.stat().st_size > SMALL: return ''
        return path.read_bytes().decode('utf-8', 'replace')
    except OSError:
        return ''


def _xray(root, exe_rel: str, files: list[str]) -> dict | None:
    lower = _lower(files)
    for ltx in sorted((path for path in lower if PurePosixPath(path).name == 'fsgame.ltx'), key=lambda path: path.count('/')):
        folder = _folder(ltx)
        engine = next((lower[_join(folder, name)] for name in XRAY_ENGINES if _join(folder, name) in lower), '')
        if not engine: continue
        soc = engine.casefold().endswith('xr_3da.exe')
        # Call of Pripyat ships a DirectX 11 renderer; Clear Sky's maps and modes are the same.
        cop = _join(folder, 'bin/xrrender_r4.dll') in lower or any('stalker-cop' in path for path in lower)
        location, mode = ('testers_mp_factory', 'deathmatch') if soc else ('mp_pool', 'dm')
        common = '-nointro -r2'
        reasons = [f'X-Ray ({"Shadow of Chernobyl" if soc else "Call of Pripyat" if cop else "Clear Sky"}) : '
                   f'{PurePosixPath(engine).name} lancé directement ; le joueur 1 héberge {location} '
                   f'({mode}) par -start server(…), les autres s’y connectent par -start client(…)']
        out = {'engine': 'xray', 'exec': engine, 'workdir': folder or '.',
               'host_args': f'{common} -start server({location}/{mode}/public=0/maxplayers=4/hname=SplitDeck/portsv={XRAY_PORT}) '
                            'client(localhost/name=$PROFILE)',
               'args': f'{common} -start client($SERVER_HOST/port=$SERVER_PORT/name=$PROFILE)',
               'join': {'protocol': 'udp', 'port': XRAY_PORT}, 'join_lan': False, 'isolated': True, 'pause': 40,
               'reasons': reasons}
        # Where the players' settings and saves go: « $app_data_root$ = …|$fs_root$|_appdata_\ » keeps them in the game
        # folder (GOG), shared by both players unless each gets a copy.
        match = re.search(r'^\s*\$app_data_root\$\s*=\s*[^|]*\|[^|]*\|\s*\$fs_root\$\s*\|\s*([^\r\n|]+?)\s*$',
                          _read(root, lower[ltx]), re.M)
        if match:
            data = match.group(1).replace('\\', '/').strip('/')
            relative = _join(folder, data)
            prefix = relative.casefold() + '/'
            sample = next((lower[path] for path in sorted(lower) if path.startswith(prefix)), '')
            if re.fullmatch(r'[A-Za-z0-9_. \-]{1,64}', data) and sample:
                out['profile_dirs'] = [sample[:len(relative)]]
                reasons.append(f'réglages et sauvegardes du jeu ({data}) copiés pour chaque joueur')
        return out
    return None


def _swat4(root, exe_rel: str, files: list[str]) -> dict | None:
    lower = _lower(files)
    wanted = [path for path in lower if re.search(r'(^|/)content(expansion)?/system/swat4x?\.exe$', path)]
    if not wanted: return None
    chosen = exe_rel.casefold() if exe_rel.casefold() in wanted else sorted(wanted, key=lambda path: ('expansion' in path, path))[0]
    exe = lower[chosen]
    system = _folder(exe)
    stem = PurePosixPath(exe).stem
    ini = {}
    engine_ini = lower.get(_join(system, stem + '.ini').casefold())
    if engine_ini:
        ini[engine_ini] = {'WinDrv.WindowsClient': {'StartupFullscreen': 'False', 'WindowedViewportX': '1280',
                                                    'WindowedViewportY': '800'}}
    state = lower.get(_join(system, 'SwatGUIState.ini').casefold())
    if state:
        ini[state] = {'SwatGame.ServerSettings': {'GameType': 'MPM_COOP', 'bLAN': 'True', 'MaxPlayers': '4'}}
    if not ini: return None   # without its INI files this is not a playable SWAT 4 folder
    reasons = [f'SWAT 4 (Unreal Engine 2.5) : le joueur 1 ouvre la mission coopérative {SWAT_MAP} en serveur '
               f'(URL « ?listen »), les autres s’y connectent par adresse (URL « $SERVER »)']
    if state: reasons.append('SwatGUIState.ini : mode coopération en LAN pour la session')
    return {'engine': 'swat4', 'exec': exe, 'workdir': system or '.', 'host_args': f'{SWAT_MAP}?listen', 'args': '$SERVER',
            'join': {'protocol': 'udp', 'port': SWAT_PORT}, 'join_lan': False, 'isolated': True, 'pause': 30,
            'ini_values': ini, 'reasons': reasons}


def _source(root, exe_rel: str, files: list[str]) -> dict | None:
    lower = _lower(files)
    folder = _folder(exe_rel.casefold())
    for info in sorted(path for path in lower if PurePosixPath(path).name == 'gameinfo.txt'):
        mod_dir = _folder(info)
        if _folder(mod_dir) != folder or not mod_dir: continue
        mod = PurePosixPath(lower[info]).parent.name
        maps = sorted(PurePosixPath(path).stem for path in lower if _folder(path) == _join(mod_dir, 'maps') and path.endswith('.bsp'))
        if not maps: continue
        location = next((name for name in SOURCE_MAPS if name in maps), '') or next((name for name in maps if not SOURCE_SKIP.match(name)), '')
        if not location: continue
        common = f'-game {PurePosixPath(lower[info]).parent.name} -windowed -noborder -w $WIDTH -h $HEIGHT -novid +name $PROFILE'
        return {'engine': 'source', 'exec': lower[exe_rel.casefold()] if exe_rel.casefold() in lower else exe_rel,
                'workdir': folder or '.', 'host_args': f'{common} +sv_lan 1 +maxplayers 4 +map {location}',
                'args': f'{common} +connect $SERVER', 'join': {'protocol': 'udp', 'port': SOURCE_PORT}, 'join_lan': True,
                'isolated': False, 'pause': 45,
                'reasons': [f'Source ({mod}) : le joueur 1 héberge {location} (+sv_lan 1 +map), les autres s’y connectent '
                            'par +connect sur l’adresse de la console']}
    return None


GZDOOM_PORT = 5029      # GZDoom's default network port (-port), UDP


def _gzdoom(root, exe_rel: str, files: list[str]) -> dict | None:
    """28/12/2026, REKKR: Sunken Land (GOG): a game shipped on GZDoom (``gzdoom.pk3`` beside its executable, which loads
    the game's own IWAD by itself). GZDoom's peer-to-peer netcode starts from its command line: player 1 waits with
    ``-host <players>``, the others ``-join <address:port>``; the game starts once everyone is in (co-op, as no
    ``-deathmatch`` is given). Each player in a network of their own, so that both instances keep port 5029."""
    lower = _lower(files)
    folder = _folder(exe_rel.casefold())
    if _join(folder, 'gzdoom.pk3') not in lower: return None
    exe = lower.get(exe_rel.casefold(), exe_rel)
    common = '-width $WIDTH -height $HEIGHT +vid_fullscreen 0 +fullscreen 0 +name $PROFILE'
    return {'engine': 'gzdoom', 'exec': exe, 'workdir': _folder(exe) or '.',
            'host_args': f'{common} -host $INSTANCECOUNT -port {GZDOOM_PORT}', 'args': f'{common} -join $SERVER',
            'join': {'protocol': 'udp', 'port': GZDOOM_PORT}, 'join_lan': False, 'isolated': True, 'pause': 15,
            'reasons': ['GZDoom (gzdoom.pk3) : le joueur 1 attend les autres avec « -host », les autres le rejoignent par '
                        '« -join » sur son adresse ; la partie coopérative démarre quand tous sont là']}


def detect(root, exe_rel: str, files: list[str]) -> dict:
    """The command-line host and join recipe of the game's engine, or ``{}``."""
    for finder in (_xray, _swat4, _source, _gzdoom):
        found = finder(root, exe_rel, files)
        if found: return found
    return {}


def apply(handler: dict, recipe: dict) -> dict:
    """``handler`` hosting and joining by the recipe's command lines."""
    out = dict(handler, exec=recipe['exec'], splitdeck_workdir=recipe['workdir'], args=recipe['args'],
               splitdeck_host_args=recipe['host_args'], splitdeck_join=dict(recipe['join']),
               pause_between_starts=max(int(handler.get('pause_between_starts') or 0), int(recipe['pause'])))
    if recipe.get('join_lan'): out['splitdeck_join_lan'] = True
    if recipe.get('isolated'): out['splitdeck_isolated_network'] = True
    if recipe.get('ini_values'): out['splitdeck_ini_values'] = {path: {section: dict(keys) for section, keys in sections.items()}
                                                                for path, sections in recipe['ini_values'].items()}
    if recipe.get('profile_dirs'): out['splitdeck_profile_dirs'] = list(recipe['profile_dirs'])
    # A launch dialog found in the launcher's resources does not concern the engine started directly.
    if recipe['exec'] != handler.get('exec'):
        for key in ('splitdeck_launch_dialog', 'splitdeck_unity_dialog', 'splitdeck_keep_window'): out.pop(key, None)
    return out
