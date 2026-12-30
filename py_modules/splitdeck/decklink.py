"""SplitDeck ↔ DeckLink: what a running session tells DeckLink, and the joins DeckLink asks for.

DeckLink's provider contract (``deck-presence:update``, contract 1): SplitDeck announces its session with
``joinability: 'lan'`` and ``lanInfo`` (this console's private IPv4 address and the port of the game server the session
started). A friend on the same network joins that address; a friend at a distance joins through DeckLink's ``lan-udp``
tunnel, whose end listens on the same port of their console's loopback (127.0.0.1). The friend's DeckLink then asks
SplitDeck (``splitdeck:join``) to start a session that joins that server instead of starting one."""
from __future__ import annotations

import os
import re
import socket
import time

IPV4 = re.compile(r'^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$')


def private_ipv4(value) -> str:
    """The address when it is private or loopback IPv4 (DeckLink's own rule), else ''."""
    text = value.strip() if isinstance(value, str) else ''
    match = IPV4.match(text)
    if not match: return ''
    parts = [int(part) for part in match.groups()]
    if any(part > 255 for part in parts) or any(str(part) != raw for part, raw in zip(parts, match.groups())): return ''
    a, b = parts[0], parts[1]
    return text if a in (10, 127) or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168) else ''


def lan_address(probe=None) -> str:
    """This console's private IPv4 on its local network: the source address of a route to a public address (a UDP
    socket that is never sent anything), else ''."""
    try:
        if probe: return private_ipv4(probe())
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(('192.0.2.1', 9))  # TEST-NET-1: only picks the route, nothing leaves the console
            address = private_ipv4(sock.getsockname()[0])
            return '' if address.startswith('127.') else address
    except OSError:
        return ''


def _alive(pid, proc: str = '/proc') -> bool:
    try: pid = int(pid or 0)
    except (TypeError, ValueError): return False
    if pid <= 0: return False
    try: os.kill(pid, 0)
    except OSError: return False
    # A process that ended but was not waited for (a zombie) still answers signal 0 (24/12/2026).
    try:
        with open(os.path.join(proc, str(pid), 'stat'), encoding='ascii', errors='replace') as stat:
            return stat.read().rsplit(')', 1)[1].split()[0] not in ('Z', 'X')
    except (OSError, IndexError):
        return True


STOPPED_FOR = 60.0


def port_listening(port, protocol: str, root: str = '/proc/net') -> bool:
    """Is something on this machine listening on ``port`` (TCP in LISTEN, or a bound UDP socket)? Read from
    ``/proc/net`` without opening any connection."""
    if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535 or protocol not in ('tcp', 'udp'): return False
    for name in (protocol, protocol + '6'):
        try:
            with open(os.path.join(root, name), encoding='ascii', errors='replace') as table: rows = table.read().splitlines()[1:]
        except OSError: continue
        for row in rows:
            fields = row.split()
            if len(fields) < 4 or ':' not in fields[1]: continue
            try: local = int(fields[1].rsplit(':', 1)[1], 16)
            except ValueError: continue
            if local == port and (protocol == 'udp' or fields[3] == '0A'): return True
    return False


VARIANT = re.compile(r'^(.*\S)\s*\(([^()]*)\)\s*$')


def game_title(name) -> str:
    """The game's own title for a friend: a profile's variant suffix left out (« Hypersomnia (network) » → « Hypersomnia »),
    as the page shows it (src/gameList.ts, splitName)."""
    text = str(name or '').strip()
    match = VARIANT.match(text)
    return match.group(1) if match else text


def split_screen(players: int) -> str:
    """« Écran partagé · 2 joueurs », DeckLink's ``activity.mode`` and the start of every ``joinReason``."""
    return f'Écran partagé · {players} joueur{"s" if players > 1 else ""}'


def game_release(game: dict, libraries) -> dict | None:
    """The installed game's version as DeckLink compares it between friends: its Steam build (``buildid`` of the
    library manifest whose folder holds the game), else None. 30/12/2026: SplitDeck's own version was sent instead."""
    appid, root = game.get('steam_appid'), str(game.get('game_root') or '')
    if type(appid) is not int or appid <= 0 or not root or not game.get('installed'): return None
    for library in libraries or ():
        manifest = os.path.join(str(library), f'appmanifest_{appid}.acf')
        try:
            with open(manifest, encoding='utf-8', errors='replace') as file: text = file.read(65536)
        except OSError:
            continue
        folder = re.search(r'"installdir"\s*"([^"]+)"', text)
        build = re.search(r'"buildid"\s*"(\d{1,12})"', text)
        if not folder or not build: continue
        installed = os.path.join(str(library), 'common', folder.group(1))
        if root != installed and not root.startswith(installed + os.sep): continue
        return {'version': build.group(1), 'source': 'Steam', 'release': ''}
    return None


