"""Automatic profile: what a Windows game needs to be played by two on one console, read from its files.

Every recipe SplitDeck ships was first written by hand (``handlers/<game>/handler.json``) after trying the game. Most of
them repeat a handful of families, and what decides the family is in the game folder:

- the Steam API library (``steam_api64.dll`` or ``steam_api.dll``) and, next to it, the original the edition kept
  (``.of``, ``.rne``, ``.cdx``, ``.org``, ``_o.dll``...): each player gets the emulator's API mounted over the game's,
  with the interface versions read from the original (« API isolée », 90 shipped handlers);
- the Online-Fix files (``OnlineFix.ini``, ``OnlineFix64.dll``, ``winmm.dll``): the real App ID (``RealAppId``) and
  the edition's loader, turned off with ``onlinefix64=d;winmm=b``, or kept with ``winmm=n,b`` when the executable is
  protected by SteamStub (Railroads Online, Stronghold: Crusader DE);
- ``[EOSAuthWrapper]`` and ``EOSSDK-Win64-Shipping.dll``: EOS Reimagined (Shape of Dreams, Temtem: Swarm, Jump Space);
- Photon Realtime/PUN (``services.detect``): the local Photon server (Easy Red 2, R.E.P.O., House Flipper 2);
- the engine: Unity (``<exe>_Data``) and Unreal (``Engine``, ``*-Win64-Shipping.exe``) take a windowed size argument;
  so do older engines recognised by their files (``_engine``): Source, id Tech 3 and 4, the Call of Duty engine, Unreal
  1/2/2.5 and 3, CryEngine; X-Ray only gets ``-nointro`` (its window size lives in ``user.ltx``);
- the controller interfaces the game reads (``pad_api``): a game that reads none (no XInput, DirectInput, SDL...) gets
  the generic pad translation, each player's controller driving a pointer and keys in their own cell;
  a Unity build that ships ``<exe>_Data/ScreenSelector.bmp`` or ``.png`` gets its resolution dialog answered;
- a launch choice among the executable's own dialog resources (radio buttons or a list, OK, at most Cancel besides: Total
  War: SHOGUN 2's « DirectX 9 / DirectX11 »): ``splitdeck_launch_dialog`` answers it with OK for each player;
- the Microsoft Store editions (``_store_edition``): GDK (``MicrosoftGame.config``, ``WinGDK``, ``XGameRuntime.Thunks.dll``)
  or UWP (``AppxManifest.xml`` without them). Their online play is Xbox Live, one real Microsoft account per player, which
  Proton does not provide and no free emulator replaces. A GDK build that calls ``xgameruntime.dll`` (Windows' Gaming
  Runtime, absent under Proton) cannot start: refused with that reason. The others get ``store-lan`` (the game's own LAN
  or direct IP play, each player in a network of their own) and, when ``OnlineFix.ini`` names Steam App IDs,
  ``store-steam`` (the edition's loader and an emulated Steam client per player).

``detect`` turns these facts into an ordered list of candidate handlers (the most likely first, then the fallbacks the
shipped recipes used when the first one failed), each with its reasons and a confidence. Nothing in the game folder is
written or executed; only names, small text files and the first bytes of executables and libraries are read.
``judge`` reads the end of a session to tell whether the next candidate should be tried, and ``save`` keeps a candidate
that worked as the player's own handler."""
from __future__ import annotations

import json
import mmap
import os
import re
import shlex
import tempfile
import time
from pathlib import Path

try:
    from . import wine_wrapper
    from . import anticheat, file_overrides, handlers, meet, pad_api, prefix_setup, services, single_instance, steam_api, steam_categories, steamemu, unity_dialog
except ImportError:  # loaded as a plain module (tests, tools)
    from splitdeck import wine_wrapper
    from splitdeck import anticheat, file_overrides, handlers, meet, pad_api, prefix_setup, services, single_instance, steam_api, steam_categories, steamemu, unity_dialog
# 28/12/2026: GOG Galaxy multiplayer through UniverseLAN (galaxy_lan.py).
try:
    from . import galaxy_lan
except ImportError:  # loaded as a plain module (tests, tools)
    from splitdeck import galaxy_lan
# 13/12/2026: a local PlayFab in the players' network (playfab.py, @playfab).
try:
    from . import playfab
except ImportError:  # loaded as a plain module (tests, tools)
    from splitdeck import playfab
# 12/12/2026: Unity's network stack, IL2CPP metadata included (unity_net.py).
try:
    from . import unity_net
    from . import vram_watch
except ImportError:  # loaded as a plain module (tests, tools)
    from splitdeck import unity_net
    from splitdeck import vram_watch
# 12/12/2026: what the folder says about the installation itself (install_checks.py).
try:
    from . import install_checks
except ImportError:  # loaded as a plain module (tests, tools)
    from splitdeck import install_checks
# 13/12/2026: Microsoft components SplitDeck puts in each player's prefix (D3DX9 here, DirectPlay through the handler).
try:
    from . import prefix_components
except ImportError:  # loaded as a plain module (tests, tools)
    from splitdeck import prefix_components

VERSION = 1
SIDE_FILE = 'autoprofile.json'
PROTON = 'GE-Proton11-12-x86_64'
# Nine shipped recipes only start with UMU-Proton 10 (Operation Tango: error 998 under GE-Proton 11; Kill It With Fire 2:
# no 64-bit dxva2.dll in GE-Proton 11-12): the launch candidates are tried again with it once GE-Proton has failed.
ALTERNATE_PROTON = 'UMU-Proton-10.0-4'
# dxva2.dll: GE-Proton11-12 has it neither in 64 nor in 32 bits; Valve's
# « Proton - Experimental » (experimental-11.0-20261209) ships both, and keeps a generation-11 prefix (no separate
# pfx-<Proton> as UMU-Proton 10 needs). Fallback order after a failure of a game that imports dxva2.dll: Proton -
# Experimental when installed and its dxva2.dll for the game's bits is really there, then UMU-Proton 10 (Blazing Sails,
# Kill It With Fire 2, 64 bits), then « -nocef » under the default Proton when the executable takes it.
EXPERIMENTAL_PROTON = 'Proton - Experimental'
DXVA2_PROTONS = (EXPERIMENTAL_PROTON, ALTERNATE_PROTON)


def proton_has_dxva2(proton_path, bits: int) -> bool:
    """Whether a Proton folder really ships ``dxva2.dll`` for a ``bits`` game (``files/lib/wine/<arch>-windows``)."""
    if not proton_path: return False
    arch = 'x86_64-windows' if int(bits or 64) == 64 else 'i386-windows'
    try: return (Path(proton_path) / 'files/lib/wine' / arch / 'dxva2.dll').is_file()
    except OSError: return False


def dxva2_protons(find, bits: int) -> list[str]:
    """The Protons to retry a dxva2 game under, in order. ``find(name)`` returns an installed Proton's folder or ''.
    Proton - Experimental only when its dxva2.dll is there; UMU-Proton 10 when its dxva2.dll is there, or for a 64-bit
    game even when the layout hides it (the rule demonstrated on Blazing Sails and Kill It With Fire 2)."""
    out = []
    for name in DXVA2_PROTONS:
        path = find(name)
        if not path: continue
        if proton_has_dxva2(path, bits) or (name == ALTERNATE_PROTON and int(bits or 64) == 64): out.append(name)
    return out
# 0.3.316: an automatic profile renders at its cell (1920×540 in « Haut / bas » on a 1080p screen), at most this size;
# it fixed 1280×800 before, 16:10 shrunk into the cell between two bands and about 2.2 times the pixels shown.
RENDER_MAX = list(handlers.AUTO_RENDER_MAX)
# 31 shipped recipes render at 960×600: two instances of the game did not fit in 16 GiB at 1280×800.
SMALL_RENDER = [960, 600]
GOG_GALAXY_NOTICE = ('édition GOG avec GOG Galaxy (Galaxy64.dll) : son multijoueur en ligne passe par Galaxy, que la partie à deux '
                     'ne remplace pas ; seul un mode LAN ou par adresse IP du jeu peut marcher, sinon chercher une édition Steam ou Online-Fix')
HD_RENDER = [1280, 720]  # not 1280×800: handlers.LEGACY_AUTO_RENDER turns that one into a ceiling
FPS = 30
PAUSE = 12
FAKE_APPID = 480  # Spacewar: what Online-Fix editions tell Steam
WALK_DEPTH = 12  # Oh Deer: Engine/Plugins/Marketplace/SteamCorePro/.../redistributable_bin/win64
WALK_LIMIT = 60000
INTERFACE_MAX = 32 * 1024 * 1024

# Window arguments per engine. The older engines' come from their documentation and from the shipped handlers (Source:
# counter-strike-source-network, garrys-mod-network, left-4-dead-network; id Tech 3: openarena, tremulous, urbanterror;
# Call of Duty engine: cod-waw-plutonium). These engines ignore an argument they do not know.
ARGS = {
    'unity': '-screen-fullscreen 0 -screen-width $WIDTH -screen-height $HEIGHT',
    'unreal': '-windowed -ResX=$WIDTH -ResY=$HEIGHT',
    'godot': '--windowed --resolution $WIDTHx$HEIGHT',
    'source': '-windowed -noborder -w $WIDTH -h $HEIGHT -novid',
    # Quake III's r_mode -1 takes r_customwidth/r_customheight (cvar names are not case sensitive).
    'idtech3': '+set r_fullscreen 0 +set r_mode -1 +set r_customwidth $WIDTH +set r_customheight $HEIGHT',
    # Call of Duty 2 to World at War: r_mode is the size itself (« 1280x800 »).
    'iw': '+set r_fullscreen 0 +set r_mode $RESOLUTION',
    'idtech4': '+set r_fullscreen 0 +set r_mode -1 +set r_customWidth $WIDTH +set r_customHeight $HEIGHT',
    # Unreal 1, 2 and 2.5 parse the same switches as Unreal 3 and later; not confirmed for every game of that age.
    'unreal2': '-windowed -ResX=$WIDTH -ResY=$HEIGHT',
    # CRYENGINE 3 and 5 launchers run « +cvar value » arguments as console commands.
    'cryengine': '+r_Fullscreen 0 +r_Width $WIDTH +r_Height $HEIGHT',
    # X-Ray (S.T.A.L.K.E.R.): without a renderer, Call of Pripyat answered « Your video card doesn't meet game
    # requirements » under Proton (9 December 2026); -r2 is DirectX 9 with dynamic lighting, in the three games.
    'xray': '-nointro -r2',
    'other': '',
}
ENGINE_REASONS = {
    'unity': 'fenêtre par -screen-width/-screen-height',
    'unreal': 'Unreal : fenêtre par -ResX/-ResY',
    'godot': 'Godot : fenêtre par --resolution',
    'source': 'Source : fenêtre par -windowed -w/-h',
    'idtech3': 'id Tech 3 : fenêtre par r_mode -1 et r_customwidth/r_customheight',
    'iw': 'moteur Call of Duty : fenêtre par r_mode <largeur>x<hauteur>',
    'idtech4': 'id Tech 4 : fenêtre par r_mode -1 et r_customWidth/r_customHeight',
    'unreal2': 'Unreal 1/2/2.5 : fenêtre par -windowed -ResX/-ResY (non confirmé pour tous les jeux de cette génération)',
    'cryengine': 'CryEngine : fenêtre par +r_Fullscreen 0 +r_Width/+r_Height',
    'xray': 'X-Ray (S.T.A.L.K.E.R.) : démarré depuis le dossier de fsgame.ltx, rendu -r2 (DirectX 9), sans vidéos d’introduction ; taille de fenêtre dans user.ltx (vid_mode, rs_fullscreen)',
    'other': 'moteur non reconnu : aucun argument de fenêtre',
}
# Engines whose own code reads controllers (Unity's UnityPlayer.dll, Unreal, Godot): their executables are not scanned.
PAD_ENGINES = ('unity', 'unreal', 'godot')
# The translation a game that reads no controller gets (input_mapper.PROFILES).
GENERIC_INPUT = 'generic'
# 19/12/2026 (P14): a Unity or Unreal game whose files bind no controller (pad_api.unity_support, unreal_support).
ENGINE_KBM_REASON = ('le moteur lit la manette, mais le jeu n’en lie aucune : conversion manette générique dès le premier '
                     'essai, la manette de chaque joueur pilote un pointeur et le clavier dans sa propre case (variante @pad '
                     'pour l’enlever)')
API_NAMES = {'steam_api64.dll': 64, 'steam_api.dll': 32}
EOS_LIBRARY = 'eossdk-win64-shipping.dll'
# Folders that never hold what the game loads: installers, redistributables, the crack archives' unpacked copies.
SKIP_DIRS = {'_commonredist', 'commonredist', 'redist', '_redist', '__installer', 'directx', 'vcredist', 'dotnet',
             '.gamedeck-extras', 'paks', 'movies', 'shadercache', 'saved', 'logs', 'support'}
# 'nodvd' (Total War: SHOGUN 2, 9 December 2026): spare emulator copies shipped beside the game, not its own libraries.
SKIP_WORDS = ('crack', 'fix repair', 'fix_repair', 'update', 'bonus', 'soundtrack', 'artbook', 'nodvd', 'no dvd', 'no-dvd')
# Executables that are not the game.
NOT_GAME = re.compile(r'(unitycrashhandler|crashreportclient|crashpad|unins\d*|setup|install|vc_?redist|dxsetup|'
                      r'dotnet|eosauthlauncher|easyanticheat|eac_?launcher|be(?:service|launcher)|uplay|'
                      # Anti-cheat launchers (anticheat.py): start_protected_game, <Game>_EAC, <Game>_BE, <game>battleye.
                      r'start_protected_game|_eac\.exe$|_be\.exe$|battleye|'
                      r'launcherpatcher|ue4prereq|ueprereq|prereq|redist|7z|config(?:urator)?|settings|'
                      # 12/12/2026: Online-Fix's .NET launchers « Launch_<Game>_With_Fix.exe » (Blazing Sails, with
                      # BlazingSails_Fix.dll): they start the game themselves and stopped on the same EAC error.
                      r'[_ -]with[_ -]?fix\.exe$|'
                      # SmartSteamEmu's loader starts the game with its own emulator (Flight Simulator X, 9 December 2026).
                      r'smartsteamloader)', re.I)
# Originals an edition keeps next to the library it replaced: Online-Fix ``.of``, RUNE ``.rne``, other groups ``.cdx``,
# ``.org``, ``_o.dll`` or ``_of.dll``; In Silence keeps « 1steam_api.dll ».
ORIGINAL_SUFFIXES = ('.of', '.rne', '.cdx', '.org', '.orig', '.original', '.bak', '.old')
ORIGINAL_STEM_ENDS = ('_o', '_of', '_org', '_orig', '_original', '_bak', '_old')
# Small configuration files of Steam emulators where an App ID may be written.
APPID_FILES = ('steam_appid.txt', 'steam_settings/steam_appid.txt', 'steam_emu.ini', 'cream_api.ini', 'steamconfig.ini',
               'coldclientloader.ini', 'rune.ini', 'tenoke.ini', 'ali213.ini', 'valve.ini')
# One literal: translated in src/i18n.ts.
STEAM_AUTH_REASON = 'L’hôte a refusé l’authentification Steam de l’invité : ticket Steam à l’ancien format à essayer'
# One literal: translated in src/i18n.ts.
REGISTRY_REASON = 'Le jeu ne trouve pas la clé de registre de son installateur : valeurs à déclarer dans splitdeck_registry'
# 19/12/2026: one literal each, translated in src/i18n.ts.
STEAMWORKS_FIX_REASON = 'Le correctif Steamworks de l’édition ne trouve pas le client Steam : API Steam isolée à essayer'
STEAM_INIT_REASON = 'Le jeu n’a pas trouvé Steam'
SAME_IDENTITY_REASON = 'Les deux joueurs ont la même identité : un émulateur Steam par joueur est nécessaire'
SERVICE_REFUSED_REASON = 'Le service en ligne de l’éditeur a refusé la connexion : variantes réseau de cette édition arrêtées, jonction par son compte uniquement'
EDITION_OUTDATED_REASON = 'Cette édition est refusée par le jeu en ligne (mise à jour exigée) : choisir une édition plus récente dans le catalogue'
DEMO_EXPIRED_REASON = 'Cette édition est une démonstration expirée : choisir une autre source dans le catalogue'
STORE_APP_REASON = 'Cette édition est une application du Microsoft Store, qui ne se lance pas directement : prendre l’édition Steam du jeu'
WEBAPI_TICKET_REASON = 'Cette édition attend un ticket Steam pour l’API web, que l’émulateur ne fournit pas : réglage automatique arrêté pour cette édition'
EAC_NOT_ENABLED_REASON = 'EasyAntiCheat non activé pour Proton par l’éditeur : seul le chargeur Online-Fix de l’édition le contourne'
FRAME_RATE_REASON = 'Le jeu refuse le mode en ligne avec la limite d’images : écran à 60 Hz sans limite à essayer'
# 19/12/2026, second batch: one literal each, translated in src/i18n.ts (the missing library's name: BACKEND_PREFIX).
ONLINEFIX_998_REASON = 'Le chargeur Online-Fix n’a pas chargé le client Steam (erreur 998) : autre Proton à essayer'
ONLINEFIX_INIT_REASON = 'Le correctif Online-Fix signale une erreur d’initialisation'
TOO_HEAVY_REASON = 'Trop lourd pour cette machine : une instance est encore tuée faute de mémoire après rendu réduit, qualité minimale et démarrages espacés'
RESOLUTION_REASON = 'Le jeu refuse une fenêtre plus petite que sa résolution minimale'
CUT_INTERFACE_REASON = 'Interface du jeu coupée : rendu 1280×720 à essayer'
MISSING_DLL_REASON = 'Bibliothèque Windows absente au démarrage : '
# 19/12/2026, third batch: one literal each, translated in src/i18n.ts.
UE_JOIN_FAILED_REASON = 'L’invité n’a pas pu se connecter à la partie Unreal de l’hôte : autre jonction à essayer'
EOS_TOKEN_REASON = 'EOS a refusé le jeton Steam de l’émulateur : EOS Reimagined à essayer'
EOS_JOIN_REFUSED_REASON = 'La partie EOS de l’hôte a refusé l’invité : réseau Unreal en IP directe à essayer'
GOG_GALAXY_REASON = 'Édition GOG : le multijoueur passe par GOG Galaxy, que la partie à deux ne remplace pas ; essayer une édition Steam ou Online-Fix'
EPIC_LAUNCHER_REASON = 'Cette édition Epic exige son lanceur EOSAuthLauncher et un compte Epic : prendre une autre édition dans le catalogue'
STEAM_API_LOCKED_REASON = 'Le lanceur du jeu réécrit l’API Steam dans le dossier du jeu, refusée par l’API isolée : recette qui garde l’API du jeu à essayer'
# 24/12/2026: log signatures routed to recipes next_candidate already has; one literal each, translated in src/i18n.ts.
GAMESCOPE_EI_REASON = 'Le compositeur imbriqué s’est arrêté sur une entrée pendant la fenêtre de lancement : fenêtre de transition à essayer'
UNSTEAM_REASON = 'Le chargeur unsteam de l’édition exige le vrai client Steam : recettes Steam émulé à essayer'
EOS_LOBBY_OWNER_REASON = 'Le salon EOS de l’hôte a refusé l’invité (LobbyNotOwner) : EOS Reimagined à essayer'
STEAM_API_CHECKED_REASON = 'Le jeu vérifie sa propre API Steam et refuse l’API isolée : recette qui garde l’API du jeu à essayer'
D3DCOMPILER_REASON = 'Le compilateur de shaders de Wine ne compile pas les effets du jeu : d3dcompiler_43 de Microsoft à essayer'
LOG_SIGNATURES = (
    ('vkAllocateMemory failed (VkResult: -2)', 'memoire', 'L’allocation de mémoire vidéo a échoué'),
    ('VK_ERROR_OUT_OF_DEVICE_MEMORY', 'memoire', 'L’allocation de mémoire vidéo a échoué'),
    # 24/12/2026: DXVK's own line when an allocation fails (src/dxvk/dxvk_memory.cpp, logMemoryError).
    ('DxvkMemoryAllocator: Memory allocation failed', 'memoire', 'L’allocation de mémoire vidéo a échoué'),
    ('resolution is too low', 'resolution', RESOLUTION_REASON),
    ('SettingsUI.DetectResolutions', 'resolution', RESOLUTION_REASON),
    ('Application load error', 'steamstub', 'Protection SteamStub : l’API isolée ne démarre pas'),
    ('EasyAntiCheat Error: Failed to load', 'eac-runtime', 'EasyAntiCheat ne trouve pas son module : runtime Proton absent'),
    ('Game client not launched through EasyAntiCheat', 'eac-launcher', 'Le jeu exige son lanceur EasyAntiCheat'),
    # 13/12/2026: PlayFab's sign-in failed (Shotgun Farmers 1.6.10.2: renamed domain, Raft/Aragami 2: Steam ticket).
    ('playfacapi.com', 'playfab', 'Connexion PlayFab de l’éditeur impossible : PlayFab local à essayer'),
    ('InvalidSteamTicket', 'playfab', 'Connexion PlayFab de l’éditeur impossible : PlayFab local à essayer'),
    ('PlayFab] - Authentication Failure', 'playfab', 'Connexion PlayFab de l’éditeur impossible : PlayFab local à essayer'),
    # 26/12/2026 (Spanky!, UE 5.1): the game's own message when its PlayFab sign-in fails.
    ('error logging into playfab', 'playfab', 'Connexion PlayFab de l’éditeur impossible : PlayFab local à essayer'),
    # Clone Drone in the Danger Zone 1.12.1.7 (13/12/2026): PlayFab's own answer to the emulator's ticket.
    ('Steam API AuthenticateUserTicket error', 'playfab', 'Connexion PlayFab de l’éditeur impossible : PlayFab local à essayer'),
    # Gordian Quest GOG 1.4.3 (13/12/2026): a GOG build whose multiplayer signs in through GOG Galaxy, which no Steam
    # emulator replaces; every Steam variant meets the same refusal.
    ('GALAXY_SERVICE_NOT_AVAILABLE', 'gog-galaxy', GOG_GALAXY_REASON),
    # Element TD 2 1.4.1 (13/12/2026): « connected event triggered / Steam Authentication failed / disconnect event
    # triggered » once the players met in the Steam lobby. gbe_fork's BeginAuthSession accepts its own tickets whatever
    # the network (dll/auth.cpp, Auth_Manager::beginAuth); the one emulator-side refusal is a ticket that was never
    # made: the modern ticket (new_app_ticket=1, default) needs a buffer of 170 bytes or more, else GetAuthSessionTicket
    # answers k_HAuthTicketInvalid and the host gets an empty ticket. The 24-byte legacy ticket (« @auth ») fits.
    ('Steam Authentication failed', 'steam-auth', STEAM_AUTH_REASON),
    # Earth 2160 GOG 1.3.8 (13/12/2026), Wine's msgbox channel: the installer's registry key is missing from the player's
    # prefix (GameDeck unpacks an Inno installer's files, not its [Registry] section). splitdeck_registry writes it.
    ("Game isn't properly installed", 'registry', REGISTRY_REASON),
    ('EOS_Sessions_NotAllowed', 'eos-join-refused', EOS_JOIN_REFUSED_REASON),
    ('EosAntiCheatModuleNotLoadedError', 'eac-not-proton', 'EOS Anti-Cheat non activé pour Proton par l’éditeur'),
    ('Failed to get OnlineFix interface', 'onlinefix-interface', 'Le correctif Online-Fix exige sa propre API Steam'),
    # 19/12/2026 (Hydroneer OF 2.2.2, GameDeck's own launch): the edition's Steamworks fix finds no Steam client; the
    # recipes that keep the edition's loader meet the same error, the isolated API does not load it.
    ('Failed to get IClientEngine interface', 'steamworks-fix', STEAMWORKS_FIX_REASON),
    # Message boxes reach the player's log through Wine's « msgbox » channel (plan.WINE_MESSAGE_BOXES): the Online-Fix
    # loader's own, when the client library the prefix's registry names is missing (How to Fish, Error code: 126).
    ('Failed to load original steamclient', 'steamclient', 'Le client Steam attendu par le correctif est introuvable'),
    ('SteamAPI_Init() failed', 'steam-init', STEAM_INIT_REASON),
    ('Steam must be running', 'steam-init', STEAM_INIT_REASON),
    # 24/12/2026 (The Cabin Game, Don't Scream Together): the edition's unsteam loader looks for a running Steam client;
    # the emulated client recipes give it one (Don't Scream Together qualified with steamclient@hd).
    ('Unable to find Steam process', 'steam-init', UNSTEAM_REASON),
    # 24/12/2026 (Tower Networking Inc. 0.13.5, Godot): the game checks its steam_api64.dll and quits at once with
    # « ERROR: steamlib tampered. » in godot.log; qualified with the emulated client behind the game's own library.
    ('steamlib tampered', 'steam-api-locked', STEAM_API_CHECKED_REASON),
    ('Direct launch is not allowed', 'launch-data', 'Le jeu refuse un lancement direct : arguments du lanceur requis'),
    # PEAK GDK 3.0.0 (December 2026): « Failed to load xgameruntime.dll. Error code: 126 » before the menu.
    ('Failed to load xgameruntime.dll', 'gdk-runtime', 'Runtime Xbox (xgameruntime.dll) absent sous Proton : édition Microsoft Store (GDK)'),
    # gamescope 3.16.20 aborts when the game closes its last window and opens another (a launcher or a dialog, then
    # the game): KWin drops it for « attached a buffer before configure event » (upstream #2391; TerraTech, Cube World,
    # 9 December 2026). A transition window (splitdeck_keep_window) avoids it.
    # gbe_fork's box for an interface version it does not serve (The Darkness II, 9 December 2026).
    ('CALLER FN=', 'steam-interface', 'Interface Steam inconnue de l’émulateur : liste d’interfaces de l’époque du jeu nécessaire'),
    ('IWaitable hung up', 'gamescope-transition', 'Le compositeur imbriqué s’est arrêté quand le jeu a changé de fenêtre'),
    ('waylandres but no win', 'gamescope-transition', 'Le compositeur imbriqué s’est arrêté quand le jeu a changé de fenêtre'),
    # 24/12/2026 (Knockout Party, Hand Simulator: Survival): gamescope aborts (code -6) on an input sent while the launch
    # window is up; both played with the transition window (@keep).
    ('Unhandled libei event', 'gamescope-transition', GAMESCOPE_EI_REASON),
    ('Unhandled event EI_EVENT_SYNC', 'gamescope-transition', GAMESCOPE_EI_REASON),
    # 12/12/2026: what the engines write in each player's profile (engine_logs.py, read by main._session_logs).
    # Unity Player.log, Photon Fusion refused on the publisher's cloud: Dumb Ways to Build, Frog Sqwad, PC Store Together
    # (« CustomAuthenticationFailed »), Roadside Research (« error response from Steam »), Last Pirates Die Together
    # (« Authentication type 'None' not supported »).
    ('CustomAuthenticationFailed', 'photon-auth', 'Réseau Photon Fusion de l’éditeur : authentification Steam requise'),
    ('error response from Steam', 'photon-auth', 'Réseau Photon Fusion de l’éditeur : authentification Steam requise'),
    ("Authentication type 'None' not supported", 'photon-auth', 'Réseau Photon Fusion de l’éditeur : authentification Steam requise'),
    # Ghost Exile: « ReturnCode 32757 (Max CCU of 1 reached) » on the edition's shared Photon application.
    ('Max CCU', 'photon-ccu', 'Compte Photon de l’édition saturé : serveur Photon local nécessaire'),
    # 27/12/2026 (Rogue Shift, Photon PUN): on the local Photon server the client connected, set up encryption, then
    # left with « Photon Disconnected: ClientTimeout »; the publisher's cloud played. The other Photon network is tried.
    ('ClientTimeout', 'photon-timeout', 'Serveur Photon sans réponse (ClientTimeout) : l’autre réseau Photon à essayer'),
    # Void Crew with a shared Steam client: « UserId already joined the specified game ».
    ('UserId already joined', 'same-identity', SAME_IDENTITY_REASON),
    # Happy's Humble Burger Cult: « +connect_lobby » read in Awake, before Steam is ready.
    ('Steamworks is not initialized', 'lobby-too-early', 'Le jeu lit la jonction avant que Steam soit prêt : invitation Steam à essayer'),
    ('at LobbyHandler.OnLobbyEnterSuccess', 'invite-too-early', 'L’invitation est arrivée avant que le jeu soit prêt : invitation plus tardive à essayer'),
    # Unreal CrashContext: Blazing Sails and Return to Moria (libcef.dll without dxva2.dll under GE-Proton 11-12).
    # 24/12/2026 (Force of Nature 1.1.20, SlimDX): Wine's own words when its d3dcompiler cannot compile an effect; the
    # game stops before its title. Microsoft's d3dcompiler_43 in each prefix (prefix_components.py, June 2010).
    ('E5017: Aborting due to not yet implemented feature', 'd3dcompiler', D3DCOMPILER_REASON),
    # 27/12/2026 (Collapsed, Unity 32-bit): under GE-Proton 11 a second instance froze or crashed when both players
    # loaded their base (« GetThreadContext failed » from the crash handler); both played under UMU-Proton 10.
    ('GetThreadContext failed', 'wine-thread', 'Plantage de Wine (GetThreadContext failed) : même essai sous l’autre Proton'),
    ('0xc06d007e', 'delayload', 'Bibliothèque à chargement différé absente (0xc06d007e) : Proton avec dxva2 à essayer'),
    # Trail & Error: the Development build started against the Shipping data (« ObjectSerializationError »).
    ('ObjectSerializationError', 'unreal-content', 'Exécutable et données du jeu incohérents : vérifier l’exécutable choisi et l’édition'),
    # Hover (Unity 5.6 Mono): XmlSerializer's generation fails; MONO_XMLSERIALIZER_THS=no removed it.
    ('Windows mono path not found', 'mono-xml', 'Sérialisation XML de Mono en échec : variante MONO_XMLSERIALIZER_THS=no à essayer'),
)
# 12/12/2026: signatures that tell why the players did not meet; the players' « séparés » answer keeps them (main.py).
ENGINE_JOIN_SIGNATURES = ('photon-auth', 'photon-ccu', 'photon-timeout', 'same-identity', 'lobby-too-early', 'invite-too-early', 'eos-join-refused',
                          'playfab', 'gog-galaxy', 'steam-auth')
# 19/12/2026: the same for an edition refused by the game's service, a web API ticket the emulator does not give, online
# play refused at a capped frame rate (EARLY_LOG_SIGNATURES).
LATE_JOIN_SIGNATURES = ('edition-outdated', 'webapi-ticket', 'frame-rate',
                        # Third batch: Unreal's own log (engine_logs.unreal_logs): the guest's connection failed, EOS
                        # refused the emulator's Steam ticket.
                        'ue-join-failed', 'eos-token')
# 19/12/2026: the hints (EARLY_LOG_SIGNATURES written during a longer session) that a « séparés » answer turns into the outcome.
HINT_SIGNATURES = (*ENGINE_JOIN_SIGNATURES, *LATE_JOIN_SIGNATURES, 'service-auth')
# 19/12/2026: lines a healthy session may also write (a service refusal before an offline menu, an update notice on a
# menu that still works). Matched case-insensitively, they decide the outcome only when the session lasted less than
# ``min_run`` or the line came through Wine's message boxes (« :msgbox: »). In a longer session they are kept as a hint
# (``hint``, ``hint_reason``) that a « séparés » answer uses when its signature is a join one (main.py).
EARLY_LOG_SIGNATURES = (
    # The Survivalists OF 1.1.13 (Unity 32 bits, BootFlow.Awake): both games quit before the menu.
    (r'Steam does not appear to be installed', 'steam-init', STEAM_INIT_REASON),
    (r'Failed to initiali[sz]e Steam API', 'steam-init', STEAM_INIT_REASON),
    (r'SteamApi_Init returned false', 'steam-init', STEAM_INIT_REASON),
    (r'DllNotFoundException: steam_api', 'steam-init', STEAM_INIT_REASON),
    # A shared Steam client: the guest is refused as the host's own account (EOS « Room not found! »; The Survivalists'
    # Russian « could not connect to the owner »; « already joined » tied to the user or the lobby, never alone).
    (r'Room not found', 'same-identity', SAME_IDENTITY_REASON),
    (r'Не удалось подключиться к владельцу', 'same-identity', SAME_IDENTITY_REASON),
    (r'\b(?:userid|lobby)\b[^\n]*already joined|already joined[^\n]*\blobby\b', 'same-identity', SAME_IDENTITY_REASON),
    # Publisher services that refuse the emulated account (Vermintide 2, Mycopunk, Phasmophobia, Victoria 3, SpyParty,
    # Friends vs Friends, PEAK Luxon…): the same LAN-only fallback as the coordinator's 401 (install_checks.SERVICE_AUTH).
    (r'Backend rejected the challenge', 'service-auth', SERVICE_REFUSED_REASON),
    (r'Failed SES authentication', 'service-auth', SERVICE_REFUSED_REASON),
    (r'Linking Steam account failed', 'service-auth', SERVICE_REFUSED_REASON),
    (r'CloudCodeException', 'service-auth', SERVICE_REFUSED_REASON),
    (r'Paradox Account is required', 'service-auth', SERVICE_REFUSED_REASON),
    (r'You must be logged into ProNet', 'service-auth', SERVICE_REFUSED_REASON),
    (r'Game under maintenance', 'service-auth', SERVICE_REFUSED_REASON),
    (r'Steam Login Error', 'service-auth', SERVICE_REFUSED_REASON),
    (r'Could not sign in to multiplayer services', 'service-auth', SERVICE_REFUSED_REASON),
    # Editions older than what the game's service accepts (Feather Party 0.0.11.7, Bloons TD 6, Mycopunk): no recipe
    # changes the build the service checks (the Online-Fix BuildId is already reported on every emulated row).
    (r'Incorrect game version', 'edition-outdated', EDITION_OUTDATED_REASON),
    (r'An update is required to continue', 'edition-outdated', EDITION_OUTDATED_REASON),
    (r'VERSION UPDATE.{0,200}download the new patch', 'edition-outdated', EDITION_OUTDATED_REASON),
    (r'A new update is available\. Please restart', 'edition-outdated', EDITION_OUTDATED_REASON),
    (r'The demo period is over', 'demo-expired', DEMO_EXPIRED_REASON),
    (r'can.t be executed directly\. Run the app instead', 'store-app', STORE_APP_REASON),
    # PEAK (December 2026): the game waits for GetAuthTicketForWebApi, which the emulator answers with nothing.
    (r'GetAuthTicketForWebApi[^\n]{0,120}\bnull\b|\bnull\b[^\n]{0,120}GetAuthTicketForWebApi', 'webapi-ticket', WEBAPI_TICKET_REASON),
    (r'Failed to get SteamAuthenticationTicket', 'webapi-ticket', WEBAPI_TICKET_REASON),
    # Demeo PC Edition (28/12/2026): the publisher's service checks the ticket with Steam (« Ticket for other app », 403).
    (r'Could not validate ticket with steam', 'webapi-ticket', WEBAPI_TICKET_REASON),
    # Dark Souls III OF: « Unable to start in online mode due to a detected frame rate issue » at the 30 fps limit.
    (r'frame rate issue', 'frame-rate', FRAME_RATE_REASON),
    # 19/12/2026, second batch (World in Conflict, Sudden Strike 4, Kingdom Gun…): a minimum window size the cell does not
    # reach. Early only: a healthy log may list the resolutions it supports.
    (r'Unsupported resolution', 'resolution', RESOLUTION_REASON),
    (r'minimum resolution', 'resolution', RESOLUTION_REASON),
    (r'requires a display of at least', 'resolution', RESOLUTION_REASON),
    # 19/12/2026, third batch (P10): Unreal's own log (Saved/Logs, engine_logs.unreal_logs), its lines after the guest was
    # welcomed or the game began to exit already left out. The guest's pending connection to the host failed (Everwind,
    # Entropy Survivors, UpGun, Deadzone, RV There Yet…).
    (r'PendingConnectionFailure|TravelFailure', 'ue-join-failed', UE_JOIN_FAILED_REASON),
    # The host's EOS session was not found through the EOS net driver: the same plain IP fallback as EOS_Sessions_NotAllowed.
    (r'NetDriverEOS.{0,300}SE_HOST_NOT_FOUND|SE_HOST_NOT_FOUND.{0,300}NetDriverEOS', 'eos-join-refused', EOS_JOIN_REFUSED_REASON),
    # EOS refused the emulator's Steam ticket at login (Everwind « EOS_Connect_ExternalTokenValidationFailed »).
    (r'ExternalTokenValidationFailed', 'eos-token', EOS_TOKEN_REASON),
    # 24/12/2026 (S.O.N.A.R., Nomad Drive): the host's EOS lobby refused the guest, unknown to it; EOS Reimagined introduces
    # each player to the others (eosr.py). Early only, as the other EOS join lines.
    (r'\bLobbyNotOwner\b', 'eos-token', EOS_LOBBY_OWNER_REASON),
    # 24/12/2026 (You Suck at Parking, Clone Drone in the Danger Zone, Raft 1.1.01): PlayFab's error 101 on the emulator's
    # Steam ticket. Early only: the words alone are too common to decide a long session.
    (r'\bInvalid ticket\b', 'playfab', 'Connexion PlayFab de l’éditeur impossible : PlayFab local à essayer'),
    # P12: GOG Galaxy's sign-in, the dialog's own words (Gordian Quest, Sniper Elite V2, Sudden Strike 4 GOG).
    (r'Could not establish a connection to GOG', 'gog-galaxy', GOG_GALAXY_REASON),
    # P12: an Epic build that only starts from its account launcher (Northgard Epic).
    (r'Launch (?:the )?game from EOSAuthLauncher', 'epic-launcher', EPIC_LAUNCHER_REASON),
    # 28/12/2026 (Verdun Online-Fix, Epic Games Store build with a leftover Steam library): the game reads the Epic
    # launcher's command line (« No argument named -epicusername was passed ») and stops before its menu, whatever the
    # Steam recipe or the edition's loader. Same outcome as the line above.
    (r'No argument named -epic(?:username|userid|app|env)\b', 'epic-launcher', EPIC_LAUNCHER_REASON),
    # 19/12/2026, fourth batch: a launcher that rewrites the Steam API in the game folder at each start, refused by the
    # isolated API mounted read-only over it (Rising World 0.9.6, Java SteamLoader: « java.io.FileNotFoundException:
    # Z:\\…\\steam_api64.dll (Access denied) »). The recipes that leave the game's own library in place.
    (r'steam_api(?:64)?(?:\.dll)?[^\n]{0,200}(?:Access (?:is )?denied|Accès refusé|AccessDenied)'
     r'|(?:Access (?:is )?denied|Accès refusé|AccessDenied)[^\n]{0,200}steam_api(?:64)?\.dll'
     r'|FileNotFoundException[^\n]{0,300}steam_api(?:64)?\.dll', 'steam-api-locked', STEAM_API_LOCKED_REASON),
)
# 19/12/2026, fourth batch: hints that say why the game never showed itself: a « rien » answer turns them into the outcome
# (main.py) instead of the launch dialog guess (« @dialog »).
NOT_STARTED_HINTS = ('steam-api-locked',)
# 19/12/2026, third batch (P10): the guest was welcomed by the host in Unreal's log, or House Always Wins' « Join
# succeeded »: the players' games met (``met`` on the verdict).
MET_LINES = re.compile(r'Welcomed by server|Join succeeded', re.I)
EARLY_LOG_PATTERNS = tuple((re.compile(text, re.I | re.S), key, message) for text, key, message in EARLY_LOG_SIGNATURES)
# 19/12/2026, second batch. The Online-Fix loader's own box when the client library would not load, error 998: before
# 0.3.111 (shared Steam with UMU_USE_STEAM=0 under GE-Proton 11, VOID_CREW_DIAGNOSTIC) it came from GE's script turning
# lsteamclient off. Matched on a message box line only, with both texts on it, before the « steamclient » row (How to
# Fish, error 126, keeps that one). Its follow-up is the other Proton once, then the usual chain.
ONLINEFIX_998 = re.compile(r':msgbox:[^\n]*(?:Failed to load original steamclient[^\n]*\b998\b|\b998\b[^\n]*Failed to load original steamclient)', re.I)
# « Initialization error » alone is ambiguous (Eden Crafters' 32-bit exe, Castle Crashers, Duck Game): only a box that
# names OnlineFix, and only as the reason, the chain unchanged.
ONLINEFIX_INIT = re.compile(r':msgbox:[^\n]*(?:Initiali[sz]ation error[^\n]*OnlineFix|OnlineFix[^\n]*Initiali[sz]ation error)', re.I)
# Wine's loader when a library the executable imports is missing (WINEDEBUG « err+module », plan.WINE_MESSAGE_BOXES):
# « err:module:import_dll Library MSVCP140.dll (which is needed by L"Z:\\...\\Game.exe") not found ». Read only for a
# session that ended early (an optional plugin may fail to import in a game that runs).
IMPORT_DLL = re.compile(r'err:module:import_dll\s+Library\s+([^\s()\\/"]+\.dll)\b[^\n]*not found', re.I)
IMPORT_DLL_MAX = 8
# What a missing library's name leads to (next_candidate, ``missing_dll``).
MISSING_DLL_REDIST = re.compile(r'(?i)(?:msvcp|msvcr|vcruntime|vcomp|mfc|concrt|ucrtbase|api-ms-win-crt-|openal32)')
MISSING_DLL_DXVA2 = re.compile(r'(?i)(?:dxva2|mf[a-z0-9]*)\.dll$')
MISSING_DLL_D3DX9 = re.compile(r'(?i)(d3dx9_\d+|d3dcompiler_43)\.dll$')
MISSING_DLL_GDK = re.compile(r'(?i)xgameruntime')
# 19/12/2026 (P4): an engine line, in a session that ended early, that names the window size as the problem.
RESOLUTION_HINT = re.compile(r'(?i)\b(?:resolution|screen size)\b[^\n]{0,80}\b(?:too (?:low|small)|not supported|unsupported|'
                             r'invalid|below)\b|\b(?:invalid|unsupported)\b[^\n]{0,40}\b(?:resolution|screen size)\b')
