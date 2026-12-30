"""Game handlers: how to run one game several times side by side.

The format is PartyDeck's ``handler.json`` (spec 3) so that existing handlers can be reused, read from the player's
handlers (``~/.local/share/splitdeck/handlers``), then SplitDeck's own, then PartyDeck's
(``~/.local/share/partydeck/handlers``). SplitDeck extends it with optional ``splitdeck_*`` fields (and ``max_players``),
which PartyDeck ignores; ``parse`` below validates every field it reads, and unknown fields are ignored.

Every field, its default, its effect and its errors: docs/HANDLERS.md (French) and docs/HANDLERS.en.md (English)."""
from __future__ import annotations

import json
import math
import pickle
import threading
import re
import shlex
from pathlib import Path

from . import profile_saves, file_overrides, steam_api, prefix_setup, steamemu, community, eosr, photon, netiso, ini_values, hosts, byte_patches, galaxy_lan
from . import unity_dialog as dialogs
from . import prefix_components, profile_seed  # 12/12/2026: old games (DirectPlay, Soldier of Fortune Gold's CD key)
from . import registry  # 13/12/2026: an installer's registry values (Earth 2160 GOG)
from . import playfab  # 13/12/2026: local PlayFab in the players' network
from . import console_typer  # 20/12/2026: console lines typed in the game (Ground Branch)
from . import eosr_control  # 29/12/2026: guests join player 1's lobby through EOS Reimagined's control broker (Everwind)
from .input_mapper import PROFILES as INPUT_PROFILES

SPEC_MAX = 3
FIELDS_STR = ('name', 'author', 'version', 'info', 'path_gameroot', 'runtime', 'exec', 'args', 'env')
NATIVE_ENGINES = {
    'chocolate-heretic': (Path('/usr/games/chocolate-heretic'), Path('/usr/bin/chocolate-heretic')),
    'chocolate-hexen': (Path('/usr/games/chocolate-hexen'), Path('/usr/bin/chocolate-hexen')),
}


# Notes are shown in full under the game in the panel; the longest bundled note is about 1,400 characters.
NOTES_MAX = 1600
# Automatic profiles (autoprofile.py): the fixed size they used to write, and the ceiling they render under since 0.3.316.
LEGACY_AUTO_RENDER = [1280, 800]
AUTO_RENDER_MAX = [1920, 1080]

def _clean(value, limit=400) -> str:
    return str(value if value is not None else '').replace('\0', '')[:limit]


def _number(raw: dict, key: str, default, integer=True):
    value = raw.get(key)
    if value is None: return default
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f'{key} : nombre attendu')
    try:
        number = float(value)
        if not math.isfinite(number) or (integer and not number.is_integer()): raise ValueError()
        return int(number) if integer else number
    except (ValueError, OverflowError):
        raise ValueError(f'{key} : nombre invalide') from None


