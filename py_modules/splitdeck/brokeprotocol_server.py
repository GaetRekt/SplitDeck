"""BROKE PROTOCOL dedicated server for two local clients, under the session's Proton.

The game has a single executable: ``BrokeProtocol.exe -batchmode`` is the server (the edition's ``Server.bat``). It reads
``settings.json`` and its other text files next to the executable (``Paths.AbsolutePath``: the parent of
``Application.dataPath``), so the server runs from a private mirror of the game folder: links to the game's directories
and large files, copies of its text files, and a ``settings.json`` written for the session. The game folder is never
written. Accounts, the map cache and the Unity log live in this server's own Proton prefix.

The client has no command-line connect option: each player joins with Play Online > Direct, 127.0.0.1, port 5557.
"""
from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import pwd
import shutil
import signal
import socket
import subprocess
import sys
import threading

if __package__:
    from .tinkertown_server import start_display, stop_process
else:
    from tinkertown_server import start_display, stop_process

EXECUTABLE = 'BrokeProtocol.exe'
GAME_PORT = 5557  # UDP, ENet
HTTP_PORT = 5559  # TCP; the game's default 8080 is often taken
STEAM_APPID = '696370'
# Text files the server reads or rewrites (groups.json): copied once, so its changes never reach the game folder.
COPIED_SUFFIXES = ('.json', '.txt', '.default')
# Never mirrored: the edition's Steam loader (the server needs no Steam), files this helper writes, earlier server output.
# Everyone on this private server may find the other players again (spawns are random across the city):
# teleport to, summon and spectate, nothing that bans, kicks or stops the server.
REGROUP_GROUP = {'Type': 'AccountID', 'Name': 'SplitDeck', 'Tag': '', 'Permissions': ['bp.teleport', 'bp.summon',
                 'bp.spectate'], 'CustomData': {'Data': {}}, 'Members': ['*'], 'Inherits': ['Default']}
SKIPPED = {'settings.json', 'server.log', 'server.tmp', 'winmm.dll', 'onlinefix64.dll', 'onlinefix.ini', 'onlinefix.url',
           'steamoverlay64.dll', 'dlllist.txt', 'server.bat'}


def game_folder(root: Path) -> Path:
    """The folder holding BrokeProtocol.exe: the game root itself or one folder below it (GameDeck editions)."""
    if (root / EXECUTABLE).is_file():
        return root
    found = sorted(path.parent for path in root.glob(f'*/{EXECUTABLE}') if path.is_file())
    if len(found) != 1:
        raise ValueError(f'{EXECUTABLE} not found in the game folder')
    return found[0]


def strip_comments(text: str) -> str:
    """JSON with // and /* */ comments and trailing commas (Newtonsoft's reader) as strict JSON. Strings are kept whole."""
    out, i, size = [], 0, len(text)
    while i < size:
        char = text[i]
        if char == '"':
            end = i + 1
            while end < size and text[end] != '"':
                end += 2 if text[end] == '\\' else 1
            out.append(text[i:end + 1])
            i = end + 1
        elif text.startswith('//', i):
            end = text.find('\n', i)
            i = size if end < 0 else end
        elif text.startswith('/*', i):
            end = text.find('*/', i + 2)
            i = size if end < 0 else end + 2
        elif char in '}]':
            # A trailing comma before a closing bracket.
            j = len(out) - 1
            while j >= 0 and not out[j].strip():
                j -= 1
            if j >= 0 and out[j].rstrip().endswith(','):
                out[j] = out[j].rstrip()[:-1]
            out.append(char)
            i += 1
        else:
            out.append(char)
            i += 1
    return ''.join(out)


def settings(folder: Path) -> dict:
    """The edition's settings (or its .default copy) with a private name, fixed ports and no whitelist."""
    for name in ('settings.json', 'settings.json.default'):
        try:
            values = json.loads(strip_comments((folder / name).read_text(encoding='utf-8-sig')))
        except (OSError, ValueError):
            continue
        if isinstance(values, dict):
            break
    else:
        raise ValueError('BROKE PROTOCOL settings.json is missing or unreadable')
    values.update(serverName='SplitDeck', port=GAME_PORT, hostName='', whitelist=False, cef=False)
    http = values.get('http') if isinstance(values.get('http'), dict) else {}
    values['http'] = {**http, 'port': HTTP_PORT}
    announcements = values.get('announcements') if isinstance(values.get('announcements'), dict) else {}
    values['announcements'] = {**announcements, 'enabled': False}
    database = values.get('database') if isinstance(values.get('database'), dict) else {}
    values['database'] = {**database, 'path': None}  # the server prefix's users.db, never a path of the edition
    return values