# 19/12/2026 (P5): a memory step that spaces the players' starts (``@stagger``), a hypothesis not replayed yet.
STAGGER_PAUSE = 90
# 19/12/2026: signatures after which no recipe or variant changes the outcome (the reason names the edition).
STOP_SIGNATURES = ('gdk-runtime', 'edition-outdated', 'demo-expired', 'store-app', 'webapi-ticket', 'epic-launcher')
# The order of recipes with an emulator per player (same-identity; « séparés » after the shared client, P6).
INVENTORY_LOADER_REASON = ('inventaire Steam d’Online-Fix (Inventory=true, inventory.json) : chargeur gardé en premier, '
                           'l’émulateur seul laisse le joueur sans objets (Dice Kingdoms)')
OWN_IDENTITY_KINDS = ('api-loader', 'api', 'of-steamclient', 'steamclient')
# 12/12/2026 (Hover): Mono's XmlSerializer without its background generation thread (« @mono »).
# MONO_XML_ENV: defined below with the @monoxml variant (same variable for @mono).
LABELS = {
    'api': 'API Steam isolée par joueur',
    'api-loader': 'API Steam isolée et chargeur Online-Fix (SteamStub)',
    'steamclient': 'Steam émulé, API d’origine du jeu',
    'of-steamclient': 'Chargeur Online-Fix et Steam émulé',
    'api-invite': 'API Steam isolée expérimentale (invitations)',
    'shared': 'Recette Online-Fix, client Steam partagé',
    'store-steam': 'Édition Microsoft Store : chargeur Online-Fix et Steam émulé',
    'store-lan': 'Édition Microsoft Store : LAN ou IP, réseau séparé par joueur',
    'lan': 'Jeu sans Steam : LAN ou IP, réseau séparé par joueur',
    # meet.py (10 December 2026): the engine hosts and joins from its command line.
    'lan-cli': 'Jeu sans Steam : hébergement et jonction par la ligne de commande',
}
# When a candidate is worth trying: after a launch that failed, or once the game runs but the players do not meet.
WHEN = {'api': 'demarrage', 'api-loader': 'demarrage', 'steamclient': 'demarrage', 'of-steamclient': 'demarrage',
        'api-invite': 'jonction', 'shared': 'demarrage', 'store-steam': 'demarrage', 'store-lan': 'demarrage',
        'lan': 'demarrage', 'lan-cli': 'demarrage'}

# « @low » (10 December 2026): the engine's lowest quality on its command line, and less video memory reported by DXVK
# (DXVK_CONFIG, DXVK 2.3 and later) so that the game picks smaller textures. Unity matches the quality level by name.
LOW_ARGS = {'unity': '-screen-quality "Very Low"',
            # Unreal (12/12/2026): « @low » added nothing on the command line. The scalability groups through -ExecCmds,
            # the syntax of the qualified handlers (nuclear-nightmare, cuffbust, the-headliners, murky-divers). Their
            # note says ExecCmds alone did not change the menu's settings in Nuclear Nightmare: hypothesis kept in @low.
            'unreal': '-ExecCmds="sg.ResolutionQuality 50,sg.ViewDistanceQuality 0,sg.AntiAliasingQuality 0,'
                      'sg.ShadowQuality 0,sg.PostProcessQuality 0,sg.TextureQuality 0,sg.EffectsQuality 0,sg.FoliageQuality 0"'}
LOW_ENV = 'DXVK_CONFIG=dxgi.maxDeviceMemory=1024;dxgi.maxSharedMemory=1024'
# dxvk.maxMemoryBudget (12/12/2026, report 08): dxgi.maxDeviceMemory only reports less memory (Dirty Business read
# « VRAM: 1024 MB » and still filled 7449 of 8192 MiB). The budget keeps each instance under its share of the card:
# (VRAM − 1400 MiB for gamescope and the desktop) / 2 players, 1024 MiB at least; 3396 MiB on the test machine's 8 GiB card. A DXVK
# that does not know the option (UMU-Proton 10's 2.5.1) ignores it.
LOW_PLAYERS = 2
LOW_VRAM_RESERVE = 1400
LOW_VRAM_DEFAULT = 8192
# Unity Mono's XmlSerializer (12/12/2026, Hover 1.7.2, qa-hover-mono-2305): « Windows mono path not found » stopped the
# saves; MONO_XMLSERIALIZER_THS=no removed the trace from both Unity logs. One game only: a variant, @monoxml.
MONO_XML_ENV = ('MONO_XMLSERIALIZER_THS', 'no')
# Unity takes the quality level by its name and ignores a name the game does not declare. « Very Low » is only the
# built-in pipeline's default: 4 of 28 Unity games declare it. Dirty Business (Unity
# 6000.3, URP template) has High Fidelity, Balanced and Performant, and stayed at High Fidelity under @low before
# being killed for want of memory. The names are length-prefixed strings in globalgamemanagers; the lowest found
# wins, « Very Low » stays when none is.
UNITY_LOW_QUALITIES = ('Very Low', 'Lowest', 'Low', 'Performant', 'Performance', 'Fastest', 'Fast')
UNITY_QUALITY_SCAN_MAX = 64 * 1024 * 1024

# Microsoft Store editions (9 December 2026: Mount & Blade: Warband OF 1.174 « GDK », Rise of Nations: Extended Edition
# OF 1.0.16.2 UWP). File names in lower case.
GDK_LIBRARIES = ('xgameruntime.thunks.dll', 'xcurl.dll')
# 13/12/2026, Clone Drone in the Danger Zone (two Online-Fix editions, Unity): the Unity GDK plugin
# « XGamingRuntimeThunks.dll » loads Windows' Gaming Runtime (« XGameRuntimeInitialize 0x89240101 », endless loading).
GDK_UNITY_THUNKS = 'xgamingruntimethunks.dll'
GDK_THUNKS = ('xgameruntime.thunks.dll', GDK_UNITY_THUNKS)
GDK_FILES = ('microsoftgame.config', *GDK_LIBRARIES, GDK_UNITY_THUNKS)
APPX_FILES = ('appxmanifest.xml', 'appxblockmap.xml', 'appxsignature.p7x')
XBOX_FILES = ('party.dll', 'partywin.dll', 'partyxboxlive.dll', 'playfabmultiplayeruwp.dll', 'playfabmultiplayerwin.dll',
              'playfabmultiplayergdk.dll', 'xcurl.dll', 'libhttpclient.gdk.dll')
STORE_KINDS = {'gdk': 'GDK', 'uwp': 'UWP', 'store': 'Microsoft Store'}
RUNTIME_NAME = re.compile(rb'(?i)x(?:\0)?g(?:\0)?a(?:\0)?m(?:\0)?e(?:\0)?r(?:\0)?u(?:\0)?n(?:\0)?t(?:\0)?i(?:\0)?m(?:\0)?e')
RUNTIME_SCAN_MAX = 512 * 1024 * 1024
# Older Online-Fix loaders (32-bit OnlineFix.dll, 2019-2021) stop with this message unless a window titled « Steam »
# exists (FindWindowA(NULL, "Steam"), Men of War: Assault Squad 2, 9 December 2026).
STEAM_WINDOW_MESSAGE = b'Steam is not launched'
STEAM_WINDOW_SCAN_MAX = 64 * 1024 * 1024
STEAM_WINDOW_REASON = ('le correctif Online-Fix cherche la fenêtre « Steam » du client : jeu lancé par steam.exe de Proton '
                       '(lsteamclient coupé, Steam émulé par joueur)')
FAKE_APPID_REASON = ('{ini} : FakeAppId mis à {appid} pour la session, le chargeur Online-Fix gardé ne présente plus le jeu '
                     'en Spacewar (480) à l’émulateur')
# One literal: the panel's translation table (src/i18n.ts) is checked against the backend's text.
DIRECTML_REASON = 'Unreal : DirectML livré (module NNE), coupé (directml=d) ; l’inférence reste sur le processeur (A Game About Chopping Trees)'
# Candidate variants that change only how the players meet, not how the game starts (next_candidate after a failure).
JOIN_ONLY_VARIANTS = ('lobby', 'friend', 'invite', 'net')
BOLT_NET_REASON = 'Photon Bolt : port UDP fixe de l’hôte, chaque joueur dans son propre réseau (Garden Paws)'
GDK_RUNTIME_BLOCKED = 'Édition Microsoft Store (GDK) : le runtime Xbox (xgameruntime.dll) manque sous Proton, le jeu ne démarre pas ; prendre l’édition Steam du jeu'
# What a game keeps in its own folder, read at the game folder, the executable's folder and one level below the game
# folder (Barony « savegames », FlatOut 2 « Savegame », Ember Knights « <exe>_Data/SaveData », Spelunky 2 « savegame.sav »,
# Ale and Tale Tavern's shared « settings.json »). Both players would write the same files: each gets a copy of the
# folder (splitdeck_game_overlay). Logs are left out: two players sharing one is harmless.
WRITE_DIRS = {'save', 'saves', 'savegame', 'savegames', 'savedata', 'savefiles', 'saved', 'savedgames', 'saved games',
              'profiles', 'profile', 'userdata', 'playerdata',
              # 19/12/2026 (P12): saves and records kept in the game folder by Starbound, Barony, Besiege, Labyrinthine.
              'storage', 'players', 'replays', 'scores', 'profilecollections', 'savedmachines',
              # 19/12/2026, fourth batch: the worlds a game generates in its own folder (Rising World 0.9.6, Java: two
              # players generating « Worlds/New World » in one shared folder stayed at 0 %).
              'worlds'}
WRITE_FILES = {'settings.json', 'settings.ini', 'settings.cfg', 'options.ini', 'options.txt', 'options.cfg', 'config.ini',
               'prefs.ini', 'preferences.ini', 'user.cfg',
               # 19/12/2026, fourth batch: a Java game's settings beside its jar (Rising World).
               'config.properties'}
WRITE_SUFFIXES = ('.sav', '.save')
STORE_NOTICE = ('Xbox Live : la connexion à un compte Microsoft n’existe pas sous Proton et aucun émulateur libre ne la '
                'remplace ; seul un mode LAN ou IP directe du jeu peut réunir les joueurs')


# ---------------------------------------------------------------------------------------------------------------- files

CONNECT_LOBBY_REASON = ('le jeu rejoint un salon Steam passé par « +connect_lobby » : l’invité démarre dans le salon '
                        'de l’hôte dès qu’il existe (l’hôte crée sa partie d’abord)')
CONNECT_LOBBY_LIMIT = 128 * 1024 * 1024
CONNECT_LOBBY_EXE_LIMIT = 512 * 1024 * 1024
CONNECT_LOBBY_TOKENS = (b'+connect_lobby', '+connect_lobby'.encode('utf-16-le'))
# 12/12/2026: any case, ASCII or UTF-16 (Conan Unconquered's ClientG.exe reads « +CONNECT_LOBBY »).
CONNECT_LOBBY_RE = re.compile(rb'\+connect_lobby|\+\x00c\x00o\x00n\x00n\x00e\x00c\x00t\x00_\x00l\x00o\x00b\x00b\x00y\x00', re.I)
# 12/12/2026: a native game's own Steam callback for « join a friend » (MSVC type names of CCallback<…_t>); never read in
# steam_api*.dll, which names every callback. Unreal is left out: OnlineSubsystemSteam registers it for every game.
FRIEND_JOIN_RE = re.compile(rb'GameLobbyJoinRequested_t|GameRichPresenceJoinRequested_t')
# 12/12/2026: Unreal's EOSPlus subsystem logs into EOS with the Steam ticket, which Epic refuses from the emulator
# (Everwind: EOS_Connect_ExternalTokenValidationFailed, 401, analysis 02).
EOS_PLUS_RE = re.compile(rb'OnlineSubsystemEOSPlus|O\x00n\x00l\x00i\x00n\x00e\x00S\x00u\x00b\x00s\x00y\x00s\x00t\x00e\x00m\x00'
                         rb'E\x00O\x00S\x00P\x00l\x00u\x00s\x00')
FRIEND_JOIN_REASON = ('le jeu rejoint un ami par l’invitation Steam (GameLobbyJoinRequested) : invitation au salon de '
                      'l’hôte remise à chaque invité')
NGO_FRIEND_REASON = 'Netcode for GameObjects sur le transport Steam Facepunch : l’invité rejoint par l’invitation au salon de l’hôte, la liste des parties ne relie pas sa connexion à l’hôte'
FRIEND_FIRST_REASON = ('bibliothèque Steam Heathen ou Facepunch : « +connect_lobby » peut être lu avant le démarrage de '
                       'Steam (Happy’s Humble Burger Cult), l’invitation au salon est essayée d’abord')


def _connect_lobby(root: Path, files: list[str], exe_rel: str) -> str:
    """Relative path to Unity code containing « +connect_lobby », or ''. Read at most 128 MiB per file."""
    names = [path for path in files if path.endswith(('_Data/Managed/Assembly-CSharp.dll',
                                                      '_Data/il2cpp_data/Metadata/global-metadata.dat'))]
    # Unity projects can put game code in a named assembly, for example RailRoute.dll beside Assembly-CSharp.dll.
    exe = Path(exe_rel)
    managed = (exe.parent / f'{exe.stem}_Data' / 'Managed').as_posix().casefold()
    stem = re.sub(r'[^a-z0-9]', '', exe.stem.casefold())
    for path in files:
        lower = path.casefold()
        if not lower.startswith(managed + '/') or not lower.endswith('.dll'):
            continue
        assembly = Path(lower)
        if assembly.parent.as_posix() == managed and re.sub(r'[^a-z0-9]', '', assembly.stem) == stem and stem:
            names.insert(0, path)
    keep = max(len(token) for token in CONNECT_LOBBY_TOKENS) - 1
    for name in names[:4]:
        try:
            with open(root / name, 'rb') as stream:
                tail, read = b'', 0
                while read < CONNECT_LOBBY_LIMIT:
                    chunk = stream.read(4 * 1024 * 1024)
                    if not chunk: break
                    read += len(chunk)
                    data = tail + chunk
                    if CONNECT_LOBBY_RE.search(data): return name
                    tail = data[-keep:]
        except OSError:
            continue
    return ''


def _connect_lobby_exe(root: Path, exe_rel: str) -> str:
    """The Unreal executable when its engine code reads « +connect_lobby » (OnlineSubsystemSteam, a UTF-16 string; The
    House Always Wins, 10 December 2026), else ''. 512 MiB read at most: shipping executables reach 330 MB.
    Any case since 12 December 2026 (``_exe_tokens``)."""
    return exe_rel if 'connect_lobby' in _exe_tokens(root, exe_rel, {'connect_lobby': CONNECT_LOBBY_RE}) else ''


# 12/12/2026: one bounded read of an executable for several signs (« +connect_lobby » in any engine, a native « join a
# friend » callback, Unreal's EOSPlus).
def _exe_tokens(root: Path, exe_rel: str, patterns: dict, limit: int = CONNECT_LOBBY_EXE_LIMIT) -> set[str]:
    """The keys of ``patterns`` (compiled bytes expressions) found in the file, read by 8 MiB chunks with an overlap."""
    found: set[str] = set()
    keep = 128
    try:
        path = root / exe_rel
        if path.is_symlink(): return found
        with open(path, 'rb') as stream:
            tail, read = b'', 0
            while read < limit and len(found) < len(patterns):
                chunk = stream.read(8 * 1024 * 1024)
                if not chunk: break
                read += len(chunk)
                data = tail + chunk
                found |= {key for key, pattern in patterns.items() if key not in found and pattern.search(data)}
                tail = data[-keep:]
    except OSError:
        pass
    return found


def _connect_lobby_pck(root: Path, files: list[str], exe_rel: str) -> str:
    """12/12/2026: a Godot pack beside the executable whose scripts name « +connect_lobby » (plain text only: a script
    exported as tokens may hide it), or ''. 128 MiB read at most."""
    exe = Path(exe_rel)
    want = (exe.parent / f'{exe.stem}.pck').as_posix().casefold().removeprefix('./')
    pack = next((path for path in files if path.casefold() == want), '')
    if not pack: return ''
    return pack if 'connect_lobby' in _exe_tokens(root, pack, {'connect_lobby': CONNECT_LOBBY_RE}, CONNECT_LOBBY_LIMIT) else ''


def _skip_words(root: Path, own: str = '') -> tuple:
    """SKIP_WORDS without those the game folder's own name or the executable's path contains (« CRACK », 10 December
    2026: the game ships in CRACK/CRACK.exe with CRACK_Data beside it)."""
    own = (root.name + '/' + own).casefold()
    return tuple(word for word in SKIP_WORDS if word not in own)


def _walk(root: Path, depth: int = WALK_DEPTH, limit: int = WALK_LIMIT, own: str = '') -> list[str]:
    """Relative POSIX paths of the files under the game folder, links and installer folders left out, bounded."""
    out, stack, seen = [], [(root, 0, '')], 0
    # A skip word in the game's own name is not a spare copy: CRACK (App ID 4312190) ships in CRACK/CRACK.
    words = _skip_words(root, own)
    while stack and seen < limit:
        folder, level, prefix = stack.pop()
        try: entries = sorted(os.scandir(folder), key=lambda entry: entry.name)
        except OSError: continue
        for entry in entries:
            seen += 1
            if seen > limit: break
            try:
                if entry.is_symlink(): continue
                relative = prefix + entry.name
                if entry.is_dir():
                    lower = entry.name.casefold()
                    if level < depth and lower not in SKIP_DIRS and not any(word in lower for word in words):
                        stack.append((Path(entry.path), level + 1, relative + '/'))
                elif entry.is_file():
                    out.append(relative)
            except OSError:
                continue
    return sorted(out)


def _pe(path: Path) -> dict:
    """Machine (64 or 32 bits) of a Windows executable, and whether SteamStub's ``.bind`` section is there."""
    try:
        with open(path, 'rb') as stream: head = stream.read(4096)
    except OSError:
        return {'bits': 0, 'steamstub': False}
    if head[:2] != b'MZ' or len(head) < 64: return {'bits': 0, 'steamstub': False}
    offset = int.from_bytes(head[60:64], 'little')
    if offset <= 0 or head[offset:offset + 4] != b'PE\0\0': return {'bits': 0, 'steamstub': False}
    machine = int.from_bytes(head[offset + 4:offset + 6], 'little')
    bits = 64 if machine in (0x8664, 0xAA64) else 32 if machine == 0x14C else 0
    return {'bits': bits, 'steamstub': steam_api.steamstub(path)}


def _small_text(path: Path, limit: int = 65536) -> str:
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > limit: return ''
        return path.read_bytes().decode('utf-8', 'replace').replace('\0', '')
    except OSError:
        return ''


def _interfaces(path: Path) -> int:
    """How many Steam interface versions a library carries (0: a wrapper, or not a Steam library)."""
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > INTERFACE_MAX: return 0
    except OSError:
        return 0
    text = steamemu.interfaces(path)
    return len(text.splitlines()) if text else 0


# 19/12/2026: Steam's lobby interface (ISteamMatchmaking, « SteamMatchMaking009 »), not the server browser's
# (« SteamMatchMakingServers002 »).
LOBBY_INTERFACE = re.compile(r'(?i)^SteamMatchMaking\d{3}$')


def _exe_lobby_interface(path: Path) -> str:
    """« no » when a native executable names at least 3 Steam interface versions (it was built against the C++ SDK, whose
    accessors put the version of each interface the game asks for in its code) and none is the lobby one; « yes » when it
    names it; '' when the executable names fewer (a wrapper, an engine that reaches Steam through another library)."""
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > INTERFACE_MAX: return ''
    except OSError:
        return ''
    names = steamemu.interfaces(path).splitlines()
    if len(names) < 3: return ''
    return 'yes' if any(LOBBY_INTERFACE.match(name) for name in names) else 'no'


VALVE = (b'Valve Corp', 'Valve Corporation'.encode('utf-16-le'))


def _valve(path: Path) -> bool:
    """Whether a library is Valve's own build (its version resource or signature names Valve). Emulators' builds
    carry interface names too, but do not load the Steam client a per-player emulator provides."""
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > INTERFACE_MAX: return False
        data = path.read_bytes()
    except OSError:
        return False
    return any(marker in data for marker in VALVE)


def _valid_relative(relative: str) -> bool:
    try:
        file_overrides.parse({relative: '__splitdeck_auto__'})
        return True
    except ValueError:
        return False


def _ancestors(root: Path, folder: Path) -> list[Path]:
    """``folder`` and its parents up to the game folder included."""
    out = [folder]
    while folder != root and root in folder.parents:
        folder = folder.parent
        out.append(folder)
    return out


# ----------------------------------------------------------------------------------------------------------- executable

def _shipping(files: list[str], folder: str = '') -> list[str]:
    """Unreal shipping executables of the project folders found in ``folder`` (the bootstrap's own folder; the game
    folder when empty). Bus Simulator 18 keeps everything in a wrapper folder (9 December 2026)."""
    prefix = re.escape(folder + '/') if folder else ''
    found = [path for path in files if re.fullmatch(prefix + r'[^/]+/Binaries/Win64/[^/]+-Win64-Shipping\.exe', path, re.I)]
    # A Shipping build renamed without its suffix (12/12/2026, Blazing Sails OF 21062022: BlazingSails.exe bootstrap,
    # BlazingSails/Binaries/Win64/BlazingSails-Win64.exe, CrashContext « BuildConfiguration=Shipping »): « <Project>-Win64.exe »
    # in its own project's Binaries/Win64, the only executable there, and only when no « -Shipping » one was found.
    if not found:
        for path in files:
            match = re.fullmatch(prefix + r'([^/]+)/Binaries/Win64/([^/]+)-Win64\.exe', path, re.I)
            if not match or match.group(1).casefold() != match.group(2).casefold(): continue
            folder_lower = path.rsplit('/', 1)[0].casefold() + '/'
            if sum(1 for other in files if other.casefold().startswith(folder_lower) and other.lower().endswith('.exe')
                   and '/' not in other[len(folder_lower):]) == 1:
                found.append(path)
    return found


def _development_build(root: Path, files: list[str], relative: str) -> str:
    """The Shipping executable beside an Unreal development build (« <Project>.exe » or « <Project>-Win64-DebugGame.exe »
    in ``Binaries/Win64``), else ''. Trail & Error OF 08072026 (12 December 2026): the edition kept the studio's
    Development build of 3 June next to the Shipping one of 8 July; the content, cooked for the latter, stopped the
    former at its first data asset (« ObjectSerializationError … Bad export index »). The staging manifest
    (``Manifest_NonUFSFiles_Win64.txt``) lists what the studio shipped: when it names the chosen executable, it stays."""
    match = re.fullmatch(r'((?:[^/]+/)*)[^/]+/Binaries/Win64/([^/]+)\.exe', relative, re.I)
    if not match or match.group(2).lower().endswith('-win64-shipping'): return ''
    folder = relative.rsplit('/', 1)[0] + '/'
    shipping = [path for path in files if path.lower().startswith(folder.lower())
                and re.fullmatch(r'[^/]+-Win64-Shipping\.exe', path[len(folder):], re.I)]
    if len(shipping) != 1: return ''
    for path in files:
        if Path(path).name.casefold() != 'manifest_nonufsfiles_win64.txt': continue
        prefix = path.rsplit('/', 1)[0] + '/' if '/' in path else ''
        if not relative.lower().startswith(prefix.lower()): continue
        listed = {line.split('\t', 1)[0].strip().replace('\\', '/').casefold()
                  for line in _small_text(root / path, 1 << 20).splitlines()}
        if relative[len(prefix):].casefold() in listed: return ''
    return shipping[0]


def _known(files: list[str]) -> set[str]:
    """Lower-case file paths, and every folder holding them as « folder/ »."""
    out = set()
    for path in files:
        parts = path.casefold().split('/')
        out.add('/'.join(parts))
        out.update('/'.join(parts[:index]) + '/' for index in range(1, len(parts)))
    return out


def _score_exe(path: str, known: set[str]) -> int:
    if NOT_GAME.search(Path(path).name): return -100
    stem = Path(path).stem.casefold()
    folder = str(Path(path).parent).casefold()
    prefix = '' if folder == '.' else folder + '/'
    score = 10 - path.count('/') * 3
    if f'{prefix}{stem}_data/' in known: score += 40
    if path.lower().endswith('-win64-shipping.exe'): score += 35
    if f'{prefix}unityplayer.dll' in known: score += 5
    return score


def _unity_beside(files: list[str], relative: str, folder: str) -> str:
    """The one Unity game (``<name>.exe`` with ``<name>_Data/``) in the chosen executable's folder, when the chosen one
    has no Unity data of its own, else ''."""
    prefix = folder + '/' if folder else ''
    stem = relative[len(prefix):].rsplit('.', 1)[0]
    names = set()
    for path in files:
        if not path.startswith(prefix): continue
        head, sep, _ = path[len(prefix):].partition('_Data/')
        if sep and '/' not in head: names.add(head)
    if stem in names: return ''
    present = set(files)
    games = [f'{prefix}{name}.exe' for name in sorted(names) if f'{prefix}{name}.exe' in present]
    return games[0] if len(games) == 1 and games[0] != relative else ''


def _choose_exe(root: Path, exe: Path, files: list[str], reasons: list[str]) -> tuple[str, float]:
    """The executable to run, relative to the game folder; a launcher or an Unreal bootstrap gives way to the game."""
    relative = exe.relative_to(root).as_posix()
    known = _known(files)
    folder = relative.rsplit('/', 1)[0] if '/' in relative else ''
    shipping = _shipping(files, folder)
    if len(shipping) == 1 and not relative.lower().endswith('-win64-shipping.exe') and \
            '/binaries/' not in ('/' + relative.lower()):
        reasons.append(f'Unreal : « {shipping[0]} » lancé directement plutôt que l’amorce « {relative} »')
        return shipping[0], 1.0
    development = _development_build(root, files, relative)
    if development:
        reasons.append(f'Unreal : « {relative} » est une compilation de développement laissée dans l’édition ; '
                       f'« {development} », livré avec le contenu, lancé à sa place')
        return development, 1.0
    engine = _xray_engine(files, relative)
    if engine and engine != relative:
        # Call of Pripyat GOG: Stalker-COP.exe starts the engine and leaves at once (9 December 2026).
        reasons.append(f'X-Ray : « {engine} » lancé directement plutôt que « {relative} »')
        return engine, 0.9
    if exe.name.casefold() == 'smartsteamloader.exe':
        # SmartSteamEmu's ini names the game it starts (Flight Simulator X: « Target = fsx.exe »).
        target = re.search(r'^\s*Target\s*=\s*([^\r\n]+?)\s*$', _small_text(exe.parent / 'SmartSteamEmu.ini'), re.I | re.M)
        if target:
            candidate = (exe.parent / target.group(1).replace('\\', '/')).resolve()
            if root in candidate.parents and candidate.is_file():
                chosen = candidate.relative_to(root).as_posix()
                reasons.append(f'« {exe.name} » (SmartSteamEmu) démarre « {chosen} » : lancé directement')
                return chosen, 0.9
    cheat = anticheat.detect(root, exe)
    if cheat and cheat['launcher'] and cheat['direct']:
        # EasyAntiCheat's bootstrapper names the game it starts (EasyAntiCheat/Settings.json).
        reasons.append(f'« {exe.name} » est le lanceur anti-triche ({", ".join(cheat["names"])}) : '
                       f'« {cheat["direct"]} » lancé directement')
        return cheat['direct'], 0.9
    # 13/12/2026, Independence War 2: the Flux engine's launcher (EdgeOfChaos.exe, a dialog with Play/Readme) exits after
    # starting bin/release/loader.exe, which the session would then lose; the loader is started directly.
    flux_loader = (folder + '/' if folder else '') + 'bin/release/loader.exe'
    if flux_loader in files and (root / folder / 'flux.ini').is_file() and relative != flux_loader:
        reasons.append(f'moteur Flux : « {flux_loader} » lancé directement plutôt que le lanceur « {relative} »')
        return flux_loader, 0.9
    unity = _unity_beside(files, relative, folder)
    if unity:
        # Crime Simulator OF (10 December 2026): GameDeck kept Launcher.exe, a .NET launcher with no Unity data, next to
        # « Crime Simulator.exe » and its « Crime Simulator_Data »; the game is started directly.
        reasons.append(f'« {exe.name} » n’est pas le jeu Unity : « {unity} » lancé directement')
        return unity, 0.9
    if NOT_GAME.search(exe.name):
        found = sorted((path for path in files if path.lower().endswith('.exe') and path != relative),
                       key=lambda path: (-_score_exe(path, known), path))
        if found and _score_exe(found[0], known) > 0:
            reasons.append(f'« {exe.name} » est un lanceur : « {found[0]} » choisi à sa place')
            return found[0], 0.7
    return relative, 1.0


def _writes_in_folder(root: Path, exe_rel: str) -> list[str]:
    """Folders and files the game keeps in its own folder (``WRITE_DIRS``, ``WRITE_FILES``), relative, links ignored."""
    out = set()

    def entries(folder: Path):
        try: return [entry for entry in os.scandir(folder) if not entry.is_symlink()]
        except OSError: return []

    # The root, then every folder between it and the executable: Unreal's <Project>/Saved sits beside Binaries/Win64
    # (The House Always Wins, 10 December 2026).
    parts = exe_rel.split('/')[:-1]
    folders = [root, *(root.joinpath(*parts[:index]) for index in range(1, len(parts) + 1))]
    for folder in folders:
        for entry in entries(folder):
            name = entry.name.casefold()
            relative = Path(entry.path).relative_to(root).as_posix()
            try:
                if entry.is_dir():
                    if name in WRITE_DIRS: out.add(relative)
                    else:
                        # One level below the root or the executable's folder: Unity's <exe>_Data/SaveData, Unreal's
                        # <Project>/Saved beside the executable (The House Always Wins, 10 December 2026).
                        out.update(Path(inner.path).relative_to(root).as_posix() for inner in entries(Path(entry.path))
                                   if inner.is_dir() and inner.name.casefold() in WRITE_DIRS)
                elif entry.is_file() and (name in WRITE_FILES or name.endswith(WRITE_SUFFIXES)):
                    out.add(relative)
            except OSError:
                continue
    return sorted(out)[:12]


def _launch_data(root: Path, exe: Path) -> tuple[str, str] | None:
    """The executable and arguments an Online-Fix ``launch_data.of`` asks for, relative to the game folder."""
    found = steam_api.launch_data(exe)
    if not found: return None
    wanted, args = found
    for folder in _ancestors(root, exe.parent):
        if (folder / 'launch_data.of').is_file():
            target = (folder / wanted)
            try: target = target.resolve()
            except OSError: return None
            if target.is_file() and root.resolve() in target.parents:
                return target.relative_to(root.resolve()).as_posix(), args
            return None
    return None


# 13/12/2026, Battlezone (2016) 1.08: the library kept Launcher/battlezone.exe, a 32-bit launcher, while the edition's
# run.bat at the game root (« bin\battlezone_dx11.exe ») starts the game itself, from the root.
BAT_LIMIT = 4096
BAT_NOISE = re.compile(r'^(?:@?echo\s+(?:off|on)|@?(?:rem\b|::).*|@?(?:cd\s+/d|cd|pushd)\s+"?%~dp0\\?"?|@?popd|@?exit(?:\s+/b)?(?:\s+\d+)?)$', re.I)
BAT_RUN = re.compile(r'^@?(?:start\s+(?:"[^"]*"\s+)?(?:/(?:b|wait|d\s+"?%~dp0\\?"?)\s+)*)?'
                     r'(?:"(?P<quoted>[^"]+\.exe)"|(?P<plain>[^\s"]+\.exe))(?:\s+(?P<args>.*))?$', re.I)
BAT_NOT_GAME = re.compile(r'regsvr32|regedit|msiexec|reg\.exe|\.(?:bat|cmd|msi|reg)\b', re.I)


def _bat_launcher(root: Path, exe_rel: str, files: list[str]) -> tuple[str, str, str] | None:
    """The executable, arguments and name of the game root's only small .bat/.cmd when it runs one game executable."""
    try:
        bats = [entry for entry in os.scandir(root) if entry.name.lower().endswith(('.bat', '.cmd'))
                and entry.is_file(follow_symlinks=False)]
    except OSError:
        return None
    if len(bats) != 1: return None
    try:
        if bats[0].stat(follow_symlinks=False).st_size >= BAT_LIMIT: return None
        raw = Path(bats[0].path).read_bytes()[:BAT_LIMIT]
    except OSError:
        return None
    try: text = raw.decode('utf-8')
    except UnicodeDecodeError: text = raw.decode('cp1252', 'ignore')
    runs = []
    for line in text.replace('\0', '').splitlines():
        line = line.strip()
        if not line or BAT_NOISE.match(line): continue
        if BAT_NOT_GAME.search(line): return None
        found = BAT_RUN.match(line)
        if not found: return None  # any other command (cd elsewhere, set, call, if...) is not a plain start
        runs.append(found)
    if len(runs) != 1: return None
    found = runs[0]
    target = (found.group('quoted') or found.group('plain')).replace('\\', '/')
    if target.lower().startswith('%~dp0'): target = target[5:].lstrip('/')
    args = (found.group('args') or '').replace('%*', '').strip()
    if not target or target.startswith('/') or ':' in target or '%' in target or '%' in args or '"' in args: return None
    if NOT_GAME.search(Path(target).name): return None
    try: path = (root / target).resolve()
    except OSError: return None
    if not path.is_file():
        # Windows names are case-insensitive: the walked files give the real spelling.
        same = [item for item in files if item.casefold() == target.casefold()]
        if len(same) != 1: return None
        path = root / same[0]
        if path.is_symlink() or not path.is_file(): return None
    if root not in path.parents: return None
    chosen = path.relative_to(root).as_posix()
    if chosen.casefold() == exe_rel.casefold(): return None
    return chosen, args, bats[0].name


# 23/12/2026, Aquapark Tycoon: the library chose Aquapark Tycoon/bin/TycoonGame.exe; started from bin it stops on « Could
# not load Aquapark Tycoon data files ». The edition's START.bat (« bin\TycoonGame.exe --watermark %* ») starts it from the
# .bat's folder with --watermark. The .bat is read, never run, and used only when exactly one of them starts that executable.
BAT_START_LEVELS = 2  # the executable's folder and two above it, never above the game folder
BAT_START_FILES = 8
BAT_START_IGNORED = re.compile(r'(?:^|[ _.-])(?:_?common_?redist|redist|vc_?redist|vcredist|dxsetup|directx|setup|'
                               r'install|uninstall|unins\d*|prereq|dotnet|register|regsvr|fix_?repair)', re.I)
BAT_START_NOISE = re.compile(r'^(?:echo(?:[\s.].*)?|rem(?:\s.*)?|::.*|title(?:\s.*)?|setlocal(?:\s.*)?|endlocal|cls|'
                             r'pause|popd|exit(?:\s+/b)?(?:\s+\d+)?|chcp\s+\d+)$', re.I)
BAT_START_CD = re.compile(r'^(?:cd|chdir|pushd)(?:\s+/d)?\s+(?:"(?P<quoted>[^"]*)"|(?P<plain>\S+))$', re.I)
BAT_START_RUN = re.compile(r'^(?:start\s+(?:"[^"]*"\s+)?(?:/(?:b|wait|min|max|high|normal|abovenormal)\s+)*'
                           r'(?:/d\s*(?:"(?P<dq>[^"]*)"|(?P<dp>\S+))\s+)?(?:/(?:b|wait|min|max|high|normal)\s+)*)?'
                           r'(?:"(?P<quoted>[^"]+\.exe)"|(?P<plain>[^\s"]+\.exe))(?:\s+(?P<args>.*))?$', re.I)
BAT_START_PARAMS = re.compile(r'(?<!\S)%(?:\*|~?\d)(?!\S)')
BAT_START_REDIRECT = re.compile(r'(?<!\S)\d?>>?\s*(?:&\d|"[^"]*"|[^\s&|]+)|(?<!\S)<\s*(?:"[^"]*"|[^\s&|]+)')


def _bat_path(bat_folder: str, base: str, text: str) -> str | None:
    """A path a .bat names, relative to the game folder (``%~dp0`` is the .bat's folder, else ``base``); None outside."""
    text = text.replace('\\', '/').strip()
    if text.lower().startswith('%~dp0'): text, base = text[5:], bat_folder
    if text.startswith('/') or ':' in text or '%' in text: return None
    out: list[str] = []
    for part in (base + '/' + text).split('/'):
        if part in ('', '.'): continue
        if part == '..':
            if not out: return None
            out.pop()
        else: out.append(part)
    return '/'.join(out)