def parse(raw: dict, folder: Path) -> dict:
    """A validated handler, or ValueError with the reason."""
    if not isinstance(raw, dict): raise ValueError('handler.json n’est pas un objet')
    spec = _number(raw, 'spec_ver', 0)
    if spec > SPEC_MAX: raise ValueError(f'Spec {spec} non prise en charge')
    out = {key: _clean(raw.get(key)) for key in FIELDS_STR}
    if not out['name']: raise ValueError('Nom manquant')
    if not out['exec']: raise ValueError('Exécutable manquant')
    if Path(out['exec']).is_absolute() or '..' in Path(out['exec']).parts: raise ValueError('Chemin d’exécutable invalide')
    gamedeck_executable = raw.get('splitdeck_gamedeck_executable', '')
    if gamedeck_executable != '':
        if (not isinstance(gamedeck_executable, str) or len(gamedeck_executable) > 400
                or any(part in ('', '.', '..') for part in gamedeck_executable.split('/'))
                or any(char in gamedeck_executable for char in ('\0', '\\', ':'))):
            raise ValueError('Chemin d’exécutable relatif invalide')
        out['gamedeck_executable'] = gamedeck_executable
    if out['runtime'] not in ('', 'scout', 'soldier', 'sniper', 'steamrt4'): raise ValueError('Runtime inconnu')
    native_engine = raw.get('splitdeck_native_engine', '')
    if not isinstance(native_engine, str) or (native_engine and native_engine not in NATIVE_ENGINES):
        raise ValueError('Moteur natif inconnu')
    if native_engine and (out['runtime'] or raw.get('use_goldberg') or raw.get('splitdeck_community_launcher')
                          or out['exec'].lower().endswith(('.exe', '.bat', '.cmd', '.jar'))):
        raise ValueError('Moteur natif réservé à un jeu Linux sans runtime externe')
    java_heap = raw.get('splitdeck_java_heap_mb')
    if java_heap is not None:
        if type(java_heap) is not int or not 256 <= java_heap <= 8192:
            raise ValueError('Mémoire Java invalide : entier entre 256 et 8192 Mo attendu')
        if not out['exec'].lower().endswith('.jar') or out['runtime']:
            raise ValueError('Lancement Java réservé à un fichier JAR natif')
    workdir = raw.get('splitdeck_workdir', '.')
    if workdir is None or workdir == '': workdir = '.'
    if not isinstance(workdir, str) or len(workdir) > 400 or '\0' in workdir or '\\' in workdir or Path(workdir).is_absolute() or '..' in Path(workdir).parts:
        raise ValueError('Dossier de travail relatif invalide')
    profile_workdir = raw.get('splitdeck_profile_workdir')
    if profile_workdir is not None:
        profile_workdir = profile_saves.relatives(profile_workdir)
        if workdir != '.':
            raise ValueError('Dossier de travail du profil incompatible avec splitdeck_workdir')
    proton_defaults = profile_saves.defaults(raw.get('splitdeck_proton_defaults', {}))
    # 13/12/2026, Abiotic Factor (UE5): the game deletes an Engine.ini it did not write; these defaults are rewritten
    # each session and left read-only, which the engine keeps (it only reads them).
    proton_readonly = raw.get('splitdeck_proton_defaults_readonly', [])
    if (not isinstance(proton_readonly, list) or len(proton_readonly) > 8
            or any(not isinstance(name, str) or name not in proton_defaults for name in proton_readonly)):
        raise ValueError('splitdeck_proton_defaults_readonly : noms de splitdeck_proton_defaults attendus')
    overrides = file_overrides.parse(raw.get('splitdeck_file_overrides', {}))
    if overrides and (raw.get('splitdeck_profile_dirs') or profile_workdir is not None):
        raise ValueError('Substitutions de fichiers incompatibles avec les copies de dossiers du profil')
    # Keys of a game INI changed for the session (PEAK.ini « [Photon] OfflineMode », 9 December 2026): one mount per file.
    ini = ini_values.parse(raw.get('splitdeck_ini_values'))
    if ini and (set(ini) & (set(overrides) | set(overrides.values())) or raw.get('splitdeck_profile_dirs')
                or profile_workdir is not None):
        raise ValueError('splitdeck_ini_values : sans substitution du même fichier ni copies de dossiers du profil')
    # 25/12/2026, Knockout Party: a few bytes of a game file changed for the session, from a pinned edition only.
    patched = byte_patches.parse(raw.get('splitdeck_byte_patches'))
    if patched and set(patched) & (set(overrides) | set(overrides.values()) | set(ini)):
        raise ValueError('splitdeck_byte_patches : sans autre substitution du même fichier')
    if proton_defaults and not out['exec'].lower().endswith(('.exe', '.bat', '.cmd')):
        raise ValueError('Réglages Proton réservés aux exécutables Windows')
    keep_window = raw.get('splitdeck_keep_window', False)
    if not isinstance(keep_window, bool): raise ValueError('splitdeck_keep_window doit être un booléen')
    # 23/12/2026 (Pizza House Simulator): the players' clipboards shared during the session. 27/12/2026: only when the
    # handler asks for it (a game whose guest pastes the host's code); off by default.
    share_clipboard = raw.get('splitdeck_share_clipboard', False)
    if type(share_clipboard) is not bool:
        raise ValueError('splitdeck_share_clipboard doit être un booléen')
    # 27/12/2026 (School Labyrinth): text typed with the controller (pad_text_entry.py), on unless the game conflicts.
    text_entry = raw.get('splitdeck_text_entry', True)
    if type(text_entry) is not bool:
        raise ValueError('splitdeck_text_entry doit être un booléen')
    # 30/12/2026 (Veloren, console report): a game whose menus need a real mouse says so on the page before « Lancer ».
    needs_mouse = raw.get('splitdeck_needs_mouse', False)
    if type(needs_mouse) is not bool:
        raise ValueError('splitdeck_needs_mouse doit être un booléen')
    # 27/12/2026 (The Anomaly Project, Hospital 666): the translated pointer recentred at the display edge in mouse look.
    look_recenter = raw.get('splitdeck_look_recenter', True)
    if type(look_recenter) is not bool:
        raise ValueError('splitdeck_look_recenter doit être un booléen')
    gamescope_stretch = raw.get('splitdeck_gamescope_stretch', False)
    if type(gamescope_stretch) is not bool:
        raise ValueError('splitdeck_gamescope_stretch doit être un booléen')
    input_map = raw.get('splitdeck_input_map', '')
    if not isinstance(input_map, str) or (input_map and input_map not in INPUT_PROFILES):
        raise ValueError('Conversion manette inconnue')
    if input_map and raw.get('splitdeck_native_split') is True:
        raise ValueError('Conversion manette incompatible avec le mode natif')
    input_map_only = raw.get('splitdeck_input_map_only', False)
    if type(input_map_only) is not bool or (input_map_only and not input_map):
        raise ValueError('splitdeck_input_map_only nécessite une conversion manette et un booléen')
    steam_build_id = steamemu.validate_build_id(raw.get('splitdeck_steam_build_id'))
    if steam_build_id is not None and not raw.get('use_goldberg'):
        raise ValueError('Build Steam réservé à un jeu avec émulateur Steam')
    # Proton's anti-cheat runtimes (anticheat.py): 'auto' follows the game's Linux modules.
    anticheat_runtime = raw.get('splitdeck_anticheat_runtime', 'auto')
    if anticheat_runtime not in ('auto', 'eac', 'battleye', 'off'):
        raise ValueError('splitdeck_anticheat_runtime : auto, eac, battleye ou off')
    share_steam = raw.get('splitdeck_share_steam_client', False)
    steam_allow_internet = raw.get('splitdeck_steam_allow_internet', False)
    steam_overlay = raw.get('splitdeck_steam_overlay', False)
    steam_input = raw.get('splitdeck_steam_input', False)
    if type(steam_input) is not bool:
        raise ValueError('splitdeck_steam_input doit être un booléen')
    if type(steam_overlay) is not bool:
        raise ValueError('splitdeck_steam_overlay doit être un booléen')
    if steam_overlay and (not raw.get('use_goldberg') or not out['exec'].lower().endswith(('.exe', '.bat', '.cmd'))):
        raise ValueError('Overlay local réservé à un jeu Windows avec émulateur Steam')
    if type(steam_allow_internet) is not bool:
        raise ValueError('splitdeck_steam_allow_internet doit être un booléen')
    if steam_allow_internet and (not raw.get('use_goldberg') or not out['exec'].lower().endswith(('.exe', '.bat', '.cmd'))):
        raise ValueError('Accès réseau étendu réservé à un jeu Windows avec émulateur Steam')
    # PartyDeck (partydeck/partydeck, handler.rs, 06/12/2026): fields SplitDeck now honours.
    ps_xinput = raw.get('ps_xinput', True)
    if type(ps_xinput) is not bool: raise ValueError('ps_xinput doit être un booléen')
    sdl2_override = raw.get('sdl2_override', 'No')
    if sdl2_override not in ('No', 'Srt', 'Sys'): raise ValueError('sdl2_override : No, Srt ou Sys attendu')
    private_tmp = raw.get('splitdeck_private_tmp', False)
    if type(private_tmp) is not bool: raise ValueError('splitdeck_private_tmp doit être un booléen')
    windata_dirs = raw.get('splitdeck_windata_dirs', [])
    if (not isinstance(windata_dirs, list) or len(windata_dirs) > 8
            or any(not isinstance(item, str) or not item or len(item) > 200 or '\0' in item or ':' in item
                   or item.startswith(('/', '\\')) or any(part in ('', '.', '..') for part in item.replace('\\', '/').split('/'))
                   for item in windata_dirs)):
        raise ValueError('splitdeck_windata_dirs : huit chemins relatifs maximum attendus')
    copy_dirs = {kind: str(folder / f'profile_copy_{kind}') for kind in ('home', 'windata')
                 if (folder / f'profile_copy_{kind}').is_dir() and not (folder / f'profile_copy_{kind}').is_symlink()}
    if 'windata' in copy_dirs and not out['exec'].lower().endswith(('.exe', '.bat', '.cmd')):
        copy_dirs.pop('windata')
    game_copy = raw.get('splitdeck_game_overlay', False)
    # true: fuse-overlayfs when installed, else the kernel's overlayfs mounted by bubblewrap (game_overlay.backend).
    if type(game_copy) is not bool and game_copy not in ('fuse', 'kernel'):
        raise ValueError('splitdeck_game_overlay : true, false, "fuse" ou "kernel" attendu')
    overlay_dir = folder / 'overlay'
    game_overlay = str(overlay_dir) if overlay_dir.is_dir() and not overlay_dir.is_symlink() else ''
    # Automatic join: each guest's emulator accepts invitations on its own, for games whose only way in is
    # a Steam friend's invitation.
    auto_accept = raw.get('splitdeck_steam_auto_accept_invite', False)
    if type(auto_accept) is not bool:
        raise ValueError('splitdeck_steam_auto_accept_invite doit être un booléen')
    if auto_accept and not raw.get('use_goldberg'):
        raise ValueError('Acceptation automatique des invitations réservée à un jeu avec émulateur Steam')
    # The host's emulator sends the lobby invitation itself when the game opens Steam's invite dialog (gbe_fork,
    # steam_settings/auto_send_invite.txt, 9 December 2026): for games whose only join path is an overlay invitation.
    auto_send = raw.get('splitdeck_steam_auto_send_invite', False)
    if type(auto_send) is not bool:
        raise ValueError('splitdeck_steam_auto_send_invite doit être un booléen')
    if auto_send and not raw.get('use_goldberg'):
        raise ValueError('Envoi automatique des invitations réservé à un jeu avec émulateur Steam')
    # Each guest's game starts once the host's emulator announces a lobby, with « +connect_lobby <id> » (lobby_join.py,
    # 9 December 2026): the lobby is joined without overlay nor invitation, for games that read that argument.
    join_lobby = raw.get('splitdeck_steam_join_lobby', False)
    if type(join_lobby) is not bool:
        raise ValueError('splitdeck_steam_join_lobby doit être un booléen')
    if join_lobby and not raw.get('use_goldberg'):
        raise ValueError('Jonction au salon Steam de l’hôte réservée à un jeu avec émulateur Steam')
    if join_lobby and raw.get('splitdeck_native_split') is True:
        raise ValueError('Jonction au salon Steam de l’hôte incompatible avec le mode natif')
    # Games that join a friend only from Steam's friend list (Burglin' Gnomes, 12 December 2026): once the guest's game
    # runs, SplitDeck hands its emulator the host's lobby invitation, which gbe_fork turns into GameLobbyJoinRequested_t.
    lobby_invite = raw.get('splitdeck_steam_lobby_invite', False)
    if type(lobby_invite) is not bool:
        raise ValueError('splitdeck_steam_lobby_invite doit être un booléen')
    if lobby_invite and not raw.get('use_goldberg'):
        raise ValueError('Invitation au salon Steam de l’hôte réservée à un jeu avec émulateur Steam')
    if lobby_invite and raw.get('splitdeck_native_split') is True:
        raise ValueError('Invitation au salon Steam de l’hôte incompatible avec le mode natif')
    # When the invitation goes out, in seconds after the guest's emulator started (lobby_join.INVITE_AFTER: 15). A game
    # whose intro or first-run screens last longer throws it away (Happy's Humble Burger Cult, 12 December 2026:
    # « OnLobbyEnterSuccess » NullReferenceException during the intro): a later single send.
    invite_after = raw.get('splitdeck_steam_lobby_invite_after')
    if invite_after is not None and (type(invite_after) is not int or not 5 <= invite_after <= 300 or not lobby_invite):
        raise ValueError('splitdeck_steam_lobby_invite_after : de 5 à 300 secondes, avec splitdeck_steam_lobby_invite')
    # gbe_fork's legacy 24-byte auth ticket (configs.main.ini ``new_app_ticket=0``, 13 December 2026, Element TD 2): the
    # modern ticket needs a 170-byte buffer, a smaller one gets no ticket and the host refuses the guest.
    # 26/12/2026 (Dice Kingdoms OF): each player owns one of every item of splitdeck_steam_items (gbe_fork's
    # default_items.json); the game unlocks its civilizations from owned items and froze on « Create » without them.
    owned_items = raw.get('splitdeck_steam_owned_items', False)
    if type(owned_items) is not bool:
        raise ValueError('splitdeck_steam_owned_items doit être un booléen')
    if owned_items and not raw.get('splitdeck_steam_items'):
        raise ValueError('splitdeck_steam_owned_items exige splitdeck_steam_items')
    legacy_ticket = raw.get('splitdeck_steam_legacy_ticket', False)
    if type(legacy_ticket) is not bool:
        raise ValueError('splitdeck_steam_legacy_ticket doit être un booléen')
    if legacy_ticket and not raw.get('use_goldberg'):
        raise ValueError('Ticket Steam à l’ancien format réservé à un jeu avec émulateur Steam')
    # 27/12/2026 (Dungeon Done OF): gbe_fork refuses a stat it has no definition for; a game that keeps its player data
    # in Steam stats (registration, appearance, gold) then reads zero back and loops. allow_unknown_stats accepts them.
    unknown_stats = raw.get('splitdeck_steam_unknown_stats', False)
    if type(unknown_stats) is not bool:
        raise ValueError('splitdeck_steam_unknown_stats doit être un booléen')
    if unknown_stats and not raw.get('use_goldberg'):
        raise ValueError('Statistiques Steam libres réservées à un jeu avec émulateur Steam')
    # Older 32-bit Online-Fix loaders (OnlineFix.dll, 2019-2021) look for the real client's hidden « Steam » window and
    # stop with « Steam is not launched. » (Men of War: Assault Squad 2, 9 December 2026): Proton's steam.exe creates it.
    steam_window = raw.get('splitdeck_steam_window', False)
    if type(steam_window) is not bool:
        raise ValueError('splitdeck_steam_window doit être un booléen')
    if steam_window and (not raw.get('use_goldberg') or not out['exec'].lower().endswith(('.exe', '.bat', '.cmd'))):
        raise ValueError('Fenêtre Steam réservée à un jeu Windows avec émulateur Steam')
    # Unity 4.x-2019.2 players can open their resolution dialog (« <Product> Configuration », Play!/Quit) before the game
    # and wait for a click (TerraTech, 9 December 2026): a small Windows program starts the game and answers it.
    unity_dialog = raw.get('splitdeck_unity_dialog', False)
    if type(unity_dialog) is not bool:
        raise ValueError('splitdeck_unity_dialog doit être un booléen')
    if unity_dialog and not out['exec'].lower().endswith(('.exe', '.bat', '.cmd')):
        raise ValueError('Fenêtre de configuration Unity réservée aux jeux Windows')
    # Other launch dialogs (renderer or resolution pickers waiting for « OK », Total War: SHOGUN 2, 9 December 2026):
    # the same program answers a choice dialog, or the button the handler names (unity_dialog.parse).
    launch_dialog = dialogs.parse(raw.get('splitdeck_launch_dialog'))
    if launch_dialog is not None and not out['exec'].lower().endswith(('.exe', '.bat', '.cmd')):
        raise ValueError('Fenêtre de lancement réservée aux jeux Windows')
    if launch_dialog is not None and unity_dialog:
        raise ValueError('splitdeck_launch_dialog et splitdeck_unity_dialog : une seule fenêtre de lancement par handler')
    if not isinstance(share_steam, bool): raise ValueError('splitdeck_share_steam_client doit être un booléen')
    if share_steam and raw.get('use_goldberg'):
        raise ValueError('Client Steam partagé incompatible avec use_goldberg')
    render_size = raw.get('splitdeck_render_size')
    fps_limit = raw.get('splitdeck_fps_limit')
    if fps_limit is not None and (type(fps_limit) is not int or not 15 <= fps_limit <= 240):
        raise ValueError('Limite FPS invalide : entier entre 15 et 240 attendu')
    proton_tool = raw.get('splitdeck_proton', '')
    if not isinstance(proton_tool, str) or (proton_tool and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 ._+\-]{0,127}', proton_tool)):
        raise ValueError('Nom de version Proton invalide')
    if render_size is not None and (
        not isinstance(render_size, list) or len(render_size) != 2
        or any(type(value) is not int for value in render_size)
        or not 320 <= render_size[0] <= 3840 or not 200 <= render_size[1] <= 2160
    ):
        raise ValueError('Résolution de rendu invalide : [largeur, hauteur] attendue')
    # A ceiling instead of a fixed size: the game renders at its cell, scaled down to fit in it (automatic profiles).
    render_max = raw.get('splitdeck_render_max')
    if render_max is not None and (
        not isinstance(render_max, list) or len(render_max) != 2
        or any(type(value) is not int for value in render_max)
        or not 320 <= render_max[0] <= 7680 or not 200 <= render_max[1] <= 4320
    ):
        raise ValueError('Résolution de rendu maximale invalide : [largeur, hauteur] attendue')
    if (render_max is None and render_size == LEGACY_AUTO_RENDER
            and str(raw.get('version') or '').startswith('auto-')):
        # Automatic profiles kept before 0.3.316 fixed 1280×800 in every layout, 16:10 shrunk into a 1920×540 cell:
        # they now render at their cell, like a new automatic profile. Their 960×600 (memory) stays fixed.
        render_size, render_max = None, list(AUTO_RENDER_MAX)
    for item in shlex.split(out['env']):
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*=.*', item): raise ValueError('Variable d’environnement invalide')
    steam_appid = raw.get('steam_appid')
    null_paths = raw.get('game_null_paths', [])
    if not isinstance(null_paths, list) or any(not isinstance(item, str) for item in null_paths):
        raise ValueError('game_null_paths : liste de chemins attendue')
    out.update({
        'id': re.sub(r'[^A-Za-z0-9._-]', '_', folder.name)[:64],
        'folder': str(folder),
        'spec_ver': spec,
        'use_goldberg': bool(raw.get('use_goldberg')),
        'native_split': raw.get('splitdeck_native_split') is True,
        'proton_tool': proton_tool,
        'render_size': list(render_size) if render_size is not None else None,
        'render_max': list(render_max) if render_max is not None else None,
        'fps_limit': fps_limit,
        'workdir': workdir,
        'native_engine': native_engine,
        'community_launcher': raw.get('splitdeck_community_launcher', ''),
        'profile_workdir': profile_workdir,
        'keep_window': keep_window,
        'gamescope_stretch': gamescope_stretch,
        'input_map': input_map,
        'input_map_only': input_map_only,
        'java_heap_mb': java_heap,
        'share_steam_client': share_steam,
        'steam_allow_internet': steam_allow_internet,
        'steam_overlay': steam_overlay,
        'steam_auto_accept_invite': auto_accept,
        'steam_auto_send_invite': auto_send,
        'steam_join_lobby': join_lobby,
        'steam_lobby_invite': lobby_invite,
        'proton_defaults_readonly': list(proton_readonly),
        'steam_lobby_invite_after': invite_after,
        'steam_legacy_ticket': legacy_ticket,
        'steam_owned_items': owned_items,
        'steam_unknown_stats': unknown_stats,
        'steam_window': steam_window,
        'unity_dialog': unity_dialog,
        'launch_dialog': launch_dialog,
        'console': console_typer.parse(raw.get('splitdeck_console')),
        'share_clipboard': share_clipboard,
        'text_entry': text_entry,
        'needs_mouse': needs_mouse,
        'look_recenter': look_recenter,
        'ps_xinput': ps_xinput,
        'sdl2_override': sdl2_override,
        'private_tmp': private_tmp,
        'profile_copy_dirs': copy_dirs,
        'eos_paths': eosr.parse(raw.get('splitdeck_eos_paths', [])),
        'eosr_auto_join': eosr_control.parse(raw.get('splitdeck_eosr_auto_join')),
        # 28/12/2026: the game's GOG Galaxy libraries, replaced by UniverseLAN for the session (galaxy_lan.py).
        'galaxy_lan': galaxy_lan.parse(raw.get('splitdeck_galaxy_lan')),
        'photon_server': photon.parse(raw.get('splitdeck_photon_server')),
        # A network namespace per player, for games that listen on a fixed port (netiso.py, 9 December 2026).
        'isolated_network': netiso.parse(raw.get('splitdeck_isolated_network')),
        # Names the game looks up, sent to the console, the host's game or an address in each sandbox (hosts.py).
        'hosts': hosts.parse(raw.get('splitdeck_hosts')),
        # 13/12/2026: a local stand-in for PlayFab's client API in the players' own network (playfab.py).
        'playfab': playfab.parse(raw.get('splitdeck_playfab')),
        'windata_dirs': [item.replace('\\', '/') for item in windata_dirs],
        'handler_overlay': game_overlay,
        'game_overlay': game_copy,
        'steam_build_id': steam_build_id,
        'anticheat_runtime': anticheat_runtime,
        'file_overrides': overrides,
        'ini_values': ini,
        'byte_patches': patched,
        'steam_api_paths': steam_api.parse(raw.get('splitdeck_steam_api_paths', [])),
        'steam_api_variant': steam_api.parse_variant(raw.get('splitdeck_steam_api_variant', 'regular')),
        'steam_api_allow_missing': raw.get('splitdeck_steam_api_allow_missing', False),
        'steam_interfaces_source': steam_api.parse_interface_source(raw.get('splitdeck_steam_interfaces_source')),
        'steam_items': steamemu.parse_items(raw.get('splitdeck_steam_items')),
        'steam_appid': int(steam_appid) if isinstance(steam_appid, int) and steam_appid > 0 else None,
        'pause_between_starts': max(0.0, min(_number(raw, 'pause_between_starts', 0.5, integer=False), 120.0)),
        'game_null_paths': [_clean(item, 200) for item in null_paths][:32],
        'profile_dirs': profile_saves.relatives(raw.get('splitdeck_profile_dirs', [])),
        'proton_defaults': proton_defaults,
        'profile_defaults': profile_saves.defaults(raw.get('splitdeck_profile_defaults', {})),
        'profile_config_append': profile_saves.config_additions(raw.get('splitdeck_profile_config_append', {}),
                                                               raw.get('splitdeck_profile_dirs', [])),
        'windows': out['exec'].lower().endswith(('.exe', '.bat', '.cmd')),
        'max_players': max(2, min(_number(raw, 'max_players', 4), 4)),
        'min_players': raw.get('splitdeck_min_players', 1),
        'server': _clean(raw.get('splitdeck_server')),
        'notes': _clean(raw.get('splitdeck_notes'), NOTES_MAX),
        'join': _join(raw.get('splitdeck_join'), ' '.join([out['args'], *_guest_console_lines(raw.get('splitdeck_console'))])),
        # The smallest height the game renders at (gamescope scales it into its cell): SuperTuxKart needs 480.
        'min_height': max(0, min(_number(raw, 'splitdeck_min_height', 0), 2160)),
        # Arguments of a first run, once per player profile, before the game (SuperTuxKart: « --init-user » creates the player and
        # answers the first-start questions; without it, joining the server at once crashed the game).
        'first_run_args': _clean(raw.get('splitdeck_first_run_args')),
        'prefix_setup': prefix_setup.parse(raw.get('splitdeck_prefix_setup')),
        'directplay_exit': raw.get('splitdeck_directplay_exit', False),
        # The first player's arguments when that player's game hosts the session (Source games: « +map »); the others
        # join it with ``args`` and $SERVER. Instead of a separate ``splitdeck_server``.
        'host_args': _clean(raw.get('splitdeck_host_args')),
        # Local players reach the session through the console's LAN address: Source treats 127.0.0.1 as its own
        # internal loopback, and its server listens on the network interface (Insurgency).
        'join_lan': raw.get('splitdeck_join_lan', False),
    })
    minimum = out['min_players']
    if type(minimum) is not int or not 1 <= minimum <= out['max_players']:
        raise ValueError('splitdeck_min_players : entier entre 1 et max_players attendu')
    if type(out['join_lan']) is not bool or (out['join_lan'] and not out['join']):
        raise ValueError('splitdeck_join_lan : booléen, avec splitdeck_join')
    if out['host_args']:
        if out['server'] or out['native_split'] or raw.get('splitdeck_local_hosts') is not None:
            raise ValueError('splitdeck_host_args est incompatible avec splitdeck_server, splitdeck_native_split et splitdeck_local_hosts')
        if not any(shlex.split(out['args'])):
            raise ValueError('splitdeck_host_args exige des arguments invités dans args')
        if not out['join']:
            server_fields = set(re.findall(r'\$(SERVER(?:_HOST|_PORT)?)(?![A-Z0-9_])',
                                           out['args'] + ' ' + out['host_args']))
            if out['isolated_network']:
                server_fields.discard('SERVER_HOST')  # Player 1 has a private address even with no advertised port.
            if server_fields:
                raise ValueError('splitdeck_host_args exige splitdeck_join avec les variables de serveur')
    if out['photon_server'] and (out['server'] or out['host_args']):
        raise ValueError('splitdeck_photon_server remplace le serveur de session : sans splitdeck_server ni splitdeck_host_args')
    if out['galaxy_lan'] and (out['server'] or out['host_args'] or out['photon_server'] or out['join'] or out['native_split']):
        raise ValueError('splitdeck_galaxy_lan remplace le serveur de session : sans splitdeck_server, splitdeck_host_args, '
                         'splitdeck_join, serveur Photon local ni mode natif')
    if out['galaxy_lan'] and not out['exec'].lower().endswith('.exe'):
        raise ValueError('splitdeck_galaxy_lan réservé aux jeux Windows')
    if out['galaxy_lan'] and len(out['proton_defaults']) > 6:
        raise ValueError('splitdeck_galaxy_lan : six splitdeck_proton_defaults au plus (UniverseLAN en ajoute deux)')
    if out['isolated_network'] and (out['native_split'] or raw.get('splitdeck_local_hosts') is not None):
        # Native split screen is one game, and local hosts are loopback addresses: in a player's namespace, they would
        # be that player's own. The local Photon server is reached on the gateway there (9 December 2026).
        raise ValueError('splitdeck_isolated_network : sans mode natif ni splitdeck_local_hosts')
    if out['eosr_auto_join'] and (not out['eos_paths'] or out['isolated_network'] or out['native_split']):
        # The brokers listen on each game's loopback: with a network per player, the runner cannot reach them.
        raise ValueError('splitdeck_eosr_auto_join exige splitdeck_eos_paths, sans réseau isolé ni mode natif')
    if out['playfab'] and not out['isolated_network']:
        raise ValueError('splitdeck_playfab exige splitdeck_isolated_network (adresse et port 443 du réseau des joueurs)')
    if out['photon_server'] and set(out['hosts']) & set(photon.NAME_SERVERS):
        raise ValueError('splitdeck_hosts : les noms de Photon reviennent au serveur Photon local')
    if out['prefix_setup'] and not out['windows']:
        raise ValueError('splitdeck_prefix_setup réservé aux jeux Windows')
    if type(out['directplay_exit']) is not bool:
        raise ValueError('splitdeck_directplay_exit doit être un booléen')
    if out['directplay_exit'] and (
            not out['exec'].lower().endswith('.exe') or out['native_split'] or out['share_steam_client']
            or out['community_launcher'] or out['steam_window'] or out['unity_dialog'] or launch_dialog is not None):
        raise ValueError('splitdeck_directplay_exit exige le lancement direct d’un jeu Windows et des préfixes privés')
    # ---- 12/12/2026: old games (analysis « anciens jeux »). Microsoft DirectPlay put by SplitDeck in each player's prefix
    # (Wine's own cannot host or join: Stronghold Crusader HD, GTA 2, DethKarz, Racer, System Shock 2), and an edition's
    # files copied into each player's HOME (Soldier of Fortune Gold Linux: « cd key/sof » → « ~/.loki/sof »).
    out['prefix_components'] = prefix_components.parse(raw.get('splitdeck_prefix_components'))
    if out['prefix_components'] and (not out['windows'] or out['share_steam_client'] or out['native_split']):
        raise ValueError('splitdeck_prefix_components réservé aux jeux Windows avec des préfixes privés')
    # 13/12/2026: the registry values an installer writes (Earth 2160 GOG: « Game isn't properly installed »), in each
    # player's own prefix.
    out['registry'] = registry.parse(raw.get('splitdeck_registry'))
    if out['registry'] and (not out['windows'] or out['share_steam_client'] or out['native_split']):
        raise ValueError('splitdeck_registry réservé aux jeux Windows avec des préfixes privés')
    out['profile_seed'] = profile_seed.parse(raw.get('splitdeck_profile_seed'))
    if set(out['profile_seed']) & set(out['profile_defaults']):
        raise ValueError('splitdeck_profile_seed : sans splitdeck_profile_defaults sur le même fichier')
    # ---- end of the 12/12/2026 block
    if steam_input:
        if not out['windows'] or not out['use_goldberg'] or out['native_split'] or out['input_map_only']:
            raise ValueError('Steam Input : émulateur Steam Windows et manettes isolées requis')
        out['steam_input'] = str(steamemu.steam_input_directory(folder / 'steam-input'))
    community.validate(out)
    steam_api.validate(out)
    if out['native_split'] and out['join']:
        raise ValueError('Jonction distante non qualifiée pour le mode natif')
    local_hosts = raw.get('splitdeck_local_hosts')
    if local_hosts is not None:
        if (not isinstance(local_hosts, list) or len(local_hosts) != out['max_players']
                or any(host not in ('127.0.0.1', '::1') for host in local_hosts)
                or not out['server'] or not out['join']):
            raise ValueError('splitdeck_local_hosts exige une boucle locale par joueur et un serveur joignable')
        out['local_hosts'] = list(local_hosts)
    return out


