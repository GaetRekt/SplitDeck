"""Online services a game uses besides Steam, read from its files before a session (8 December 2026).

Online-Fix editions often carry a second network layer next to the Steam API: Photon (``PhotonIntegration`` and
``PhotonBridge.dll``), Epic Online Services, PlayFab, Unity Gaming Services, or a Microsoft Store (GDK) build. The
per-player Steam emulator only replaces Steam. This module names the other layers so the session log says what to
expect, and which SplitDeck option helps: the local Photon server for Photon Realtime/PUN (Easy Red 2, R.E.P.O.), EOS
Reimagined for EOS (handled in ``steam_api.eos_auth``). Layers no free replacement covers are named too, so a failure is
not a surprise: Photon Fusion/Bolt, PlayFab (Aragami 2, Lonely Mountains), Unity Services sign-in (Phasmophobia), GDK.

Since 9 December 2026 also: Photon Chat (Sker Ritual's groups and matchmaking, which the local server lacks), Unity Relay
and Lobby, Mirror/FishNet/Netcode for GameObjects without a Steam transport (the game's own IP or LAN play), and the
GameSpy SDK (master servers closed in 2014: LAN play, or ``splitdeck_hosts`` towards a replacement master server).

Only file names and a bounded look at Unity's IL2CPP metadata are used; nothing in the game is changed."""
from __future__ import annotations

import mmap
import re
import uuid
from pathlib import Path

PHOTON_FILES = ('Photon3Unity3D.dll', 'PhotonRealtime.dll', 'PhotonUnityNetworking.dll', 'PhotonBridge.dll',
                # 12/12/2026: Photon Realtime SDK 5 (PC Store Together, Last Pirates: « Photon.Realtime.dll » with a dot,
                # « PhotonClient.dll »); a PUN/Realtime 5 game without Fusion was missed, and the local server with it.
                'Photon.Realtime.dll', 'PhotonClient.dll')
FUSION_FILES = ('Fusion.Runtime.dll', 'Fusion.Realtime.dll', 'Fusion.Sockets.dll')
# 12/12/2026: Bolt and Quantum named apart from Fusion. Bolt's rooms open on the local server (The Watchers: room
# created, guest matched, then Bolt's own transport fails), Quantum needs a server plugin (Songs of Silence); You Suck at
# Parking ships Quantum as « PhotonQuantum.dll » and « PhotonDeterministic.dll », without the dots.
BOLT_FILES = ('bolt.dll', 'Photon.Bolt.dll', 'PhotonBolt.dll', 'udpkit.platform.photon.dll')
QUANTUM_FILES = ('Quantum.Engine.dll', 'Quantum.Core.dll', 'quantum.code.dll', 'Photon.Deterministic.dll',
                 'PhotonDeterministic.dll', 'PhotonQuantum.dll')
PLAYFAB_FILES = ('PlayFab.dll', 'PlayFabSdk.dll', 'PlayFabMultiplayerWin.dll', 'PartyWin.dll', 'PlayFabMultiplayerUwp.dll',
                 'PlayFabMultiplayerGDK.dll')
UGS_FILES = ('Unity.Services.Authentication.dll', 'Unity.Services.CloudCode.dll')
# Photon Chat ships with PUN 2 even when unused: named as a possibility, never as a conclusion.
CHAT_FILES = ('PhotonChat.dll', 'Photon.Chat.dll')
UGS_RELAY_FILES = ('Unity.Services.Relay.dll', 'Unity.Services.Lobbies.dll', 'Unity.Services.Multiplayer.dll',
                   'Unity.Services.Matchmaker.dll')
# Multiplayer frameworks, and the Steam transports that carry them through the Steam API (the emulator's ground).
NETCODE_FILES = ('Mirror.dll', 'FishNet.Runtime.dll', 'Unity.Netcode.Runtime.dll')
STEAM_TRANSPORT_FILES = ('FizzySteamworks.dll', 'FizzyFacepunch.dll', 'FishySteamworks.dll', 'FishyFacepunch.dll',
                         'Mirror.FizzySteamworks.dll', 'SteamNetworkingSocketsTransport.dll', 'Netcode.Transports.Facepunch.dll',
                         'Netcode.Transports.SteamNetworkingSockets.dll')