def _bat_start_read(root: Path, bat_rel: str, exe_rel: str) -> tuple[str, str] | None:
    """Working folder and fixed arguments when this .bat starts ``exe_rel`` once and does nothing else that matters."""
    bat_folder = Path(bat_rel).parent.as_posix()
    bat_folder = '' if bat_folder == '.' else bat_folder
    try:
        path = root / bat_rel
        if path.is_symlink() or path.stat().st_size >= BAT_LIMIT: return None
        raw = path.read_bytes()[:BAT_LIMIT]
    except OSError:
        return None
    try: text = raw.decode('utf-8-sig')
    except UnicodeDecodeError: text = raw.decode('cp1252', 'ignore')
    cwd, found = bat_folder, None
    for line in text.replace('\0', '').splitlines():
        line = line.strip().lstrip('@').strip()
        if not line or BAT_START_NOISE.match(line): continue
        line = ' '.join(BAT_START_REDIRECT.sub(' ', line).split())
        if not line: continue
        if re.search(r'[&|^]', line): return None  # chains, pipes and escapes: not a plain start
        cd = BAT_START_CD.match(line)
        if cd:
            folder = _bat_path(bat_folder, cwd, cd.group('quoted') if cd.group('quoted') is not None else cd.group('plain'))
            if folder is None: return None
            cwd = folder
            continue
        run = BAT_START_RUN.match(line)
        if not run: return None  # set, call, if, goto...: the start depends on more than a folder and arguments
        if found: return None  # a second program
        target = _bat_path(bat_folder, cwd, run.group('quoted') or run.group('plain'))
        if target is None or target.casefold() != exe_rel.casefold(): return None
        workdir = cwd
        start_dir = run.group('dq') if run.group('dq') is not None else run.group('dp')
        if start_dir is not None:
            workdir = _bat_path(bat_folder, cwd, start_dir)
            if workdir is None: return None
        args = ' '.join(BAT_START_PARAMS.sub(' ', run.group('args') or '').split())
        if '%' in args or '"' in args: return None
        found = (workdir or '.', args)
    return found


def _bat_start(root: Path, exe_rel: str) -> dict | None:
    """The one .bat/.cmd shipped beside the game (the executable's folder and two above) that starts that executable."""
    bats: list[str] = []
    for folder in _ancestors(root, (root / exe_rel).parent)[:BAT_START_LEVELS + 1]:
        relative = folder.relative_to(root).as_posix()
        if any(part.casefold() in SKIP_DIRS for part in Path(relative).parts): continue
        try: entries = sorted(os.scandir(folder), key=lambda entry: entry.name.casefold())
        except OSError: continue
        for entry in entries:
            try:
                if not entry.name.lower().endswith(('.bat', '.cmd')) or not entry.is_file(follow_symlinks=False): continue
            except OSError:
                continue
            if BAT_START_IGNORED.search(Path(entry.name).stem): continue
            bats.append(entry.name if relative == '.' else f'{relative}/{entry.name}')
            if len(bats) > BAT_START_FILES: return None
    found = [(bat, read) for bat in bats if (read := _bat_start_read(root, bat, exe_rel))]
    if len(found) != 1: return None  # none, or several launchers that may not agree
    bat, (workdir, args) = found[0]
    return {'bat': bat, 'workdir': workdir, 'args': args}


def _engine(root: Path, exe_rel: str, files: list[str]) -> tuple[str, str]:
    """('unity' | 'unreal' | 'godot' | 'other', 'il2cpp' | 'mono' | '')."""
    folder = str(Path(exe_rel).parent)
    prefix = '' if folder == '.' else folder + '/'
    stem = Path(exe_rel).stem
    lower = {path.casefold() for path in files}
    if _xray_engine(files, exe_rel) == exe_rel: return 'xray', ''
    data = f'{prefix}{stem}_Data/'.casefold()
    if any(path.startswith(data) for path in lower) or f'{prefix}unityplayer.dll'.casefold() in lower:
        backend = ('il2cpp' if f'{prefix}gameassembly.dll'.casefold() in lower or any(path.startswith(data + 'il2cpp_data/') for path in lower)
                   else 'mono' if any(path.startswith(data + 'managed/') for path in lower) else '')
        return 'unity', backend
    if (exe_rel.lower().endswith('-win64-shipping.exe') or '/binaries/win64/' in '/' + exe_rel.lower()
            or any(path.startswith('engine/binaries/') for path in lower)):
        return 'unreal', ''
    if f'{prefix}{stem}.pck'.casefold() in lower:
        return 'godot', ''
    # Unreal 3: the executable under Binaries/ (Win32, Win64 or directly), with cooked content or the engine's settings.
    if '/binaries/' in '/' + exe_rel.lower() and any('cookedpc/' in path or path.startswith('engine/config/') for path in lower):
        return 'unreal', ''
    # The older engines, by what lies beside the executable (its folder and one or two levels below).
    beside = {path[len(prefix.casefold()):] for path in lower if path.startswith(prefix.casefold())}
    if any(re.fullmatch(r'bin/(?:x64/|win64/)?engine\.dll', path) for path in beside) and \
            any(re.fullmatch(r'[^/]+/gameinfo\.txt', path) for path in beside):
        return 'source', ''
    if 'crysystem.dll' in beside: return 'cryengine', ''
    if 'xrcore.dll' in beside: return 'xray', ''
    if beside & {'core.u', 'engine.u'}: return 'unreal2', ''
    if any(re.fullmatch(r'main/[^/]+\.iwd', path) for path in beside): return 'iw', ''
    if any(re.fullmatch(r'(?:[^/]+/)?[^/]+/[^/]+\.pk4', path) and path.count('/') <= 2 for path in beside): return 'idtech4', ''
    if any(re.fullmatch(r'(?:[^/]+/)?[^/]+/[^/]+\.pk3', path) and path.count('/') <= 2 for path in beside): return 'idtech3', ''
    return 'other', ''


# ------------------------------------------------------------------------------------------- launch facts (9/12/2026)

XRAY_ENGINES = ('xrengine.exe', 'xr_3da.exe')  # Clear Sky and Call of Pripyat; Shadow of Chernobyl
# Small files where an edition's emulator may list the interface versions of the game's era.
INTERFACE_LISTS = ('steam_interfaces.txt', 'steam_settings/steam_interfaces.txt', 'steam_api.ini', 'rld.ini',
                   'smartsteamemu.ini', 'steam_emu.ini', 'ali213.ini', '3dmgame.ini', 'revolt.ini', 'steamconfig.ini')
INTERFACE_LIST_MAX = 256 * 1024
# Redistributables a Steam installation runs once (installscript.vdf). DirectX is left out: Proton provides it.
REDIST_DIRS = {'_commonredist', 'commonredist', 'redist', '_redist', '__redist', 'redistributables', 'vcredist', '__installer'}
REDIST_INSTALLERS = (
    (re.compile(r'msxml4[^/]*\.exe', re.I), '/quiet'),
    (re.compile(r'(?:vcredist|vc_redist)[^/]*\.exe', re.I), '/q'),
    (re.compile(r'oalinst\.exe', re.I), '/s'),
    # Unreal's prerequisites (12/12/2026): Blazing Sails, Everwind, FlyKnight, Main Assembly, Zombieville ship it in
    # Engine/Extras/Redist/<language>/; « /install /quiet /norestart » installed it in 15-17 s (BIGFOOT_DIAGNOSTIC).
    (re.compile(r'ue4?prereqsetup_x64\.exe', re.I), '/install /quiet /norestart'),
)
REDIST_DEPTH = 5
# Folders walked on the way to Unreal's Engine/Extras/Redist (12/12/2026), (parent, child) in lower case.
REDIST_PATH_STEPS = {('.', 'engine'), ('engine', 'extras')}


def _xray_root(files: list[str], exe_rel: str) -> str:
    """The folder holding ``fsgame.ltx`` (X-Ray's file system), the executable's folder or one of its parents."""
    lower = {path.casefold() for path in files}
    folder = Path(exe_rel).parent
    for candidate in [folder, *folder.parents]:
        prefix = '' if str(candidate) == '.' else candidate.as_posix() + '/'
        if f'{prefix}fsgame.ltx'.casefold() in lower: return candidate.as_posix()
    return ''


def _xray_engine(files: list[str], exe_rel: str) -> str:
    """The X-Ray engine executable for ``exe_rel``: itself, or ``bin/xrEngine.exe`` beside a launcher in the fsgame
    folder; empty when the folder is not an X-Ray game."""
    if Path(exe_rel).name.casefold() in XRAY_ENGINES:
        return exe_rel if _xray_root(files, exe_rel) else ''
    folder = Path(exe_rel).parent
    prefix = '' if str(folder) == '.' else folder.as_posix() + '/'
    if f'{prefix}fsgame.ltx'.casefold() not in {path.casefold() for path in files}: return ''
    for path in files:
        if path.casefold() in (f'{prefix}bin/{name}'.casefold() for name in XRAY_ENGINES): return path
    return ''


def _xray_renderers(files: list[str], exe_rel: str) -> list[str]:
    """The renderers shipped beside the engine (``xrRender_R1.dll``…), as ``r1``, ``r2``, ``r4``."""
    folder = Path(exe_rel).parent
    prefix = ('' if str(folder) == '.' else folder.as_posix() + '/').casefold()
    out = set()
    for path in files:
        match = re.fullmatch(re.escape(prefix) + r'xrrender_(r\d)\.dll', path.casefold())
        if match: out.add(match.group(1))
    return sorted(out)


def _interface_lists(root: Path, exe_rel: str, apis: list[str], files: list[str]) -> list[str]:
    """Emulator files beside the Steam API or above the executable that name at least two interface versions."""
    lower = {path.casefold(): path for path in files}
    folders = []
    for start in [*(Path(api).parent for api in apis), *_ancestors(root, (root / exe_rel).parent)]:
        folder = start.relative_to(root).as_posix() if start.is_absolute() else start.as_posix()
        if folder not in folders: folders.append(folder)
    out = []
    for folder in folders:
        prefix = '' if folder == '.' else folder + '/'
        for name in INTERFACE_LISTS:
            path = lower.get((prefix + name).casefold())
            if not path or path in out or not _valid_relative(path): continue
            try:
                if (root / path).stat().st_size > INTERFACE_LIST_MAX: continue
            except OSError:
                continue
            if _interfaces(root / path) >= 2: out.append(path)
    return out[:4]


def _redistributables(root: Path, bits: int) -> list[dict]:
    """Visual C++, MSXML 4 and OpenAL installers of the edition (``_CommonRedist``, ``_Redist``…), as ``splitdeck_prefix_setup``
    entries: one per file name, the 64-bit ones only for a 64-bit game."""
    found, seen = [], 0
    for folder, dirs, names in os.walk(root):
        relative = Path(folder).relative_to(root)
        inside = any(part.casefold() in REDIST_DIRS for part in relative.parts)
        seen += len(dirs) + len(names)
        if seen > WALK_LIMIT: break
        dirs[:] = sorted(name for name in dirs if len(relative.parts) < REDIST_DEPTH
                         and (inside or not relative.parts or name.casefold() in REDIST_DIRS
                              or (relative.as_posix().casefold(), name.casefold()) in REDIST_PATH_STEPS
                              # 13/12/2026, Fortified OF: the Unreal tree one folder down (« Fortified/Engine/Extras/Redist »).
                              or (len(relative.parts) == 1 and name.casefold() == 'engine')
                              or (len(relative.parts) == 2 and relative.parts[1].casefold() == 'engine' and name.casefold() == 'extras'))
                         and not any(word in name.casefold() for word in ('crack', 'nodvd', 'no dvd', 'no-dvd') if word not in root.name.casefold()))
        if inside or not relative.parts:
            found += [(relative / name).as_posix() for name in names]
    out, taken = [], set()
    for path in sorted(found, key=str.casefold):
        name = path.rsplit('/', 1)[-1]
        for pattern, args in REDIST_INSTALLERS:
            if not pattern.fullmatch(name): continue
            if (bits == 32 and re.search(r'x64|amd64|64\.exe$', name, re.I)) or name.casefold() in taken: break
            if (root / path).is_symlink() or not _valid_relative(path): break
            taken.add(name.casefold())
            out.append({'exe': path, 'args': args})
            break
    return out[:4]


# -------------------------------------------------------------------------------------------------------------- scan

def _originals(root: Path, api: str, files: list[str]) -> list[str]:
    """Files next to an API library that may be its original: known suffixes first, then any « steam_api » name."""
    folder = str(Path(api).parent)
    prefix = '' if folder == '.' else folder + '/'
    stem = Path(api).stem.casefold()
    known, other = [], []
    for path in files:
        if not path.startswith(prefix) or '/' in path[len(prefix):] or path == api: continue
        name = path[len(prefix):].casefold()
        if Path(name).name in API_NAMES: continue
        if name.endswith(('.txt', '.ini', '.json', '.cfg', '.log')): continue
        if (any(name == stem + suffix for suffix in ORIGINAL_SUFFIXES)
                or any(name == stem + end + '.dll' for end in ORIGINAL_STEM_ENDS)):
            known.append(path)
        elif 'steam_api' in name:
            other.append(path)
    return known + other


def _online_fix(root: Path, exe: Path, files: list[str]) -> dict:
    """``OnlineFix.ini`` near the executable (its folder and parents, then the game folder) and the loader files."""
    ini_path, text = '', ''
    for folder in [*_ancestors(root, exe.parent)]:
        candidate = folder / 'OnlineFix.ini'
        text = _small_text(candidate)
        if text:
            ini_path = candidate.relative_to(root).as_posix()
            break
    if not text:
        for path in files:
            if Path(path).name.casefold() == 'onlinefix.ini':
                text = _small_text(root / path)
                if text:
                    ini_path = path
                    break
    value = lambda key: (re.search(rf'^\s*{key}\s*=\s*(\d+)\s*$', text, re.I | re.M) or [None, ''])[1]
    names = {Path(path).name.casefold() for path in files}
    dlls = {path for path in files if Path(path).name.casefold() in ('onlinefix64.dll', 'onlinefix.dll')}
    loader_dir = {str(Path(path).parent) for path in dlls}
    winmm = any(str(Path(path).parent) in loader_dir and Path(path).name.casefold() == 'winmm.dll' for path in files)
    return {
        'ini': ini_path,
        'real_appid': int(value('RealAppId')) if value('RealAppId') else 0,
        'fake_appid': int(value('FakeAppId')) if value('FakeAppId') else 0,
        # The Steam build the edition reports (Bogos Binted OF: BuildId=12). Some games compare it with a number they
        # publish themselves and stop on « VERSION UPDATE » when it is lower; 0 means Online-Fix leaves it alone.
        'build_id': int(value('BuildId')) if value('BuildId') and 0 < int(value('BuildId')) < 2 ** 31 else 0,
        # 25/12/2026 (Dice Kingdoms): the edition's Steam item definitions, beside its OnlineFix.ini.
        'inventory': next((path for path in files if ini_path and Path(path).name.casefold() == 'inventory.json'
                           and Path(path).parent == Path(ini_path).parent), ''),
        # 26/12/2026 (Dice Kingdoms): Online-Fix answers the Steam inventory itself (items owned, promo bundles);
        # gbe_fork alone leaves the player without items and some games wait for them forever.
        'inventory_layer': bool(re.search(r'^\s*Inventory\s*=\s*true', text, re.I | re.M)),
        # 27/12/2026 (Dungeon Done): the edition answers Steam stats itself, so the game stores data there without
        # publishing stat definitions; gbe_fork then needs allow_unknown_stats.
        'stats_layer': bool(re.search(r'^\s*UserStats\s*=\s*true', text, re.I | re.M)),
        'eos_wrapper': bool(re.search(r'^\s*\[EOSAuthWrapper\]', text, re.I | re.M)),
        'photon': bool(re.search(r'^\s*PhotonIntegration\s*=\s*true', text, re.I | re.M)),
        # Microsoft Store licence of a « GDK » fix (Prodeus, Warband); Epic editions write « RealProductId ».
        'product_id': (re.search(r'^\s*ProductId\s*=\s*([A-Za-z0-9]{1,32})\s*$', text, re.I | re.M) or [None, ''])[1],
        'dll': 'onlinefix64' if any(Path(path).name.casefold() == 'onlinefix64.dll' for path in dlls)
               else 'onlinefix' if dlls else '',
        'loader': bool(dlls) and winmm,
        'overlay_dll': 'steamoverlay64.dll' in names,
        # Extra libraries some Online-Fix packages load (Gunfire Reborn: custom.dll, dnet.dll).
        'extra_dlls': [name for name in ('custom', 'dnet') if f'{name}.dll' in names] if dlls else [],
        'stubdrm': any(Path(path).name.casefold() in ('stubdrm64.dll', 'stubdrm32.dll') for path in files),
        'steam_window': any(_wants_steam_window(root / path) for path in sorted(dlls)[:4]),
        # The « wrapper » format (Orcs Must Die! 2): steam_api.dll is the fix itself and the original library is renamed
        # (ValveDll32=steam_api_of.dll); no winmm loader.
        'wrapper': bool(re.search(r'^\s*ValveDll(?:32|64)\s*=\s*\S', text, re.I | re.M)),
        # winmm.dll beside OnlineFix.ini (Stronghold Crusader 2: wrapper format, no OnlineFix.dll; GameDeck keeps it native).
        'winmm': bool(ini_path) and any(Path(path).name.casefold() == 'winmm.dll'
                                        and str(Path(path).parent) == str(Path(ini_path).parent) for path in files),
        'present': bool(text) or bool(dlls),
    }


# ------------------------------------------------------------------- Online-Fix: Custom.dll, patched executable (12/12/2026)
OF_IMPORTS = ('onlinefix64.dll', 'onlinefix.dll')
OF_IMPORT_SCAN_MAX = 64 * 1024 * 1024
OF_RELAY_REASON = ('Custom.dll d’Online-Fix (dlllist.txt) : il envoie Photon vers le nuage du correctif, sans ticket '
                   'Steam ; chargeur Online-Fix gardé, identité Steam émulée par joueur (précédent : Supermarket Simulator)')
OF_PATCHED_REASON = ('exécutable modifié par Online-Fix (il importe {dll}) : original « {original} » monté à sa place '
                     'pour les recettes sans le chargeur')
OF_PATCHED_KEEP_REASON = 'exécutable modifié par Online-Fix (il importe {dll}) : le correctif n’est jamais coupé'
EOS_DEVICE_REASON = ('[EOSAuthWrapper] en DeviceIdAuth : connexion EOS anonyme par identifiant d’appareil, '
                     'propre à chaque joueur, sans compte Epic')
FUSION_AUTH_REASON = ('Photon Fusion sans relais Online-Fix : si l’éditeur exige un ticket Steam '
                      '(« CustomAuthenticationFailed »), aucune variante de jonction n’y change rien ; elles passent en '
                      'fin de file')