def _guest_console_lines(raw) -> list[str]:
    """The guest's console lines (20/12/2026, Quake 4: the guest joins by typing ``connect $SERVER``)."""
    guest = raw.get('guest') if isinstance(raw, dict) else None
    commands = guest.get('commands') if isinstance(guest, dict) else None
    return [line for line in commands if isinstance(line, str)] if isinstance(commands, list) else []


def _join(value, args: str) -> dict | None:
    """The server port a friend can join, only when the players' arguments (or the guest's console lines) name the server (``$SERVER``)."""
    if value is None: return None
    if not isinstance(value, dict): raise ValueError('splitdeck_join invalide')
    protocol, port = value.get('protocol'), value.get('port')
    if protocol not in ('udp', 'tcp') or not isinstance(port, int) or not 1 <= port <= 65535: raise ValueError('splitdeck_join invalide')
    variables = set(re.findall(r'\$([A-Z][A-Z0-9_]*)', args))
    if 'SERVER' not in variables and not {'SERVER_HOST', 'SERVER_PORT'} <= variables:
        raise ValueError('splitdeck_join exige $SERVER ou $SERVER_HOST et $SERVER_PORT dans les arguments ou les lignes de console de l’invité')
    return {'protocol': protocol, 'port': port}


BUILTIN = Path(__file__).resolve().parent / 'handlers'