def activity(session: dict, version: str, address: str = '', alive=_alive, now: float | None = None, listening=None,
             release: dict | None = None) -> dict:
    """The session as DeckLink reads it. ``state``: running, stopped (ended less than a minute ago) or idle.
    ``game`` is the game's own title and ``mode`` « Écran partagé · N joueurs »; ``releaseInfo`` is the game's version
    (``release``, game_release) and is left out when unknown. ``version`` stays SplitDeck's (``providerVersion``)."""
    state = session.get('state') or 'idle'
    running = state in ('starting', 'running') and alive(session.get('runner'))
    if not running:
        # A session ended hours before was still announced « stopped ».
        try: recent = (time.time() if now is None else now) - float(session.get('updated') or 0) < STOPPED_FOR
        except (TypeError, ValueError): recent = False
        ended = state in ('starting', 'running', 'ended') and session.get('game') and recent
        return {'state': 'stopped' if ended else 'idle', 'game': game_title(session.get('game')) if ended else '', 'version': version}
    players = int(session.get('active_players', session.get('players')) or 0)
    # lanInfo.game keeps the profile's full name: a friend's SplitDeck finds the same profile by it (match_handler).
    profile = str(session.get('game') or '')
    mode = split_screen(players)
    guest = session.get('guest_of') if isinstance(session.get('guest_of'), dict) else None
    lan = session.get('lan') if isinstance(session.get('lan'), dict) else None
    out = {'state': 'running', 'game': game_title(profile), 'mode': mode, 'version': version, 'players': players,
           'handler': session.get('handler') or ''}
    if release: out['releaseInfo'] = release
    if guest:
        out.update(joinability='unavailable', joinReason=f'{mode} dans la partie d’un ami')
        return out
    if lan and isinstance(session.get('server_ended'), dict):
        out.update(joinability='unavailable', joinReason=f'{mode} · serveur de la partie arrêté')
        return out
    if session.get('server'):
        server_up = state == 'running' and alive(session.get('server'))
    else:
        # host_args: no separate server, player 1's game hosts. It used to be never announced, since there is
        # no server process to check; it is announced once the game really listens on the port.
        server_up = state == 'running' and bool(lan) and listening is not None and listening(lan.get('port'), lan.get('protocol'))
    if lan and server_up and address:
        out.update(joinability='lan', joinReason=f'{mode} · un ami peut rejoindre',
                   lanInfo={'address': address, 'port': int(lan['port']), 'protocol': lan['protocol'],
                            'store_appid': int(lan.get('steam_appid') or 0), 'game': profile})
    elif lan and server_up:
        out.update(joinability='unavailable', joinReason=f'{mode} · aucune adresse réseau local')
    elif lan:
        out.update(joinability='unavailable', joinReason=f'{mode} · serveur en démarrage')
    else:
        out.update(joinability='unavailable', joinReason=f'{mode} · jonction distante non configurée pour cette session')
    return out


def read_join(lan) -> dict:
    """A join request's target (DeckLink's ``lanInfo``), checked again here; ValueError with the reason."""
    if not isinstance(lan, dict): raise ValueError('Partie à rejoindre invalide')
    address = private_ipv4(lan.get('address'))
    port, protocol, store = lan.get('port'), lan.get('protocol'), lan.get('store_appid') or 0
    if not address: raise ValueError('Adresse de la partie refusée (réseau local ou tunnel vers un ami seulement)')
    if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535: raise ValueError('Port de la partie invalide')
    if protocol not in ('udp', 'tcp'): raise ValueError('Protocole de la partie invalide')
    if not isinstance(store, int) or isinstance(store, bool) or not 0 <= store <= 0xffffffff: store = 0
    return {'address': address, 'port': port, 'protocol': protocol, 'store_appid': store, 'game': str(lan.get('game') or '')[:120]}


def match_handler(games: list[dict], target: dict) -> dict:
    """Resolve identity, endpoint and mode without depending on catalogue order."""
    usable = [game for game in games if not game.get('error') and game.get('join')]
    name = target['game'].casefold()
    if target['store_appid']:
        found = [game for game in usable if game.get('steam_appid') == target['store_appid']]
    else:
        found = [game for game in usable if name and game.get('name', '').casefold() == name]
    if not found: raise ValueError(f"Aucun profil de jeu sur cette console pour {target['game'] or '?'}")
    # A mode's exact name takes precedence over another mode sharing the same app id.
    named = [game for game in found if name and game.get('name', '').casefold() == name]
    if named: found = named
    found = [game for game in found if game['join']['port'] == target['port']
             and game['join']['protocol'] == target['protocol']]
    if not found:
        raise ValueError('Le serveur de votre ami ne correspond pas au handler de cette console')
    installed = [game for game in found if game.get('installed')]
    if not installed: raise ValueError(f"{target['game'] or found[0]['name']} n’est pas installé sur cette console")
    if len(installed) != 1:
        raise ValueError('Plusieurs handlers correspondent à cette partie ; le mode de jeu doit être précisé')
    return installed[0]