def _of_patched_exe(root: Path, exe_rel: str, files: list[str]) -> tuple[str, str]:
    """(library, original) when the executable imports Online-Fix's loader itself (Eden Crafters OF 0.45l: section
    ``.of``, imports « KERNEL32.dll, OnlineFix64.dll »; « EdenCrafters.of » beside it imports only KERNEL32). Turning
    ``onlinefix64`` off then stops the executable before its first window. ``original`` is '' when no PE sits beside it."""
    path = root / exe_rel
    try:
        if path.is_symlink() or not 0 < path.stat().st_size <= OF_IMPORT_SCAN_MAX: return '', ''
        with open(path, 'rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
            library = next((name for name in pad_api.imports(data) if name in OF_IMPORTS), '')
    except (OSError, ValueError):
        return '', ''
    if not library: return '', ''
    wanted = str(Path(exe_rel).with_suffix('.of')).casefold()
    original = next((item for item in files if item.casefold() == wanted), '')
    if original:
        try:
            with open(root / original, 'rb') as stream: head = stream.read(2)
            if head != b'MZ' or (root / original).is_symlink(): original = ''
        except OSError:
            original = ''
    return library, original


def _online_fix_20261212(root: Path, exe: Path, exe_rel: str, files: list[str], online_fix: dict) -> dict:
    """Facts added to ``online_fix`` on 12 December 2026: ``custom`` (Custom.dll in dlllist.txt, services.online_fix_relay),
    ``patched_exe``/``exe_original`` (``_of_patched_exe``), ``eos_device_id`` (steam_api.eos_device_id)."""
    if not online_fix.get('present'): return {'custom': False, 'patched_exe': '', 'exe_original': '', 'patched_dll': '',
                                              'eos_device_id': False}
    library, original = _of_patched_exe(root, exe_rel, files)
    return {'custom': bool(online_fix.get('dll')) and services.online_fix_relay(root, exe),
            'patched_exe': exe_rel if library else '', 'exe_original': original, 'patched_dll': library,
            'eos_device_id': steam_api.eos_device_id(exe)}


# 12/12/2026: installation checks (install_checks.py), all read-only. Inno uninstaller without the game (Desynced, Drox,
# UnEpic) and the main archive left unextracted (Rush Rally 3, Mall: Tidy Up Together) block with GameDeck's step to
# redo; an executable in a side folder (Hexen II splash/, Rush Rally 3 Crack/, Dying Light 2 DevTools/) gives way to the
# main one; a demonstration build (Redneck Rampage DEMO/, Quake III q3test) is said before the session, low confidence.
def _install_checks_20261212(root: Path, files: list[str], exe_rel: str, factor: float,
                             reasons: list[str]) -> tuple[str, float, list[str]]:
    if NOT_GAME.search(Path(exe_rel).name) and install_checks.inno_unfinished(files, NOT_GAME):
        raise ValueError(install_checks.INNO_BLOCKED)
    known = _known(files)
    chosen, why = install_checks.side_folder(root, files, exe_rel, NOT_GAME, lambda path: _score_exe(path, known))
    if why:
        reasons.append(why)
        if chosen: exe_rel = chosen
        factor = min(factor, install_checks.SIDE_FACTOR) if chosen else factor * install_checks.SIDE_FACTOR
    archive, blocking = install_checks.unextracted_archive(root, files, exe_rel)
    if blocking: raise ValueError(install_checks.ARCHIVE_BLOCKED + archive)
    if archive:
        reasons.append(f'grande archive « {archive} » à côté du jeu : si le jeu ne démarre pas, vérifier l’installation dans le catalogue')
    notices = []
    hits = install_checks.demo(files, exe_rel, NOT_GAME, root.name)
    if hits:
        notices.append(install_checks.DEMO_NOTICE + ', '.join(hits))
        reasons.insert(0, notices[0])
        factor *= install_checks.DEMO_FACTOR
    return exe_rel, factor, notices


# 19/12/2026 (P12): a « Fix Repair » archive GameDeck kept aside (.gamedeck-extras) while the game folder holds no
# Online-Fix files: the edition's fix was not applied (Civilization IV OF: SMCIV_Fix_Repair_Steam.rar, an encrypted
# archive). Said before any session; nothing is extracted or changed.
FIX_REPAIR = re.compile(r'fix[ _.-]*repair', re.I)
FIX_REPAIR_NOTICE = 'Correctif de l’édition livré à part et non appliqué dans le dossier du jeu : le jeu en ligne risque de manquer, vérifier l’installation dans le catalogue ; archive : '


# 19/12/2026 (Sanctum 2 OF): some « Fix Repair » archives are a CreamAPI wrapper, not Online-Fix files; once applied
# the game holds cream_api.ini or the Steam API original kept beside it (steam_api_o.dll, steam_api64.of). Seen in the
# game folder (four levels at most), the fix counts as applied: no notice.
FIX_APPLIED = re.compile(r'^(cream_api\.ini|steam_api(64)?(_o\.dll|\.of))$', re.I)


def _fix_applied(root: Path, depth: int = 4) -> bool:
    base = Path(root)
    try:
        for current, dirs, files in os.walk(base):
            if any(FIX_APPLIED.match(name) for name in files): return True
            if len(Path(current).relative_to(base).parts) >= depth: dirs[:] = []
            dirs[:] = [d for d in dirs if d != '.gamedeck-extras']
    except (OSError, ValueError):
        return False
    return False


def _fix_repair_notice(root: Path, online_fix: dict) -> list[str]:
    if online_fix.get('present'): return []
    try:
        extras = Path(root) / '.gamedeck-extras'
        if extras.is_symlink() or not extras.is_dir(): return []
        names = sorted(entry.name for entry in os.scandir(extras) if not entry.is_symlink() and FIX_REPAIR.search(entry.name))
    except OSError:
        return []
    return [FIX_REPAIR_NOTICE + ', '.join(names[:3])] if names and not _fix_applied(root) else []


def _appid(root: Path, exe: Path, files: list[str], online_fix: dict, hints: dict) -> tuple[int, str]:
    """The game's real Steam App ID and where it was read."""
    hinted = hints.get('steam_appid')
    if type(hinted) is int and 0 < hinted < 2 ** 31 and hinted != FAKE_APPID:
        return hinted, 'bibliothèque de jeux'
    if online_fix.get('real_appid') and online_fix['real_appid'] != FAKE_APPID:
        return online_fix['real_appid'], f'RealAppId de {online_fix["ini"]}'
    folders = [folder.relative_to(root).as_posix() for folder in _ancestors(root, exe.parent)]
    lower = {path.casefold(): path for path in files}
    for folder in folders:
        prefix = '' if folder == '.' else folder + '/'
        # An emulator's own settings name the App ID it serves; a steam_appid.txt beside them may hold another id
        # (Dungeon of the Endless: steam_emu.ini 249050, steam_appid.txt 324810), so the settings are read first.
        for name in sorted(APPID_FILES, key=lambda name: name.endswith('.txt')):
            path = lower.get((prefix + name).casefold())
            if not path: continue
            text = _small_text(root / path, 16384)
            match = (re.fullmatch(r'\s*(\d{1,10})\s*', text) if name.endswith('.txt')
                     else re.search(r'^\s*app_?id\s*=\s*(\d{1,10})\s*$', text, re.I | re.M))
            if match and 0 < int(match.group(1)) < 2 ** 31 and int(match.group(1)) != FAKE_APPID:
                return int(match.group(1)), path
    # Emulator settings sometimes sit next to the Steam API rather than above the executable (Left 4 Dead,
    # bin/cream_api.ini): any such file in the folder, shallowest first.
    names = {name.split('/')[-1].casefold() for name in APPID_FILES}
    for path in sorted((path for path in files if path.split('/')[-1].casefold() in names),
                       key=lambda path: (path.count('/'), path)):
        name = path.split('/')[-1]
        text = _small_text(root / path, 16384)
        match = (re.fullmatch(r'\s*(\d{1,10})\s*', text) if name.casefold().endswith('.txt')
                 else re.search(r'^\s*app_?id\s*=\s*(\d{1,10})\s*$', text, re.I | re.M))
        if match and 0 < int(match.group(1)) < 2 ** 31 and int(match.group(1)) != FAKE_APPID:
            return int(match.group(1)), path
    # 22/12/2026, Backrooms Lost Runners (SteamRIP 23785714): « steamfix.ini » beside steamfix64.dll and a winmm.dll
    # proxy, no steam_appid.txt. RealAppId is the game; FakeAppId (480, Spacewar) is what the fix shows Steam. The
    # proxy needs the real Steam client: the default « winmm=b » keeps it builtin. Read last, before giving up.
    ini = _steamfix_appid(root, exe, files)
    if ini: return ini
    return 0, ''


def _steamfix_appid(root: Path, exe: Path, files: list[str]) -> tuple[int, str] | None:
    """``RealAppId`` of a ``steamfix.ini`` above the executable, else the shallowest one in the game folder."""
    found = [folder / 'steamfix.ini' for folder in _ancestors(root, exe.parent)]
    found += [root / path for path in sorted((path for path in files if path.split('/')[-1].casefold() == 'steamfix.ini'),
                                             key=lambda path: (path.count('/'), path))]
    for path in found:
        text = _small_text(path, 16384)
        real = re.search(r'^\s*RealAppId\s*=\s*(\d{1,10})\s*$', text, re.I | re.M)
        if not real or not 0 < int(real.group(1)) < 2 ** 31 or int(real.group(1)) == FAKE_APPID: continue
        fake = re.search(r'^\s*FakeAppId\s*=\s*(\d{1,10})\s*$', text, re.I | re.M)
        return int(real.group(1)), (f'{path.relative_to(root).as_posix()}, RealAppId'
                                    + (f' ; FakeAppId {fake.group(1)} ignoré' if fake else ''))
    return None


def _calls_runtime(path: Path) -> bool:
    """Whether an executable names ``xgameruntime`` (import, or a LoadLibrary string in ANSI or UTF-16)."""
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > RUNTIME_SCAN_MAX: return False
        with open(path, 'rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
            return RUNTIME_NAME.search(data) is not None
    except (OSError, ValueError):
        return False


def _wants_steam_window(path: Path) -> bool:
    """Whether an Online-Fix library carries the « Steam is not launched » refusal (ANSI or UTF-16)."""
    try:
        if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= STEAM_WINDOW_SCAN_MAX: return False
        with open(path, 'rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
            return (data.find(STEAM_WINDOW_MESSAGE) >= 0
                    or data.find(STEAM_WINDOW_MESSAGE.decode().encode('utf-16-le')) >= 0)
    except (OSError, ValueError):
        return False


# ------------------------------------------------------------------------------------------------------------- graphics
# Games that ran while the players saw a black, white or frozen picture, with DXVK as with WineD3D (9 December 2026:
# Orcs Must Die! 2, Resident Evil 5, Star Wars: Empire at War, Farming Simulator 17). The renderer is not the only
# suspect: the nested display runs at the session's frame limit (29.83 Hz for 30), and older games choose a display
# mode by its rate (Resident Evil 5: « RefreshRate=60Hz »). One variant at a time, after the players' answer « image ».
# « .dll » is found first (a literal: fast on large executables), then the name before it.
DLL_SUFFIX = re.compile(rb'\.[dD][lL][lL](?![A-Za-z0-9_])')
GRAPHICS_LIBRARY = re.compile(rb'(?i)[^A-Za-z0-9_](d3d8|d3d9|d3d10(?:_1)?|d3d11|d3d12|dxgi|ddraw|opengl32|vulkan-1|'
                              rb'd3dx9_\d\d|d3dx10_\d\d|d3dx11_\d\d|d3dcompiler_\d\d)$')
GRAPHICS_API_NAMES = {'d3d8': 'd3d8', 'd3d9': 'd3d9', 'd3d10': 'd3d10', 'd3d10_1': 'd3d10', 'd3d11': 'd3d11', 'dxgi': 'd3d11',
                      'd3d12': 'd3d12', 'ddraw': 'ddraw', 'opengl32': 'opengl', 'vulkan-1': 'vulkan'}
GRAPHICS_API_LABELS = {'d3d8': 'DirectX 8', 'd3d9': 'DirectX 9', 'd3d10': 'DirectX 10', 'd3d11': 'DirectX 11',
                       'd3d12': 'DirectX 12', 'ddraw': 'DirectDraw', 'opengl': 'OpenGL', 'vulkan': 'Vulkan'}
DXVK_APIS = {'d3d8', 'd3d9', 'd3d10', 'd3d11'}
DXSETUP_DEPTH = 5
DXSETUP_LIMIT = 20000
# Variant suffixes that change the picture path only, in the order they are tried.
GRAPHICS_STEPS = ('60', 'd3dx', 'defer', 'wined3d', 'vulkan')
DEFER_CONFIG = 'd3d9.deferSurfaceCreation=True;dxgi.deferSurfaceCreation=True'


def _dxva2(root: Path, exe_rel: str, files: list[str]) -> list[str]:
    """The executable and the Chromium Embedded libraries (``libcef.dll``, Unreal's web browser) that import
    ``dxva2.dll``, which GE-Proton 11-12 lacks in 64 and 32 bits. Blazing Sails OF 21062022 (12 December 2026): libcef.dll did
    not load (« Missing import: dxva2.dll »), the game stopped on « Unhandled Exception: 0xc06d007e » before its menu."""
    out = []
    for relative in [exe_rel, *[path for path in files if Path(path).name.casefold() == 'libcef.dll'][:4]]:
        try:
            with open(root / relative, 'rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                if 'dxva2.dll' in pad_api.imports(data): out.append(relative)
        except (OSError, ValueError):
            continue
    return out


# Unreal options (12/12/2026). « nocef » as a UTF-16 string in the executable (Blazing Sails, Deadzone: Rogue): the engine
# skips its embedded browser (libcef.dll, which needs dxva2.dll). A « Binaries/Win64/D3D12 » folder (Agility SDK:
# Deadzone: Rogue, A Game About Chopping Trees) marks a D3D12 renderer, which vkd3d runs and DXVK's options do not reach.
# 19/12/2026 (P10): Steam's net drivers (OnlineSubsystemSteam « SteamNetDriver », SteamSockets « SteamSocketsNetDriver »).
UNREAL_TOKENS = ('nocef', 'NetDriverEOS', 'SteamNetDriver', 'SteamSocketsNetDriver')
# 22/12/2026: the build's branch name, « ++UE5+Release-5.x » in an Unreal Engine 5 executable (ANSI or UTF-16).
UE5_MARKER = b'++UE5+'
# 23/12/2026, WheelMates (UE5 Lyra project, content in IoStore): not found by ++UE5+ alone. Other cheap proofs, each
# absent from Unreal Engine 4 builds:
# - the engine version string « 5.N.N-<changelist>+++<branch> » (any branch name, a licensee's own included);
# - a « +UE5- » branch (« ++UE5-Main »);
# - the console variables of Lumen and Nanite (« r.Lumen. », « r.Nanite. »), registered by name in every UE5 build;
# - an IoStore table of contents (.utoc) of version 4 or later (PerfectHash, UE 5.0): UE 4.26 and 4.27 write 2 and 3,
#   so a .utoc alone proves nothing;
# - Engine/Build/Build.version with MajorVersion 5, when the edition ships it.
# « ++UE4+ », a « 4.N.N-…+++ » version string or MajorVersion 4 prove Unreal Engine 4.
UE5_MARKERS = (b'++UE5+', b'+UE5-', b'r.Lumen.', b'r.Nanite.')
UE4_MARKERS = (b'++UE4+',)
UE_VERSION_RE = re.compile(rb'(?<![0-9.])([45])\.(\d{1,2})\.(\d{1,2})-\d{1,12}$')
UE_VERSION_SCAN = 64  # « +++ » occurrences looked at per chunk and encoding
UTOC_MAGIC = b'-==--==--==--==-'
UTOC_UE5_VERSION = 4
UTOC_FILES = 16
IPNET_ENGINE_INI = ('[/Script/OnlineSubsystemEOS.NetDriverEOS]\r\nbIsUsingP2PSockets=False\r\nConnectionTimeout=120.0\r\n'
                    'InitialConnectTimeout=120.0\r\n\r\n[/Script/SocketSubsystemEOS.NetDriverEOSBase]\r\n'
                    'bIsUsingP2PSockets=False\r\n\r\n[/Script/OnlineSubsystemUtils.IpNetDriver]\r\n'
                    'ConnectionTimeout=120.0\r\nInitialConnectTimeout=120.0\r\n')
UE5_LOW_LABEL = 'Unreal Engine 5 : ombres au niveau 1 (sg.ShadowQuality 0 arrête le rendu)'
# 23/12/2026: an Unreal build whose major version is not proven keeps shadows at 1 as well. Level 1 is still a low
# preset on Unreal Engine 4 (slightly larger shadow maps); level 0 stopped a UE5 game within 15 s.
UE_UNKNOWN_LOW_LABEL = 'Unreal de version non établie : ombres au niveau 1 (0 seulement sur Unreal Engine 4 reconnu)'
UE5_REASON_FORMAT = ('Unreal Engine 5 ({evidence}) : @low garde sg.ShadowQuality 1, le niveau 0 arrête le rendu des '
                     'ombres (We Are So Dead)')
UE5_EXE_EVIDENCE = '++UE5+ dans l’exécutable'
UE5_REASON = UE5_REASON_FORMAT.format(evidence=UE5_EXE_EVIDENCE)
IPNET_REASON = 'Unreal : réseau EOS en P2P ; variante @ipnet (IP directe, l’invité rejoint par adresse:7777) si la jonction EOS échoue'
UNREAL_TOKEN_LIMIT = 512 * 1024 * 1024


def _ue_version_strings(data: bytes) -> set[int]:
    """Major versions (4, 5) of the engine's « M.m.p-<changelist>+++ » strings in ``data``, ANSI or UTF-16."""
    majors = set()
    for marker, wide in ((b'+++', False), ('+++'.encode('utf-16-le'), True)):
        start = 0
        for _ in range(UE_VERSION_SCAN):
            at = data.find(marker, start)
            if at < 0: break
            start = at + 1
            before = data[max(0, at - (64 if wide else 32)):at]
            if wide:
                if len(before) % 2: before = before[1:]
                if before[1::2].strip(b'\0'): continue
                before = before[0::2]
            found = UE_VERSION_RE.search(before)
            if found: majors.add(int(found.group(1)))
    return majors


def _project_parts(exe_rel: str) -> tuple | None:
    """The parts of ``<Project>`` for ``<Project>/Binaries/<platform>/<exe>``; None for another layout."""
    parts = Path(exe_rel).parts
    lower = [part.casefold() for part in parts]
    return parts[:lower.index('binaries')] if 'binaries' in lower else None


def _utoc_version(root: Path, exe_rel: str) -> int:
    """The highest IoStore table-of-contents version among the game's own ``<Project>/Content/Paks/*.utoc``, 0 if none."""
    project = _project_parts(exe_rel)
    if project is None: return 0
    folder = root.joinpath(*project, 'Content', 'Paks')
    best = 0
    try:
        if folder.is_symlink() or not folder.is_dir(): return 0
        names = sorted(entry.name for entry in os.scandir(folder)
                       if entry.name.casefold().endswith('.utoc') and entry.is_file(follow_symlinks=False))
        for name in names[:UTOC_FILES]:
            with open(folder / name, 'rb') as stream:
                head = stream.read(len(UTOC_MAGIC) + 1)
            if len(head) == len(UTOC_MAGIC) + 1 and head.startswith(UTOC_MAGIC): best = max(best, head[-1])
    except OSError:
        pass
    return best


def _build_version_major(root: Path, exe_rel: str) -> int:
    """MajorVersion (4 or 5) of ``Engine/Build/Build.version`` beside the project folder or at the game's root, else 0."""
    project = _project_parts(exe_rel)
    bases = [root.joinpath(*project[:-1])] if project and len(project) > 1 else []
    for base in [*bases, root]:
        text = _small_text(base / 'Engine' / 'Build' / 'Build.version')
        if not text: continue
        try: major = json.loads(text).get('MajorVersion')
        except (ValueError, AttributeError): continue
        if type(major) is int and major in (4, 5): return major
    return 0


def _unreal_options(root: Path, exe_rel: str, files: list[str]) -> dict:
    """``{'nocef': bool, 'd3d12': bool, …}`` for an Unreal executable; 512 MiB read at most, like ``_connect_lobby_exe``.
    ``ue_major`` (4 or 5) when the engine's major version is proven, with ``ue5`` and ``ue5_evidence`` for 5."""
    folder = exe_rel.rsplit('/', 1)[0].casefold() + '/' if '/' in exe_rel else ''
    d3d12 = '/binaries/win64/' in '/' + folder and any(path.casefold().startswith(folder + 'd3d12/') for path in files)
    tokens = {name: name.encode('utf-16-le') for name in UNREAL_TOKENS}
    both = lambda markers: [(marker.decode(), form) for marker in markers  # noqa: E731
                            for form in (marker, marker.decode().encode('utf-16-le'))]
    ue5, ue4 = both(UE5_MARKERS), both(UE4_MARKERS)
    found, ue5_evidence, is_ue4 = set(), '', False
    try:
        with open(root / exe_rel, 'rb') as stream:
            tail, read = b'', 0
            while read < UNREAL_TOKEN_LIMIT and (len(found) < len(tokens) or not ue5_evidence):
                chunk = stream.read(8 * 1024 * 1024)
                if not chunk: break
                read += len(chunk)
                data = tail + chunk
                found.update(name for name, token in tokens.items() if token in data)
                if not ue5_evidence:
                    majors = _ue_version_strings(data)
                    hit = next((text for text, form in ue5 if form in data), '')
                    if hit == UE5_MARKER.decode(): ue5_evidence = UE5_EXE_EVIDENCE
                    elif hit and 'UE5' in hit: ue5_evidence = f'{hit} dans l’exécutable'
                    elif 5 in majors: ue5_evidence = 'version 5.x dans l’exécutable'
                    elif hit: ue5_evidence = 'variables Lumen/Nanite dans l’exécutable'
                    is_ue4 = is_ue4 or 4 in majors or any(form in data for _, form in ue4)
                tail = data[-96:]
    except OSError:
        pass
    if not ue5_evidence:
        utoc = _utoc_version(root, exe_rel)
        if utoc >= UTOC_UE5_VERSION: ue5_evidence = f'conteneur IoStore de version {utoc}'
    build_major = _build_version_major(root, exe_rel)
    if not ue5_evidence and build_major == 5: ue5_evidence = 'Engine/Build/Build.version'
    major = 5 if ue5_evidence else 4 if (is_ue4 or build_major == 4) else 0
    # 13/12/2026: Unreal's NNE runtime (onnxruntime) ships DirectML.dll (A Game About Chopping Trees « Binaries/Win64/DML/x64 »,
    # Everwind « Binaries/Win64/DML »). Loaded, it brought DXCore and a second D3D12 device into the game; off, the engine
    # keeps NNE on the CPU and Chopping Trees ran in D3D12 for both players.
    directml = [path for path in files if path.casefold().endswith('/directml.dll') and '/binaries/' in '/' + path.casefold()]
    return {'nocef': 'nocef' in found, 'd3d12': d3d12, 'eos_netdriver': 'NetDriverEOS' in found, 'directml': directml[:2],
            **({'ue5': True, 'ue5_evidence': ue5_evidence} if ue5_evidence else {}),
            **({'ue_major': major} if major else {}),
            **({'steam_netdriver': True} if found & {'SteamNetDriver', 'SteamSocketsNetDriver'} else {})}


def _directx_setup(root: Path) -> str:
    """The DirectX redistributable shipped with the game (``DXSETUP.exe`` beside cabinets of d3dx or d3dcompiler),
    relative to the game folder; installer folders are looked into here, unlike ``_walk``."""
    stack, seen = [(root, 0)], 0
    while stack and seen < DXSETUP_LIMIT:
        folder, level = stack.pop()
        try: entries = sorted(os.scandir(folder), key=lambda entry: entry.name)
        except OSError: continue
        names = {entry.name.casefold(): entry for entry in entries}
        seen += len(entries)
        setup = names.get('dxsetup.exe')
        if setup is not None and not setup.is_symlink() and setup.is_file() and any(
                name.endswith('.cab') and ('d3dx' in name or 'd3dcompiler' in name) for name in names):
            relative = Path(setup.path).relative_to(root).as_posix()
            try:
                prefix_setup.parse([{'exe': relative, 'args': '/silent'}])
                return relative
            except ValueError:
                pass
        if level < DXSETUP_DEPTH:
            stack.extend((Path(entry.path), level + 1) for entry in reversed(entries)
                         if not entry.is_symlink() and entry.is_dir() and entry.name.casefold() not in ('.gamedeck-extras',))
    return ''


def _graphics(root: Path, exe: Path) -> dict:
    """The graphics libraries the executable names (imports or LoadLibrary strings) and the game's DirectX setup."""
    found = set()
    try:
        if not exe.is_symlink() and exe.is_file() and 0 < exe.stat().st_size <= RUNTIME_SCAN_MAX:
            with open(exe, 'rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                for suffix in DLL_SUFFIX.finditer(data):
                    start = suffix.start()
                    name = GRAPHICS_LIBRARY.search((b'\0' if start <= 24 else b'') + data[max(0, start - 24):start])
                    if name: found.add(name.group(1).decode('ascii').casefold())
                    if len(found) >= 32: break
    except (OSError, ValueError):
        found = set()
    return {'apis': sorted({GRAPHICS_API_NAMES[name] for name in found if name in GRAPHICS_API_NAMES}),
            'd3dx': sorted(name for name in found if name.startswith(('d3dx', 'd3dcompiler'))),
            'directx_setup': _directx_setup(root)}


# 13/12/2026, Age of Empires III Complete (FitGirl, bin/age3y.exe): every 3D scene black with DXVK and with WineD3D. The
# executable imports d3dx9_25.dll and compiles HLSL text shaders at run time, which Wine's builtin D3DX9 cannot (Wine bugs
# 27104, 24931); the repack ships no D3DX9 library. Microsoft's, from the DirectX redistributable SplitDeck already uses for
# DirectPlay, is put in each player's prefix and set to native for that game alone (prefix_components.py). This differs from
# the ``@d3dx`` graphics variant: that one runs the game's own DXSETUP.exe, and exists only when the edition ships it.
D3DX9_LIBRARY_FILES = 64
D3DX9_MAX = 3


def _d3dx9_missing(root: Path, exe: Path, graphics: dict) -> list[str]:
    """The D3DX9 versions (``d3dx9_24`` to ``d3dx9_42``) that the executable names, or that a library beside it imports,
    and that the game does not ship beside the executable or in its folder (where Windows looks first)."""
    named = {name for name in graphics.get('d3dx') or [] if name in prefix_components.D3DX9}
    folder = Path(exe).parent
    try: entries = sorted(folder.iterdir())[:1024]
    except OSError: entries = []
    libraries = [path for path in entries if path.suffix.casefold() == '.dll' and not path.name.casefold().startswith('d3dx9_')]
    for path in libraries[:D3DX9_LIBRARY_FILES]:
        try:
            if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= RUNTIME_SCAN_MAX: continue
            with open(path, 'rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                named.update(name[:-4] for name in pad_api.imports(data) if name[:-4] in prefix_components.D3DX9)
        except (OSError, ValueError):
            continue
    shipped = set()
    for base in dict.fromkeys((folder, Path(root))):
        for name in named:
            try:
                if any(entry.name.casefold() == f'{name}.dll' and entry.is_file() for entry in base.iterdir()):
                    shipped.add(name)
            except OSError:
                continue
    return sorted(named - shipped)[:D3DX9_MAX]


def _env_items(text: str) -> list[str]:
    try: return shlex.split(text or '')
    except ValueError: return []


def _env_join(items: list[str]) -> str:
    return ' '.join(item if re.fullmatch(r'[A-Za-z0-9_=;,.:/+@%$-]+', item) else shlex.quote(item) for item in items)


def _env_value(text: str, key: str) -> str:
    return next((item.split('=', 1)[1] for item in _env_items(text) if item.split('=', 1)[0] == key), '')


def _env_set(text: str, key: str, value: str) -> str:
    """The handler's environment with ``key`` set (replaced in place when present)."""
    items, done = [], False
    for item in _env_items(text):
        if item.split('=', 1)[0] == key:
            if not done: items.append(f'{key}={value}')
            done = True
        else:
            items.append(item)
    return _env_join(items if done else [*items, f'{key}={value}'])


def _graphics_variant(handler: dict, step: str, facts: dict) -> tuple[dict, str] | None:
    """``handler`` with one graphics change, and its label; None when the change does not apply."""
    out = dict(handler)
    wined3d = _env_value(out.get('env', ''), 'PROTON_USE_WINED3D') == '1'
    if step == '60':
        if out.get('splitdeck_fps_limit') is None: return None
        out.pop('splitdeck_fps_limit')
        return out, 'écran virtuel à 60 Hz, sans limite à 30 i/s'
    if step == 'defer':
        if wined3d: return None
        previous = _env_value(out.get('env', ''), 'DXVK_CONFIG').rstrip(';')
        out['env'] = _env_set(out.get('env', ''), 'DXVK_CONFIG', (previous + ';' if previous else '') + DEFER_CONFIG)
        return out, 'DXVK : surfaces créées au premier affichage'
    if step == 'wined3d':
        if wined3d or _env_value(out.get('env', ''), 'DXVK_CONFIG'): return None
        out['env'] = _env_set(out.get('env', ''), 'PROTON_USE_WINED3D', '1')
        return out, 'rendu WineD3D (OpenGL)'
    if step == 'd3dx':
        graphics = facts.get('graphics') or {}
        setup = graphics.get('directx_setup') or ''
        entries = list(out.get('splitdeck_prefix_setup') or [])
        if not setup or len(entries) >= prefix_setup.MAX: return None
        out['splitdeck_prefix_setup'] = [*entries, {'exe': setup, 'args': '/silent'}]
        overrides = _env_value(out.get('env', ''), 'WINEDLLOVERRIDES')
        for name in [*(graphics.get('d3dx') or []), 'd3dcompiler_43']:
            if not any(part.split('=', 1)[0].casefold() == name for part in overrides.split(';')):
                overrides = ';'.join(part for part in [*overrides.split(';'), f'{name}=n,b'] if part)
        out['env'] = _env_set(out.get('env', ''), 'WINEDLLOVERRIDES', overrides)
        return out, 'DirectX natif du jeu (d3dx9, d3dcompiler)'
    return None


def _graphics_steps(facts: dict) -> list[str]:
    """Graphics variants worth trying for this game, in order: the display rate first (it affects every renderer), the
    game's own DirectX runtime when the executable names d3dx or d3dcompiler, then DXVK's option, then WineD3D. A game
    whose executable names only OpenGL or Vulkan gets the display rate alone."""
    graphics = facts.get('graphics') or {}
    apis = set(graphics.get('apis') or [])
    # Unreal shipping a D3D12 renderer (12/12/2026, A Game About Chopping Trees: « Shaders Compiling » for 4 min, the
    # studio documents -dx11): D3D11 first.
    if (facts.get('unreal_options') or {}).get('d3d12'): return ['dx11', *_graphics_steps({**facts, 'unreal_options': {}})]
    # 22/12/2026, Slay the Spire 2 SteamRIP 0.111.0: a Godot 4 build set to Direct3D 12 stays black under Proton
    # (« swap_chain_resize » ERR_CANT_CREATE in godot.log); « --rendering-driver vulkan » shows it. Vulkan first.
    if facts.get('engine') == 'godot': return ['vulkan', *_graphics_steps({**facts, 'engine': ''})]
    if apis and not apis & (DXVK_APIS | {'ddraw'}): return ['60']
    steps = ['60']
    if graphics.get('directx_setup') and graphics.get('d3dx'): steps.append('d3dx')
    return [*steps, 'defer', 'wined3d']


def _store_edition(root: Path, exe_rel: str, files: list[str], online_fix: dict, hints: dict) -> dict:
    """Whether the folder holds a Microsoft Store build, GDK or UWP, and what its online play needs."""
    names = {Path(path).name.casefold() for path in files}
    lower_exe = '/' + exe_rel.casefold()
    gdk = [name for name in GDK_FILES if name in names]
    if '/wingdk/' in lower_exe or '-wingdk-' in lower_exe: gdk.append(Path(exe_rel).name)
    appx = [name for name in APPX_FILES if name in names]
    hinted = hints.get('delivered_edition') == 'microsoft-store'
    steam_route = bool(online_fix.get('dll') and (online_fix.get('real_appid') or online_fix.get('fake_appid')))
    calls_runtime = bool(gdk or hinted) and _calls_runtime(root / exe_rel)
    if (gdk and set(gdk) <= set(GDK_LIBRARIES) and not (hinted or appx or online_fix.get('product_id') or calls_runtime)
            and steam_route and names & {'steam_api.dll', 'steam_api64.dll'}):
        # A Steam build can ship optional Xbox libraries (Shift at Midnight). They do not identify its edition.
        gdk = []
    kind = 'gdk' if gdk else 'uwp' if appx else 'store' if hinted else ''
    xbox = sorted(name for name in names if name in XBOX_FILES or name.startswith(('microsoft.xbox.services', 'crossplaynetlib'))
                  or (name.endswith('.dll') and 'uwp' in name))[:12] if kind else []
    needs = kind in ('gdk', 'store') and (bool(names & set(GDK_THUNKS)) or Path(exe_rel).name in gdk or calls_runtime)
    return {
        'kind': kind, 'evidence': [*gdk, *appx, *(['fiche du catalogue (microsoft-store)'] if hinted else [])][:6],
        'xbox_services': xbox, 'needs_runtime': needs, 'runtime_bundled': bool(kind) and 'xgameruntime.dll' in names,
        'product_id': online_fix.get('product_id', '') if kind else '',
        # An Online-Fix ini that names Steam App IDs routes the edition through Steam, as its Steam fixes do.
        'steam_route': bool(kind) and steam_route,
    }


PLAYFAB_SCAN_MAX = 256 * 1024 * 1024
PLAYFAB_SCAN_FILES = 16


def _playfab_domains(root: Path, files: list[str]) -> list[str]:
    """PlayFab domains written in the game's code (IL2CPP metadata, managed assemblies); 13/12/2026."""
    candidates = [path for path in files
                  if path.casefold().endswith('il2cpp_data/metadata/global-metadata.dat')
                  or ('/managed/' in '/' + path.casefold() and path.casefold().endswith('.dll')
                      and ('playfab' in path.casefold() or 'assembly-csharp' in path.casefold()))]
    found: list[str] = []
    for path in candidates[:PLAYFAB_SCAN_FILES]:
        try:
            target = root / path
            if target.is_symlink() or not 0 < target.stat().st_size <= PLAYFAB_SCAN_MAX: continue
            with open(target, 'rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                for domain in playfab.domains_in(data[:]):
                    if domain not in found: found.append(domain)
        except (OSError, ValueError):
            continue
    return found[:playfab.MAX_DOMAINS]


def scan(game_root, exe, hints: dict | None = None) -> dict:
    """Facts about one installed game, JSON-ready. Raises ValueError when the executable is not in the folder."""
    hints = dict(hints or {})
    root = Path(game_root).resolve()
    exe = Path(exe)
    exe = (root / exe) if not exe.is_absolute() else exe
    try: exe = exe.resolve()
    except OSError as error: raise ValueError('Exécutable illisible') from error
    if not root.is_dir(): raise ValueError('Dossier du jeu introuvable')
    if root not in exe.parents or not exe.is_file():
        # 12/12/2026: an archive GameDeck did not extract, an Inno installation stopped before the copy (Din's Curse,
        # Descent 2 on the test machine: only .gamedeck-inno-job.json) say why (install_checks.missing_executable).
        raise ValueError(install_checks.missing_executable(root, _walk(root), NOT_GAME) or 'Exécutable absent du dossier du jeu')
    wrapper_reason = ''
    if exe.suffix.lower() not in ('.exe', '.bat', '.cmd'):
        # 12/12/2026: a portable Wine wrapper script (LinuxRuleZ, Kron4ek): the Windows game it starts (wine_wrapper.py).
        inner = wine_wrapper.inner_exe(root, exe)
        if inner:
            wrapper_reason = wine_wrapper.REASON.format(script=exe.name, exe=inner.relative_to(root).as_posix())
            exe = inner
    if exe.suffix.lower() not in ('.exe', '.bat', '.cmd'): raise ValueError('Réglage automatique réservé aux jeux Windows')
    files = _walk(root, own=exe.relative_to(root).as_posix())
    reasons: list[str] = [wrapper_reason] if wrapper_reason else []
    exe_rel, exe_factor = _choose_exe(root, exe, files, reasons)
    exe_rel, exe_factor, install_notices = _install_checks_20261212(root, files, exe_rel, exe_factor, reasons)  # 12/12/2026
    args_extra = ''
    bat_workdir = ''
    library_rel = exe.relative_to(root).as_posix()
    bat = _bat_launcher(root, exe_rel, files) if exe_rel == library_rel and exe.suffix.lower() == '.exe' else None
    if bat:
        # 13/12/2026, Battlezone (2016): the edition's own .bat names the game; started like it, from the game root.
        exe_rel, args_extra, bat_name = bat
        exe_factor, bat_workdir = 0.9, '.'
        reasons.append(f'exécutable lu dans {bat_name} : {exe_rel.replace("/", chr(92))}'
                       + (f' {args_extra}' if args_extra else '')
                       + ' (le lanceur choisi par la bibliothèque n’est pas le jeu)')
    launch = _launch_data(root, root / exe_rel)
    if launch:
        exe_rel, args_extra = launch
        reasons.append(f'launch_data.of : « {exe_rel} {args_extra} »'.replace('  ', ' '))
    exe = root / exe_rel
    pe = _pe(exe)
    online_fix = _online_fix(root, exe, files)
    online_fix.update(_online_fix_20261212(root, exe, exe_rel, files, online_fix))  # 12/12/2026
    engine, backend = _engine(root, exe_rel, files)
    bat_start = None
    if not bat and not launch and exe_rel.lower().endswith('.exe'):
        # 23/12/2026, Aquapark Tycoon: started like the edition's START.bat, from its folder with its fixed arguments.
        bat_start = _bat_start(root, exe_rel)
    if bat_start:
        # X-Ray's folder (fsgame.ltx) and Unreal's shipping build chosen over its bootstrap keep their engine's folder.
        bat_start['workdir_kept'] = engine == 'xray' or (engine == 'unreal' and exe_rel != library_rel)
        shown = bat_start['bat'].replace('/', chr(92))
        reasons.append(f'lancé comme {shown} : '
                       + (f'dossier de la règle {"X-Ray" if engine == "xray" else "Unreal"} gardé' if bat_start['workdir_kept']
                          else f'dossier « {bat_start["workdir"].replace("/", chr(92))} »')
                       + (f', arguments « {bat_start["args"]} »' if bat_start['args'] else ', sans argument'))
    bits = pe['bits'] or 64
    apis_all = [path for path in files if Path(path).name.casefold() in API_NAMES and _valid_relative(path)]
    apis = [path for path in apis_all if API_NAMES[Path(path).name.casefold()] == bits]
    if not apis and apis_all and not pe['bits']:
        bits = API_NAMES[Path(apis_all[0]).name.casefold()]
        apis = [path for path in apis_all if API_NAMES[Path(path).name.casefold()] == bits]
    apis = sorted(apis, key=lambda path: (path.count('/'), path.casefold()))[:8]
    sources = {}
    for api in apis[:8]:
        own = _interfaces(root / api)
        original = ''
        for path in _originals(root, api, files)[:6]:
            if _valid_relative(path) and _interfaces(root / path) > 0:
                original = path
                break
        sources[api] = {'interfaces': own, 'original': original, 'valve': own > 0 and _valve(root / api)}
    eos = [path for path in files if Path(path).name.casefold() == EOS_LIBRARY and _valid_relative(path)]
    eos_originals = {}
    for path in eos:
        candidate = str(Path(path).with_suffix('.of'))
        if any(item.casefold() == candidate.casefold() for item in files): eos_originals[path] = candidate
    # 13/12/2026: also on the executable actually started (Independence War 2: the launcher has no DirectPlay, its loader has).
    try: layers = sorted(services.detect(root, exe) | services.detect(root, root / exe_rel))
    except (OSError, ValueError): layers = []
    if online_fix['photon'] and 'photon' not in layers: layers = sorted({*layers, 'photon'})
    appid, appid_from = _appid(root, exe, files, online_fix, hints)
    store = _store_edition(root, exe_rel, files, online_fix, hints)
    lists = _interface_lists(root, exe_rel, apis, files)
    exes = [path for path in files if path.lower().endswith('.exe') and not NOT_GAME.search(Path(path).name)]
    cheat = anticheat.detect(root, exe)
    boot = single_instance.boot_config(root, exe)
    pad = (pad_api.support(root, exe_rel, files) if engine not in PAD_ENGINES and exe.suffix.lower() == '.exe'
           # 19/12/2026 (P14): Unity and Unreal by the game's own code, input settings and libraries; « none » only on
           # positive evidence, else « engine » as before.
           else pad_api.unity_support(root, exe_rel, files, backend) if engine == 'unity'
           else pad_api.unreal_support(root, exe_rel, files) if engine == 'unreal'
           else {'kind': 'engine', 'evidence': []})
    graphics = _graphics(root, exe)
    return {
        'version': VERSION, 'game_root': str(root), 'exec': exe_rel, 'exec_factor': exe_factor, 'args_extra': args_extra,
        # 13/12/2026: the folder the edition's .bat starts the game from (Battlezone: the game root).
        'bat_workdir': bat_workdir,
        # 23/12/2026 (Aquapark Tycoon): the edition's .bat that starts the chosen executable: its folder and fixed arguments.
        'bat_start': bat_start or {},
        # 19/12/2026: the edition's launch_data.of was read and applied; without one, a « launch-data » refusal has no automatic fix.
        'launch_data': bool(launch),
        'bits': bits, 'steamstub': pe['steamstub'] or online_fix['stubdrm'], 'engine': engine, 'unity_backend': backend,
        'steam_apis': apis, 'steam_apis_other_bits': [path for path in apis_all if path not in apis],
        'api_sources': sources, 'online_fix': online_fix, 'eos_libraries': eos[:4], 'eos_originals': eos_originals,
        'eos_auth': steam_api.eos_auth(exe), 'layers': layers,
        # 13/12/2026: the PlayFab domains the game names (Shotgun Farmers: « playfacapi.com »), for @playfab.
        'playfab_domains': _playfab_domains(root, files) if 'playfab' in layers else [],
        # An edition's own INI that keeps Photon offline (PEAK FitGirl 1.61.b: PEAK.ini, [Photon] OfflineMode=default).
        'photon_offline_ini': services.photon_offline_ini(root) if 'photon' in layers else '', 'steam_appid': appid, 'appid_from': appid_from,
        'store': store, 'exe_count': len(exes),
        # Interface versions when the edition kept no Valve library: an emulator's list, then the executable's own.
        'interface_lists': lists, 'exe_interfaces': exe_rel if apis and _interfaces(exe) >= 3 else '',
        # 19/12/2026 (SpellForce 3 OF 2019): whether the executable names Steam's lobby interface (« yes »/« no », '' unknown).
        'exe_lobby_interface': _exe_lobby_interface(exe) if apis and engine not in PAD_ENGINES else '',
        'xray_root': _xray_root(files, exe_rel) if engine == 'xray' else '',
        'xray_renderers': _xray_renderers(files, exe_rel) if engine == 'xray' else [],
        # 19/12/2026 (P12): a Quake III-era OpenGL renderer that crashes on today's long extension string.
        'gl_extension_cap': _gl_extension_cap(root, exe_rel, files) if engine in ('idtech3', 'iw') else False,
        'redistributables': _redistributables(root, bits), 'file_count': len(files), 'reasons': reasons,
        # 12/12/2026: what the player reads before the session (install_checks.py: demonstration build).
        'install_notices': [*install_notices, *_fix_repair_notice(root, online_fix)],
        'gog': any(re.fullmatch(r'goggame-\d+\.info', Path(path).name, re.I) for path in files[:WALK_LIMIT]),
        # 13/12/2026 (Gordian Quest, Sudden Strike 4, Sniper Elite V2 Remastered GOG): multiplayer through GOG Galaxy.
        'gog_galaxy': any(Path(path).name.casefold() in ('galaxy64.dll', 'galaxy.dll') for path in files[:WALK_LIMIT]),
        # Unity's resolution dialog: its banner ships only with builds that may open it (unity_dialog.py).
        'unity_dialog': unity_dialog.banner(files, exe_rel) if engine == 'unity' else '',
        # Another launch dialog: a choice among the executable's own dialog resources (unity_dialog.choice_dialog).
        'launch_dialog': unity_dialog.choice_dialog(exe) if engine != 'unity' else '',
        # Graphics libraries named by the executable and the game's DirectX redistributable (graphics variants).
        'graphics': graphics,
        # 13/12/2026: the D3DX9 versions the game needs and does not ship (Microsoft's, in each prefix: Age of Empires III).
        'd3dx9_missing': _d3dx9_missing(root, exe, graphics),
        # Libraries that need dxva2.dll, absent from GE-Proton 11-12 in 64 and 32 bits (12/12/2026): Proton - Experimental,
        # then UMU-Proton 10 after a failure (DXVA2_PROTONS).
        'dxva2': _dxva2(root, exe_rel, files),
        # Unreal command-line options the executable takes (12/12/2026): @nocef, @dx11.
        'unreal_options': _unreal_options(root, exe_rel, files) if engine == 'unreal' else {},
        # Two copies of one game side by side: anti-cheat, Unity's single instance, files written in the game folder.
        'anticheat': cheat['names'] if cheat else [],
        # The anti-cheat's Linux module ships with the game: Proton's runtime runs it (anticheat.runtime_env).
        'anticheat_runtime': [kind for kind in ('eac', 'battleye') if cheat and cheat['proton'][kind]],
        'single_instance': boot.relative_to(root).as_posix() if boot else '',
        'writes_in_folder': _writes_in_folder(root, exe_rel),
        # The controller interfaces the game reads (pad_api.support).
        'pad': pad,
        # Host and join on the command line (meet.py): X-Ray, SWAT 4, Source.
        'meet': meet.detect(root, exe_rel, files),
        # Unity code that reads « +connect_lobby » from its command line.
        'connect_lobby': (_connect_lobby(root, files, exe_rel) if engine == 'unity' else
                          _connect_lobby_exe(root, exe_rel) if engine == 'unreal' else ''),
        # 19/12/2026, fourth batch: an Unreal Engine 3 game's playable maps (@ue3map), a Java launcher (steamclient first).
        'ue3_maps': _ue3_maps(root, files, exe_rel) if engine == 'unreal' else [],
        'java_launcher': _java_launcher(root, files, exe_rel),
        **_join_facts(root, files, exe_rel, engine, backend, eos),
    }


# 12/12/2026: join methods read from the files (analyses 04 and 06): « +connect_lobby » in every engine and any case,
# the « join a friend » handler, Unity's network stack (IL2CPP metadata included) and Unreal's EOS login.
def _join_facts(root: Path, files: list[str], exe_rel: str, engine: str, backend: str, eos: list[str]) -> dict:
    out = {'friend_join': '', 'unity_net': {}, 'eos_login': ''}
    if engine == 'unity':
        net = unity_net.detect(root, files, exe_rel, backend)
        out['unity_net'] = net
        libraries = [kind for kind in ('heathen', 'facepunch') if kind in net['steam_libs']]
        out['friend_join'] = net['friend_join'] or (libraries[0] if libraries else '')
    elif engine == 'unreal':
        if eos and 'eosplus' in _exe_tokens(root, exe_rel, {'eosplus': EOS_PLUS_RE}): out['eos_login'] = 'steam-ticket'
    else:
        # Conan Unconquered (Petroglyph, « +CONNECT_LOBBY »), Godot packs, native games.
        found = _exe_tokens(root, exe_rel, {'connect_lobby': CONNECT_LOBBY_RE, 'friend': FRIEND_JOIN_RE})
        if 'connect_lobby' in found: out['connect_lobby'] = exe_rel
        elif engine == 'godot': out['connect_lobby'] = _connect_lobby_pck(root, files, exe_rel)
        if 'friend' in found: out['friend_join'] = 'exe'
    if eos and any('/redpointeos/' in '/' + path.casefold() for path in files): out['eos_login'] = 'redpoint'
    return out


# ------------------------------------------------------------------------------------------------------- candidates

def _overrides(facts: dict, loader: bool, shared: bool = False, extra: tuple = (), keep_winmm: bool = False) -> str:
    api = 'steam_api64' if facts['bits'] == 64 else 'steam_api'
    fix = facts['online_fix']['dll'] or ('onlinefix64' if facts['bits'] == 64 else 'onlinefix')
    if shared:
        parts = [f'{fix}=n', f'{api}=n']
        if facts['online_fix'].get('overlay_dll'): parts.append('steamoverlay64=n')
        parts.append('winmm=n,b')
        return ';'.join([*extra, *parts])
    if loader:
        return f'{api}=n;winmm=n,b;{fix}=n'
    if keep_winmm:
        return f'{api}=n;winmm=n,b'
    parts = [f'{api}=n', 'winmm=b']
    if facts['online_fix'].get('patched_exe') and not facts['online_fix'].get('exe_original'):
        # 12/12/2026 (Eden Crafters OF): the executable imports the loader itself, « =d » would stop it at once.
        parts.append(f'{fix}=n')
    elif facts['online_fix']['present']: parts.append(f'{fix}=d')
    return ';'.join(parts)


def _env(appid: int, overrides: str, share: bool = False) -> str:
    umu = '1' if share else '0'
    path = ' PATH="$HOSTHOME/Games/GameDeck/Runtime/web:/usr/local/bin:/usr/bin:/bin"' if share else ''
    return f'PROTON_USE_XALIA=0 SteamAppId={appid} SteamGameId={appid} UMU_ID=0 UMU_USE_STEAM={umu} WINEDLLOVERRIDES={overrides}{path}'


def _interfaces_source(facts: dict) -> tuple[str, str]:
    """(relative source, reason): the edition's original, else the library itself when it is Valve's, else none."""
    apis = facts['steam_apis']
    for api in apis:
        original = facts['api_sources'][api]['original']
        if original:
            return original, f'interfaces Steam lues sur l’original « {original} »'
    for api in apis:
        if facts['api_sources'][api]['interfaces'] and facts['api_sources'][api].get('valve', True):
            return api, f'interfaces Steam lues sur « {api} » (bibliothèque d’origine)'
    # No Valve library (The Darkness II SteamRIP, 9 December 2026): the versions of the game's own era, else the
    # emulator answers with today's and a 2012 game stops on a missing interface.
    for path in facts.get('interface_lists') or []:
        return path, f'interfaces Steam lues dans « {path} » (réglages de l’émulateur de l’édition)'
    if facts.get('exe_interfaces'):
        return facts['exe_interfaces'], 'interfaces Steam lues dans l’exécutable du jeu (versions de son SDK)'
    for api in apis:
        if facts['api_sources'][api]['interfaces']:
            return api, f'interfaces Steam lues sur « {api} »'
    return '', 'aucune bibliothèque Steam d’origine : interfaces par défaut de l’émulateur'


def _base(facts: dict, hints: dict) -> dict:
    title = str(hints.get('title') or Path(facts['exec']).stem)[:120].strip() or 'Jeu'
    args = ARGS[facts['engine']]
    if facts['args_extra']: args = (args + ' ' + facts['args_extra']).strip()
    # The edition's .bat arguments come first, as it passes them, then the window's (Aquapark Tycoon: --watermark).
    bat_args = (facts.get('bat_start') or {}).get('args') or ''
    if bat_args: args = (bat_args + ' ' + args).strip()
    return {
        'spec_ver': 3, 'name': f'{title} (auto)', 'author': 'SplitDeck', 'version': f'auto-{VERSION}',
        'info': 'Réglage automatique', 'path_gameroot': facts['game_root'], 'exec': facts['exec'], 'args': args,
        # Up to four: some games refuse to start under three players (Scam Line, 13 December 2026: « Min: 3 »).
        'max_players': 4, 'pause_between_starts': PAUSE, 'splitdeck_proton': str(hints.get('proton') or ''),
        'splitdeck_render_max': list(RENDER_MAX), 'splitdeck_fps_limit': FPS,
        'splitdeck_workdir': _workdir(facts),
        # The dialog closes before the game opens its window: the transition window keeps gamescope alive.
        **({'splitdeck_unity_dialog': True, 'splitdeck_keep_window': True} if facts.get('unity_dialog') else
           {'splitdeck_launch_dialog': True, 'splitdeck_keep_window': True} if facts.get('launch_dialog') else {}),
        # A game that reads no controller: each player's controller drives a pointer and keys in their own X server only.
        **({'splitdeck_input_map': GENERIC_INPUT, 'splitdeck_input_map_only': True}
           if (facts.get('pad') or {}).get('kind') == 'none' else {}),
        # Saves or settings in the game folder: each player writes in a copy of it (game_overlay.py).
        **({'splitdeck_game_overlay': True} if facts.get('writes_in_folder') else {}),
    }


def _workdir(facts: dict) -> str:
    """Windows starts a game in its executable's folder; MudRunner reads Config.xml from there (9 December 2026). Steam
    starts it in the game's root instead, and some packages rely on it: Sniper Elite 3 keeps bin/SniperElite3.exe but its
    steam_api.dll one folder up, found only through the working folder. Then the API's folder is used."""
    if facts.get('xray_root'): return facts['xray_root']  # X-Ray reads fsgame.ltx from its working folder
    if facts.get('bat_workdir'): return facts['bat_workdir']  # the edition's .bat starts it there (13/12/2026)
    bat_start = facts.get('bat_start') or {}
    if bat_start.get('workdir') and not bat_start.get('workdir_kept'): return bat_start['workdir']  # 23/12/2026
    folder = Path(facts['exec']).parent
    parents = {Path(api).parent for api in facts.get('steam_apis') or []}
    if parents and folder not in parents:
        above = [parent for parent in parents if parent == Path('.') or parent in folder.parents]
        if above: folder = max(above, key=lambda parent: len(parent.parts))
    return folder.as_posix() or '.'


def _emulated(facts: dict, hints: dict, kind: str) -> dict:
    """The candidates where each player has an emulated Steam (gbe_fork)."""
    appid = facts['steam_appid']
    handler = dict(_base(facts, hints), steam_appid=appid, use_goldberg=True, splitdeck_share_steam_client=False,
                   splitdeck_steam_allow_internet=True, splitdeck_steam_overlay=True)
    if facts['online_fix'].get('build_id'):
        # The emulator would report its own default build instead of the one the edition was made to report.
        handler['splitdeck_steam_build_id'] = facts['online_fix']['build_id']
    if facts['online_fix'].get('inventory'):
        handler['splitdeck_steam_items'] = facts['online_fix']['inventory']
        if facts['online_fix'].get('inventory_layer'):
            # 26/12/2026 (Dice Kingdoms OF): an edition that serves the inventory itself; the players own the items too.
            handler['splitdeck_steam_owned_items'] = True
    if facts['online_fix'].get('stats_layer') and handler.get('use_goldberg'):
        # 27/12/2026 (Dungeon Done OF): registration kept in Steam stats looped back to the start without it.
        handler['splitdeck_steam_unknown_stats'] = True
    if facts.get('eos_originals') and not facts.get('eos_auth'):
        # Satisfactory: the edition wrapped the EOS library and kept the original as « .of »; the original is mounted back.
        handler['splitdeck_file_overrides'] = dict(list(facts['eos_originals'].items())[:4])
    patched = facts['online_fix'].get('patched_exe')
    if patched and facts['online_fix'].get('exe_original') and kind in ('api', 'api-invite', 'steamclient'):
        # 12/12/2026 (Eden Crafters OF): the recipes without the loader run the edition's untouched executable, kept as
        # « <exe>.of »; the patched one would not start without OnlineFix64.dll.
        handler['splitdeck_file_overrides'] = {**(handler.get('splitdeck_file_overrides') or {}),
                                               patched: facts['online_fix']['exe_original']}
    if kind in ('api', 'api-loader', 'api-invite'):
        source, _ = _interfaces_source(facts)
        handler['splitdeck_steam_api_paths'] = facts['steam_apis'][:8]
        if source: handler['splitdeck_steam_interfaces_source'] = source
        handler['env'] = _env(appid, _overrides(facts, loader=kind == 'api-loader'))
        of = facts['online_fix']
        if kind == 'api-loader' and of.get('ini') and appid and of.get('fake_appid') != appid:
            # The loader kept on answers the game with FakeAppId (Spacewar 480), meant for the real client it fools; the
            # emulator needs no disguise. How to Fish OF 1.1.3 (9 December 2026): Heathen's Steamworks quit 26 s after
            # the start on « The reported AppId is not as expected: Reported = 480, Expected = 4001890 ».
            handler['splitdeck_ini_values'] = {of['ini']: {'Main': {'FakeAppId': str(appid)}}}
        if kind == 'api-invite':
            handler['splitdeck_steam_api_variant'] = 'experimental'
            handler['splitdeck_steam_auto_accept_invite'] = True
            # The host's emulator sends the invitation when the game opens Steam's invite dialog (gbe_fork).
            handler['splitdeck_steam_auto_send_invite'] = True
    elif kind == 'steamclient':
        of = facts['online_fix']
        handler['env'] = _env(appid, _overrides(facts, loader=False,
                                                keep_winmm=bool(of.get('wrapper') and of.get('winmm') and not of['loader'])))
    elif kind == 'of-steamclient':
        # The edition's loader answers Steam as Spacewar; the emulator still gives each player an identity.
        # 12/12/2026 (The Long Drive OF: FakeAppId=324810): the App ID the loader really presents, 480 by default.
        handler['env'] = _env(facts['online_fix'].get('fake_appid') or FAKE_APPID, _overrides(facts, loader=True, shared=True))
    if kind in ('api-loader', 'of-steamclient') and facts['online_fix'].get('steam_window'):
        # The edition's loader stays on and checks for the client's window: Proton's steam.exe provides it.
        handler['splitdeck_steam_window'] = True
    if kind in ('steamclient', 'of-steamclient') and facts['steamstub']:
        # SteamStub with the game's own API and the emulated client: through umu.exe the game waited without a window
        # (Orcs Must Die! 2, 9 December 2026); started by Proton's steam.exe it runs.
        handler['splitdeck_steam_window'] = True
    if kind in ('steamclient', 'of-steamclient'):
        # The emulator's own client library would draw its overlay here; Astroneer and KLETKA only quit cleanly without.
        handler['splitdeck_steam_overlay'] = False
    return handler


def _shared(facts: dict, hints: dict) -> dict:
    extra = tuple(f'{name}=n' for name in facts['online_fix'].get('extra_dlls') or [])
    fake = facts['online_fix'].get('fake_appid') or FAKE_APPID  # 12/12/2026: The Long Drive OF, FakeAppId=324810
    handler = dict(_base(facts, hints), use_goldberg=False, splitdeck_share_steam_client=True,
                   env=_env(fake, _overrides(facts, loader=True, shared=True, extra=extra), share=True))
    if facts['steam_appid']: handler['steam_appid'] = facts['steam_appid']
    dll_overrides = hints.get('dll_overrides')
    if isinstance(dll_overrides, list) and dll_overrides and all(isinstance(item, str) and re.fullmatch(r'[A-Za-z0-9_.-]+=[nb,d]+', item)
                                                                 for item in dll_overrides[:16]):
        handler['env'] = _env(fake, ';'.join(dll_overrides[:16]), share=True)
    return handler


def _store_lan(facts: dict, hints: dict) -> dict:
    """No Steam at all: the edition as it starts (its Online-Fix licence shim kept), each player in a network of their own
    so that the game's fixed LAN ports and broadcasts work between the two instances (netiso)."""
    handler = dict(_base(facts, hints), use_goldberg=False, splitdeck_share_steam_client=False, splitdeck_isolated_network=True)
    if facts['steam_appid']: handler['steam_appid'] = facts['steam_appid']
    of = facts['online_fix']
    overrides = ([*(['winmm=n,b'] if of['loader'] else []), f"{of['dll']}=n"] if of['dll'] else [])
    handler['env'] = 'PROTON_USE_XALIA=0' + (f' WINEDLLOVERRIDES={";".join(overrides)}' if overrides else '')
    return handler


def _store_candidates(facts: dict, hints: dict, factor: float) -> list[dict]:
    """A Microsoft Store build without Steam API: the edition's loader through Steam when its ini says so, then LAN/IP."""
    out = []
    store, of = facts['store'], facts['online_fix']
    if store['steam_route'] and facts['steam_appid']:
        out.append(_candidate('store-steam', _emulated(facts, hints, 'of-steamclient'), 0.45 * factor,
                              ['OnlineFix.ini nomme des App ID Steam : chargeur Online-Fix gardé, Steam émulé par joueur',
                               STORE_NOTICE]))
    lan = ['jeu en LAN ou par adresse IP, sans Xbox Live : chaque joueur dans son propre réseau']
    if of['dll']: lan.append('correctif Online-Fix gardé tel que l’édition le charge (licence Microsoft Store)')
    if store['kind'] == 'uwp': lan.append('UWP sous Proton : les appels Xbox Live échouent, le jeu peut refuser son menu multijoueur')
    out.append(_candidate('store-lan', _store_lan(facts, hints), 0.35 * factor, [*lan, STORE_NOTICE]))
    return out


def _with_eos(handler: dict, facts: dict) -> dict:
    """EOS Reimagined takes the place of the game's EOS library: no substitution on the same file."""
    out = dict(handler, splitdeck_eos_paths=list(facts['eos_libraries'][:4]))
    kept = {target: source for target, source in (out.get('splitdeck_file_overrides') or {}).items()
            if target not in out['splitdeck_eos_paths']}
    if kept: out['splitdeck_file_overrides'] = kept
    else: out.pop('splitdeck_file_overrides', None)
    return out


def _with_photon(handler: dict, facts: dict | None = None) -> dict:
    out = dict(handler, splitdeck_photon_server=True)
    ini = (facts or {}).get('photon_offline_ini')
    if ini: out['splitdeck_ini_values'] = {**(handler.get('splitdeck_ini_values') or {}),
                                           ini: {section: dict(keys) for section, keys in services.OFFLINE_KEY.items()}}
    return out


def _engine_of(handler: dict) -> str:
    """The engine a candidate's window arguments name (``ARGS``), for the variants that add engine arguments."""
    args = str(handler.get('args') or '')
    return next((engine for engine, text in ARGS.items() if text and text.split()[0] in args), 'other')


def unity_low_quality(handler: dict) -> str:
    """The lowest quality level a Unity game declares (``UNITY_LOW_QUALITIES``), « Very Low » when none is found."""
    try:
        exe = Path(handler['path_gameroot']) / handler['exec']
        with open(exe.parent / f'{exe.stem}_Data' / 'globalgamemanagers', 'rb') as file:
            data = file.read(UNITY_QUALITY_SCAN_MAX)
    except (KeyError, TypeError, OSError):
        return UNITY_LOW_QUALITIES[0]
    for name in UNITY_LOW_QUALITIES:
        raw = name.encode('ascii')
        if len(raw).to_bytes(4, 'little') + raw in data: return name
    return UNITY_LOW_QUALITIES[0]


# « @low » memory budget (12/12/2026): the card's size, read once.
_VRAM_CACHE: list[int] = []


def _vram_mib() -> int:
    """Video memory in MiB: amdgpu's sysfs, else ``nvidia-smi``, else ``LOW_VRAM_DEFAULT``."""
    if _VRAM_CACHE: return _VRAM_CACHE[0]
    _VRAM_CACHE.append(vram_watch.total_mib() or LOW_VRAM_DEFAULT)
    return _VRAM_CACHE[0]


def low_memory_budget(vram_mib: int | None = None, players: int = LOW_PLAYERS) -> int:
    """``dxvk.maxMemoryBudget`` for each instance: (VRAM − LOW_VRAM_RESERVE) / players, 1024 MiB at least."""
    vram = _vram_mib() if vram_mib is None else int(vram_mib)
    return max(1024, (vram - LOW_VRAM_RESERVE) // max(1, int(players)))


def _merge_exec_cmds(args: str, extra: str) -> str:
    """``args`` whose first ``-ExecCmds="…"`` gets the commands of ``extra`` it does not set yet (by console variable)."""
    wanted = re.search(r'-ExecCmds="([^"]*)"', extra)
    current = re.search(r'-ExecCmds="([^"]*)"', args)
    if not wanted or not current: return args
    commands = [item.strip() for item in current.group(1).split(',') if item.strip()]
    names = {item.split()[0].casefold() for item in commands}
    commands += [item for item in wanted.group(1).split(',') if item.split()[0].casefold() not in names]
    return args[:current.start()] + '-ExecCmds="' + ','.join(commands) + '"' + args[current.end():]


def _level(confidence: float) -> str:
    return 'élevée' if confidence >= 0.75 else 'moyenne' if confidence >= 0.5 else 'faible' if confidence > 0 else 'aucune'


def _candidate(kind: str, handler: dict, confidence: float, reasons: list[str], variant: str = '', suffix: str = '') -> dict:
    confidence = round(max(0.0, min(confidence, 1.0)), 2)
    label = LABELS[kind] + (f' · {suffix}' if suffix else '')
    return {'id': kind + (f'+{variant}' if variant else ''), 'kind': kind, 'label': label,
            'when': WHEN[kind], 'handler': handler, 'confidence': confidence, 'level': _level(confidence),
            'reasons': list(reasons)}


def candidates(facts: dict, hints: dict | None = None) -> tuple[list[dict], list[str], str]:
    """(ordered candidates, common reasons, blocking message)."""
    hints = dict(hints or {})
    reasons = list(facts.get('reasons') or [])
    of = facts['online_fix']
    apis = facts['steam_apis']
    layers = set(facts['layers'])
    factor = facts.get('exec_factor', 1.0)
    engine = facts['engine']
    reasons.append(('Unity' + (f' ({facts["unity_backend"].upper() if facts["unity_backend"] == "il2cpp" else "Mono"})'
                               if facts['unity_backend'] else '') + ' : ' if engine == 'unity' else '') + ENGINE_REASONS[engine])
    if engine == 'other': factor *= 0.9
    pad = facts.get('pad') or {}
    evidence = ', '.join(pad.get('evidence') or [])
    if pad.get('kind') == 'none' and engine in PAD_ENGINES:
        # 19/12/2026 (P14): the engine reads controllers, the game binds none (pad_api.unity_support, unreal_support).
        reasons.append(f'{ENGINE_KBM_REASON} ({evidence})')
    elif pad.get('kind') == 'none':
        reasons.append('aucune lecture de manette dans le jeu (ni XInput, ni DirectInput, ni SDL) : conversion manette générique, '
                       'la manette de chaque joueur pilote un pointeur et le clavier dans sa propre case (variante @pad pour l’enlever)')
    elif pad.get('kind') == 'dinput':
        reasons.append(f'manette par DirectInput seulement ({evidence}) : si elle ne répond pas, variante @kbm '
                       '(conversion manette générique en pointeur et clavier)')
    if facts.get('unity_dialog'):
        reasons.append(f'Unity : fenêtre de configuration ({facts["unity_dialog"].rsplit("/", 1)[-1]}) validée par « Play! » '
                       'pour chaque joueur, case « Windowed » cochée, fenêtre de transition pour gamescope')
    elif facts.get('launch_dialog'):
        reasons.append(f'fenêtre de lancement dans l’exécutable ({facts["launch_dialog"]}) : choix proposé gardé, '
                       'validée par OK pour chaque joueur, fenêtre de transition pour gamescope')
    if facts['bits'] == 32: reasons.append('exécutable 32 bits : steam_api.dll')
    if (facts.get('unreal_options') or {}).get('directml'): reasons.append(DIRECTML_REASON)
    if facts.get('dxva2'):
        reasons.append('dxva2.dll requis (' + ', '.join(Path(path).name for path in facts['dxva2'][:3]) + ') : '
                       'absent de GE-Proton 11-12, Proton - Experimental (s’il le contient) puis UMU-Proton 10 '
                       'essayés dès le premier échec')
    # Unreal and Unity Mono variants (12/12/2026): offered, never applied by default.
    unreal_options = facts.get('unreal_options') or {}
    if unreal_options.get('nocef'):
        reasons.append('Unreal : l’exécutable accepte -nocef (variante @nocef, navigateur intégré coupé si libcef plante)')
    if unreal_options.get('eos_netdriver'): reasons.append(IPNET_REASON)
    if unreal_options.get('ue5'):
        reasons.append(UE5_REASON_FORMAT.format(evidence=unreal_options.get('ue5_evidence') or UE5_EXE_EVIDENCE))
    if unreal_options.get('d3d12'):
        reasons.append('Unreal : rendu DirectX 12 livré (Binaries/Win64/D3D12) ; variante @dx11 essayée si l’image reste figée')
    if engine == 'godot':
        reasons.append('Godot : variante @vulkan (--rendering-driver vulkan) essayée si l’image reste noire (Direct3D 12 sous Proton)')
    if engine == 'unity' and facts.get('unity_backend') == 'mono':
        reasons.append('Unity Mono : variante @monoxml (MONO_XMLSERIALIZER_THS=no) si les sauvegardes échouent (Hover)')
    graphics = facts.get('graphics') or {}
    if graphics.get('apis'):
        reasons.append('rendu ' + ', '.join(GRAPHICS_API_LABELS[api] for api in graphics['apis'])
                       + (' ; DirectX du jeu disponible (' + graphics['directx_setup'] + ')'
                          if graphics.get('directx_setup') and graphics.get('d3dx') else ''))
    if facts.get('writes_in_folder'):
        reasons.append('sauvegardes ou réglages dans le dossier du jeu (' + ', '.join(facts['writes_in_folder'][:4])
                       + ') : une copie du dossier du jeu par joueur')
    if facts.get('single_instance'):
        reasons.append(f'Unity « instance unique » ({facts["single_instance"]}) : désactivée pour la session')
    if facts.get('anticheat_runtime'):
        names = ', '.join(anticheat.RUNTIME_NAMES[kind] for kind in facts['anticheat_runtime'])
        reasons.append(f'anti-triche {names} activé pour Proton par l’éditeur : runtime Proton branché, '
                       'partie hébergée par un joueur')
    elif facts.get('anticheat'):
        reasons.append(f'anti-triche {", ".join(facts["anticheat"])} : lancé sans lui, serveurs officiels exclus')
        factor *= 0.8
    if of['present']:
        reasons.append('édition Online-Fix' + (f' ({of["ini"]})' if of['ini'] else ''))
    if facts['steam_appid']:
        reasons.append(f'App ID Steam {facts["steam_appid"]} ({facts["appid_from"]})')
        if facts['appid_from'] not in ('bibliothèque de jeux',) and not facts['appid_from'].startswith('RealAppId'):
            factor *= 0.9
    if hints.get('split_screen'):
        reasons.append('écran partagé natif signalé : le mode du jeu suffit peut-être')
        factor *= 0.6
    store = facts.get('store') or {}
    if store.get('kind'):
        reasons.append(f'édition Microsoft Store ({STORE_KINDS[store["kind"]]}) : ' + ', '.join(store['evidence']))
        if store['product_id']: reasons.append(f'OnlineFix.ini : licence Microsoft Store (ProductId {store["product_id"]})')
        if store['xbox_services']: reasons.append('services Xbox : ' + ', '.join(store['xbox_services'][:6]))
        if store['runtime_bundled']: reasons.append('xgameruntime.dll fourni dans le dossier du jeu')
        missing_runtime = store['needs_runtime'] and not store['runtime_bundled']
        if apis:
            reasons.append('API Steam trouvée malgré les fichiers Microsoft Store : recettes Steam d’abord')
            if missing_runtime and store['product_id'] and not store['steam_route']:
                # 13/12/2026, Clone Drone in the Danger Zone OF (two editions): an Online-Fix ini holding only a Store
                # licence runs the Store build; its leftover Steam API is never used and the Xbox runtime is required.
                return [], reasons, GDK_RUNTIME_BLOCKED
            if missing_runtime:
                reasons.append('l’exécutable appelle xgameruntime.dll, absent sous Proton')
                factor *= 0.5
        elif missing_runtime:
            # What no recipe can replace: Windows' Gaming Runtime (PEAK GDK, Torchlight III WinGDK).
            return [], reasons, GDK_RUNTIME_BLOCKED
        else:
            return _store_candidates(facts, hints, factor), reasons, ''
    if facts['eos_auth'] and not apis and not facts['eos_libraries'] and not of.get('eos_device_id'):
        return [], reasons, 'Édition Epic sans API Steam : connexion à un compte Epic requise'
    if not apis and not of['present']:
        # No Steam at all (GOG packages, older LAN games): the game's own LAN or IP multiplayer, each player in a network
        # of their own. FlatOut 2, Far Cry 2, Splinter Cell: Chaos Theory and Rainbow Six Vegas 2 were qualified that way
        # by hand (9 December 2026).
        lan = ['aucune API Steam : multijoueur LAN ou IP du jeu, chaque joueur dans son propre réseau']
        if facts.get('gog'): lan.append('paquet GOG (goggame-*.info) : multijoueur sans Steam')
        if facts.get('gog_galaxy'):
            # Three GOG editions in a row only offered GOG Galaxy's online play (« Could not establish a connection to
            # GOG »): only a LAN or direct-IP mode of the game itself can work; lower confidence, said up front.
            lan.append(GOG_GALAXY_NOTICE)
            factor *= 0.5
        # SWAT 4, S.T.A.L.K.E.R., Empire Earth (9 December 2026): the Internet list is gone with GameSpy, LAN remains.
        if 'gamespy' in layers: lan.append(services.NOTICES['gamespy'])
        rows = [_candidate('lan', _store_lan(facts, hints), 0.4 * factor, lan)]
        if 'photon' in layers and not layers & {'fusion', 'bolt', 'quantum'}:
            # 28/12/2026, Powerlust (Unity, PUN, no Steam library at all): its rooms are Photon's, not a LAN. The local
            # Photon server first, as for the Steam editions (Krampus is Home), the publisher's cloud (the edition as
            # it starts) second; neither needs a network per player.
            cloud = dict(rows[0]['handler'])
            cloud.pop('splitdeck_isolated_network', None)
            rows = [_candidate('lan', _with_photon(cloud, facts), 0.45 * factor,
                               [*lan[:1], 'Photon Realtime/PUN : serveur Photon local'], 'photon-local',
                               'serveur Photon local'),
                    _candidate('lan', cloud, 0.4 * factor, [*lan[:1], 'Photon : nuage de l’éditeur'], 'photon-cloud',
                               'Photon en ligne'),
                    *rows]
            # The LAN label says « a network per player », which these two do not have.
            rows[0]['label'], rows[1]['label'] = 'Jeu sans Steam : serveur Photon local', 'Jeu sans Steam : nuage Photon de l’éditeur'
            if 'photon-chat' in layers: rows[0]['reasons'].append(services.NOTICES['photon-chat'])
        if 'r4' in facts.get('xray_renderers', []):
            # DirectX 11 (DXVK) when the DirectX 9 renderer does not start; DirectX 10 (-r3) failed under Wine.
            handler = dict(rows[0]['handler'], args=rows[0]['handler']['args'].replace('-r2', '-r4'))
            rows.append(_candidate('lan', handler, 0.3 * factor, [*lan, 'X-Ray : rendu -r4 (DirectX 11)'], 'r4', 'DirectX 11'))
        recipe = facts.get('meet') or {}
        if recipe:
            # The engine hosts and joins by itself (meet.py): tried first, the menus stay the fallback.
            rows.insert(0, _candidate('lan-cli', meet.apply(_store_lan(facts, hints), recipe), 0.45 * factor,
                                      [*recipe['reasons'], *lan[1:]]))
        return rows, reasons, ''
    risk = 1.0
    notes = []
    # Fusion, Bolt or Quantum: no local server; the publisher's cloud accepted ASKA's two players, Quantum's match failed.
    if 'fusion' in layers:
        risk *= 0.6
        notes.append(services.NOTICES['fusion'])
    # PlayFab stopped Aragami 2 and Lonely Mountains; ASKA ships it without using it for its sessions.
    if 'playfab' in layers:
        risk *= 0.5
        notes.append(services.NOTICES['playfab'])
        reasons.append(playfab.REASON)
    if 'ugs' in layers:
        risk *= 0.6
        notes.append(services.NOTICES['ugs'])
    # ---- 12/12/2026: Online-Fix and Photon (reports « online-fix » and « photon-tiers »).
    # Bolt and Quantum, named apart from Fusion since 12/12/2026, keep the risk they had as « fusion ».
    if layers & {'bolt', 'quantum'} and 'fusion' not in layers:
        risk *= 0.6
        notes += [services.NOTICES[layer] for layer in ('bolt', 'quantum') if layer in layers]
    # Custom.dll in dlllist.txt beside the loader, with Photon: the loader kept sends Photon to Online-Fix's cloud.
    relay = bool(of.get('custom') and of['loader'] and layers & {'photon', 'fusion', 'bolt', 'quantum'})
    relay_lift = 1 / 0.6 if relay and layers & {'fusion', 'bolt', 'quantum'} else 1.0
    if relay:
        notes = [note for note in notes if note not in (services.NOTICES['fusion'], services.NOTICES['bolt'],
                                                        services.NOTICES['quantum'])]
        notes.append(services.NOTICES['photon-relay'])
        reasons.append(OF_RELAY_REASON)
    elif 'fusion' in layers and apis:
        reasons.append(FUSION_AUTH_REASON)
    if of.get('patched_exe'):
        reasons.append((OF_PATCHED_REASON if of.get('exe_original') else OF_PATCHED_KEEP_REASON)
                       .format(dll=of.get('patched_dll') or 'OnlineFix64.dll', original=of.get('exe_original')))
    if of.get('eos_device_id'): reasons.append(EOS_DEVICE_REASON)
    # ---- end of the 12/12/2026 block
    if facts['eos_auth'] and not facts['eos_libraries'] and not of.get('eos_device_id'):
        risk *= 0.2
        notes.append(steam_api.EOS_AUTH_NOTICE)
    photon = 'photon' in layers and not layers & {'fusion', 'bolt', 'quantum'}
    # Named, without lowering the confidence: these layers do not always carry the session (9 December 2026).
    if photon and 'photon-chat' in layers: notes.append(services.NOTICES['photon-chat'])
    notes += [services.NOTICES[layer] for layer in ('ugs-relay', 'netcode-direct', 'gamespy') if layer in layers]
    # 12/12/2026: Unity's network stack, read from IL2CPP metadata too (unity_net.py; analysis 06, R2).
    net = facts.get('unity_net') or {}
    if net.get('frameworks') or net.get('steam_libs'):
        reasons.append('pile réseau Unity : ' + ', '.join([*net.get('frameworks', []), *net.get('steam_libs', [])])
                       + (' (transport Steam)' if net.get('steam_transport') else ''))
    if (set(net.get('frameworks') or []) & {'mirror', 'fishnet', 'netcode'} and not net.get('steam_transport')
            and 'netcode-direct' not in layers):
        notes.append(services.NOTICES['netcode-direct'])
    eos_wrapper = facts['eos_auth'] and bool(facts['eos_libraries'])
    eos_maybe = bool(facts['eos_libraries']) and not facts['eos_auth']
    if photon: reasons.append('Photon Realtime/PUN : serveur Photon local')
    if photon and facts.get('photon_offline_ini'):
        reasons.append(f"{facts['photon_offline_ini']} : [Photon] OfflineMode mis à false pour la session (serveur local)")
    if eos_wrapper: reasons.append(('connexion EOS de l’édition ([EOSAuthWrapper], DeviceIdAuth)' if of.get('eos_device_id')
                                    else 'connexion Epic de l’édition ([EOSAuthWrapper])') + ' : EOS Reimagined sur '
                                   + ', '.join(facts['eos_libraries']))
    if eos_maybe: reasons.append('bibliothèque EOS présente : EOS Reimagined essayé en second')
    # 12/12/2026: how the game logs into EOS (analysis 02, R3): a Steam ticket the real EOS refuses from the emulator.
    if eos_maybe and facts.get('eos_login'):
        reasons.append({'steam-ticket': 'connexion EOS par ticket Steam (EOSPlus) : refusée par Epic avec l’émulateur, '
                                        'EOS Reimagined probablement nécessaire',
                        'redpoint': 'Redpoint EOS : sessions et invitations par EOS, EOS Reimagined probablement nécessaire'}
                       [facts['eos_login']])
    out: list[dict] = []
    appid = facts['steam_appid']
    source, source_reason = _interfaces_source(facts) if apis else ('', '')
    genuine = any(facts['api_sources'][api].get('valve') for api in apis)

    def add(kind: str, confidence: float, extra_reasons: list[str], eos: bool = eos_wrapper, use_photon: bool = photon,
            variant: str = '', suffix: str = ''):
        handler = _shared(facts, hints) if kind == 'shared' else _emulated(facts, hints, kind)
        if eos: handler = _with_eos(handler, facts)
        if use_photon: handler = _with_photon(handler, facts)
        if handler.get('splitdeck_steam_window') and of.get('steam_window'): extra_reasons = [*extra_reasons, STEAM_WINDOW_REASON]
        if of.get('ini') in (handler.get('splitdeck_ini_values') or {}) and kind == 'api-loader':
            extra_reasons = [*extra_reasons, FAKE_APPID_REASON.format(ini=of['ini'], appid=appid)]
        if kind == 'shared' and handler.get('splitdeck_photon_server'):
            handler.pop('splitdeck_photon_server')
        if (facts.get('unreal_options') or {}).get('directml'):  # 13/12/2026, A Game About Chopping Trees: DirectML off
            overrides = _env_value(handler.get('env', ''), 'WINEDLLOVERRIDES')
            if 'directml=' not in overrides.casefold():
                handler['env'] = _env_set(handler.get('env', ''), 'WINEDLLOVERRIDES', ';'.join(p for p in [overrides, 'directml=d'] if p))
        out.append(_candidate(kind, handler, confidence * factor * risk, [*extra_reasons, *notes], variant, suffix))

    api_reasons = [f'API Steam isolée sur {", ".join(apis[:8])}', source_reason] if apis else []
    if apis and not appid:
        reasons.append('App ID Steam introuvable : l’émulateur Steam ne peut pas être préparé')
    if facts['steamstub']:
        reasons.append('exécutable protégé par SteamStub')
        if apis and appid and of['loader']:
            add('api-loader', 0.8 * relay_lift, [*api_reasons, 'chargeur Online-Fix gardé (winmm=n,b) contre SteamStub'],
                use_photon=photon and not relay)  # 12/12/2026: Custom.dll sends Photon to Online-Fix's cloud
            add('of-steamclient', 0.4, ['chargeur Online-Fix et Steam émulé, API du jeu'], eos=False)
        if apis and appid and of['dll'] and not of['loader']:
            # The edition's steam_api is Online-Fix's own and loads OnlineFix64.dll itself, without winmm (Farming
            # Simulator 19, 9 December 2026): both kept, the emulated client gives each player an identity.
            add('of-steamclient', 0.5, ['correctif Online-Fix chargé par sa propre API Steam, Steam émulé'], eos=False)
        if apis and appid and not of['loader'] and not of.get('wrapper') and source:
            # No crack: SteamStub checks the client. The game's API and the emulated client, started by steam.exe, got
            # Orcs Must Die! 2 past it (9 December 2026); low confidence, the real client stays the vendor's recipe.
            add('steamclient', 0.35, ['API d’origine gardée, Steam émulé lancé par steam.exe (SteamStub sans correctif)'],
                eos=False)
        if apis and appid and of.get('wrapper') and not of['loader']:
            # The fix wraps the game's API and calls the original one, which loads the emulated Steam client.
            add('steamclient', 0.5, ['correctif Online-Fix en enveloppe (ValveDll) gardé, Steam émulé'], eos=False)
        if of['present']:
            add('shared', 0.3, ['client Steam réel partagé : même compte pour les deux joueurs'], eos=False, use_photon=False)
        if eos_maybe:
            # 12/12/2026: SteamStub with the game's own EOS library (Just Die Already: « Login Failed », no EOS
            # Reimagined offered; analysis 02, R2). Each recipe again with EOS Reimagined, right after it.
            rows = list(out)
            out.clear()
            for row in rows:
                out.append(row)
                if row['kind'] in ('api-loader', 'steamclient') and not row['handler'].get('splitdeck_eos_paths'):
                    out.append(_candidate(row['kind'], _with_eos(row['handler'], facts), row['confidence'] * 0.8,
                                          [*row['reasons'], 'EOS Reimagined monté sur la bibliothèque EOS du jeu'],
                                          'eosr', 'EOS Reimagined'))
        if not out:
            return [], reasons, 'Protection SteamStub sans chargeur Online-Fix : le vrai client Steam est nécessaire'
    else:
        if apis and appid:
            primary = 0.9 if source else 0.8
            if eos_wrapper: primary *= 0.75
            if photon: primary *= 0.85
            lobby = facts.get('connect_lobby') and not photon
            if relay:
                # 12/12/2026: Custom.dll with Photon first, loader and Custom.dll kept, gbe_fork per player, no local
                # Photon server (Supermarket Simulator qualified so; Roadside Research, Dumb Ways to Build and Frog Sqwad
                # had only been tried with the loader off). The local server stays on « api » next (House Flipper 2).
                add('api-loader', primary * relay_lift, [*api_reasons, OF_RELAY_REASON], use_photon=False)
            # 12/12/2026: « join a friend » handled by the game (Burglin' Gnomes, Facepunch). With Heathen or Facepunch
            # and « +connect_lobby », the invitation first: Heathen reads the command line in Awake, before Steam starts
            # (Happy's Humble Burger Cult, Player.log: « Steamworks is not initialized »). Not yet replayed there.
            friend = bool(facts.get('friend_join')) and not photon
            friend_first = friend and bool(lobby) and bool({'heathen', 'facepunch'} & set(net.get('steam_libs') or []))
            # 25/12/2026 (TDS, Werewolf Party): Netcode for GameObjects over the Facepunch Steam transport joins a friend
            # through the invitation; joined from the game's own lobby list, the guest's connection request is never
            # matched by the host's listen socket (« Connecting… » for ever). The invitation first there too.
            ngo_steam = (friend and 'netcode' in (net.get('frameworks') or []) and net.get('steam_transport')
                         and 'facepunch' in (net.get('steam_libs') or []))
            if ngo_steam and not friend_first:
                friend_first = True
                add('api', primary, [*api_reasons, NGO_FRIEND_REASON], variant='friend',
                    suffix='invitation au salon de l’hôte')
                out[-1]['handler']['splitdeck_steam_lobby_invite'] = True
            elif friend_first:
                add('api', primary, [*api_reasons, FRIEND_FIRST_REASON], variant='friend',
                    suffix='invitation au salon de l’hôte')
                out[-1]['handler']['splitdeck_steam_lobby_invite'] = True
            if lobby and facts['engine'] == 'unity':
                # The game reads « +connect_lobby » (CRACK, Schedule I, 10 December 2026): the guests' games start in
                # the host's Steam lobby once it exists (lobby_join.py), with no invite to send. Tried first.
                add('api', primary, [*api_reasons, CONNECT_LOBBY_REASON], variant='lobby', suffix='jonction au salon de l’hôte')
                out[-1]['handler']['splitdeck_steam_join_lobby'] = True
            add('api', primary, api_reasons)
            if 'bolt' in layers and not layers & {'fusion', 'quantum'} and not relay:
                # 13/12/2026, Garden Paws OF 22062021: the host's Bolt holds a fixed UDP port (64300), the second game on
                # the same network stays at « BoltStarting ». Each player in a network of their own, the publisher's
                # cloud still reached: rooms listed, joined, played. Right after the plain recipe.
                add('api', primary * 0.9, [*api_reasons, BOLT_NET_REASON], variant='net', suffix='réseau séparé par joueur')
                out[-1]['handler']['splitdeck_isolated_network'] = True
            if 'bolt' in layers and not layers & {'fusion', 'quantum'}:
                # 12/12/2026: Bolt's rooms and matching work on the local server (The Watchers), its transport may not;
                # the publisher's cloud stays first (Cooking Simulator OF qualified through it). Offered next.
                add('api', primary * 0.8, [*api_reasons, 'Photon Bolt : salon et appariement sur le serveur Photon local'],
                    use_photon=True, variant='photon-local', suffix='serveur Photon local')
            # Every engine but Unity (12/12/2026: Petroglyph, Godot, native games): right after the plain one.
            if lobby and facts['engine'] != 'unity':
                # Unreal's OnlineSubsystemSteam reads it for every game, used or not (The House Always Wins, 10 December
                # 2026: « Join Game » opens nothing under the emulator, the lobby join works): right after the plain one.
                add('api', primary * 0.95, [*api_reasons, CONNECT_LOBBY_REASON], variant='lobby',
                    suffix='jonction au salon de l’hôte')
                out[-1]['handler']['splitdeck_steam_join_lobby'] = True
            if friend and not friend_first:
                # 12/12/2026: after the lobby join and the plain recipe (analysis 04, R2).
                add('api', primary * 0.95, [*api_reasons, FRIEND_JOIN_REASON], variant='friend',
                    suffix='invitation au salon de l’hôte')
                out[-1]['handler']['splitdeck_steam_lobby_invite'] = True
            if facts.get('meet') and not photon:
                # The engine hosts and joins from its command line (meet.py): the same recipe, joined on its own.
                add('api', primary * 0.95, [*api_reasons, *facts['meet']['reasons']], variant='host',
                    suffix='hébergement automatique')
                out[-1]['handler'] = meet.apply(out[-1]['handler'], facts['meet'])
            if photon:
                add('api', primary * 0.8, [*api_reasons, 'Photon : nuage de l’éditeur plutôt que le serveur local'],
                    use_photon=False, variant='photon-cloud', suffix='Photon en ligne')
            if eos_maybe:
                add('api', primary * (0.85 if facts.get('eos_login') else 0.7), [*api_reasons, 'EOS Reimagined monté sur la bibliothèque EOS du jeu'],
                    eos=True, variant='eosr', suffix='EOS Reimagined')
            if of['loader'] and not relay and of.get('inventory_layer') and of.get('inventory'):
                # 26/12/2026 (Dice Kingdoms OF): « Create » froze the host with the emulator alone and worked with the
                # edition's loader kept, which answers the inventory: tried first.
                add('api-loader', primary * 1.05, [*api_reasons, INVENTORY_LOADER_REASON])
            elif of['loader'] and not relay:
                add('api-loader', primary * 0.75, [*api_reasons, 'chargeur Online-Fix gardé (winmm=n,b)'])
            elif of.get('patched_exe') and not of['loader']:
                # 12/12/2026 (Eden Crafters OF): the patched executable with its own loader, gbe_fork per player.
                add('api-loader', primary * 0.75, [*api_reasons, OF_PATCHED_KEEP_REASON.format(dll=of.get('patched_dll'))])
            if genuine:
                add('steamclient', 0.6, ['API d’origine du jeu chargeant le Steam émulé'])
            if of['loader']:
                add('of-steamclient', 0.5, ['chargeur Online-Fix gardé, Steam émulé'], eos=False)
            add('api-invite', primary * 0.7, [*api_reasons, 'API expérimentale : overlay et acceptation automatique des invitations'])
        if of['present']:
            add('shared', 0.35 if out else 0.45, ['client Steam réel partagé : même compte pour les deux joueurs'],
                eos=False, use_photon=False)
    if not out:
        return [], reasons, ('App ID Steam introuvable : choisir le jeu dans le catalogue ou ajouter steam_appid.txt'
                             if apis and not appid else 'Aucune recette applicable')
    return out, reasons, ''


# ---- 12/12/2026: DirectPlay (analysis « anciens jeux », R1). When the game uses DirectPlay (services.directplay: the
# import of dplayx.dll or DirectPlay's class ids), every candidate with private prefixes gets Microsoft's DirectPlay in each
# player's prefix: Wine's own answers DPERR_UNSUPPORTED to hosting and joining, and the six DirectPlay games qualified on
# the test machine (Stronghold Crusader HD, GTA 2, DethKarz, Racer, System Shock 2, Jedi Knight) all ran with Microsoft's. Xalia off
# (DethKarz's host process stayed with it), the DirectPlay broker closed after the game, and the second player started once
# the first prefix is ready, as in those recipes.
DIRECTPLAY_REASON = ('DirectPlay détecté : DirectPlay Microsoft installé dans le préfixe de chaque joueur '
                     '(celui de Wine ne sait ni héberger ni rejoindre une partie)')
DIRECTPLAY_PAUSE = 8
_candidates_before_directplay = candidates


def _with_directplay(handler: dict) -> dict | None:
    """The handler with DirectPlay in each player's prefix; None when its players share a prefix or it is not Windows."""
    if (not str(handler.get('exec') or '').lower().endswith(('.exe', '.bat', '.cmd'))
            or handler.get('splitdeck_share_steam_client') or handler.get('splitdeck_native_split') is True):
        return None
    out = dict(handler)
    components = list(out.get('splitdeck_prefix_components') or [])
    out['splitdeck_prefix_components'] = components if 'directplay' in components else [*components, 'directplay']
    env = str(out.get('env') or '')
    if not re.search(r'(^|\s)PROTON_USE_XALIA=', env): out['env'] = (env + ' PROTON_USE_XALIA=0').strip()
    if (str(out['exec']).lower().endswith('.exe') and not any(out.get(key) for key in (
            'splitdeck_steam_window', 'splitdeck_unity_dialog', 'splitdeck_launch_dialog', 'splitdeck_community_launcher'))):
        out['splitdeck_directplay_exit'] = True
    pause = out.get('pause_between_starts')
    out['pause_between_starts'] = max(pause if isinstance(pause, (int, float)) else 0, DIRECTPLAY_PAUSE)
    return out


# 13/12/2026, Independence War 2 (Flux engine): its DirectPlay 8 device (dx8net) stalls under Wine as soon as the
# server starts; the DirectPlay 4 device it also ships (dxnet) hosts and joins (two players, 13 December 2026). The
# Flux engine's flux.ini names the device: switched by splitdeck_ini_values in each player's copy.
FLUX_DP4_REASON = 'moteur Flux : périphérique réseau DirectPlay 4 (dxnet) au lieu de DirectPlay 8, qui se bloque sous Wine'


def _flux_dp4(root, exe_rel: str) -> dict | None:
    """``splitdeck_ini_values`` switching a Flux game's flux.ini to DirectPlay 4, when both devices ship with it."""
    try:
        folder = (Path(root) / exe_rel).parent
        for base in (folder, folder.parent, folder.parent.parent, folder.parent.parent.parent):
            ini = base / 'flux.ini'
            if not ini.is_file() or ini.is_symlink() or ini.stat().st_size > 1 << 20: continue
            text = ini.read_text(encoding='latin-1', errors='replace')
            if not re.search(r'^\s*network_device\s*=\s*dx8net\.fcNetworkDeviceDP8', text, re.I | re.M): return None
            if not any((place / 'dxnet.dll').is_file() for place in (folder, base, base / 'bin/release')): return None
            return {ini.relative_to(Path(root)).as_posix(): {'FcGame': {'network_device': 'dxnet.fcNetworkDeviceDP'},
                                                             'FcServer': {'internet_visible': '0'}}}
    except (OSError, ValueError):
        return None
    return None


def candidates(facts: dict, hints: dict | None = None) -> tuple[list[dict], list[str], str]:  # noqa: F811
    rows, reasons, blocked = _candidates_before_directplay(facts, hints)
    if 'directplay' not in (facts.get('layers') or []): return rows, reasons, blocked
    # 25/12/2026 (Pic-Me!): a Godot executable carries every DirectPlay class id in the GUID table its toolchain links in,
    # without ever using DirectPlay; Unity, Unreal and Godot games never do.
    if facts.get('engine') in PAD_ENGINES: return rows, reasons, blocked
    for row in rows:
        handler = _with_directplay(row['handler'])
        if handler is None: continue
        flux = _flux_dp4(facts.get('game_root') or '', str(handler.get('exec') or ''))
        if flux and not handler.get('splitdeck_ini_values'):
            handler['splitdeck_ini_values'] = flux
            row['reasons'] = [*row['reasons'], FLUX_DP4_REASON]
        row['handler'] = handler
        row['reasons'] = [*row['reasons'], DIRECTPLAY_REASON]
    return rows, reasons, blocked
# ---- end of the 12/12/2026 block


# ---- 13/12/2026: Microsoft's D3DX9 in each player's prefix (see _d3dx9_missing), on every candidate with private prefixes.
D3DX9_REASON = ('D3DX9 ({names}) : bibliothèque Microsoft installée dans chaque préfixe, celle de Wine ne compile pas '
                'les shaders HLSL')
_candidates_before_d3dx9 = candidates


def _with_d3dx9(handler: dict, names: list[str]) -> dict | None:
    """The handler with those D3DX9 versions among its prefix components; None when its players share a prefix, it is not
    Windows, or it already names them all."""
    if (not str(handler.get('exec') or '').lower().endswith(('.exe', '.bat', '.cmd'))
            or handler.get('splitdeck_share_steam_client') or handler.get('splitdeck_native_split') is True):
        return None
    components = list(handler.get('splitdeck_prefix_components') or [])
    added = [name for name in names if name not in components][:max(0, prefix_components.MAX - len(components))]
    if not added: return None
    return {**handler, 'splitdeck_prefix_components': [*components, *added]}


def candidates(facts: dict, hints: dict | None = None) -> tuple[list[dict], list[str], str]:  # noqa: F811
    rows, reasons, blocked = _candidates_before_d3dx9(facts, hints)
    names = list(facts.get('d3dx9_missing') or [])
    if not names: return rows, reasons, blocked
    for row in rows:
        handler = _with_d3dx9(row['handler'], names)
        if handler is None: continue
        row['handler'] = handler
        row['reasons'] = [*row['reasons'], D3DX9_REASON.format(names=', '.join(names))]
    return rows, reasons, blocked
# ---- end of the 13/12/2026 block


# ---- 19/12/2026 (P12): the OpenGL extension string capped for Quake III-era renderers. id Tech 3 copies the driver's
# extension string into a fixed buffer and crashes on today's long one (Jedi Outcast and Return to Castle Wolfenstein,
# written by hand in their handlers: MESA_EXTENSION_MAX_YEAR on Mesa, __GL_ExtensionStringVersion on NVIDIA). Only for an
# id Tech 3 or Call of Duty engine game whose executable loads opengl32 itself (its import, or the name it loads at run
# time) and ships no SDL beside it: ioquake3 and other SDL ports handle the long string.
GL_EXTENSION_CAP = (('MESA_EXTENSION_MAX_YEAR', '2003'), ('__GL_ExtensionStringVersion', '17700'))
GL_EXTENSION_CAP_REASON = ('moteur id Tech 3 en OpenGL : chaîne d’extensions limitée (MESA_EXTENSION_MAX_YEAR=2003, '
                           '__GL_ExtensionStringVersion=17700), la longue chaîne actuelle le fait planter')
GL_EXTENSION_SCAN = 64 * 1024 * 1024


def _gl_extension_cap(root: Path, exe_rel: str, files: list[str]) -> bool:
    folder = exe_rel.rsplit('/', 1)[0].casefold() + '/' if '/' in exe_rel else ''
    beside = {path.casefold()[len(folder):] for path in files if path.casefold().startswith(folder)}
    if beside & {'sdl.dll', 'sdl2.dll', 'sdl3.dll'} or re.search(r'(?i)ioq(?:uake|3)', exe_rel): return False
    try:
        path = Path(root) / exe_rel
        if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= GL_EXTENSION_SCAN: return False
        with open(path, 'rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
            if 'opengl32.dll' in pad_api.imports(data): return True
            return any(data.find(name) >= 0 for name in (b'opengl32', b'OPENGL32', b'OpenGL32'))
    except (OSError, ValueError):
        return False


_candidates_before_gl_cap = candidates


def candidates(facts: dict, hints: dict | None = None) -> tuple[list[dict], list[str], str]:  # noqa: F811
    rows, reasons, blocked = _candidates_before_gl_cap(facts, hints)
    if not facts.get('gl_extension_cap'): return rows, reasons, blocked
    for row in rows:
        env = str(row['handler'].get('env') or '')
        added = ' '.join(f'{name}={value}' for name, value in GL_EXTENSION_CAP if not _env_value(env, name))
        if not added: continue
        row['handler'] = dict(row['handler'], env=(env + ' ' + added).strip())
        row['reasons'] = [*row['reasons'], GL_EXTENSION_CAP_REASON]
    return rows, reasons, blocked


# 19/12/2026 (P12): a GOG package (goggame-*.info) with GOG Galaxy whose folder also ships a Steam API library: the Steam
# recipes are offered as before, at half confidence and with the GOG Galaxy notice, and the game's own LAN recipe comes
# last, so that a GOG Galaxy refusal (« gog-galaxy ») has somewhere to go (Gordian Quest, Sniper Elite V2, Sudden Strike 4).
_candidates_before_gog = candidates


def candidates(facts: dict, hints: dict | None = None) -> tuple[list[dict], list[str], str]:  # noqa: F811
    rows, reasons, blocked = _candidates_before_gog(facts, hints)
    if not (rows and facts.get('gog') and facts.get('gog_galaxy') and facts.get('steam_apis')): return rows, reasons, blocked
    if any(row['kind'] in ('lan', 'lan-cli', 'store-lan') for row in rows): return rows, reasons, blocked
    for row in rows:
        confidence = round(row['confidence'] * 0.5, 2)
        row.update(confidence=confidence, level=_level(confidence))
    reasons = [*reasons, GOG_GALAXY_NOTICE]
    lan = ['multijoueur LAN ou IP du jeu, chaque joueur dans son propre réseau', GOG_GALAXY_NOTICE]
    rows.append(_candidate('lan', _store_lan(facts, dict(hints or {})), 0.2 * facts.get('exec_factor', 1.0), lan))
    return rows, reasons, blocked
# ---- end of the 19/12/2026 block


# ---- 19/12/2026, fourth batch: Unreal Engine 3 maps hosted from the command line, Java launchers that write the Steam API.
#
# Unreal Engine 3 (Sanctum 2 OF 16122014): the campaign maps stay locked until a solo introduction is won, so the players
# met in a lobby with nothing to play. The engine opens any map from its command line as a listen server
# (« RockyFields_01?listen »); the guest joined it from the game's own list (Join Game → Quickmatch), while the address
# « 127.0.0.1:7777 » in its arguments opened a map it could not find. So only player 1's arguments change
# (``splitdeck_host_args``), with no ``splitdeck_join``: the guests' arguments keep no server variable.
UE3_COOKED = re.compile(r'(?i)^cooked(?:pc|pcconsole|win32|win64)$')
UE3_MAP_EXTENSIONS = {'.udk', '.umap', '.ut3'}
# Never a map, whatever folder holds it (textures, shaders, scripts, localisation, movies, fonts, pictures).
UE3_DATA_EXTENSIONS = {'.tfc', '.bin', '.txt', '.ini', '.int', '.u', '.bik', '.ttf', '.xxx', '.usf', '.dat', '.log', '.uxx',
                       '.fra', '.deu', '.esn', '.ita', '.pol', '.rus', '.jpn', '.kor', '.cht', '.chn', '.esm', '.ptb', '.cze',
                       '.hun', '.dll', '.exe', '.wav', '.ogg', '.mp3', '.png', '.jpg', '.bmp', '.tga', '.dds', '.swf', '.gfx'}
# Menus, lobbies, introductions and the engine's transition maps, and the streamed parts of a map (its art, audio or
# lighting levels), which load inside another map.
UE3_NOT_PLAYABLE = re.compile(r'(?i)menu|lobby|intro|transition|legal|characterselect|startarea|frontend|entry|tutorial|'
                              r'credits|loading|splash|startup|_(?:art|audio|sound|sfx|lighting|lights?|ld|fx|geo|geometry|'
                              r'cine|cinematics?|vista|bsp|gameplay|script(?:ing)?|env|ambient)(?:_?\d+)?$')
UE3_MAP_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_\-]{0,63}')
UE3_MAPS_MAX = 16
UE3_SERIES = re.compile(r'(.+?)_?0*(\d{1,3})')
UE3_ENDING = re.compile(r'(?i)(?:^|_)(?:end|ending|outro|epilogue|finale?|mood)(?:_|$)')
UE3_MAP_EXT = re.compile(r'(?im)^\s*MapExt\s*=\s*\.?([A-Za-z0-9]{1,16})\s*$')
UE3_MAP_REASON = ('Unreal Engine 3 : cartes jouables trouvées ({maps}) ; variante @ue3map, l’hôte ouvre la première en '
                  'écoute (« ?listen ») depuis la ligne de commande, l’invité la rejoint par la liste du jeu')


def _ue3_maps(root: Path, files: list[str], exe_rel: str) -> list[str]:
    """The playable maps of an Unreal Engine 3 game, best first: the executable under ``Binaries/`` and cooked content
    (``<Game>/CookedPC``). A map is a package of the game's own map extension (``MapExt`` in its loose engine settings),
    of UE3's usual ones, or any package (Sanctum 2's « .sanctum », a ``.upk``) in a folder named Playable, Maps or Levels
    under the cooked content. A folder named Playable comes first, then Maps or Levels; menus, lobbies, introductions and
    streamed sub-levels are left out."""
    if '/binaries/' not in '/' + exe_rel.casefold(): return []
    if any(path.casefold().endswith('.pak') for path in files[:WALK_LIMIT]): return []  # Unreal 4 or 5
    extensions = set(UE3_MAP_EXTENSIONS)
    for path in files[:WALK_LIMIT]:
        parts = path.casefold().split('/')
        if len(parts) >= 3 and parts[-2] == 'config' and parts[-1].endswith('engine.ini') and len(extensions) < 8:
            found = UE3_MAP_EXT.search(_small_text(root / path))
            if found: extensions.add('.' + found.group(1).casefold())
    ranked: dict[str, tuple[int, str]] = {}
    for path in files[:WALK_LIMIT]:
        parts = path.split('/')
        cooked = next((index for index, part in enumerate(parts[:-1]) if UE3_COOKED.match(part)), -1)
        if cooked < 0: continue
        name, extension = os.path.splitext(parts[-1])
        extension = extension.casefold()
        if not extension or extension in UE3_DATA_EXTENSIONS: continue
        inside = {part.casefold() for part in parts[cooked + 1:-1]}
        rank = 0 if 'playable' in inside else 1 if inside & {'maps', 'levels'} else 2
        if extension not in extensions and rank == 2: continue
        if not UE3_MAP_NAME.fullmatch(name) or UE3_NOT_PLAYABLE.search(name): continue
        kept = ranked.get(name.casefold())
        if kept is None or rank < kept[0]: ranked[name.casefold()] = (rank, name)
    # 19/12/2026 (Sanctum 2 on the test machine): alphabetical order put « End_Mood » (the ending) first and « Facility_01 » is the
    # introduction's hub (Facility_01_City, _Outside… load inside it). Best first: the first map of a numbered series
    # (« RockyFields_01 ») with no sub-level of its own, then the other numbered maps, then the rest.
    names = {name.casefold() for _, name in ranked.values()}
    def order(item):
        rank, name = item
        low = name.casefold()
        series = UE3_SERIES.fullmatch(low)
        hub = any(other != low and other.startswith(low + '_') for other in names)
        first = bool(series) and int(series.group(2)) <= 1 and not hub
        return (rank, 0 if first else 1 if series and not hub else 2, UE3_ENDING.search(low) is not None, low)
    return [name for _, name in sorted(ranked.values(), key=order)][:UE3_MAPS_MAX]


def _with_ue3_map(handler: dict, facts: dict) -> tuple[dict, str] | None:
    """(handler, map) with player 1 hosting the first playable map; None when the game has none, the handler already
    hosts or runs a session server, or the guests have no arguments of their own (``splitdeck_host_args`` needs them)."""
    maps = [str(name) for name in facts.get('ue3_maps') or [] if UE3_MAP_NAME.fullmatch(str(name))]
    args = str(handler.get('args') or '').strip()
    if not maps or not args or handler.get('splitdeck_host_args') or handler.get('splitdeck_server'): return None
    if handler.get('splitdeck_native_split') or handler.get('splitdeck_local_hosts') is not None: return None
    if handler.get('splitdeck_photon_server'): return None
    return {**handler, 'splitdeck_host_args': f'{maps[0]}?listen {args}'}, maps[0]


# Rising World 0.9.6 (Java, Online-Fix): its launcher (SteamLoader) writes steam_api64.dll into the game folder at each
# start; with the isolated API mounted read-only over that file, the launcher stops on a Java dialog (« FileNotFoundException
# … steam_api64.dll (Access denied) ») and the game never opens. A Java dialog is not one of Wine's message boxes, and
# whether the launcher also prints it on its output is unproven: this static rule decides the order, the log signature
# (« steam-api-locked ») only helps when the line does reach the player's log. A Java launcher: a .jar beside the
# executable, named like it, or with a bundled Java runtime, or an executable that names the Java VM or Steam's loader.
JAVA_RUNTIME_DIR = re.compile(r'(?i)^(?:java|jre[^/]*|jdk[^/]*|runtime)$')
JAVA_EXE_RE = re.compile(rb'JNI_CreateJavaVM|jvm\.dll|[Ss]team[Ll]oader|j\x00v\x00m\x00\.\x00d\x00l\x00l\x00')
JAVA_SCAN_MAX = 64 * 1024 * 1024
JAVA_LAUNCHER_REASON = ('lanceur Java ({jar}) : il réécrit l’API Steam dans le dossier du jeu à chaque démarrage, les '
                        'recettes qui gardent l’API du jeu passent avant l’API isolée (montée en lecture seule)')
API_MOUNT_KINDS = ('api', 'api-loader', 'api-invite')
KEEP_API_KINDS = ('steamclient', 'of-steamclient')


def _java_launcher(root: Path, files: list[str], exe_rel: str) -> str:
    """The jar beside a Java launcher executable, or ''."""
    folder = exe_rel.rsplit('/', 1)[0] + '/' if '/' in exe_rel else ''
    jars = [path for path in files[:WALK_LIMIT] if path.startswith(folder) and '/' not in path[len(folder):]
            and path.casefold().endswith('.jar')]
    if not jars: return ''
    stem = Path(exe_rel).stem.casefold()
    named = [path for path in jars if stem.startswith(Path(path).stem.casefold())]
    if named: return named[0]
    runtime = any(path.casefold().endswith(('/java.exe', '/javaw.exe', '/jvm.dll'))
                  and any(JAVA_RUNTIME_DIR.match(part) for part in path.split('/')[:-1]) for path in files[:WALK_LIMIT])
    if runtime or _exe_tokens(root, exe_rel, {'java': JAVA_EXE_RE}, JAVA_SCAN_MAX): return jars[0]
    return ''


_candidates_before_ue3_java = candidates


def candidates(facts: dict, hints: dict | None = None) -> tuple[list[dict], list[str], str]:  # noqa: F811
    rows, reasons, blocked = _candidates_before_ue3_java(facts, hints)
    if facts.get('ue3_maps') and rows:
        reasons = [*reasons, UE3_MAP_REASON.format(maps=', '.join(facts['ue3_maps'][:4]))]
    if facts.get('java_launcher') and rows:
        # The recipes that leave the game's own Steam API in place come before the first one that mounts over it, in
        # their order; the others follow unchanged.
        reason = JAVA_LAUNCHER_REASON.format(jar=facts['java_launcher'])
        keep = [row for row in rows if row['kind'] in KEEP_API_KINDS]
        first = next((index for index, row in enumerate(rows) if row['kind'] in API_MOUNT_KINDS), -1)
        if keep and 0 <= first < rows.index(keep[0]):
            rest = [row for row in rows if row['kind'] not in KEEP_API_KINDS]
            rows = [*rest[:first], *keep, *rest[first:]]
        for row in keep: row['reasons'] = [*row['reasons'], reason]
        reasons = [*reasons, reason]
    return rows, reasons, blocked
# ---- end of the 19/12/2026 fourth batch


# ------------------------------------------------------------------------- game hints (22 December 2026)
# Pioneers of Pagonia (.NET NativeAOT) opens its own non-Win32 window « The game is currently running on Proton. »
# that no player can answer from SplitDeck; its executable carries the switch that skips it, « -NoProtonInformation »
# (UTF-16). A switch of that shape read in the executable is passed to every candidate: it only skips a notice.
_SWITCH_PARTS = (('No', 'Skip', 'Hide', 'Disable'), ('Proton', 'Linux', 'Wine'),
                 ('Information', 'Info', 'Warning', 'Message', 'Dialog', 'Popup'))


def _wide(text: str) -> bytes:
    """``text`` (letters and spaces) as a UTF-16LE literal for a bytes expression."""
    return b''.join(re.escape(char.encode()) + b'\x00' for char in text)


def _switch_re() -> re.Pattern:
    ascii_parts = [b'(?:' + b'|'.join(word.encode() for word in words) + b')' for words in _SWITCH_PARTS]
    wide_parts = [b'(?:' + b'|'.join(_wide(word) for word in words) + b')' for words in _SWITCH_PARTS]
    return re.compile(b'(?<![A-Za-z0-9_])-' + b''.join(ascii_parts) + b'(?![A-Za-z0-9_])'
                      + b'|(?<![A-Za-z0-9_]\x00)-\x00' + b''.join(wide_parts) + b'(?![A-Za-z0-9_]\x00)')


PROTON_SWITCH_RE = _switch_re()
PROTON_SWITCH_LIMIT = CONNECT_LOBBY_EXE_LIMIT
PROTON_SWITCH_REASON = 'avertissement Proton du jeu sauté par {switch} (argument lu dans l’exécutable)'

# Mother Machine: the main menu offers « Play Split Screen ». SplitDeck adds no network profile for a game whose
# edition already plays side by side. Only a hint (strings may lie): it never removes a candidate. Readable phrases
# only: every Unreal build names « SplitScreen » and « bDisableSplitScreen » in its engine code.
SPLIT_PHRASES = ('play split screen', 'play split-screen', 'split screen', 'split-screen', 'local co-op', 'local coop',
                 'couch co-op', 'couch coop')
SPLIT_WORDS = ('Splitscreen', 'splitscreen', 'SPLITSCREEN')  # a single word, not an Unreal identifier: not for Unreal


def _split_re(words: bool) -> re.Pattern:
    ascii_alt = b'(?i:' + b'|'.join(re.escape(phrase.encode()) for phrase in SPLIT_PHRASES) + b')'
    wide_alt = b'(?i:' + b'|'.join(_wide(phrase) for phrase in SPLIT_PHRASES) + b')'
    if words:
        ascii_alt = b'(?:' + ascii_alt + b'|' + b'|'.join(word.encode() for word in SPLIT_WORDS) + b')'
        wide_alt = b'(?:' + wide_alt + b'|' + b'|'.join(_wide(word) for word in SPLIT_WORDS) + b')'
    return re.compile(b'(?<![A-Za-z0-9_])' + ascii_alt + b'(?![A-Za-z0-9_])'
                      + b'|(?<![A-Za-z0-9_]\x00)' + wide_alt + b'(?![A-Za-z0-9_]\x00)')


SPLIT_RE = _split_re(True)
SPLIT_RE_UNREAL = _split_re(False)
SPLIT_BUDGET = 64 * 1024 * 1024  # bytes read in all
SPLIT_FILE_LIMIT = 16 * 1024 * 1024  # bytes read from the start of one file
SPLIT_FILES = 24
SPLIT_REASON = ('le jeu semble déjà avoir un écran partagé local (« {phrase} » dans ses fichiers) : profil réseau '
                'inutile si c’est le cas dans cette édition')
UNITY_SPLIT_FILE = re.compile(r'(?:resources\.assets|sharedassets\d+\.assets|level\d+)', re.I)


# 24/12/2026: these expressions start with a lookbehind, which Python tries at every byte (70 to
# 330 ms per MiB: 7 to 23 s on a large game before « Jouer à deux » answered). Every match holds one of these literals
# (lower case, ASCII and UTF-16LE): ``bytes.find`` locates them on a lower-cased copy, and the expression only runs in
# a window around each one. The expression still decides; the literals only skip the bytes that cannot match.
_SCAN_WINDOW = 128  # bytes before and after a literal: longer than any match (50 bytes) plus its look-arounds


def _anchors(words) -> tuple[bytes, ...]:
    return tuple(item for word in words for item in (word.encode(), word.encode('utf-16-le')))


_MATCH_ANCHORS = {PROTON_SWITCH_RE: _anchors(word.lower() for word in _SWITCH_PARTS[1]),
                  SPLIT_RE: _anchors(('split', 'coop', 'co-op')),
                  SPLIT_RE_UNREAL: _anchors(('split', 'coop', 'co-op'))}


def _anchored_search(pattern: re.Pattern, data: bytes, anchors) -> re.Match | None:
    """``pattern.search(data)`` run only in the windows around ``anchors`` (same first match: windows that touch are
    merged, and every match holds an anchor)."""
    lowered = data.lower()
    hits = []
    for anchor in anchors:
        start = lowered.find(anchor)
        while start >= 0:
            hits.append(start)
            start = lowered.find(anchor, start + 1)
    if not hits: return None
    hits.sort()
    windows = []
    for hit in hits:
        low, high = max(0, hit - _SCAN_WINDOW), min(len(data), hit + _SCAN_WINDOW)
        if windows and low <= windows[-1][1]: windows[-1][1] = max(windows[-1][1], high)
        else: windows.append([low, high])
    for low, high in windows:
        found = pattern.search(data, low, high)
        if found: return found
    return None


def _first_match(path: Path, pattern: re.Pattern, limit: int) -> tuple[str, int]:
    """(text of the first match in the first ``limit`` bytes of the file, bytes read); links are not followed."""
    read, keep = 0, 96
    anchors = _MATCH_ANCHORS.get(pattern)
    try:
        if path.is_symlink() or not path.is_file(): return '', 0
        with open(path, 'rb') as stream:
            tail = b''
            while read < limit:
                chunk = stream.read(min(4 * 1024 * 1024, limit - read))
                if not chunk: break
                read += len(chunk)
                data = tail + chunk
                found = _anchored_search(pattern, data, anchors) if anchors else pattern.search(data)
                if found:
                    raw = found.group(0)
                    text = raw.decode('utf-16-le', 'replace') if raw[1:2] == b'\x00' else raw.decode('ascii', 'replace')
                    return text, read
                tail = data[-keep:]
    except OSError:
        pass
    return '', read


def _proton_switch(root: Path, exe_rel: str) -> str:
    """The game's own « skip the Proton notice » switch read in its executable (« -NoProtonInformation »), or ''."""
    return _first_match(root / exe_rel, PROTON_SWITCH_RE, PROTON_SWITCH_LIMIT)[0]


def _unreal_paks(root: Path, exe_rel: str) -> list[str]:
    """The game's own packs, smallest first: ``<Project>/Content/Paks/*.pak`` for ``<Project>/Binaries/<platform>/``
    (``_walk`` skips Paks folders). Engine/Content/Paks is the engine's."""
    parts = Path(exe_rel).parts
    lower = [part.casefold() for part in parts]
    if 'binaries' not in lower: return []
    project = Path(*parts[:lower.index('binaries')]) if lower.index('binaries') else Path('.')
    if project.as_posix().casefold() == 'engine': return []
    folder = root / project / 'Content' / 'Paks'
    try:
        if folder.is_symlink() or not folder.is_dir(): return []
        found = [(entry.stat().st_size, entry.name) for entry in os.scandir(folder)
                 if entry.name.casefold().endswith('.pak') and entry.is_file(follow_symlinks=False)]
    except OSError:
        return []
    return [(project / 'Content' / 'Paks' / name).as_posix() for _, name in sorted(found)]


def _split_files(root: Path, files: list[str], exe_rel: str, engine: str) -> list[str]:
    exe = Path(exe_rel)
    folder = '' if exe.parent.as_posix() == '.' else exe.parent.as_posix() + '/'
    if engine == 'unity':
        data = (folder + exe.stem + '_Data/').casefold()
        found = [path for path in files if path.casefold().startswith(data) and '/' not in path[len(data):]
                 and UNITY_SPLIT_FILE.fullmatch(Path(path).name)]
        # resources.assets, then the first scenes (the main menu is usually scene 0) before the later ones.
        number = lambda path: int((re.search(r'\d+', Path(path).name) or [-1])[0])  # noqa: E731
        return sorted(found, key=lambda path: (number(path), path))
    if engine == 'unreal':
        return _unreal_paks(root, exe_rel)  # not the executable: engine code
    if engine == 'godot':
        return [path for path in files if path.casefold() == (folder + exe.stem + '.pck').casefold()] + [exe_rel]
    return [exe_rel]


def _native_split_screen(root: Path, files: list[str], exe_rel: str, engine: str) -> str:
    """A readable « split screen » / « local co-op » phrase found in the game's own data, or ''. Bounded: SPLIT_FILES
    files, SPLIT_FILE_LIMIT bytes from the start of each, SPLIT_BUDGET in all."""
    pattern = SPLIT_RE_UNREAL if engine == 'unreal' else SPLIT_RE
    budget = SPLIT_BUDGET
    for path in _split_files(root, files, exe_rel, engine)[:SPLIT_FILES]:
        if budget <= 0: break
        text, read = _first_match(root / path, pattern, min(SPLIT_FILE_LIMIT, budget))
        budget -= read
        if text: return text
    return ''


_scan_before_hints = scan


def scan(game_root, exe, hints: dict | None = None) -> dict:  # noqa: F811
    facts = _scan_before_hints(game_root, exe, hints)
    root = Path(facts['game_root'])
    files = _walk(root, own=facts['exec'])
    facts['proton_switch'] = _proton_switch(root, facts['exec']) if facts['exec'].casefold().endswith('.exe') else ''
    facts['native_split_screen'] = _native_split_screen(root, files, facts['exec'], facts['engine'])
    if facts['native_split_screen']:
        # First, so the page's eight reasons show it.
        facts['reasons'] = [SPLIT_REASON.format(phrase=facts['native_split_screen']), *facts['reasons']]
    return facts


_candidates_before_hints = candidates


def candidates(facts: dict, hints: dict | None = None) -> tuple[list[dict], list[str], str]:  # noqa: F811
    rows, reasons, blocked = _candidates_before_hints(facts, hints)
    switch = facts.get('proton_switch') or ''
    if switch and rows:
        for row in rows:
            args = str(row['handler'].get('args') or '')
            if switch not in args.split(): row['handler']['args'] = (args + ' ' + switch).strip()
        reasons = [*reasons, PROTON_SWITCH_REASON.format(switch=switch)]
    return rows, reasons, blocked
# ---- end of the 22/12/2026 game hints


# ------------------------------------------------------------------ Steam store categories (23 December 2026)
# Slip & Skid and WheelMates offer a local mode (« Play Locally », « Play Local ») hidden in compressed IoStore packs.
# With the App ID known and a data folder given (hints['steam_categories_dir'], set by the plugin), the store's
# « Shared/Split Screen » categories are read (steam_categories.py: one bounded request per App ID, kept on disk) and
# reported first as native_split_screen. Same rules as the file hint: no candidate removed, no notice.
STEAM_SPLIT_REASON = ('{label} : le jeu a déjà un écran partagé local selon sa fiche Steam ; profil réseau inutile si '
                      'c’est le cas dans cette édition')
_scan_before_categories = scan


def scan(game_root, exe, hints: dict | None = None) -> dict:  # noqa: F811
    facts = _scan_before_categories(game_root, exe, hints)
    folder = str((hints or {}).get('steam_categories_dir') or '')
    names = steam_categories.split_screen(facts.get('steam_appid'), Path(folder)) if folder else []
    facts['steam_split_categories'] = names
    if names:
        label = 'catégorie Steam : ' + ', '.join(names)
        facts['native_split_screen'] = label
        facts['reasons'] = [STEAM_SPLIT_REASON.format(label=label), *facts['reasons']]
    return facts
# ---- end of the 23/12/2026 Steam store categories


# ------------------------------------------------------------------------------ Steam « VR Only » (24 December 2026)
# 24/12/2026: Beyond Sandbox (3385970), a 9 GB install, reached a flat hub with no controls; Ancient Dungeon was skipped
# by hand. The store answer already read above (steam_categories.py, cached per App ID) carries category 54 « VR Only »:
# such a game is blocked before any candidate. « VR Supported » only adds a reason; no candidate changes.
VR_ONLY_REASON = ('Jeu VR seulement selon sa fiche Steam (catégorie « VR Only ») : aucune commande en vue plate, pas de '
                  'partie à deux possible sur cette console')
VR_SUPPORTED_REASON = 'Fiche Steam : réalité virtuelle prise en charge ; vérifier que le jeu a un mode écran plat'
_scan_before_vr = scan


def scan(game_root, exe, hints: dict | None = None) -> dict:  # noqa: F811
    facts = _scan_before_vr(game_root, exe, hints)
    folder = str((hints or {}).get('steam_categories_dir') or '')
    appid = facts.get('steam_appid')
    facts['steam_vr_only'] = steam_categories.vr_only(appid, Path(folder)) if folder else False
    facts['steam_vr_supported'] = steam_categories.vr_supported(appid, Path(folder)) if folder else []
    return facts


_candidates_before_vr = candidates


def candidates(facts: dict, hints: dict | None = None) -> tuple[list[dict], list[str], str]:  # noqa: F811
    rows, reasons, blocked = _candidates_before_vr(facts, hints)
    if facts.get('steam_vr_only'):
        return [], [VR_ONLY_REASON, *reasons], VR_ONLY_REASON
    if facts.get('steam_vr_supported'):
        reasons = [*reasons, VR_SUPPORTED_REASON]
    return rows, reasons, blocked
# ---- end of the 24/12/2026 Steam « VR Only »


# -------------------------------------------------------------- Unreal 4 and 5 at 1280×720 (26 December 2026)
# Underward (UE5) and Eggstraction (UE4 Online-Fix) stopped on « The current resolution is too low to run this game. » in
# a 1280×400 cell and never started; « @hd » ran both. The message is in every Unreal 4 and 5 executable: the files do not
# tell which game checks the window, and the refusal is a box that keeps the session running until the players stop it.
# 79 of the 80 shipped Unreal 4/5 profiles fix their size (960×600, 1280×720 or 1280×800), none renders at its cell, and
# four refused a short window (Backrooms: Escape Together, Backrooms Cleanup Crew, Underward, Eggstraction). An automatic
# Unreal 4/5 profile states that need, at least 720 pixels tall (``splitdeck_min_height``): the size itself is computed
# when the session is prepared, on the machine that runs it (image.render_size: 1280×720 in a 1280×400 cell, the cell
# itself on a 2560×1440 screen). The memory ladder still goes down to 960×600 (« @960 »), and the « resolution » outcome
# goes on with the next recipe.
UNREAL_HEIGHT = 720
UNREAL_HD_REASON = ('Unreal 4/5 : au moins 720 pixels de haut, le moteur peut refuser une fenêtre plus basse '
                    '(« The current resolution is too low », Underward, Eggstraction)')


def _modern_unreal(facts: dict) -> bool:
    """An Unreal 4 or 5 build: its « -Win64-Shipping » executable, or the major version read in it (not Unreal 3)."""
    if facts.get('engine') != 'unreal': return False
    return (str(facts.get('exec') or '').casefold().endswith('-win64-shipping.exe')
            or (facts.get('unreal_options') or {}).get('ue_major') in (4, 5))


_candidates_before_unreal_hd = candidates


def candidates(facts: dict, hints: dict | None = None) -> tuple[list[dict], list[str], str]:  # noqa: F811
    rows, reasons, blocked = _candidates_before_unreal_hd(facts, hints)
    if rows and _modern_unreal(facts):
        for row in rows:
            handler = row['handler']
            handler['splitdeck_min_height'] = max(UNREAL_HEIGHT, int(handler.get('splitdeck_min_height') or 0))
        reasons = [*reasons, UNREAL_HD_REASON]
    return rows, reasons, blocked
# ---- end of the 26/12/2026 Unreal 4 and 5 at 1280×720


# ------------------------------------------------------------ Unreal intro videos through Media Foundation (26/12/2026)
# Spanky! (UE 5.1 Online-Fix) plays its studio intro from Content/Movies/*.mp4 through Media Foundation (H.264). Under
# GE-Proton11-12 the video never played and the game sat on its splash at about 0 % CPU; Proton - Experimental and
# UMU-Proton-10.0-4 showed a colour-bar placeholder that never ended; GE-Proton11-19 played it and the game went on.
# Unreal stages its movies as loose files (« Content/Movies », outside the packs; _walk skips that folder), so their
# presence is read directly. The plugin passes the first installed Proton of MEDIA_PROTONS as hints['media_proton'];
# without it, a notice before the session names the Proton to install. GE-Proton11-20 comes first: it fixes media
# engine videos that stutter or stand still (a regression since 11-2) and random freezes of programs with several X11
# window threads (since 11-15); GE-Proton11-19 stays as the fallback when only it is installed.
MEDIA_PROTONS = ('GE-Proton11-20-x86_64', 'GE-Proton11-19-x86_64')
MOVIE_SUFFIXES = ('.mp4', '.m4v', '.mov')
MOVIES_MAX = 4
MOVIES_SCAN = 256
MEDIA_PROTON_REASON = ('Unreal : vidéos d’introduction en Media Foundation ({movie}) : lancées par {proton}, qui les lit '
                       '(GE-Proton11-12 reste figé sur l’écran de démarrage, Spanky!)')
# One literal before the file name: the panel's translation table (src/i18n.ts) takes it as a prefix.
MEDIA_PROTON_NOTICE = 'Vidéos d’introduction Unreal en Media Foundation : sous GE-Proton11-12 le jeu peut rester figé sur son écran de démarrage, installer GE-Proton11-20-x86_64 (ou GE-Proton11-19-x86_64) pour les lire ; vidéo : '


def media_proton(find) -> str:
    """The first installed Proton of MEDIA_PROTONS (``find(name)`` returns its folder or ''), or ''."""
    return next((name for name in MEDIA_PROTONS if find(name)), '')


def _unreal_movies(root: Path, exe_rel: str) -> list[str]:
    """Video files under ``<Project>/Content/Movies`` (two levels at most) for ``<Project>/Binaries/<platform>/``."""
    parts = Path(exe_rel).parts
    lower = [part.casefold() for part in parts]
    if 'binaries' not in lower or not lower.index('binaries'): return []
    project = Path(*parts[:lower.index('binaries')])
    if project.as_posix().casefold() == 'engine': return []
    found, stack, seen = [], [(root / project / 'Content' / 'Movies', 0)], 0
    while stack and len(found) < MOVIES_MAX and seen < MOVIES_SCAN:
        folder, level = stack.pop()
        try:
            if folder.is_symlink() or not folder.is_dir(): continue
            entries = sorted(os.scandir(folder), key=lambda entry: entry.name)
        except OSError:
            continue
        for entry in entries:
            seen += 1
            try:
                if entry.is_symlink(): continue
                if entry.is_dir() and level < 1: stack.append((Path(entry.path), level + 1))
                elif entry.is_file() and entry.name.casefold().endswith(MOVIE_SUFFIXES):
                    found.append(Path(entry.path).relative_to(root).as_posix())
            except (OSError, ValueError):
                continue
    return sorted(found)[:MOVIES_MAX]


_scan_before_movies = scan


def scan(game_root, exe, hints: dict | None = None) -> dict:  # noqa: F811
    facts = _scan_before_movies(game_root, exe, hints)
    facts['unreal_movies'] = _unreal_movies(Path(facts['game_root']), facts['exec']) if _modern_unreal(facts) else []
    hints = hints or {}
    if facts['unreal_movies'] and 'media_proton' in hints and not hints.get('media_proton'):
        # Said before the session (auto_detect's notices) only when the plugin looked for the Protons.
        facts['install_notices'] = [*(facts.get('install_notices') or []),
                                    MEDIA_PROTON_NOTICE + Path(facts['unreal_movies'][0]).name]
    return facts


_candidates_before_movies = candidates


def candidates(facts: dict, hints: dict | None = None) -> tuple[list[dict], list[str], str]:  # noqa: F811
    rows, reasons, blocked = _candidates_before_movies(facts, hints)
    proton = str((hints or {}).get('media_proton') or '')
    if rows and proton and facts.get('unreal_movies'):
        default = str((hints or {}).get('proton') or '')
        for row in rows:
            if str(row['handler'].get('splitdeck_proton') or '') == default: row['handler']['splitdeck_proton'] = proton
        reasons = [*reasons, MEDIA_PROTON_REASON.format(movie=Path(facts['unreal_movies'][0]).name, proton=proton)]
    return rows, reasons, blocked
# ---- end of the 26/12/2026 Unreal intro videos


# ----------------------------------------------------------------------------- PlayFab in Unreal games (26/12/2026)
# Spanky! (UE 5.1 Online-Fix) signs in to PlayFab before its menus: « Unknown error logging into playfab » until the
# players had their own network with the local PlayFab (splitdeck_isolated_network + splitdeck_playfab), then hosting
# and joining worked. The PlayFab layer was never seen: services.detect reads the SDK's file names and Unity's metadata,
# while Unreal's PlayFab plugin is compiled into the executable (or a « …PlayFab… » module beside it) and names its
# service host there, in UTF-16 (TEXT(".playfabapi.com")) or ASCII. Such a game gets the layer, and, when PlayFab is its
# only service besides Steam and EOS, every recipe with an emulator per player starts with the local PlayFab in the
# players' own networks (what « @playfab » adds), instead of waiting for a log line the game may only show on screen.
UNREAL_PLAYFAB_RE = re.compile(rb'playfa[a-z]api\.com|p\0l\0a\0y\0f\0a\0[a-z]\0a\0p\0i\0\.\0c\0o\0m\0', re.I)
UNREAL_PLAYFAB_FILES = 4
# Layers that need a server of their own, or the publisher's PlayFab itself (Party, Multiplayer: Xbox files): left to
# the log signature and « @playfab » as before.
PLAYFAB_ALONE_EXCLUDED = {'photon', 'fusion', 'bolt', 'quantum', 'photon-chat', 'ugs', 'ugs-relay', 'gdk', 'gamespy'}
UNREAL_PLAYFAB_REASON = ('PlayFab dans le code Unreal ({domain}) : PlayFab local dans le réseau de chaque joueur dès le '
                         'premier essai, la connexion PlayFab de l’éditeur échoue avec l’émulateur (Spanky!)')


def _unreal_playfab(root: Path, exe_rel: str, files: list[str]) -> list[str]:
    """PlayFab domains named in an Unreal executable or in a PlayFab module under a Binaries folder, PlayFab's first."""
    modules = [path for path in files if path.casefold().endswith('.dll') and 'playfab' in Path(path).name.casefold()
               and '/binaries/' in '/' + path.casefold()]
    found: set[str] = set()
    for path in [exe_rel, *modules][:UNREAL_PLAYFAB_FILES]:
        try:
            target = root / path
            if target.is_symlink(): continue
            with open(target, 'rb') as stream:
                tail, read = b'', 0
                while read < UNREAL_TOKEN_LIMIT:
                    chunk = stream.read(8 * 1024 * 1024)
                    if not chunk: break
                    read += len(chunk)
                    data = tail + chunk
                    found |= {match.group(0).replace(b'\0', b'').decode('ascii').casefold()
                              for match in UNREAL_PLAYFAB_RE.finditer(data)}
                    if found: break
                    tail = data[-64:]
        except (OSError, UnicodeDecodeError):
            continue
        if found: break
    return [*[name for name in playfab.DOMAINS if name in found], *sorted(found - set(playfab.DOMAINS))][:playfab.MAX_DOMAINS]


_scan_before_unreal_playfab = scan


def scan(game_root, exe, hints: dict | None = None) -> dict:  # noqa: F811
    facts = _scan_before_unreal_playfab(game_root, exe, hints)
    facts['unreal_playfab'] = False
    if facts.get('engine') == 'unreal' and 'playfab' not in (facts.get('layers') or []):
        root = Path(facts['game_root'])
        domains = _unreal_playfab(root, facts['exec'], _walk(root, own=facts['exec']))
        if domains:
            facts['unreal_playfab'] = True
            facts['layers'] = sorted({*(facts.get('layers') or []), 'playfab'})
            facts['playfab_domains'] = domains
    return facts


_candidates_before_unreal_playfab = candidates


def candidates(facts: dict, hints: dict | None = None) -> tuple[list[dict], list[str], str]:  # noqa: F811
    rows, reasons, blocked = _candidates_before_unreal_playfab(facts, hints)
    layers = set(facts.get('layers') or [])
    if (not rows or not facts.get('unreal_playfab') or layers & PLAYFAB_ALONE_EXCLUDED
            or (facts.get('online_fix') or {}).get('custom') or (facts.get('store') or {}).get('kind')):
        return rows, reasons, blocked
    extra = [domain for domain in facts.get('playfab_domains') or [] if domain not in playfab.DOMAINS]
    changed = False
    for row in rows:
        handler = row['handler']
        if not handler.get('use_goldberg') or handler.get('splitdeck_share_steam_client') or handler.get('splitdeck_playfab'):
            continue
        handler['splitdeck_playfab'] = {'domains': extra} if extra else True
        handler['splitdeck_isolated_network'] = True
        changed = True
    if changed:
        reasons = [*reasons, UNREAL_PLAYFAB_REASON.format(domain=(facts.get('playfab_domains') or ['playfabapi.com'])[0])]
    return rows, reasons, blocked
# ---- end of the 26/12/2026 PlayFab in Unreal games


# ------------------------------------------------------------------- a playable render height (26 December 2026)
# Since 0.3.316 an automatic profile renders at its cell: 1280×400 per player in « Haut / bas » on a 1280×800 screen.
# 319 of the 341 shipped Windows profiles the automatic setup covers render at least 600 pixels tall (126 at 960×600,
# 197 at 720 or more), and « @960 » was added to 71 of the 116 recipes named in the test journal, as much for the
# height as for the memory. An automatic profile now asks for a minimum height per engine (image.render_size keeps
# the shape between 4:3 and 16:9 when it raises a short cell): 720 for Unreal, 540 for the engines below, 480 for the
# others. 540 and not 600: a 1920×540 cell (« Haut / bas » at 1080p) keeps rendering at its cell, as the console review
# of 13/12/2026 asked (test_console_feedback_20261213); the 1280×400 cell of a 1280×800 screen renders at 960×540.
# Only the need is written: the size, and a pixel budget from the card's memory and the players' count, are computed
# on the machine that runs the session (image.render_size, image.pixel_budget, plan.build).
MIN_HEIGHTS = {'unreal': 720, 'unity': 540, 'godot': 540, 'source': 540, 'cryengine': 540, 'idtech4': 540}
MIN_HEIGHT_DEFAULT = 480
MIN_HEIGHT_REASON = 'rendu d’au moins {height} pixels de haut, proportions entre 4:3 et 16:9'


def min_height(facts: dict) -> int:
    return MIN_HEIGHTS.get(str(facts.get('engine') or ''), MIN_HEIGHT_DEFAULT)


_candidates_before_min_height = candidates


def candidates(facts: dict, hints: dict | None = None) -> tuple[list[dict], list[str], str]:  # noqa: F811
    rows, reasons, blocked = _candidates_before_min_height(facts, hints)
    if not rows: return rows, reasons, blocked
    height = min_height(facts)
    for row in rows:
        handler = row['handler']
        handler['splitdeck_min_height'] = max(height, int(handler.get('splitdeck_min_height') or 0))
    reasons = [*reasons, MIN_HEIGHT_REASON.format(height=height)]
    return rows, reasons, blocked
# ---- end of the 26/12/2026 playable render height


# ------------------------------------------------------------- controller support on the Steam page (26/12/2026)
# The owner requires controller play. 88 shipped Windows profiles translate the controller into a pointer and keys
# (31 with the generic map), and « @kbm » was added to 32 of the 116 recipes of the test journal (SpellForce 3, War
# Mongrels, Planet Centauri, Starship EVO…). The store answer already cached for the split-screen hint names controller
# support (steam_categories.controller). A game whose page names none gets the generic map from its first attempt,
# unless its own executable imports XInput (pad_api.support); « @pad » leaves the controller to the game again.
# « Partial » only adds a reason. Hypothesis: the page describes the current edition, not always the one installed.
# 27/12/2026, after Remnant Records (Unity) and Zombie Survival Game Online (UE5), both « partial » and both played with
# « @kbm »: the store categories of the 424 shipped profiles with an App ID give the translation in 15 of 78 « partial »
# ones (Unity 4/33, Unreal 5/25), 20 of 212 « full » ones and 71 of 134 « none » ones. A partial page keeps the native
# controller first: the translation would be wrong for about four partial games in five.
STEAM_NO_PAD_REASON = ('fiche Steam : aucune prise en charge des manettes ; conversion manette générique dès le premier '
                       'essai, variante @pad pour la retirer')
STEAM_PARTIAL_PAD_REASON = 'fiche Steam : manettes prises en charge en partie ; variante @kbm si la manette ne répond pas'
_scan_before_controller = scan


def scan(game_root, exe, hints: dict | None = None) -> dict:  # noqa: F811
    facts = _scan_before_controller(game_root, exe, hints)
    folder = str((hints or {}).get('steam_categories_dir') or '')
    facts['steam_controller'] = steam_categories.controller(facts.get('steam_appid'), Path(folder)) if folder else ''
    return facts


_candidates_before_controller = candidates


def candidates(facts: dict, hints: dict | None = None) -> tuple[list[dict], list[str], str]:  # noqa: F811
    rows, reasons, blocked = _candidates_before_controller(facts, hints)
    support = facts.get('steam_controller') or ''
    if rows and support == 'none' and (facts.get('pad') or {}).get('kind') != 'xinput':
        for row in rows:
            handler = row['handler']
            if handler.get('splitdeck_input_map'): continue
            handler['splitdeck_input_map'] = GENERIC_INPUT
            handler['splitdeck_input_map_only'] = True
        reasons = [*reasons, STEAM_NO_PAD_REASON]
    elif rows and support == 'partial':
        reasons = [*reasons, STEAM_PARTIAL_PAD_REASON]
    return rows, reasons, blocked
# ---- end of the 26/12/2026 controller support on the Steam page


# ------------------------------------------------------------- copy and paste in the game's own code (27/12/2026)
# The shared clipboard is off unless asked (decision of 27/12/2026). Remnant Records (Unity Mono, Photon PUN)
# offers « Copy room code » to the host and a paste button to the guest: with the relay on, the guest joins by one
# press. A Unity Mono game names a property it reads or writes in its assembly's string heap (« get_systemCopyBuffer »,
# « set_systemCopyBuffer », GUIUtility.systemCopyBuffer): both in the game's own code means the game copies something
# and pastes something back, which is the reliable signal the setup needs; the relay is then on from the first attempt.
# Read only in the game's own assemblies (Assembly-CSharp, or the one named after the executable), 64 MiB each: Unity's
# own InputField (UnityEngine.UI.dll, Unity.TextMeshPro.dll) copies and pastes for every text field and is never read.
# An assembly that compiles an input field in (old TextMesh Pro sources, « GenerateCaret ») gives no signal: its copy
# and paste are the text field's. Not read: IL2CPP (global-metadata.dat names every method of every assembly, used or
# not), Unreal (reflected functions are named in the executable whether the game calls them or not, game data packed).
# Otherwise « @clip » stays the last step of the join ladder.
CLIPBOARD_REASON = ('Unity : le jeu copie et colle lui-même un texte (GUIUtility.systemCopyBuffer lu et écrit dans {name}) : '
                    'presse-papiers partagé entre les joueurs dès le premier essai, un code copié par l’hôte se colle chez l’invité')
CLIPBOARD_LIMIT = 64 * 1024 * 1024
CLIPBOARD_PATTERNS = {'get': re.compile(rb'get_systemCopyBuffer\0'), 'set': re.compile(rb'set_systemCopyBuffer\0'),
                      'field': re.compile(rb'GenerateCaret\0')}


def _own_assemblies(files: list[str], exe_rel: str) -> list[str]:
    """The game's own Unity Mono assemblies: the one named after the executable first, then Assembly-CSharp.dll."""
    exe = Path(exe_rel)
    managed = (exe.parent / f'{exe.stem}_Data' / 'Managed').as_posix().casefold().removeprefix('./')
    stem = re.sub(r'[^a-z0-9]', '', exe.stem.casefold())
    out = []
    for path in files:
        lower = path.casefold()
        if not lower.startswith(managed + '/') or lower.count('/') != managed.count('/') + 1 or not lower.endswith('.dll'):
            continue
        name = re.sub(r'[^a-z0-9]', '', Path(lower).stem)
        if stem and name == stem: out.insert(0, path)
        elif Path(lower).name == 'assembly-csharp.dll': out.append(path)
    return out[:2]


def _copy_and_paste(root: Path, files: list[str], exe_rel: str) -> str:
    """The game's own assembly that both reads and writes the system clipboard, or ''."""
    for name in _own_assemblies(files, exe_rel):
        found = _exe_tokens(root, name, CLIPBOARD_PATTERNS, CLIPBOARD_LIMIT)
        if {'get', 'set'} <= found and 'field' not in found: return name
    return ''


_scan_before_clipboard = scan


def scan(game_root, exe, hints: dict | None = None) -> dict:  # noqa: F811
    facts = _scan_before_clipboard(game_root, exe, hints)
    facts['copy_paste'] = ''
    if facts.get('engine') == 'unity' and facts.get('unity_backend') == 'mono':
        root = Path(facts['game_root'])
        facts['copy_paste'] = _copy_and_paste(root, _walk(root, own=facts['exec']), facts['exec'])
    return facts


_candidates_before_clipboard = candidates


def candidates(facts: dict, hints: dict | None = None) -> tuple[list[dict], list[str], str]:  # noqa: F811
    rows, reasons, blocked = _candidates_before_clipboard(facts, hints)
    assembly = facts.get('copy_paste') or ''
    if rows and assembly:
        for row in rows:
            row['handler']['splitdeck_share_clipboard'] = True
        reasons = [*reasons, CLIPBOARD_REASON.format(name=assembly.rsplit('/', 1)[-1])]
    return rows, reasons, blocked
# ---- end of the 27/12/2026 copy and paste in the game's own code


def detect(game_root, exe, hints: dict | None = None) -> dict:
    """Handler, reasons and confidence for one installed game.

    Returns ``{'ok', 'handler', 'candidates', 'reasons', 'confidence', 'level', 'blocked', 'facts'}``: ``handler`` is
    the first candidate's raw ``handler.json`` (None when ``blocked`` says why nothing applies); the next candidates
    are the fallbacks, in the order to try them."""
    hints = dict(hints or {})
    try:
        facts = scan(game_root, exe, hints)
    except ValueError as error:
        return {'ok': False, 'handler': None, 'candidates': [], 'reasons': [], 'confidence': 0.0, 'level': 'aucune',
                'blocked': str(error), 'facts': {}}
    rows, reasons, blocked = candidates(facts, hints)
    first = rows[0] if rows else None
    return {'ok': bool(first), 'handler': first['handler'] if first else None, 'candidates': rows,
            'reasons': reasons + (first['reasons'] if first else []), 'confidence': first['confidence'] if first else 0.0,
            'level': first['level'] if first else 'aucune', 'blocked': blocked, 'facts': facts}


# --------------------------------------------------------------------------------- detect cache (12 December 2026)
# Optimisation pass, 12/12/2026: one automatic attempt calls detect three times on the same game (auto_detect,
# prepare_auto_session, auto_session_result in main.py). Measured on a Unity game of 6,000 files: ~780 ms and 535 MB
# read per call, while walking the tree alone costs ~8 ms. The result is kept only while the fingerprint of the whole
# tree stays the same: path, type, inode, size, mtime and ctime of every entry (installer folders included), with the
# hints and VERSION. ctime cannot be set by hand, so any write, replacement or rename under the folder drops the entry.
# A link to a folder, a tree past the limit or a read error turn the cache off for that game (full scan, as before).
# Every caller gets its own deep copy. ``detect`` above stays the uncached computation, under ``_detect_uncached``.
import copy as _copy  # noqa: E402
import hashlib as _hashlib  # noqa: E402
import threading as _threading  # noqa: E402

DETECT_CACHE_SIZE = 4
# 25/12/2026: 900 s made the answer given after a real session scan the whole game again. The tree
# fingerprint covers the game folder; the two things read outside it are added below (the store categories' cache file,
# and a Flux engine's flux.ini up to three folders above the executable). What is left is the store's retry of a failed
# request, decided by the clock: the result lasts as long as that delay.
DETECT_CACHE_TTL = steam_categories.RETRY_AFTER
DETECT_FINGERPRINT_LIMIT = 100000
_DETECT_CACHE: dict = {}
_DETECT_LOCK = _threading.Lock()
_detect_uncached = detect


def _tree_fingerprint(root: Path) -> str:
    """Every entry under ``root`` by its own stat (links not followed); '' when the tree cannot be fingerprinted."""
    digest, stack, seen = _hashlib.blake2b(digest_size=20), [(str(root), '')], 0
    try:
        own = root.stat()
        digest.update(f'.\0{own.st_ino}\0{own.st_mtime_ns}\0{own.st_ctime_ns}\n'.encode())
        while stack:
            folder, prefix = stack.pop()
            with os.scandir(folder) as found:
                entries = sorted(found, key=lambda entry: entry.name)
            for entry in entries:
                seen += 1
                if seen > DETECT_FINGERPRINT_LIMIT: return ''
                st = entry.stat(follow_symlinks=False)
                relative = prefix + entry.name
                line = f'{relative}\0{st.st_mode}\0{st.st_ino}\0{st.st_size}\0{st.st_mtime_ns}\0{st.st_ctime_ns}'
                if entry.is_symlink():
                    # Some helpers open the file a link names: track that file too; a linked folder is not tracked.
                    if not os.path.isfile(entry.path): return ''
                    target = os.stat(entry.path)
                    line += f'\0{os.readlink(entry.path)}\0{target.st_ino}\0{target.st_size}\0{target.st_mtime_ns}\0{target.st_ctime_ns}'
                elif entry.is_dir(follow_symlinks=False):
                    stack.append((entry.path, relative + '/'))
                digest.update(os.fsencode(line) + b'\n')
    except (OSError, ValueError):
        return ''
    return digest.hexdigest()


def _outside_fingerprint(root: Path, exe, hints: dict | None) -> str:
    """The files ``scan`` may read outside the game folder, by their stat ('-' when absent)."""
    paths = []
    folder = str((hints or {}).get('steam_categories_dir') or '')
    if folder: paths.append(Path(folder) / steam_categories.CACHE_FILE)
    try:
        start = (root / str(exe)).parent
        paths += [base / 'flux.ini' for base in (start, *list(start.parents)[:3]) if root != base and root not in base.parents]
    except (TypeError, ValueError):
        pass
    parts = []
    for path in paths:
        try:
            st = path.stat()
            parts.append(f'{path}\0{st.st_ino}\0{st.st_size}\0{st.st_mtime_ns}\0{st.st_ctime_ns}')
        except OSError:
            parts.append(f'{path}\0-')
    return ':' + _hashlib.blake2b('\n'.join(parts).encode('utf-8', 'surrogateescape'), digest_size=12).hexdigest()


def detect(game_root, exe, hints: dict | None = None) -> dict:  # noqa: F811
    """``_detect_uncached`` remembered while the game's files stay the same (cache of 12 December 2026, above)."""
    try:
        root = Path(game_root).resolve()
        key = json.dumps([VERSION, str(root), str(exe), dict(hints or {})], sort_keys=True, default=str)
    except (OSError, ValueError, TypeError, RuntimeError):
        return _detect_uncached(game_root, exe, hints)
    fingerprint = _tree_fingerprint(root) if root.is_dir() else ''
    if fingerprint: fingerprint += _outside_fingerprint(root, exe, hints)
    now = time.monotonic()
    if fingerprint:
        with _DETECT_LOCK:
            kept = _DETECT_CACHE.get(key)
            if kept and kept[0] == fingerprint and now - kept[1] < DETECT_CACHE_TTL:
                return _copy.deepcopy(kept[2])
    result = _detect_uncached(game_root, exe, hints)
    if fingerprint and result.get('facts'):
        with _DETECT_LOCK:
            _DETECT_CACHE.pop(key, None)
            _DETECT_CACHE[key] = (fingerprint, now, _copy.deepcopy(result))
            while len(_DETECT_CACHE) > DETECT_CACHE_SIZE: _DETECT_CACHE.pop(next(iter(_DETECT_CACHE)))
    return result


# ------------------------------------------------------------------------------------------------- session outcome

def _short_hash(key: str) -> str:
    return _hashlib.blake2b(str(key).encode('utf-8', 'surrogateescape'), digest_size=4).hexdigest()


def slug(text: str, key: str = '') -> str:
    """``auto-<title>``. A title without any Latin letter or digit gave « auto-jeu » to every such game (24/12/2026:
    東方神霊廟 and Герои меча overwrote each other): with ``key``, it gets a short fingerprint of it."""
    value = re.sub(r'[^a-z0-9]+', '-', str(text or '').casefold()).strip('-')[:48]
    if not value and key: return 'auto-jeu-' + _short_hash(key)
    return 'auto-' + (value or 'jeu')


def judge(status: dict, log_text: str = '', min_run: float = 120.0, sure_run: float = 300.0) -> dict:
    """What the end of a session says about the candidate it ran.

    ``verdict``: ``en_cours``; ``echec`` (try the next candidate); ``incertain`` (the game ran: ask the players);
    ``probable`` (long session, normal exits: offered for saving, still confirmed by the players)."""
    state = status.get('state')
    if state in ('starting', 'running'): return {'verdict': 'en_cours', 'reason': '', 'signature': ''}
    if state != 'ended': return {'verdict': 'incertain', 'reason': 'Aucune session terminée', 'signature': ''}
    codes = list(status.get('instance_codes') or [])
    stopped = bool(status.get('stop_requested'))
    # SplitDeck's own warnings quote the messages they warn about (« Application load error » in the SteamStub notice):
    # only the games' lines count (Occupy Mars, 9 December 2026).
    game_text = '\n'.join(line for line in (log_text or '').splitlines() if ' attention : ' not in line)
    if (status.get('end_reason') == 'out_of_memory' or 'mémoire insuffisante (OOM' in game_text
            or (not stopped and any(code in (-9, 137) for code in codes))):
        # SIGKILL nobody asked for: the kernel's out-of-memory killer (7 Days to Die, Sunkenland, Icarus, Occupy Mars).
        # 19/12/2026 (P5): ``memory_kind`` says a process was killed (ram) rather than a video allocation logged (vram).
        return {'verdict': 'echec', 'reason': 'Une instance a été tuée, probablement faute de mémoire', 'signature': 'memoire',
                'memory_kind': 'ram'}
    if codes and all(code in (-6, 134) for code in codes) and "physical device doesn't support VK_EXT_physical_device_drm" in game_text:
        return {'verdict': 'echec', 'reason': 'Gamescope ne trouve pas de pilote Vulkan compatible. Vérifier le pilote graphique avant de relancer.',
                'signature': 'vulkan-driver'}
    if install_checks.service_auth(game_text):
        # 12/12/2026 (Conan Unconquered, log/LogFile_0.txt): the publisher's coordinator answered 401 to the login.
        return {'verdict': 'echec', 'reason': install_checks.SERVICE_AUTH_REASON, 'signature': 'service-auth'}
    if ONLINEFIX_998.search(game_text):
        return {'verdict': 'echec', 'reason': ONLINEFIX_998_REASON, 'signature': 'onlinefix-998'}
    for text, key, message in LOG_SIGNATURES:
        if text.casefold() in game_text.casefold():
            return {'verdict': 'echec', 'reason': message, 'signature': key,
                    **({'memory_kind': 'vram'} if key == 'memoire' else {})}
    if ONLINEFIX_INIT.search(game_text):
        # No re-route of its own (« onlinefix-init » has no branch in next_candidate): the reason only.
        return {'verdict': 'echec', 'reason': ONLINEFIX_INIT_REASON, 'signature': 'onlinefix-init'}
    if status.get('error'):
        return {'verdict': 'echec', 'reason': str(status['error'])[:200], 'signature': 'error'}
    try: duration = float(status.get('updated') or 0) - float(status.get('started') or 0)
    except (TypeError, ValueError): duration = 0.0
    hint = {}
    for pattern, key, message in EARLY_LOG_PATTERNS:
        # 19/12/2026: lines a healthy session may write too decide only for a short session or a message box.
        found = pattern.search(game_text)
        if not found: continue
        start = game_text.rfind('\n', 0, found.start()) + 1
        end = game_text.find('\n', start)
        if duration < min_run or ':msgbox:' in game_text[start:end if end >= 0 else len(game_text)]:
            return {'verdict': 'echec', 'reason': message, 'signature': key}
        # The first line that explains players apart wins over one that does not (« steam-init » in a long session).
        if not hint or (hint['hint'] not in HINT_SIGNATURES and key in HINT_SIGNATURES):
            hint = {'hint': key, 'hint_reason': message}
    clean = all(code in (0, None) for code in codes)
    if duration < min_run and not stopped:
        verdict = {'verdict': 'echec', 'reason': f'Les jeux se sont arrêtés après {int(duration)} s', 'signature': 'early-exit'}
        # 19/12/2026 (P9, P4): the libraries Wine did not find, in order, and an engine line that blames the window size.
        missing = list(dict.fromkeys(match.group(1) for match in IMPORT_DLL.finditer(game_text)))[:IMPORT_DLL_MAX]
        if missing: verdict['missing_dlls'] = missing
        if RESOLUTION_HINT.search(game_text): verdict['resolution_hint'] = True
        return verdict
    # 19/12/2026, third batch (P10): the engine’s log says the guest was welcomed by the host (``met``:
    # a fact kept with the saved recipe (autoprofile.json); the players' answer still decides).
    if MET_LINES.search(game_text): hint['met'] = True
    # 24/12/2026: an instance that ended alone while another kept running (``lone_exit``), read by the « séparés »
    # answer (main._auto_session_result); the outcome itself does not change.
    lone = lone_exit(status, codes)
    if lone: hint['lone_exit'] = lone
    if duration >= sure_run and (clean or stopped):
        return {'verdict': 'probable', 'reason': f'Session de {int(duration // 60)} min sans arrêt anormal', 'signature': '', **hint}
    return {'verdict': 'incertain', 'reason': f'Session de {int(duration)} s : la partie commune reste à confirmer', 'signature': '', **hint}


# 22/12/2026: a failed attempt while the card was almost full (session.json ``vram_peak``, vram_watch.py) goes down the
# memory ladder like an instance killed for memory. Only these outcomes are replaced: a reason read in a log, a missing
# library or a join failure explains the attempt better than the card's use.
MEMORY_SIGNATURES = ('memoire', 'vram')
# 24/12/2026: « instance-exit », a player's game that ended alone (lone_exit), counts too: Fuel Harvest Together and
# Inferno Protocol lost their guest at level load with 7.7 of 8 GiB in use.
VRAM_REPLACES = ('early-exit', 'image', 'fenetre', 'error', '', 'instance-exit')
# 24/12/2026: an instance that ended this many seconds before the session did, while another kept running, left alone
# (Fuel Harvest Together's guest, Hand Simulator: Horror's host, both with code 0 at level load).
LONE_EXIT_GAP = 30.0
INSTANCE_EXIT_REASON = 'Le joueur {player} a quitté seul pendant la session'


def lone_exit(status: dict, codes: list) -> dict | None:
    """The first instance (session.json ``instance_ends``, runner.wait_for_instances) that ended at least
    ``LONE_EXIT_GAP`` s before the session did, in a session of two players or more: its player, its code and the
    card's use at that moment when it was sampled."""
    if len(codes) < 2: return None
    try:
        end = float(status.get('updated') or 0)
        ends = sorted((row for row in status.get('instance_ends') or [] if isinstance(row, dict)),
                      key=lambda row: float(row.get('at') or 0))
        for row in ends:
            if float(row['at']) <= end - LONE_EXIT_GAP:
                found = {'player': int(row['index']) + 1, 'code': row.get('code')}
                for key in ('vram_used_mib', 'vram_total_mib'):
                    if row.get(key) is not None: found[key] = row[key]
                return found
    except (TypeError, ValueError, KeyError): return None
    return None


def with_vram_peak(verdict: dict, status: dict) -> dict:
    """``verdict`` with signature ``vram`` when the attempt failed (``echec``) and the session's video memory peak reached
    ``vram_watch.FULL_RATIO`` of the card; any other outcome, a successful or undecided one first, is kept. A player who
    left alone with the card's use sampled at that moment (``lone_exit``) is judged on that sample instead."""
    peak = (status or {}).get('vram_peak')
    lone = verdict.get('lone_exit')
    if isinstance(lone, dict) and lone.get('vram_used_mib') is not None and lone.get('vram_total_mib') is not None:
        peak = {'used_mib': lone['vram_used_mib'], 'total_mib': lone['vram_total_mib']}
    else:
        lone = {}
    if (verdict.get('verdict') != 'echec' or verdict.get('signature', '') not in VRAM_REPLACES
            or verdict.get('missing_dll') or verdict.get('resolution_hint') or not vram_watch.is_full(peak)):
        return verdict
    used, total = int(peak['used_mib']), int(peak['total_mib'])
    when = f"quand le joueur {lone.get('player')} a quitté seul" if lone.get('player') else 'pendant la session'
    return {'verdict': 'echec', 'signature': 'vram', 'memory_kind': 'vram',
            'reason': f'Mémoire vidéo presque pleine {when} ({vram_watch.mib_text(used)} / '
                      f'{vram_watch.mib_text(total)} Mio)',
            'vram_peak': {'used_mib': used, 'total_mib': total}}


def with_missing_dll(verdict: dict, result: dict) -> dict:
    """19/12/2026 (P9): an early exit with libraries Wine did not find (``missing_dlls``, judge) gets the first one the
    game does not ship in its folder as ``missing_dll`` and in its reason; the Xbox runtime's is the GDK stop. A library
    the game ships failed for another reason (a dependency of its own): not named."""
    names = list(verdict.get('missing_dlls') or [])
    if verdict.get('signature') != 'early-exit' or not names: return verdict
    root = (result.get('facts') or {}).get('game_root')
    shipped = set()
    if root:
        wanted = {name.casefold() for name in names}
        shipped = {Path(path).name.casefold() for path in _walk(Path(root)) if Path(path).name.casefold() in wanted}
    first = next((name for name in names if name.casefold() not in shipped), '')
    if not first: return verdict
    if MISSING_DLL_GDK.match(first):
        reason = next(message for _, key, message in LOG_SIGNATURES if key == 'gdk-runtime')
        return dict(verdict, signature='gdk-runtime', reason=reason, missing_dll=first.casefold())
    return dict(verdict, reason=MISSING_DLL_REASON + first, missing_dll=first.casefold())


# 27/12/2026: the label of the « @clip » variant (players' clipboards shared, clipboard_relay.py).
CLIP_LABEL = 'presse-papiers partagé entre les joueurs'


def variant(result: dict, candidate_id: str) -> dict | None:
    """A candidate by id, variants included: ``<id>@960`` renders at 960×600, ``<id>@keep`` keeps a transition window,
    ``<id>@net`` gives each player a network, ``<id>@dialog`` answers a launch dialog, ``<id>@kbm`` translates the
    controller into a pointer and keys, ``<id>@pad`` leaves the controller to the game, ``<id>@invite`` lets the
    emulators send and accept Steam invitations, ``<id>@lobby`` starts the guests in the host's Steam lobby
    (``+connect_lobby``), ``<id>@friend`` hands each guest's emulator the host's lobby invitation, ``<id>@<Proton>`` runs another Proton. Graphics: ``@60`` drops the frame limit (60 Hz virtual display), ``@defer`` sets DXVK's deferred surfaces,
    ``@wined3d`` renders with WineD3D, ``@d3dx`` installs the game's own DirectX runtime in each prefix. 12/12/2026:
    ``@dx11`` runs an Unreal D3D12 build in D3D11, ``@nocef`` skips Unreal's embedded browser, ``@monoxml`` sets
    ``MONO_XMLSERIALIZER_THS=no`` for Unity Mono. 13/12/2026: ``@auth`` gives gbe_fork's legacy auth ticket. 19/12/2026:
    ``@exp`` gives gbe_fork's experimental API and its overlay, without automatic invitations. 22/12/2026: ``@vulkan``
    runs a Godot 4 build with « --rendering-driver vulkan ». 27/12/2026: ``@clip`` shares the players' clipboards
    (``splitdeck_share_clipboard``), for a game whose guest pastes a code the host copied."""
    base, *suffixes = str(candidate_id).split('@')
    row = next((item for item in result.get('candidates') or [] if item['id'] == base), None)
    if row is None: return None
    handler, labels = dict(row['handler']), []
    for suffix in suffixes:
        if suffix == '960':
            handler['splitdeck_render_size'] = list(SMALL_RENDER)
            labels.append('rendu 960×600')
        elif suffix == 'hd':
            # 13/12/2026 (Just Another Night Shift OF): automatic profiles render at their cell since 0.3.316, and a
            # game that checks the window refuses a short cell (« The current resolution is too low to run this game »):
            # a fixed 1280×720 render, scaled down into the cell by gamescope.
            # 26/12/2026: a recipe that already asks for 720 pixels (UNREAL_HD_REASON) gets them on every machine.
            if not handler.get('splitdeck_render_size') and int(handler.get('splitdeck_min_height') or 0) >= HD_RENDER[1]:
                return None
            handler['splitdeck_render_size'] = list(HD_RENDER)
            handler.pop('splitdeck_render_max', None)
            labels.append('rendu 1280×720')
        elif suffix == 'keep':
            # A transition window while the game swaps its windows (gamescope 3.16.20, upstream #2391).
            handler['splitdeck_keep_window'] = True
            labels.append('fenêtre de transition')
        elif suffix == 'dialog':
            # A launch dialog nobody found in the files (unity_dialog.py): answered by OK when it is a choice.
            if handler.get('splitdeck_unity_dialog') or handler.get('splitdeck_launch_dialog'): return None
            handler['splitdeck_launch_dialog'] = True
            handler['splitdeck_keep_window'] = True
            labels.append('fenêtre de lancement validée')
        elif suffix == 'invite':
            # Invitations sent and accepted by the emulators themselves (10 December 2026): the host's gbe_fork
            # invites the other players when the game opens Steam's invite dialog, the guests' accept on their own.
            if not handler.get('use_goldberg'): return None
            if handler.get('splitdeck_steam_auto_send_invite') and handler.get('splitdeck_steam_auto_accept_invite'): return None
            handler['splitdeck_steam_auto_send_invite'] = True
            handler['splitdeck_steam_auto_accept_invite'] = True
            labels.append('invitations Steam automatiques')
        elif suffix == 'lobby':
            # The guests' games start in the host's Steam lobby (lobby_join.py, Schedule I, 9 December 2026): once the
            # host's emulator announces a lobby, each guest's game starts with « +connect_lobby <id> », no overlay needed.
            if not handler.get('use_goldberg') or handler.get('splitdeck_steam_join_lobby'): return None
            handler['splitdeck_steam_join_lobby'] = True
            labels.append('jonction au salon Steam de l’hôte')
        elif suffix == 'friend':
            # Games that join a friend only from Steam's friend list (Burglin' Gnomes, 12 December 2026): once the guest's
            # game runs, its emulator gets the host's lobby invitation and posts GameLobbyJoinRequested_t (lobby_join.py).
            if not handler.get('use_goldberg') or handler.get('splitdeck_steam_lobby_invite'): return None
            handler['splitdeck_steam_lobby_invite'] = True
            labels.append('invitation au salon Steam de l’hôte')
        elif suffix == 'late':
            # 12/12/2026, Happy's Humble Burger Cult: the guest's intro outlasted the 15 s invitation; sent at 60 s.
            if not handler.get('splitdeck_steam_lobby_invite') or handler.get('splitdeck_steam_lobby_invite_after'): return None
            handler['splitdeck_steam_lobby_invite_after'] = 60
            labels.append('invitation envoyée après 60 s')
        elif suffix == 'low':
            # Less memory after an instance was killed (Occupy Mars, 9 December 2026): the lowest quality the engine
            # takes on its command line, and less video memory reported by DXVK, so that textures stay smaller.
            engine = _engine_of(handler)
            extra = LOW_ARGS.get(engine, '')
            if engine == 'unity': extra = f'-screen-quality "{unity_low_quality(handler)}"'
            ue_major = ((result.get('facts') or {}).get('unreal_options') or {}).get('ue_major', 0)
            if engine == 'unreal' and ue_major != 4:
                # 22/12/2026, We Are So Dead (UE5, SteamRIP 24859746): « sg.ShadowQuality 0 » stopped it within 15 s
                # (« Assertion failed » in ShadowRendering.cpp:693); it ran at the default quality. Shadows stay at 1.
                # 23/12/2026: also when the major version is not proven (WheelMates, UE5 unrecognised, got 0); level 0
                # is kept for a proven Unreal Engine 4 only, where it is safe and level 1 would cost little more.
                extra = extra.replace('sg.ShadowQuality 0', 'sg.ShadowQuality 1')
                labels.append(UE5_LOW_LABEL if ue_major == 5 else UE_UNKNOWN_LOW_LABEL)
            if engine == 'unreal' and '-ExecCmds=' in str(handler.get('args') or ''):
                # 12/12/2026: a handler's own -ExecCmds gets the missing scalability commands, no second option.
                handler['args'] = _merge_exec_cmds(str(handler.get('args') or ''), extra)
            elif extra and extra not in str(handler.get('args') or ''):
                handler['args'] = (str(handler.get('args') or '') + ' ' + extra).strip()
            # 12/12/2026: dxvk.maxMemoryBudget on top of the reported memory, and an existing DXVK_CONFIG (@defer, a
            # handler's own) completed and said so instead of left alone in silence.
            low_config = LOW_ENV.split('=', 1)[1] + f';dxvk.maxMemoryBudget={low_memory_budget()}'
            previous = _env_value(str(handler.get('env') or ''), 'DXVK_CONFIG').rstrip(';')
            if 'DXVK_CONFIG=' not in str(handler.get('env') or ''):
                handler['env'] = (str(handler.get('env') or '') + ' DXVK_CONFIG=' + low_config).strip()
                labels.append('mémoire réduite')
            else:
                have = {item.split('=', 1)[0].strip() for item in previous.split(';') if item.strip()}
                missing = [item for item in low_config.split(';') if item.split('=', 1)[0] not in have]
                if missing:
                    handler['env'] = _env_set(str(handler.get('env') or ''), 'DXVK_CONFIG', ';'.join([*([previous] if previous else []), *missing]))
                    labels.append('mémoire réduite (DXVK_CONFIG existant complété)')
                else:
                    labels.append('mémoire réduite (DXVK_CONFIG existant déjà réglé, inchangé)')
        elif suffix == 'dx11':
            # 12/12/2026: an Unreal game shipping a D3D12 renderer (Binaries/Win64/D3D12) in D3D11, where DXVK and its
            # memory options apply (Demonologist unblocked by -dx11; A Game About Chopping Trees, studio's advice).
            if not (result.get('facts') or {}).get('unreal_options', {}).get('d3d12'): return None
            args = str(handler.get('args') or '')
            if '-dx11' in args.split() and not re.search(r'(?i)(?:^|\s)-(?:d3d12|dx12)(?=\s|$)', args): return None
            args = re.sub(r'(?i)(?:^|\s)-(?:d3d12|dx12)(?=\s|$)', '', args).strip()
            handler['args'] = args if '-dx11' in args.split() else (args + ' -dx11').strip()
            labels.append('Unreal en DirectX 11 (-dx11)')
        elif suffix == 'ipnet':
            # 13/12/2026, Abiotic Factor 1.5.0 (UE5): its config sends multiplayer through EOS's P2P sockets, which EOS
            # Reimagined refuses (« EOS_Sessions_NotAllowed »). With P2P off, the same NetDriverEOS listens on plain IP
            # (« IpNetDriver listening on port 7777 ») and the guest joins by Direct Connect 127.0.0.1:7777. The game
            # deletes an Engine.ini it did not write: rewritten each session and left read-only.
            if not (result.get('facts') or {}).get('unreal_options', {}).get('eos_netdriver'): return None
            # The Saved folder is named after the project, the folder holding Binaries/Win64: TerraTech Worlds runs
            # TT2/Binaries/Win64/TT2EOS-Win64-Shipping.exe and keeps AppData/Local/TT2 (27/12/2026). The executable's
            # name is only the fallback for a path without that layout.
            exe = Path(str(handler.get('exec') or ''))
            parts = [part.lower() for part in exe.parts]
            if len(parts) >= 4 and parts[-3:-1] == ['binaries', 'win64']: project = exe.parts[-4]
            else: project = re.sub(r'(?i)-win64-shipping\.exe$', '', exe.name)
            if not project or project.lower().endswith('.exe'): return None
            # 27/12/2026: UE4 Shipping builds read Saved/Config/WindowsNoEditor, UE5 reads Saved/Config/Windows; an
            # engine of unknown version gets both.
            major = (result.get('facts') or {}).get('unreal_options', {}).get('ue_major')
            folders = {4: ('WindowsNoEditor',), 5: ('Windows',)}.get(major, ('Windows', 'WindowsNoEditor'))
            names = [f'AppData/Local/{project}/Saved/Config/{folder}/Engine.ini' for folder in folders]
            defaults = dict(handler.get('splitdeck_proton_defaults') or {})
            if any(name in defaults for name in names): return None
            for name in names: defaults[name] = IPNET_ENGINE_INI
            handler['splitdeck_proton_defaults'] = defaults
            handler['splitdeck_proton_defaults_readonly'] = [*(handler.get('splitdeck_proton_defaults_readonly') or []), *names]
            labels.append('réseau Unreal en IP (sockets P2P d’EOS coupés)')
        elif suffix == 'nocef':
            # 12/12/2026: the executable takes « -nocef » (Blazing Sails, Deadzone: Rogue): the engine skips its
            # embedded browser, libcef.dll and its dxva2.dll import. Hypothesis not replayed: a variant only.
            if not (result.get('facts') or {}).get('unreal_options', {}).get('nocef'): return None
            if '-nocef' in str(handler.get('args') or '').split(): return None
            handler['args'] = (str(handler.get('args') or '') + ' -nocef').strip()
            labels.append('navigateur intégré Unreal coupé (-nocef)')
        elif suffix == 'vulkan':
            # 22/12/2026: a Godot 4 build whose project asks for Direct3D 12 stays black under Proton (Slay the Spire 2
            # SteamRIP 0.111.0); Godot takes its renderer on the command line. Any other driver named there is replaced.
            if (result.get('facts') or {}).get('engine') != 'godot': return None
            args = str(handler.get('args') or '')
            if re.search(r'--rendering-driver[= ]vulkan(?=\s|$)', args): return None
            args = re.sub(r'\s*--rendering-driver[= ]\S+', '', args).strip()
            handler['args'] = (args + ' --rendering-driver vulkan').strip()
            labels.append('Godot en Vulkan (--rendering-driver vulkan)')
        elif suffix == 'clip':
            # 27/12/2026: the clipboard relay is off unless a handler asks for it (clipboard_relay.py). No file tells a
            # game that joins by a pasted code (Pizza House Simulator copies its invite code with a key, in Unreal
            # data), so the setup turns it on by itself only for a Unity Mono game whose own code both copies and pastes
            # (« copy_paste », 27/12/2026, above): otherwise this variant does, and the « séparés » ladder ends on it.
            if handler.get('splitdeck_share_clipboard') is True: return None
            handler['splitdeck_share_clipboard'] = True
            labels.append(CLIP_LABEL)
        elif suffix == 'monoxml':
            # 12/12/2026, Hover only: Unity Mono's XmlSerializer without its thread-safe cache (MONO_XML_ENV).
            facts = result.get('facts') or {}
            if facts.get('engine') != 'unity' or facts.get('unity_backend') != 'mono': return None
            if _env_value(str(handler.get('env') or ''), MONO_XML_ENV[0]): return None
            handler['env'] = (str(handler.get('env') or '') + f' {MONO_XML_ENV[0]}={MONO_XML_ENV[1]}').strip()
            labels.append('Unity Mono : XmlSerializer sans cache (MONO_XMLSERIALIZER_THS=no)')
        elif suffix == 'kbm':
            # Pointer and keys from the controller (pad_api): for a game whose controller path does not answer.
            if handler.get('splitdeck_input_map'): return None
            handler['splitdeck_input_map'] = GENERIC_INPUT
            handler['splitdeck_input_map_only'] = True
            labels.append('conversion manette générique')
        elif suffix == 'pad':
            # The game's own controller support, without the translation the setup chose.
            if not handler.get('splitdeck_input_map'): return None
            handler.pop('splitdeck_input_map'); handler.pop('splitdeck_input_map_only', None)
            labels.append('manette native')
        elif suffix == 'playfab':
            # 13/12/2026 (playfab.py): PlayFab answered in the players' own network, games joined on the local Photon
            # server. For a game whose PlayFab sign-in stops the multiplayer (Shotgun Farmers, Raft, Aragami 2).
            facts = result.get('facts') or {}
            if 'playfab' not in (facts.get('layers') or []) or handler.get('splitdeck_playfab'): return None
            extra = [domain for domain in facts.get('playfab_domains') or [] if domain not in playfab.DOMAINS]
            handler['splitdeck_playfab'] = {'domains': extra} if extra else True
            handler['splitdeck_isolated_network'] = True
            if 'photon' in (facts.get('layers') or []): handler['splitdeck_photon_server'] = True
            labels.append('PlayFab local')
        elif suffix == 'auth':
            # 13/12/2026 (Element TD 2): gbe_fork's legacy 24-byte auth ticket (configs.main.ini new_app_ticket=0) for a
            # game whose host refused the guest's ticket (« steam-auth »). Hypothesis from gbe_fork's code, not replayed.
            if not handler.get('use_goldberg') or handler.get('splitdeck_steam_legacy_ticket'): return None
            handler['splitdeck_steam_legacy_ticket'] = True
            labels.append('ticket Steam à l’ancien format')
        elif suffix == 'exp':
            # 19/12/2026: gbe_fork's experimental API with its overlay, without the automatic invitations « api-invite »
            # always turns on; 12 handlers qualified so (Scrap Mechanic, Allumeria, Mechanica, PILGRIM, Pratfall…).
            if not handler.get('use_goldberg') or not handler.get('splitdeck_steam_api_paths'): return None
            if handler.get('splitdeck_steam_api_variant') == 'experimental': return None
            handler['splitdeck_steam_api_variant'] = 'experimental'
            handler['splitdeck_steam_overlay'] = True
            handler.pop('splitdeck_steam_auto_send_invite', None); handler.pop('splitdeck_steam_auto_accept_invite', None)
            labels.append('API Steam expérimentale avec overlay')
        elif suffix == 'net':
            # Each player in a network of their own (netiso): for games that listen on a fixed port.
            # With the local Photon server too: Luxon is then reached on the network's gateway (9 December 2026).
            if handler.get('splitdeck_isolated_network'): return None
            handler['splitdeck_isolated_network'] = True
            labels.append('réseau séparé par joueur')
        elif suffix == 'exe':
            # The interface versions the executable names, after a missing-interface box (steam-interface).
            source = (result.get('facts') or {}).get('exe_interfaces')
            if (not source or not handler.get('splitdeck_steam_api_paths')
                    or handler.get('splitdeck_steam_interfaces_source') == source): return None
            handler['splitdeck_steam_interfaces_source'] = source
            labels.append('interfaces de l’exécutable')
        elif suffix == 'redist':
            # The edition's runtime installers, once in each player's prefix (splitdeck_prefix_setup).
            setup = (result.get('facts') or {}).get('redistributables')
            if not setup or handler.get('splitdeck_prefix_setup'): return None
            handler['splitdeck_prefix_setup'] = [dict(item) for item in setup]
            labels.append('redistribuables de l’édition')
        elif suffix == 'mono':
            # 12/12/2026 (Hover, « Windows mono path not found »): Mono's XmlSerializer generation thread off.
            if _env_value(str(handler.get('env') or ''), MONO_XML_ENV[0]): return None
            handler['env'] = (str(handler.get('env') or '') + f' {MONO_XML_ENV[0]}={MONO_XML_ENV[1]}').strip()
            labels.append('sérialisation XML de Mono')
        elif suffix == 'stagger':
            # 19/12/2026 (P5): the players' games started at least 90 s apart, so that the first one's loading peak is
            # over before the next starts. Hypothesis: no replay yet showed it avoids the kill.
            pause = handler.get('pause_between_starts')
            pause = pause if isinstance(pause, (int, float)) else 0
            if pause >= STAGGER_PAUSE: return None
            handler['pause_between_starts'] = STAGGER_PAUSE
            labels.append(f'démarrages espacés de {STAGGER_PAUSE} s')
        elif suffix in prefix_components.LIBRARIES:
            # 19/12/2026 (P9): a D3DX9 version Wine's loader did not find at start (« err:module:import_dll »), which the
            # files did not show: Microsoft's in each player's prefix (prefix_components.py), as for _d3dx9_missing.
            changed = _with_d3dx9(handler, [suffix])
            if changed is None: return None
            handler = changed
            labels.append(f'{suffix} de Microsoft dans chaque préfixe')
        elif suffix in GRAPHICS_STEPS:
            changed = _graphics_variant(handler, suffix, result.get('facts') or {})
            if changed is None: return None
            handler = changed[0]
            labels.append(changed[1])
        elif suffix == 'ue3map':
            # 19/12/2026, fourth batch (Sanctum 2): player 1 opens a playable map as a listen server from the command
            # line, past the campaign the menus keep locked; the guests keep their own arguments and join from the game's
            # server list (an address in their arguments opened the wrong map there).
            changed = _with_ue3_map(handler, result.get('facts') or {})
            if changed is None: return None
            handler, map_name = changed
            labels.append(f'hôte sur la carte {map_name} en écoute (?listen)')
        elif suffix == 'eosr':
            # 12/12/2026: EOS Reimagined on any recipe of a game that ships EOS (analysis 02, R1), read before the Proton
            # names below, which would take « eosr » for one.
            facts = result.get('facts') or {}
            if not facts.get('eos_libraries') or handler.get('splitdeck_eos_paths'): return None
            handler = _with_eos(handler, facts)
            labels.append('EOS Reimagined')
        elif re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 ._+\-]{0,127}', suffix):
            handler['splitdeck_proton'] = suffix
            labels.append(suffix)
        else:
            return None
    if not suffixes: return row
    return dict(row, id=candidate_id, handler=handler, label=row['label'] + ''.join(f' · {text}' for text in labels),
                confidence=round(row['confidence'] * 0.8, 2), level=_level(row['confidence'] * 0.8))


def _without_lobby(facts: dict) -> bool:
    """19/12/2026: a native game with no sign of a Steam lobby: its executable names Steam's interfaces but not the lobby
    one (``exe_lobby_interface``), and no « +connect_lobby » or friend's join was found."""
    return (facts.get('exe_lobby_interface') == 'no' and facts.get('engine') not in PAD_ENGINES
            and not facts.get('connect_lobby') and not facts.get('friend_join'))


def _kind_of(result: dict, candidate_id: str) -> str:
    """The kind of the recipe a candidate id (variants included) starts from, '' when unknown."""
    base = str(candidate_id).split('@', 1)[0]
    return next((row['kind'] for row in result.get('candidates') or [] if row['id'] == base), '')


# 24/12/2026: the joins that leave the meeting to SplitDeck (Steam lobby, friend list, invitation).
AUTO_JOIN = ('lobby', 'friend', 'invite')


def _apart_steps(result: dict, tried: list[str], facts: dict) -> dict | None:
    """24/12/2026: the « players apart » steps that change how the players meet rather than the Steam join, first one left.

    (a) after an automatic join, the same recipe with none, the join left to the game's menu (Card Shop Simulator only
    ran « api+lobby »; Mall Together and Tobacco Shop qualified with plain « api » and the menu; Zombieville, Trackline
    Express); (b) Photon Bolt: each player in a network of their own, on the recipe then on the local Photon server
    (Garden Paws qualified with « @net »; Knockout Party never reached it behind the Steam joins); (c) Photon PUN: the
    publisher's cloud and the local server in turn (Blood and Zombies Gold, Knockout Party: room listed, Join failed)."""
    done = set(tried)
    base, *suffixes = tried[-1].split('@')
    base_kind, base_variant = base.split('+', 1)[0], base.partition('+')[2]
    keep = [suffix for suffix in suffixes if suffix not in ('invite', 'lobby', 'friend', 'net', 'exp', 'ue3map')]
    tried_pairs = {(item.split('@')[0], frozenset(item.split('@')[1:])) for item in tried}
    candidates = result.get('candidates') or []
    ids = {row['id'] for row in candidates}
    layers = set(facts.get('layers') or [])
    steps = []
    if (base_variant in AUTO_JOIN or set(suffixes) & set(AUTO_JOIN)) and base_kind in ids:
        steps.append((base_kind, keep))
    if 'bolt' in layers and not layers & {'fusion', 'quantum'}:
        steps.append((base, [*keep, 'net']))
        if f'{base_kind}+photon-local' in ids: steps.append((f'{base_kind}+photon-local', [*keep, 'net']))
    if 'photon' in layers and not layers & {'fusion', 'bolt', 'quantum'}:
        current = next((row for row in candidates if row['id'] == base), None)
        target = ''
        if current and current['handler'].get('splitdeck_photon_server'): target = f'{base_kind}+photon-cloud'
        elif base_variant == 'photon-cloud': target = base_kind
        if target in ids: steps.append((target, keep))
    for target, options in steps:
        if (target, frozenset(options)) in tried_pairs: continue
        following = variant(result, '@'.join([target, *options]))
        if following and following['id'] not in done: return following
    return None


def next_candidate(result: dict, tried: list[str], verdict: dict | None = None, alternate_proton: str = '',
                   dxva2_protons: list[str] | None = None) -> dict | None:
    """The next candidate to try after ``tried`` (candidate ids, oldest first).

    A launch failure skips the candidates meant for joining; a SteamStub or Online-Fix interface error goes straight to
    the recipes that keep the edition's loader; an instance killed for memory (or a failure while the card was almost full, signature ``vram``) retries the same candidate at 960×600, then at the lowest quality;
    a game that ran while the players saw nothing (signature ``fenetre``) retries it once with ``@dialog``; a black, white or
    frozen picture (signature ``image``) retries it with each graphics variant; a game that imports ``dxva2.dll`` (facts ``dxva2``) retries a failed attempt under ``alternate_proton`` first. Once every launch candidate failed, they are tried again under ``alternate_proton`` (UMU-Proton 10) if installed.

    Players apart (24/12/2026), before the Steam join ladder: after an automatic join (``+lobby``, ``+friend``, ``@lobby``,
    ``@friend``, ``@invite``) the same recipe without it comes first, the join left to the game's menu. Under Photon Bolt
    (without Fusion or Quantum), ``@net`` on the recipe, then on its local Photon server row. Under Photon PUN alone, the
    recipe on the local Photon server switches to the publisher's cloud, and the cloud row back to the local server."""
    done = set(tried)
    signature = (verdict or {}).get('signature', '')
    failed = bool(verdict) and verdict.get('verdict') == 'echec'
    if signature == 'resolution' and tried:
        base, *suffixes = tried[-1].split('@')
        if 'hd' not in suffixes:
            kept = [suffix for suffix in suffixes if suffix != '960']
            taller = variant(result, '@'.join([base, *kept, 'hd']))
            if taller and taller['id'] not in done: return taller
    if signature in MEMORY_SIGNATURES and tried and '960' not in tried[-1].split('@')[1:]:
        smaller = variant(result, tried[-1] + '@960')
        if smaller and smaller['id'] not in done: return smaller
    if signature in MEMORY_SIGNATURES and tried and 'low' not in tried[-1].split('@')[1:]:
        # Still killed at 960×600: the engine's lowest quality on top (Occupy Mars, 9 December 2026).
        lighter = variant(result, tried[-1] + '@low')
        if lighter and lighter['id'] not in done: return lighter
    if signature in MEMORY_SIGNATURES and tried:
        # 19/12/2026 (P5): then an Unreal D3D12 build in D3D11 (DXVK's memory options apply), then the players' starts
        # spaced out (hypothesis: no replay yet). Once every step is used, a process killed for memory stops the chain
        # (« trop lourd », main.py): no other recipe needs less memory. A video allocation line alone (DXVK may fall back
        # after it) goes on with the usual chain.
        for step in ('dx11', 'stagger'):
            if step in tried[-1].split('@')[1:]: continue
            lighter = variant(result, f'{tried[-1]}@{step}')
            if lighter and lighter['id'] not in done: return lighter
        if (verdict or {}).get('memory_kind') == 'ram': return None
    if signature == 'gamescope-transition' and tried and 'keep' not in tried[-1].split('@')[1:]:
        steady = variant(result, tried[-1] + '@keep')
        if steady and steady['id'] not in done:
            return steady
    if signature == 'fenetre' and tried and not any('dialog' in item.split('@')[1:] for item in tried):
        # The game ran, yet the players saw no game: a launch dialog may be waiting in each player's screen. Once per
        # attempt chain; a choice dialog is answered, anything else is left alone.
        answered = variant(result, tried[-1] + '@dialog')
        if answered and answered['id'] not in done: return answered
    if signature == 'steam-interface' and tried and 'exe' not in tried[-1].split('@')[1:]:
        listed = variant(result, tried[-1] + '@exe')
        if listed and listed['id'] not in done: return listed
    # 19/12/2026: signatures no recipe changes (Microsoft Store builds, editions refused by the game's service, an
    # expired demonstration, a web API ticket the emulator does not give): the reason names the edition.
    if signature in STOP_SIGNATURES:
        return None
    rows_left = [row for row in result.get('candidates') or [] if row['id'] not in done]
    tried_kind = _kind_of(result, tried[-1]) if tried else ''
    if signature == 'launch-data' and not (result.get('facts') or {}).get('launch_data'):
        # 19/12/2026: « Direct launch is not allowed » without the edition's launch_data.of: no recipe brings the launcher's
        # arguments (detect applies the file when there is one).
        return None
    if signature == 'frame-rate' and tried and '60' not in tried[-1].split('@')[1:]:
        # 19/12/2026 (Dark Souls III OF): online play refused at the 30 fps limit; the 60 Hz display without the limit.
        uncapped = variant(result, tried[-1] + '@60')
        if uncapped and uncapped['id'] not in done: return uncapped
    if signature in ('eac-not-proton', 'eac-runtime', 'eac-launcher'):
        # 19/12/2026: EasyAntiCheat that the publisher did not enable for Proton (EOS Anti-Cheat, a missing module) or that
        # wants its launcher: only the edition's Online-Fix loader bypasses it (Blazing Sails, Night of the Dead). For the
        # launcher, the game's own LAN recipes first. Then stop. (eac-runtime with Proton's runtime really missing is an
        # environment outcome in main.py.)
        kinds = (('lan', 'lan-cli', 'store-lan') if signature == 'eac-launcher' else ()) + ('api-loader', 'of-steamclient')
        for kind in kinds:
            own = [row for row in rows_left if row['kind'] == kind]
            if own: return own[0]
        return None
    if signature == 'steam-api-locked':
        # 19/12/2026, fourth batch (Rising World): the game's launcher writes the Steam API the isolated recipes mount
        # read-only; the recipes that leave the game's library in place, then the usual chain.
        for kind in ('steamclient', 'of-steamclient', 'shared'):
            own = [row for row in rows_left if row['kind'] == kind]
            if own: return own[0]
    if signature == 'steamworks-fix':
        # 19/12/2026 (Hydroneer OF): the edition's Steamworks fix finds no client (« IClientEngine »); the isolated API does
        # not load it, the loader-keeping recipes would.
        own = [row for row in rows_left if row['kind'] == 'api']
        if own: return own[0]
    if signature == 'steam-init' and tried:
        # 19/12/2026 (The Survivalists OF, « Steam does not appear to be installed »): the game found no Steam. Under the
        # shared client, the isolated API; under the isolated API, the recipes that keep the Online-Fix loader, then the
        # emulated client behind the game's own API, then the executable's interface list.
        if tried_kind == 'shared':
            own = [row for row in rows_left if row['kind'] == 'api']
            if own: return own[0]
        elif any(_kind_of(result, item) in ('api', 'api-invite') for item in tried):
            for kind in ('api-loader', 'steamclient', 'of-steamclient'):
                own = [row for row in rows_left if row['kind'] == kind]
                if own: return own[0]
            first = next((item for item in tried if _kind_of(result, item) == 'api'), '')
            if first and 'exe' not in first.split('@')[1:]:
                listed = variant(result, first + '@exe')
                if listed and listed['id'] not in done: return listed
    # 12/12/2026: signatures read in the engines' own logs (engine_logs.py, LOG_SIGNATURES).
    if signature == 'photon-auth':
        # Photon Fusion on the publisher's cloud refuses the emulator (Dumb Ways to Build, Last Pirates Die Together):
        # the Online-Fix loader with an isolated API once, then stop; no other recipe or Proton changes the cloud's answer.
        loader = [row for row in result.get('candidates') or [] if row['kind'] == 'api-loader' and row['id'] not in done]
        if loader and not any(item.split('@', 1)[0].split('+', 1)[0] == 'api-loader' for item in tried): return loader[0]
        return None
    if signature == 'gog-galaxy':
        # 13/12/2026 (Gordian Quest GOG): GOG Galaxy's sign-in; no Steam recipe changes it, only a LAN or IP recipe could.
        # 28/12/2026: UniverseLAN first, when the game's Galaxy SDK version has a release.
        lan = [row for row in result.get('candidates') or [] if row['kind'] in ('galaxy-lan', 'lan', 'lan-cli', 'store-lan') and row['id'] not in done]
        lan.sort(key=lambda row: row['kind'] != 'galaxy-lan')
        return lan[0] if lan else None
    if signature == 'service-auth':
        # 12/12/2026 (Conan Unconquered): the publisher's online service refused the login; invitation, lobby, friend and
        # network variants all go through it. Only a recipe without Steam (LAN or IP) is still worth a try.
        lan = [row for row in result.get('candidates') or [] if row['kind'] in ('lan', 'lan-cli', 'store-lan') and row['id'] not in done]
        return lan[0] if lan else None
    if signature == 'steam-auth':
        # 13/12/2026 (Element TD 2): the host refused the guest's Steam ticket. gbe_fork decides BeginAuthSession locally,
        # so invitation, lobby and network variants change nothing; only the legacy ticket (@auth) is left, on the last
        # attempt first, then on the other emulated recipes. Afterwards the chain stops: the game's own check remains.
        for base in [*tried[-1:], *[row['id'] for row in result.get('candidates') or []]]:
            if 'auth' in base.split('@')[1:]: continue
            legacy = variant(result, base + '@auth')
            if legacy and legacy['id'] not in done: return legacy
        return None
    if signature == 'photon-ccu':
        # Ghost Exile: the edition's Photon application is full; the local Photon server.
        local = [row for row in result.get('candidates') or []
                 if row['id'] not in done and row['handler'].get('splitdeck_photon_server')]
        if local: return local[0]
    if signature == 'photon-timeout' and tried:
        # Rogue Shift: the Photon network that timed out is swapped for the other one (local server <-> publisher's
        # cloud), same recipe kind first, with the attempt's options kept.
        base, *options = tried[-1].split('@')
        rows = result.get('candidates') or []
        last = next((row for row in rows if row['id'] == base), None)
        local = bool(last and last['handler'].get('splitdeck_photon_server'))
        kind = base.split('+', 1)[0]
        others = sorted((row for row in rows if bool(row['handler'].get('splitdeck_photon_server')) != local),
                        key=lambda row: row['kind'] != kind)
        for row in others:
            following = variant(result, '@'.join([row['id'], *options])) if options else row
            if following and following['id'] not in done: return following
    if signature == 'same-identity':
        # Void Crew: both players had the same Steam identity; a recipe with an emulator per player.
        rows = [row for row in result.get('candidates') or [] if row['id'] not in done]
        for kind in OWN_IDENTITY_KINDS:
            own = [row for row in rows if row['kind'] == kind]
            if own: return own[0]
    if signature == 'playfab' and tried and 'playfab' not in tried[-1].split('@')[1:]:
        # 13/12/2026: the game stopped at PlayFab's sign-in; the same attempt with the local PlayFab (playfab.py).
        local = variant(result, tried[-1] + '@playfab')
        if local and local['id'] not in done: return local
    if signature == 'eos-join-refused' and tried and 'ipnet' not in tried[-1].split('@')[1:]:
        # Abiotic Factor (13/12/2026): EOS Reimagined refuses the guest's session join; plain IP instead.
        direct = variant(result, tried[-1] + '@ipnet')
        if direct and direct['id'] not in done: return direct
    if signature == 'eos-token' and tried and 'eosr' not in tried[-1].split('@')[1:]:
        # 19/12/2026, third batch (P10): EOS refused the emulator's Steam ticket at login; EOS Reimagined answers it.
        local = variant(result, tried[-1] + '@eosr')
        if local and local['id'] not in done: return local
    if signature == 'ue-join-failed' and tried:
        # 19/12/2026, third batch (P10): the guest's connection to the host failed in Unreal's own log. With Steam's net
        # driver, the Steam lobby then the friend's join; otherwise each player in a network of their own, then the EOS
        # net driver on plain IP. Then the usual join ladder (« séparés »).
        base, *suffixes = tried[-1].split('@')
        keep = [suffix for suffix in suffixes if suffix not in ('invite', 'lobby', 'friend', 'net', 'exp', 'ipnet')]
        steps = ((('lobby',), ('friend',)) if ((result.get('facts') or {}).get('unreal_options') or {}).get('steam_netdriver')
                 else (('net',), ('ipnet',)))
        for step in steps:
            following = variant(result, '@'.join([base, *keep, *step]))
            if following and following['id'] not in done: return following
        verdict, failed = dict(verdict or {}, verdict='incertain', apart=True), False
    if signature == 'invite-too-early' and tried and 'late' not in tried[-1].split('@')[1:]:
        # Happy's Humble Burger Cult (12/12/2026): the 15 s invitation reached the guest during its intro; at 60 s.
        later = variant(result, tried[-1] + '@late')
        if later and later['id'] not in done: return later
    if signature == 'lobby-too-early' and tried:
        # Happy's Humble Burger Cult: the guest reads « +connect_lobby » before Steam is ready; the host's invitation
        # (@friend) arrives once the game runs. Proposed, not replayed yet.
        base, *suffixes = tried[-1].split('@')
        if 'friend' not in suffixes:
            invited = variant(result, '@'.join([base, *[item for item in suffixes if item != 'lobby'], 'friend']))
            if invited and invited['id'] not in done: return invited
    if signature == 'onlinefix-998' and tried and alternate_proton:
        # 19/12/2026 (P1): the Online-Fix loader could not load the client library (error 998) under GE-Proton 11; the
        # other Proton once, then the usual chain. Coverage unproven since 0.3.111 (UMU_USE_STEAM=1 on the shared client).
        current = variant(result, tried[-1])
        if current and str(current['handler'].get('splitdeck_proton') or '').startswith('GE-Proton11'):
            again = variant(result, f'{tried[-1]}@{alternate_proton}')
            if again and again['id'] not in done: return again
    missing_dll = str((verdict or {}).get('missing_dll') or '') if signature == 'early-exit' else ''
    if missing_dll and tried:
        # 19/12/2026 (P9): the first library Wine did not find and the game does not ship. A runtime goes to the edition's
        # redistributables (below), dxva2 and Media Foundation to the dxva2 Protons (below), a D3DX9 version to
        # Microsoft's in each prefix; anything else is only named in the reason.
        d3dx9 = MISSING_DLL_D3DX9.match(missing_dll)
        library = d3dx9.group(1).casefold() if d3dx9 else ''
        if library in prefix_components.LIBRARIES and library not in tried[-1].split('@')[1:]:
            component = variant(result, f'{tried[-1]}@{library}')
            if component and component['id'] not in done: return component
    if (signature == 'early-exit' and tried and (verdict or {}).get('resolution_hint') and not missing_dll
            and 'hd' not in tried[-1].split('@')[1:]):
        # 19/12/2026 (P4): an engine line blames the window size of a game that left at once: 1280×720 before the
        # redistributables.
        base, *suffixes = tried[-1].split('@')
        taller = variant(result, '@'.join([base, *[suffix for suffix in suffixes if suffix != '960'], 'hd']))
        if taller and taller['id'] not in done: return taller
    if signature == 'delayload' and alternate_proton and tried:
        # Blazing Sails, Return to Moria: a library loaded on demand is missing (dxva2.dll for libcef.dll): the same
        # attempt under the Proton that has it, even when the files did not show the import.
        current = variant(result, tried[-1])
        if current and current['handler'].get('splitdeck_proton') != alternate_proton:
            again = variant(result, f'{tried[-1]}@{alternate_proton}')
            if again and again['id'] not in done: return again
    if signature == 'wine-thread' and alternate_proton and tried:
        # Collapsed: the same attempt under the other Proton (UMU-Proton 10).
        current = variant(result, tried[-1])
        if current and current['handler'].get('splitdeck_proton') != alternate_proton:
            again = variant(result, f'{tried[-1]}@{alternate_proton}')
            if again and again['id'] not in done: return again
    if signature == 'd3dcompiler' and tried and 'd3dcompiler_43' not in tried[-1].split('@')[1:]:
        compiler = variant(result, f'{tried[-1]}@d3dcompiler_43')
        if compiler and compiler['id'] not in done: return compiler
    if signature == 'unreal-content':
        # Trail & Error: executable and data of different builds; no recipe changes that, the reason says it.
        return None
    if signature == 'mono-xml' and tried and 'mono' not in tried[-1].split('@')[1:]:
        quiet = variant(result, tried[-1] + '@mono')
        if quiet and quiet['id'] not in done: return quiet
    if failed and signature not in MEMORY_SIGNATURES and tried and ((result.get('facts') or {}).get('dxva2')
                                                         or (missing_dll and MISSING_DLL_DXVA2.match(missing_dll)
                                                             and not MISSING_DLL_REDIST.match(missing_dll))):
        # The game needs dxva2.dll, which GE-Proton 11-12 lacks in 64 and 32 bits (Blazing Sails, 12 December 2026): the
        # same attempt under each Proton of ``dxva2_protons`` in turn (Proton - Experimental when its dxva2.dll is there,
        # then UMU-Proton 10; ``alternate_proton`` alone when the caller gives no list), then « -nocef » under the
        # default Proton when the Unreal executable takes it (12/12/2026, hypothesis: variant tried last).
        order = list(dxva2_protons) if dxva2_protons is not None else ([alternate_proton] if alternate_proton else [])
        base, *suffixes = tried[-1].split('@')
        kept = [suffix for suffix in suffixes if suffix not in DXVA2_PROTONS and suffix not in order]
        # Each step once per base candidate: « -nocef » that failed is not tried again under every Proton.
        used = {suffix for item in tried if item.split('@', 1)[0] == base for suffix in item.split('@')[1:]}
        current = variant(result, tried[-1])
        for proton in order:
            if not current or current['handler'].get('splitdeck_proton') == proton or proton in used: continue
            again = variant(result, '@'.join([base, *kept, proton]))
            if again and again['id'] not in done: return again
        if current and ((result.get('facts') or {}).get('unreal_options') or {}).get('nocef') and 'nocef' not in used:
            cut = variant(result, '@'.join([base, *kept, 'nocef']))
            if cut and cut['id'] not in done: return cut
    if signature == 'early-exit' and tried and not any('redist' in item.split('@')[1:] for item in tried):
        # A game that leaves at once may miss a runtime a Steam installation would have set up (F.E.A.R. 3: mfc90.dll);
        # installed once per player's prefix, it stays there for the candidates tried next.
        setup = variant(result, tried[-1] + '@redist')
        if setup and setup['id'] not in done: return setup
    if signature == 'image' and tried:
        # The game ran, the picture stayed black, white or frozen: the same candidate with each graphics variant in turn
        # (one at a time, the attempt's other suffixes kept), then the next candidates.
        base, *suffixes = tried[-1].split('@')
        kept = [suffix for suffix in suffixes if suffix not in GRAPHICS_STEPS]
        # 26/12/2026: the ladder is walked once per candidate; under ``alternate_proton`` reached from it, not again.
        walked = alternate_proton and alternate_proton in suffixes and any(
            item.split('@', 1)[0] == base and set(item.split('@')[1:]) & set(GRAPHICS_STEPS) for item in tried)
        for step in ([] if walked else _graphics_steps(result.get('facts') or {})):
            again = variant(result, '@'.join([base, *kept, step]))
            if again and again['id'] not in done: return again
        # 26/12/2026: once every graphics variant was tried, the same candidate under ``alternate_proton`` (UMU-Proton 10)
        # before another recipe (Deep Dish Dungeon: black picture for the guest under GE-Proton 11, shown under UMU).
        current = variant(result, tried[-1])
        if (alternate_proton and current and current['handler'].get('splitdeck_proton') != alternate_proton
                and alternate_proton not in suffixes):
            again = variant(result, '@'.join([base, *[suffix for suffix in kept if suffix not in DXVA2_PROTONS],
                                              alternate_proton]))
            if again and again['id'] not in done: return again
    facts = result.get('facts') or {}
    if verdict and verdict.get('apart') and tried_kind == 'shared':
        # 19/12/2026: the players did not meet with the real Steam client shared: both have the same account, and the
        # join variants need the emulator (only « @net » applies, never proven on a shared client: Void Crew, The
        # Survivalists). The recipes with an emulator per player, as for « same-identity », then stop.
        for kind in OWN_IDENTITY_KINDS:
            own = [row for row in rows_left if row['kind'] == kind]
            if own: return own[0]
        return None
    if (verdict and verdict.get('apart') and tried and 'fusion' in (facts.get('layers') or [])
            and not (facts.get('online_fix') or {}).get('custom')):
        # 12/12/2026: Photon Fusion without Online-Fix's Custom.dll. When the publisher's Photon app checks a Steam ticket
        # the room is refused whatever the join (Dumb Ways to Build: « CustomAuthenticationFailed » again with @invite);
        # the other recipes come first, the join variants at the end of the queue.
        remaining = [row for row in result.get('candidates') or [] if row['id'] not in done and row['when'] == 'demarrage']
        if remaining: return remaining[0]
    if verdict and verdict.get('apart') and tried:
        # 24/12/2026: the menu join after an automatic one, then the network layer (Photon Bolt, PUN), before the Steam
        # join ladder.
        changed = _apart_steps(result, tried, facts)
        if changed: return changed
        # Try the Steam invitation and lobby on the base recipe's network first. Keep the render, input and runtime settings
        # between attempts. For fixed-port games, isolation is also available on its own and then with Steam joining.
        base, *suffixes = tried[-1].split('@')
        keep = [suffix for suffix in suffixes if suffix not in ('invite', 'lobby', 'friend', 'net', 'exp', 'ue3map')]
        tried_options = {frozenset(item.split('@')[1:]) for item in tried if item.split('@', 1)[0] == base}
        # 27/12/2026: a recipe started with « @clip » keeps it along the ladder, which counts its steps without it.
        tried_joins = {options - {'clip'} for options in tried_options}
        # The friend-list join comes after the lobby one: a game that reads « +connect_lobby » has joined by then.
        # 19/12/2026: then the experimental API with its overlay and no automatic invitation (« @exp »), last so that
        # the recorded order above stays.
        ladder = (('invite',), ('lobby',), ('friend',), ('net',), ('net', 'invite'), ('net', 'invite', 'lobby'),
                  ('net', 'friend'), ('exp',))
        current = next((row for row in result.get('candidates') or [] if row['id'] == base), None)
        if current and current['handler'].get('use_goldberg'):
            # 27/12/2026: last, on a recipe with a Steam emulator per player (where the online lobbies and their codes
            # are), the join left to the game's menu with the players' clipboards shared (« @clip »): the guest may have
            # missed the host only because the code the host copied could not be pasted in another display.
            ladder = (*ladder, ('clip',))
        if _without_lobby(facts):
            # 19/12/2026 (SpellForce 3 OF 2019: its own LAN session list, « @lobby » proposed first): a native game whose
            # executable never asks for Steam's lobby interface and reads no « +connect_lobby » nor a friend's join; each
            # player in a network of their own first, the Steam joins afterwards in the recorded order.
            ladder = (('net',), *[step for step in ladder if step != ('net',)])
        if facts.get('ue3_maps') and not any('ue3map' in item.split('@')[1:] for item in tried):
            # 19/12/2026, fourth batch (Sanctum 2): an Unreal Engine 3 game first hosts a playable map from the command
            # line, once per chain. The players may have met in a lobby whose maps stay locked behind a solo campaign;
            # the engine's own « <map>?listen » needs no menu, no progression and no Steam overlay, and the guests still
            # join from the game's list. The recorded join ladder follows, without it.
            ladder = (('ue3map',), *ladder)
        for joining in ladder:
            options = [*keep, *joining]
            if (frozenset(options) in tried_options if joining == ('clip',)
                    else frozenset(options) - {'clip'} in tried_joins):
                continue
            following = variant(result, '@'.join([base, *options]))
            if following:
                return following
    rows = [row for row in result.get('candidates') or [] if row['id'] not in done]
    if signature in ('steamstub', 'onlinefix-interface'):
        preferred = [row for row in rows if row['kind'] in ('api-loader', 'of-steamclient', 'shared')]
        if preferred: return preferred[0]
    if failed: rows = [row for row in rows if row['when'] == 'demarrage']
    if failed and tried:
        # 13/12/2026, Fortified OF: « api » stopped in 12 s, the next row was « api+lobby », the same launch with another
        # join; « api-loader » (Online-Fix loader kept) ran. A recipe that did not start goes on with another launch first.
        failed_kind = tried[-1].split('@', 1)[0].split('+', 1)[0]
        rows = sorted(rows, key=lambda row: row['id'].split('+', 1)[0] == failed_kind
                      and row['id'].partition('+')[2] in JOIN_ONLY_VARIANTS)
    if rows: return rows[0]
    if alternate_proton and failed:
        for row in result.get('candidates') or []:
            if row['when'] != 'demarrage' or row['handler'].get('splitdeck_proton') == alternate_proton: continue
            again = variant(result, f"{row['id']}@{alternate_proton}")
            if again and again['id'] not in done: return again
    return None


# ------------------------------------------------------------------------------------------------------------- save

def _write_json(path: Path, value: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)


def _folder_game(folder: Path) -> str | None:
    """The game name of the handler kept in ``folder`` (without « (auto) »), '' when unreadable, None when absent."""
    file = folder / 'handler.json'
    if not file.exists(): return None
    try: return str(json.loads(file.read_text(encoding='utf-8')).get('name') or '').removesuffix(' (auto)')
    except (OSError, ValueError, AttributeError): return ''


def handler_dir(home: Path, name: str, key: str = '') -> Path:
    """The player's folder for this game's kept handler. A folder already holding this game's handler is kept, even
    under the name older versions gave it; a folder holding another game's handler (same short name, or the same first
    48 characters) is never reused: the new one gets a short fingerprint of ``key`` (App ID, else title and executable)."""
    root = Path(home) / '.local/share/splitdeck/handlers'
    plain, legacy = root / slug(name, key or name), root / slug(name)
    if legacy != plain and _folder_game(legacy) == name: return legacy
    if _folder_game(plain) in (None, name): return plain
    return root / (slug(name)[:44].rstrip('-') + '-' + _short_hash(key or name))


def save(home, result: dict, candidate_id: str, verdict: dict | None = None, now: float | None = None) -> Path:
    """Keep a candidate that worked as the player's handler (``~/.local/share/splitdeck/handlers/auto-<game>``), with
    the facts and the tried order in ``autoprofile.json``. A handler written by hand in that folder is never replaced."""
    row = variant(result, candidate_id)
    if row is None: raise ValueError('Variante automatique inconnue')
    handler = dict(row['handler'], info=f'Réglage automatique · {row["label"]}',
                   splitdeck_notes=('Réglage détecté automatiquement et confirmé par une session. '
                                    + '; '.join(row['reasons'][:3]))[:600])
    facts = result.get('facts') or {}
    appid = facts.get('steam_appid')
    key = f'appid:{appid}' if appid else f"{handler['name']}\0{facts.get('exec') or ''}"
    folder = handler_dir(Path(home), handler['name'].removesuffix(' (auto)'), key)
    if (folder / 'handler.json').exists() and not (folder / SIDE_FILE).exists():
        raise ValueError('Un handler écrit à la main existe déjà pour ce jeu')
    handlers.parse(handler, folder)
    _write_json(folder / 'handler.json', handler)
    _write_json(folder / SIDE_FILE, {'version': VERSION, 'saved': now if now is not None else time.time(),
                                     'candidate': candidate_id, 'verdict': verdict or {},
                                     'candidates': [item['id'] for item in result.get('candidates') or []],
                                     'facts': {key: value for key, value in (result.get('facts') or {}).items()
                                               if key not in ('reasons',)}})
    return folder


# ---- 28/12/2026: GOG Galaxy multiplayer through UniverseLAN (galaxy_lan.py).
#
# Core Keeper GOG 1.2.1.3 (SDK 1.152.11): with UniverseLAN's library over the game's and its server on the console, both
# players passed Galaxy's sign-in and the guest joined the host's world with its Game ID. A GOG edition whose Galaxy
# library has a UniverseLAN release gets that recipe first; the game's own LAN recipe stays the fallback.
GALAXY_LAN_REASON = 'édition GOG : multijoueur Galaxy par UniverseLAN (serveur sur la console, sans compte GOG)'
LABELS['galaxy-lan'] = 'Édition GOG : multijoueur Galaxy par UniverseLAN'
WHEN['galaxy-lan'] = 'demarrage'
GALAXY_WALK_LIMIT = 20000


def _galaxy_lan_paths(game_root) -> list[str]:
    """The game's Galaxy libraries (four at most) when UniverseLAN has a release for their SDK version, else []."""
    root = Path(game_root)
    names = {name.casefold() for name in galaxy_lan.LIBRARIES}
    found, seen = [], 0
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(name for name in dirs if not os.path.islink(os.path.join(folder, name)))
        for name in sorted(files):
            seen += 1
            if name.casefold() in names:
                found.append(Path(folder, name).relative_to(root).as_posix())
        if seen > GALAXY_WALK_LIMIT or len(found) > 4: return []
    if not found: return []
    try:
        galaxy_lan.libraries(root, found)
    except (OSError, ValueError):
        return []
    return found


_scan_before_galaxy = scan


def scan(game_root, exe, hints: dict | None = None) -> dict:  # noqa: F811
    facts = _scan_before_galaxy(game_root, exe, hints)
    if facts.get('gog') and facts.get('gog_galaxy'):
        facts['galaxy_lan'] = _galaxy_lan_paths(facts.get('game_root') or game_root)
    return facts


_candidates_before_galaxy = candidates


def candidates(facts: dict, hints: dict | None = None) -> tuple[list[dict], list[str], str]:  # noqa: F811
    rows, reasons, blocked = _candidates_before_galaxy(facts, hints)
    paths = facts.get('galaxy_lan') or []
    if not (paths and facts.get('gog')) or any(row['kind'] == 'galaxy-lan' for row in rows): return rows, reasons, blocked
    # The game's own LAN row carries what the other steps set (render size, controller); UniverseLAN needs no network
    # per player: the game reaches its server on the console.
    template = next((row['handler'] for row in rows if row['kind'] in ('lan', 'store-lan')), None)
    handler = dict(template) if template else dict(_base(facts, dict(hints or {})), use_goldberg=False)
    for key in ('splitdeck_isolated_network', 'splitdeck_playfab', 'splitdeck_host_args', 'splitdeck_join', 'splitdeck_server'):
        handler.pop(key, None)
    handler.update(use_goldberg=False, splitdeck_share_steam_client=False, splitdeck_galaxy_lan=list(paths))
    if facts.get('steam_appid'): handler['steam_appid'] = facts['steam_appid']
    row = _candidate('galaxy-lan', handler, 0.55 * facts.get('exec_factor', 1.0), [GALAXY_LAN_REASON])
    # « Galaxy is not replaced » no longer holds once UniverseLAN is offered (Aragami GOG, 28/12/2026).
    reasons = [reason for reason in reasons if reason != GOG_GALAXY_NOTICE]
    return [row, *rows], reasons, ''
# ---- end of the 28/12/2026 UniverseLAN block