def handler_dirs(plugin_dir: Path, home: Path) -> list[Path]:
    return [home / '.local/share/splitdeck/handlers', BUILTIN, home / '.local/share/partydeck/handlers']


def game_root(handler: dict, steam_libraries: list[Path]) -> Path | None:
    """Where the game is installed: the handler's own path, else the Steam library holding its app id."""
    root = handler.get('path_gameroot') or ''
    if root:
        path = Path(root).expanduser()
        if path.is_dir(): return path
    appid = handler.get('steam_appid')
    if not appid: return None
    for library in steam_libraries:
        manifest = library / f'appmanifest_{appid}.acf'
        if not manifest.is_file(): continue
        found = re.search(r'"installdir"\s*"([^"]+)"', manifest.read_text(encoding='utf-8', errors='replace'))
        if found:
            path = library / 'common' / found.group(1)
            if path.is_dir(): return path
    return None


def exec_folder(root: Path | None, exec_path: str) -> Path | None:
    """The folder the executable is relative to: the game folder, or its only subfolder holding it.
    Steam's DDNet lives in « DDraceNetwork/ddnet/DDNet »; the handler looked for « DDraceNetwork/DDNet »."""
    if root is None or (root / exec_path).is_file(): return root
    try: found = [folder for folder in root.iterdir() if folder.is_dir() and (folder / exec_path).is_file()]
    except OSError: return root
    return found[0] if len(found) == 1 else root