# GameSpy's SDK names its hosts in the executable or an engine library (SWAT 4's Engine.dll).
GAMESPY_MARKER = b'gamespy.com'
GAMESPY_MAX = 96 << 20
GAMESPY_FILES = 24
GDK_FILES = ('MicrosoftGame.config', 'MicrosoftGame.Config', 'appxmanifest.xml', 'XGameRuntime.Thunks.dll')
# Names found in IL2CPP metadata when the managed assemblies are not shipped as files.
METADATA_MARKERS = {
    b'PhotonRealtime': 'photon', b'Photon.Realtime': 'photon', b'ExitGames.Client.Photon': 'photon',
    b'Fusion.Runtime': 'fusion', b'Photon.Bolt': 'bolt',
    # Photon Quantum: the match runs a deterministic plugin on the server (Songs of Silence, 8 December 2026: the
    # room works on the local server, then « Synchronization with the other players failed »).
    b'Quantum.Core': 'quantum', b'Photon.Deterministic': 'quantum',
    # 12/12/2026: Fusion 2's socket library (Dumb Ways to Build), Bolt's Photon platform (The Watchers).
    b'Fusion.Sockets': 'fusion', b'UdpKit.Platform.Photon': 'bolt',
    b'PlayFabSdk': 'playfab', b'PlayFabMultiplayer': 'playfab',
    b'Unity.Services.Authentication': 'ugs',
    b'Photon.Chat': 'photon-chat', b'ExitGames.Client.Photon.Chat': 'photon-chat',
    b'Unity.Services.Relay': 'ugs-relay', b'Unity.Services.Lobbies': 'ugs-relay',
}
METADATA_MAX = 160 << 20

NOTICES = {
    'photon': ('Le jeu passe par Photon (salons PUN/Realtime) : sur le nuage Photon, l’authentification par ticket Steam '
               'échoue avec l’émulateur. Le serveur Photon local (splitdeck_photon_server) le remplace'),
    # ASKA (9 December 2026): Fusion through Photon's cloud accepted both emulated identities; Songs of Silence's
    # Quantum match did not start on the local server.
    # 12/12/2026: Fusion alone, said plainly before the session (Roadside Research, Dumb Ways to Build, Frog Sqwad,
    # PC Store Together, Last Pirates: the publisher's Photon app checks a Steam ticket, every join variant failed alike).
    'fusion': 'Photon Fusion : le serveur Photon local ne le prend pas en charge, la partie passe par le nuage Photon de l’éditeur. Il accepte les deux joueurs quand l’éditeur n’exige pas de ticket Steam (ASKA). Si le Player.log du jeu montre « CustomAuthenticationFailed » ou « error response from Steam », l’éditeur exige un ticket Steam : cette édition ne se joue pas à deux avec l’émulateur, les variantes de jonction n’y changent rien ; essayer une autre édition',
    'bolt': 'Photon Bolt : le serveur Photon local ouvre le salon et apparie les joueurs, mais le transport Bolt peut échouer ensuite (The Watchers) ; le nuage Photon de l’éditeur reste le premier essai (Cooking Simulator)',
    'quantum': 'Photon Quantum : la partie exige un greffon serveur que le serveur Photon local n’a pas ; le salon s’ouvre, la partie échoue à la synchronisation (Songs of Silence). Seul le nuage Photon de l’éditeur peut convenir',
    # 12/12/2026: Online-Fix's Custom.dll, loaded by its loader through dlllist.txt, sends Photon to the fix's own cloud
    # without a Steam ticket (Supermarket Simulator, qualified with the loader kept).
    'photon-relay': 'Photon : le Custom.dll d’Online-Fix (dlllist.txt) envoie le jeu vers le nuage Photon du correctif, sans ticket Steam ; le chargeur Online-Fix est gardé et chaque joueur a sa propre identité Steam émulée',
    'playfab': ('PlayFab : les salons ou la connexion peuvent demander un vrai ticket Steam, que l’émulateur ne '
                'fournit pas (Aragami 2, Lonely Mountains) ; certains jeux ne s’en servent pas pour le multijoueur (ASKA)'),
    'ugs': ('Unity Gaming Services (connexion) : le service de l’éditeur refuse souvent le ticket de l’émulateur '
            '(Phasmophobia) ; le multijoueur peut échouer'),
    # Rise of Nations, Warband (9 December 2026): the automatic profile offers the game's own LAN/IP play for them.
    'gdk': ('Fichiers Microsoft Store (GDK ou UWP) présents. Une édition qui utilise Xbox Live exige un compte Microsoft '
            'par joueur. Préférer l’édition Steam ou essayer le mode LAN ou IP directe du jeu, s’il en propose un'),
    # Sker Ritual (9 December 2026): rooms on the local server, group codes and matchmaking refused (Chat operations).
    'photon-chat': ('Photon Chat présent : si le jeu s’en sert pour ses groupes, codes ou invitations (Sker Ritual), ni le '
                    'serveur Photon local ni le nuage Photon avec l’émulateur ne le remplacent ; les salons Photon '
                    'eux-mêmes restent possibles'),
    'ugs-relay': ('Unity Relay ou Lobby : les salons passent par le nuage Unity de l’éditeur, sans serveur local de '
                  'remplacement. Une connexion anonyme Unity par joueur peut suffire ; une connexion par ticket Steam échoue'),
    'netcode-direct': ('Mirror, FishNet ou Netcode for GameObjects sans transport Steam reconnu : la partie passe sans doute '
                       'par une connexion directe (KCP, LiteNetLib, Unity Transport). Chercher « Host » et « Join » par '
                       'adresse IP ou la liste LAN du jeu (127.0.0.1, $SERVER) ; un port fixe partagé par les deux '
                       'instances se règle par splitdeck_isolated_network'),
    'gamespy': ('GameSpy : ses serveurs maîtres sont fermés depuis 2014, la liste Internet du jeu reste vide. Le mode LAN '
                'du jeu fonctionne avec un réseau par joueur (splitdeck_isolated_network) ; une liste Internet demande '
                'splitdeck_hosts vers un serveur maître de remplacement'),
}


