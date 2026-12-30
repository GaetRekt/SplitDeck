"""Luxon Server (BSD-3-Clause, github.com/niansa/LuxonServer): a free Photon Realtime / LoadBalancing server
(NameServer, Master, Game) for games whose multiplayer goes through Photon's cloud (PUN 2, Realtime).

Such games failed with SplitDeck: Photon's custom authentication asks Steam to check a ticket the per-player Steam
emulator cannot produce (Easy Red 2: « CustomAuthenticationFailed »), and the Online-Fix editions share one Photon
account that is often full (« MaxCcuReached »). With ``splitdeck_photon_server``, SplitDeck downloads the pinned
Luxon release from upstream (nothing is bundled), checks its fingerprint, starts it for the session on this console's
loopback, and gives each player's sandbox a hosts file that sends Photon's name server to it. The game is not
modified; the console's own /etc/hosts is not touched.

Each session writes its own configuration in its data folder and starts Luxon there (9 December 2026): the address
it advertises is the one the players reach (the loopback, or the gateway of their own networks with
``splitdeck_isolated_network``), and the room footprint limits meant for a public server are lifted (Luxon closes a
room whose cached events and properties pass 750 kB, « Room closed because of exceeding footprint limits »).

First verified: Easy Red 2 (Unity IL2CPP, PUN 2). The guest found the host's match in
the server list, joined it, and the faction counters and the « Join Lea » spawn entry were shared."""
from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import threading
from pathlib import Path

try:
    from . import hosts, tls
except ImportError:  # loaded as a plain module by the runner
    import hosts
    import tls

RELEASE = 'v1.6.1'
UPSTREAM = 'https://github.com/niansa/LuxonServer'
ASSET = 'luxon_server.musl-static.release.linux-x86_64'
ASSET_SHA256 = 'e8c68dce50cdd6c6054a176d8ff5cdba5f25d136f5738b4855ad809605a8acf2'
ASSET_MAX_BYTES = 32 << 20
BINARY = 'luxon_server'
# Photon's public name servers; clients look one of them up first and are sent on from there.
NAME_SERVERS = ('ns.photonengine.io', 'ns.exitgames.com')
ADDRESS = '127.0.0.1'
# NameServer, Master and Game servers, each on the two port sets Photon clients use (UDP, ENet).
PORTS = {'NameServer': (5058, 27000), 'MasterServer': (5055, 27001), 'GameServer': (5056, 27002)}
HOSTS_NAME = hosts.FILE
SESSION_DIR = 'photon-server'
_LOCK = threading.Lock()


def root(home: Path) -> Path:
    return Path(home) / '.local/share/splitdeck/photon-server' / RELEASE


def binary(home: Path) -> Path:
    return root(home) / BINARY


def status(home: Path) -> dict:
    installed = binary(home).is_file() and (root(home) / 'config.yml').is_file()
    return {'installed': installed, 'release': RELEASE, 'upstream': UPSTREAM, 'license': 'BSD-3-Clause',
            'path': str(binary(home)) if installed else ''}


def parse(value) -> bool:
    if value is None: return False
    if type(value) is not bool: raise ValueError('splitdeck_photon_server doit être un booléen')
    return value


def config_text(address: str = ADDRESS) -> str:
    """Every server listens on all interfaces and tells clients to come back on ``address``. Only keys Luxon 1.6.1
    knows: it stops on any other top-level key. A room's footprint is not limited (0): one console, its own players."""
    lines = [f'# Written by SplitDeck for one console: the players reach it on {address}.', 'Servers:']
    for role, ports in PORTS.items():
        lines.append(f'  {role}:')
        for port in ports:
            lines += [f'    - port: {port}', f'      external_address: {address}:{port}']
    lines += ['', 'EnableIPv6: false', 'NoBanner: true', 'MaxConnections: 20', 'MaxGamePeers: 0', 'TickTimeBudget: 2000',
              'MaxRoomFootprintBytes: 0', 'MaxRoomFootprintComplexity: 0', '', 'HTTP:', '  enabled: false', '']
    return '\n'.join(lines)


def install(home: Path, opener=None) -> dict:
    if not _LOCK.acquire(blocking=False):
        return {'ok': False, 'error': 'Installation du serveur Photon local déjà en cours'}
    try:
        return _install(Path(home), opener)
    finally:
        _LOCK.release()


def _install(home: Path, opener=None) -> dict:
    if status(home)['installed']: return {'ok': True, 'already': True, **status(home)}
    opener = opener or tls.urlopen
    final = root(home)
    final.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.install-', dir=final.parent))
    try:
        data = bytearray()
        with opener(f'{UPSTREAM}/releases/download/{RELEASE}/{ASSET}', timeout=120) as response:
            while True:
                chunk = response.read(1 << 16)
                if not chunk: break
                data += chunk
                if len(data) > ASSET_MAX_BYTES: raise ValueError('Téléchargement plus gros qu’annoncé')
        if hashlib.sha256(data).hexdigest() != ASSET_SHA256: raise ValueError(f'Empreinte inattendue pour {ASSET}')
        files = stage / 'files'
        files.mkdir()
        (files / BINARY).write_bytes(bytes(data))
        os.chmod(files / BINARY, 0o755)
        (files / 'config.yml').write_text(config_text(), encoding='utf-8')
        (files / 'SOURCE.txt').write_text(f'Luxon Server {RELEASE}\n{UPSTREAM}\nBSD-3-Clause — sources: {UPSTREAM}\n'
                                          f'{ASSET} sha256 {ASSET_SHA256}\n', encoding='utf-8')
        if final.exists(): shutil.rmtree(final)
        os.replace(files, final)
        return {'ok': True, **status(home)}
    except (OSError, ValueError) as error:
        return {'ok': False, 'error': f'Installation du serveur Photon local impossible : {str(error)[:160]}'}
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def hosts_text(system_hosts: Path = Path('/etc/hosts'), address: str = ADDRESS) -> str:
    """The console's hosts file without any earlier Photon line, then Photon's name servers on ``address``."""
    return hosts.render([(address, list(NAME_SERVERS))], system_hosts, 'SplitDeck: Photon local (Luxon)')


def session_folder(data_dir: Path) -> Path:
    return Path(data_dir) / SESSION_DIR


def write_session_config(data_dir: Path, address: str = ADDRESS) -> Path:
    """The session's ``config.yml`` (Luxon reads it from its working folder); that folder is returned."""
    folder = session_folder(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    temporary = folder / 'config.yml.tmp'
    temporary.write_text(config_text(address), encoding='utf-8')
    os.replace(temporary, folder / 'config.yml')
    return folder


def server_command(home: Path) -> list[str]:
    if not status(home)['installed']: raise ValueError('Serveur Photon local non installé')
    return [str(binary(home))]