def steam_libraries(home: Path) -> list[Path]:
    roots = [home / '.local/share/Steam', home / '.steam/steam', home / '.steam/root']
    out = []
    for root in roots:
        if (root / 'steamapps').is_dir(): out.append(root / 'steamapps')
        for vdf in (root / 'steamapps/libraryfolders.vdf', root / 'config/libraryfolders.vdf'):
            try: text = vdf.read_text(encoding='utf-8', errors='replace') if vdf.is_file() else ''
            except OSError: text = ''
            for found in re.findall(r'"path"\s*"([^"]+)"', text):
                out.append(Path(found.replace('\\\\', '/')) / 'steamapps')
    unique = []
    for path in out:
        try: resolved = path.resolve()
        except OSError: continue
        if resolved not in unique and resolved.is_dir(): unique.append(resolved)
    return unique


# 25/12/2026: the bundled profiles (400 and more) were parsed again at every page and every Steam page
# opened, 150 to 270 ms. They ship with the plugin and do not change while it runs: each is parsed once, kept by its
# file's identity (inode, size, times), and handed out as a fresh copy. The player's and PartyDeck's profiles, and the
# installed state of every game, are still read at every call.
_BUNDLED: dict = {}
_BUNDLED_LOCK = threading.Lock()


def _parse_bundled(file: Path, folder: Path) -> dict:
    st = file.stat()
    key = (str(file), st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    with _BUNDLED_LOCK: kept = _BUNDLED.get(str(file))
    if kept and kept[0] == key:
        if isinstance(kept[1], str): raise ValueError(kept[1])
        return pickle.loads(kept[1])
    try:
        handler = parse(json.loads(file.read_text(encoding='utf-8')), folder)
    except (ValueError, TypeError, OverflowError) as error:
        with _BUNDLED_LOCK: _BUNDLED[str(file)] = (key, str(error))
        raise
    with _BUNDLED_LOCK: _BUNDLED[str(file)] = (key, pickle.dumps(handler))
    return handler


def load_all(plugin_dir: Path, home: Path) -> list[dict]:
    """Every handler found, the player's overrides win, then bundled handlers, then PartyDeck. Names and IDs are unique."""
    libraries = steam_libraries(home)
    out, seen, seen_ids = [], set(), set()
    for base in handler_dirs(plugin_dir, home):
        try: folders = sorted(path for path in base.iterdir() if path.is_dir())
        except OSError: continue
        for folder in folders:
            file = folder / 'handler.json'
            if not file.is_file() or file.stat().st_size > 256 * 1024: continue
            try:
                handler = (_parse_bundled(file, folder) if base == BUILTIN else
                           parse(json.loads(file.read_text(encoding='utf-8')), folder))
            except (ValueError, TypeError, OverflowError, OSError) as error:
                out.append({'id': folder.name[:64], 'name': folder.name[:64], 'folder': str(folder), 'error': str(error)[:200], 'installed': False})
                continue
            if handler['name'].casefold() in seen or handler['id'] in seen_ids: continue
            seen.add(handler['name'].casefold())
            seen_ids.add(handler['id'])
            root = exec_folder(game_root(handler, libraries), handler['exec'])
            exe = (root / handler['exec']) if root else None
            source = 'splitdeck' if base == BUILTIN else ('player' if 'splitdeck' in str(base) else 'partydeck')
            # A handler kept by the automatic profile after a session the players confirmed (autoprofile.py).
            if source == 'player' and (folder / 'autoprofile.json').is_file(): source = 'auto'
            handler.update({'game_root': str(root) if root else '', 'installed': bool(exe and exe.is_file()), 'source': source})
            out.append(handler)
    return out


def substitute(text: str, values: dict) -> str:
    """PartyDeck's argument variables: $PROFILE $WIDTH $HEIGHT $RESOLUTION $INSTANCECOUNT $INSTANCENUM $GAMEDIR $HANDLERDIR,
    and SplitDeck's $SERVER (address:port), $SERVER_HOST and $SERVER_PORT."""
    for key in sorted(values, key=len, reverse=True):
        text = text.replace('$' + key, str(values[key]))
    return text