def _files(root: Path, exe: Path, depth: int = 5) -> set[str]:
    """File names under the game folder (bounded), plus the executable's own folder."""
    names: set[str] = set()
    folders = [Path(root), Path(exe).parent]
    seen = 0
    for base in folders:
        try:
            base = base.resolve()
        except OSError:
            continue
        stack = [(base, 0)]
        while stack and seen < 20000:
            folder, level = stack.pop()
            try:
                for entry in folder.iterdir():
                    seen += 1
                    if entry.is_symlink(): continue
                    if entry.is_dir():
                        if level < depth: stack.append((entry, level + 1))
                    else:
                        names.add(entry.name)
            except OSError:
                continue
    return names


def _metadata(root: Path, exe: Path | None = None) -> set[str]:
    found: set[str] = set()
    # The executable's folder first: an edition may keep the game one folder below its root (Roadside Research OF,
    # « Roadside Research/Roadside Research_Data », 10 December 2026).
    folders = [*([Path(exe).parent] if exe else []), Path(root)]
    candidates: list[Path] = []
    for folder in folders:
        try:
            candidates += [path for path in folder.glob('*_Data/il2cpp_data/Metadata/global-metadata.dat') if path not in candidates]
        except OSError:
            continue
    for path in candidates[:1]:
        try:
            if path.is_symlink() or path.stat().st_size > METADATA_MAX: continue
            with open(path, 'rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                for marker, layer in METADATA_MARKERS.items():
                    if data.find(marker) != -1: found.add(layer)
        except (OSError, ValueError):
            continue
    return found


def _gamespy(exe: Path) -> bool:
    """GameSpy's host names in the executable or a library next to it (bounded, read only)."""
    folder = Path(exe).parent
    try:
        libraries = sorted(path for path in folder.iterdir() if path.suffix.casefold() == '.dll')[:GAMESPY_FILES]
    except OSError:
        libraries = []
    for path in [Path(exe), *libraries]:
        try:
            if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= GAMESPY_MAX: continue
            with open(path, 'rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                if data.find(GAMESPY_MARKER) != -1: return True
        except (OSError, ValueError):
            continue
    return False


# ---- 12/12/2026: DirectPlay (analysis « anciens jeux », R1). Wine's DirectPlay can neither host nor join; Microsoft's,
# put in each player's prefix (splitdeck_prefix_components), can. The signs: the import of DirectPlay 4's library, or the
# COM class ids of DirectPlay 4 and 8 as they are stored in a binary (System Shock 2 2.48's SS2.exe holds DirectPlay8Peer
# and imports no dplayx, checked on the test machine).
DIRECTPLAY_IMPORTS = (b'DPLAYX.dll', b'dplayx.dll', b'DPLAYX.DLL', b'DPlayX.dll', b'DPLAY.dll', b'dplay.dll', b'DPLAY.DLL')
DIRECTPLAY_CLSIDS = {uuid.UUID(text).bytes_le: version for text, version in (
    ('D1EB6D20-8923-11D0-9D97-00A0C90A43CB', 4),   # CLSID_DirectPlay
    ('2FE8F810-B2A5-11D0-A787-0000F803ABFC', 4),   # CLSID_DirectPlayLobby
    ('286F484D-375E-4458-A272-B138E2F80A6A', 8),   # CLSID_DirectPlay8Peer
    ('743F1DC6-5ABA-429F-8BDF-C54D03253DC2', 8))}  # CLSID_DirectPlay8Client


def directplay(exe: Path) -> set[int]:
    """DirectPlay versions (4, 8) the executable or a library next to it uses (bounded, read only)."""
    folder, found = Path(exe).parent, set()
    # The libraries next to it, and two levels below: Independence War 2 keeps dx8net.dll in bin/release beside the
    # loader its EdgeOfChaos.exe starts.
    libraries, level = [], [folder]
    for _depth in range(3):
        following = []
        for current in level:
            try: entries = sorted(current.iterdir())[:256]
            except OSError: continue
            for path in entries:
                if path.is_symlink(): continue
                if path.is_dir(): following.append(path)
                elif path.suffix.casefold() == '.dll': libraries.append(path)
        level = following[:32]
    libraries = libraries[:GAMESPY_FILES]
    for path in [Path(exe), *libraries]:
        try:
            if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= GAMESPY_MAX: continue
            with open(path, 'rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                if any(data.find(name) != -1 for name in DIRECTPLAY_IMPORTS): found.add(4)
                found |= {version for clsid, version in DIRECTPLAY_CLSIDS.items() if data.find(clsid) != -1}
        except (OSError, ValueError):
            continue
    return found
# ---- end of the 12/12/2026 block


def _ini_photon(root: Path, exe: Path) -> bool:
    for folder in {Path(root), Path(exe).parent}:
        ini = folder / 'OnlineFix.ini'
        try:
            if ini.is_file() and not ini.is_symlink() and ini.stat().st_size <= 65536:
                if re.search(r'^\s*PhotonIntegration\s*=\s*true', ini.read_text(encoding='utf-8', errors='replace'), re.I | re.M):
                    return True
        except OSError:
            continue
    return False


def online_fix_relay(root: Path, exe: Path) -> bool:
    """12/12/2026: Online-Fix's ``Custom.dll`` listed in the ``dlllist.txt`` its loader reads, next to ``OnlineFix64.dll``
    in the executable's folder or the game folder. Roadside Research, Dumb Ways to Build and Frog Sqwad ship it (Frog
    Sqwad's is a .NET Harmony patch of ``Fusion.Realtime`` that drops the Steam authentication); their sessions ran with
    the loader off, so it never loaded. Supermarket Simulator was qualified with it kept."""
    for folder in dict.fromkeys((Path(exe).parent, Path(root))):
        try:
            listed = folder / 'dlllist.txt'
            if listed.is_symlink() or not listed.is_file() or listed.stat().st_size > 4096: continue
            present = {entry.name.casefold() for entry in folder.iterdir() if entry.is_file() and not entry.is_symlink()}
            if not present & {'onlinefix64.dll', 'onlinefix.dll'} or 'custom.dll' not in present: continue
            names = {line.strip().replace('\\', '/').rsplit('/', 1)[-1].casefold()
                     for line in listed.read_bytes().decode('utf-8', 'replace').splitlines()}
            if 'custom.dll' in names: return True
        except OSError:
            continue
    return False


OFFLINE_KEY = {'Photon': {'OfflineMode': 'false'}}
OFFLINE_NOTICE = ('{ini} force le mode hors ligne de Photon ([Photon] OfflineMode) : le jeu ne demande rien au serveur '
                  'Photon local et reste sur « PLAY OFFLINE ». Le handler doit mettre OfflineMode à false pour la session : '
                  '"splitdeck_ini_values": {{"{ini}": {{"Photon": {{"OfflineMode": "false"}}}}}}')


def photon_offline_ini(root: Path) -> str:
    """The INI next to the game that keeps Photon offline: some editions' own config (PEAK FitGirl 1.61.b, « PEAK.ini »:
    ``[Photon] OfflineMode=default``, documented in the file as « uses hardcoded true »). '' when none does."""
    try:
        candidates = sorted(path for path in Path(root).glob('*.ini') if path.is_file() and not path.is_symlink())[:16]
    except OSError:
        return ''
    for path in candidates:
        try:
            if path.stat().st_size > 65536: continue
            text = path.read_text(encoding='utf-8-sig', errors='replace')
        except OSError:
            continue
        section = None
        for line in text.splitlines():
            head = re.fullmatch(r'\s*\[([^\]]*)\]\s*', line)
            if head:
                section = head.group(1).strip().casefold()
                continue
            match = re.fullmatch(r'\s*OfflineMode\s*=\s*([^;#]*?)\s*', line, re.I)
            if section == 'photon' and match and match.group(1).casefold() != 'false':
                return path.name
    return ''


def offline_notices(root: Path, photon_server: bool, ini_values: dict | None) -> list[str]:
    """With the local Photon server, an INI that keeps Photon offline and that the handler does not change."""
    if not photon_server: return []
    ini = photon_offline_ini(root)
    if not ini: return []
    for path, sections in (ini_values or {}).items():
        if path.casefold() != ini.casefold(): continue
        for section, keys in sections.items():
            if section.casefold() == 'photon' and any(key.casefold() == 'offlinemode' and str(value).casefold() == 'false'
                                                       for key, value in keys.items()):
                return []
    return [OFFLINE_NOTICE.format(ini=ini)]


def detect(root: Path, exe: Path) -> set[str]:
    """Layers among photon, fusion, playfab, ugs, gdk, photon-chat, ugs-relay, netcode-direct, gamespy."""
    names = {name.casefold() for name in _files(root, exe)}
    has = lambda files: any(name.casefold() in names for name in files)
    layers = _metadata(root, exe)
    if has(PHOTON_FILES) or _ini_photon(root, exe): layers.add('photon')
    if has(FUSION_FILES): layers.add('fusion')
    if has(BOLT_FILES): layers.add('bolt')          # 12/12/2026: Bolt and Quantum apart from Fusion
    if has(QUANTUM_FILES): layers.add('quantum')
    if has(PLAYFAB_FILES): layers.add('playfab')
    if has(UGS_FILES): layers.add('ugs')
    if has(GDK_FILES): layers.add('gdk')
    if has(CHAT_FILES): layers.add('photon-chat')
    if has(UGS_RELAY_FILES): layers.add('ugs-relay')
    if has(NETCODE_FILES) and not has(STEAM_TRANSPORT_FILES): layers.add('netcode-direct')
    if _gamespy(exe): layers.add('gamespy')
    if directplay(exe): layers.add('directplay')  # 12/12/2026
    return layers


def notices(root: Path, exe: Path, photon_server: bool) -> list[str]:
    layers = detect(root, exe)
    order = ['gdk', 'fusion', 'bolt', 'quantum', 'photon', 'photon-chat', 'playfab', 'ugs', 'ugs-relay', 'netcode-direct', 'gamespy']
    # 12/12/2026: with Online-Fix's Custom.dll, Photon goes to the fix's cloud: one notice says so instead of Fusion's.
    relay = bool(layers & {'photon', 'fusion', 'bolt', 'quantum'}) and online_fix_relay(root, exe)
    out = [NOTICES['photon-relay']] if relay else []
    for layer in order:
        if layer not in layers: continue
        if relay and layer in ('fusion', 'bolt', 'quantum', 'photon'): continue
        if layer == 'photon' and (photon_server or layers & {'fusion', 'bolt', 'quantum'}): continue
        if layer == 'bolt' and 'fusion' in layers: continue
        # Chat matters only beside Photon's rooms: alone, it is a leftover of the PUN package.
        if layer == 'photon-chat' and 'photon' not in layers: continue
        out.append(NOTICES[layer])
    return out