def add_regroup_group(groups: Path) -> bool:
    """Add the SplitDeck group (every account may teleport to or summon another) to the server's groups.json."""
    try:
        values = json.loads(strip_comments(groups.read_text(encoding='utf-8-sig')))
    except (OSError, ValueError):
        return False
    if not isinstance(values, list) or not any(isinstance(item, dict) and item.get('Name') == 'Default'
                                               for item in values):
        return False
    values = [item for item in values if not (isinstance(item, dict) and item.get('Name') == REGROUP_GROUP['Name'])]
    values.append(REGROUP_GROUP)
    groups.write_text(json.dumps(values, indent=2) + '\n', encoding='utf-8')
    return True


def mirror(folder: Path, target: Path) -> Path:
    """Private server folder: links to the game's directories and files, copies of the executable and text files."""
    target.mkdir(parents=True, exist_ok=True)
    for entry in target.iterdir():
        if entry.is_symlink():  # links only; copies the server may have changed stay
            entry.unlink()
    for source in sorted(folder.iterdir()):
        name = source.name.lower()
        destination = target / source.name
        if name in SKIPPED:
            continue
        if name == EXECUTABLE.lower():
            # A real file: Unity derives the data folder, hence every server path, from the executable's own path.
            if not destination.is_file() or destination.stat().st_size != source.stat().st_size \
                    or destination.stat().st_mtime != source.stat().st_mtime:
                shutil.copy2(source, destination)
        elif source.is_file() and name.endswith(COPIED_SUFFIXES):
            if not destination.exists():
                shutil.copy2(source, destination)
        elif not destination.exists():
            destination.symlink_to(source)
    (target / 'settings.json').write_text(json.dumps(settings(folder), indent=2) + '\n', encoding='utf-8')
    add_regroup_group(target / 'groups.json')
    return target


def command(server: Path, proton: Path) -> list[str]:
    if not (server / EXECUTABLE).is_file() or not (proton / 'proton').is_file():
        raise ValueError('BROKE PROTOCOL server folder or selected Proton is missing')
    return [sys.executable, str(proton / 'proton'), 'run', str(server / EXECUTABLE),
            '-batchmode', '-nographics', '-logfile', 'Server.log']


def check_ports():
    """Refuse ports already taken by another application, before Proton starts."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(('0.0.0.0', GAME_PORT))
    with socket.socket() as probe:
        probe.bind(('0.0.0.0', HTTP_PORT))


def lan_address() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(('192.0.2.1', 9))  # Route lookup only; no packet sent.
            return probe.getsockname()[0]
        except OSError:
            return ''


def run(root: Path, home: Path, proton: Path) -> int:
    home.mkdir(parents=True, exist_ok=True)
    with (home / '.server.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check_ports()
        server_dir = mirror(game_folder(root), home / 'game')
        args = command(server_dir, proton)
        prefix = home / 'proton'
        prefix.mkdir(exist_ok=True)
        steam = Path(pwd.getpwuid(os.getuid()).pw_dir) / '.steam/root'
        if not steam.is_dir():
            raise ValueError('Steam client installation is missing')
        stopped = threading.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: stopped.set())
        display = server = None
        env = dict(os.environ, STEAM_COMPAT_DATA_PATH=str(prefix), STEAM_COMPAT_CLIENT_INSTALL_PATH=str(steam),
                   SteamAppId=STEAM_APPID, SteamGameId=STEAM_APPID, PROTON_USE_XALIA='0',
                   WINEDLLOVERRIDES='winmm=b;onlinefix64=d')
        try:
            display, env['DISPLAY'] = start_display()
            server = subprocess.Popen(args, cwd=str(server_dir), env=env)
            address = lan_address()
            print(f'BROKE PROTOCOL: server on UDP {GAME_PORT}; players use Play Online > Direct, 127.0.0.1 port {GAME_PORT}'
                  + (f' (or {address})' if address and not address.startswith('127.') else ''), flush=True)
            while server.poll() is None and not stopped.wait(.2):
                pass
            return server.returncode if server.returncode is not None else 0
        finally:
            stop_process(server)
            # Only this helper's isolated prefix, never the Steam/client prefixes.
            wineserver = proton / 'files/bin/wineserver'
            try:
                if wineserver.is_file():
                    subprocess.run([str(wineserver), '-k'], env=dict(env, WINEPREFIX=str(prefix / 'pfx')),
                                   timeout=5, check=False)
            finally:
                stop_process(display)


if __name__ == '__main__':
    if len(sys.argv) != 4:
        raise SystemExit('Expected game directory, private server directory and selected Proton directory')
    raise SystemExit(run(*(Path(value).resolve() for value in sys.argv[1:])))
