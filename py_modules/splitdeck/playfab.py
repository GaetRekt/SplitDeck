"""A local stand-in for PlayFab's client API, inside the players' own network (``splitdeck_playfab``, 13 December 2026).

Some multiplayer games sign in to the publisher's PlayFab title before they reach their game servers: Shotgun Farmers
(PlayFab, then Photon with a PlayFab token), Raft, Aragami 2. With the emulated Steam client, that sign-in fails (no
real Steam ticket) or never leaves the console (an edition that renamed ``playfabapi.com``: Shotgun Farmers 1.6.10.2,
« Could not resolve host: 77ee.playfacapi.com »), and the game stays on « Connecting… ».

With ``splitdeck_isolated_network``, the session's router namespace (netiso.py) takes one more address,
``10.77.0.4``, and serves there:

- a DNS on port 53: the PlayFab domains (``*.playfabapi.com`` and the edition's variant, if any) answer 10.77.0.4,
  every other name is relayed to slirp4netns's resolver;
- HTTPS on port 443 with a certificate signed by an authority of this console's own, which only the players' sandboxes
  trust (a certificate bundle mounted read-only over the system's);
- answers that let a game go on: a session per player, a Photon token, empty player data, and the title data the
  handler gives (``"title_data"``, 13 December 2026: Storm Chasers 0.8.0 reads four keys of it before its online menu
  opens), empty when it gives none.

Nothing of the publisher's service is used or reached, and no anti-cheat is involved: these games are joined through
the local Photon server (photon.py). The routes asked for are written to ``playfab.log`` (path only, never a ticket)."""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import shutil
import socket
import ssl
import struct
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ADDRESS_HOST = 4                   # 2 is slirp4netns's gateway, 3 its DNS, 11 and above the players
DOMAINS = ('playfabapi.com',)
# An edition can rename the domain (Shotgun Farmers: « playfacapi.com »): any « playfa?api.com » found in the game.
DOMAIN_PATTERN = re.compile(rb'playfa[a-z]api\.com')
MAX_DOMAINS = 4
# Title data a handler can give (13/12/2026): string values, as PlayFab's GetTitleData returns them.
MAX_TITLE_KEYS, MAX_TITLE_KEY, MAX_TITLE_VALUE = 64, 100, 8 << 10
CA_DIR = '.local/share/splitdeck/playfab-ca'
CA_DAYS, LEAF_DAYS = 3650, 825
LOG = 'playfab.log'
SYSTEM_BUNDLES = ('/etc/ssl/certs/ca-certificates.crt', '/etc/pki/tls/certs/ca-bundle.crt', '/etc/ssl/ca-bundle.pem',
                  '/etc/ssl/cert.pem')
# One literal: the panel's translation table (src/i18n.ts) is checked against the backend's text.
NOTICE = 'PlayFab local : connexion PlayFab des joueurs servie par cette console dans leur réseau (aucun service de l’éditeur) ; le multijoueur passe par le serveur Photon local'
OPENSSL_MISSING = 'PlayFab local : openssl introuvable sur la console, certificat impossible à créer'
REASON = ('PlayFab de l’éditeur (connexion par ticket Steam) : variante @playfab, PlayFab local dans le réseau des joueurs '
          'avec le serveur Photon local (Shotgun Farmers, Raft, Aragami 2)')


# --- Handler key and detection ----------------------------------------------------------------------------------------

def _domain(value) -> str:
    if not isinstance(value, str): raise ValueError('splitdeck_playfab : domaine attendu')
    name = value.strip().rstrip('.').casefold()
    labels = name.split('.')
    if len(labels) < 2 or not all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in labels):
        raise ValueError(f'splitdeck_playfab : domaine invalide ({str(value)[:60]})')
    return name


def _title_data(value) -> dict:
    """The handler's ``title_data``: at most MAX_TITLE_KEYS string keys and string values (PlayFab stores strings)."""
    if not isinstance(value, dict) or len(value) > MAX_TITLE_KEYS:
        raise ValueError(f'splitdeck_playfab : title_data attendu en objet de {MAX_TITLE_KEYS} clés au plus')
    out = {}
    for key, text in value.items():
        if not isinstance(key, str) or not key.strip() or len(key) > MAX_TITLE_KEY:
            raise ValueError(f'splitdeck_playfab : clé de title_data invalide ({str(key)[:60]})')
        if not isinstance(text, str) or len(text.encode('utf-8')) > MAX_TITLE_VALUE:
            raise ValueError(f'splitdeck_playfab : valeur de title_data attendue en texte de {MAX_TITLE_VALUE} octets '
                             f'au plus ({key[:60]})')
        out[key] = text
    return out


MAX_SCRIPTS = 32
MAX_SCRIPT_BYTES = 8192


def _cloudscript(value) -> dict:
    """The handler's ``cloudscript``: a CloudScript function name -> the JSON object returned as its ``FunctionResult``
    (25/12/2026, Dungeon Defenders: Going Rogue reads « CanLogIn » and « Ticket » before letting a player online)."""
    if not isinstance(value, dict) or len(value) > MAX_SCRIPTS:
        raise ValueError(f'splitdeck_playfab : cloudscript attendu en objet de {MAX_SCRIPTS} fonctions au plus')
    out = {}
    for name, result in value.items():
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', name):
            raise ValueError(f'splitdeck_playfab : nom de fonction cloudscript invalide ({str(name)[:60]})')
        if not isinstance(result, dict) or len(json.dumps(result).encode('utf-8')) > MAX_SCRIPT_BYTES:
            raise ValueError(f'splitdeck_playfab : résultat cloudscript attendu en objet de {MAX_SCRIPT_BYTES} octets au plus '
                             f'({name})')
        out[name] = result
    return out


def parse(value) -> dict | None:
    """``true`` or ``{"domains": [...], "title_data": {...}}`` (PlayFab's own domain always included); None when absent
    or false. ``title_data`` appears in the result only when the handler gives it."""
    if value is None or value is False: return None
    if value is True: return {'domains': list(DOMAINS)}
    if not isinstance(value, dict) or set(value) - {'domains', 'title_data', 'cloudscript'}:
        raise ValueError('splitdeck_playfab : true ou {"domains": [...], "title_data": {...}, "cloudscript": {...}} attendu')
    extra = value.get('domains') or []
    if not isinstance(extra, list) or len(extra) > MAX_DOMAINS:
        raise ValueError(f'splitdeck_playfab : liste de {MAX_DOMAINS} domaines au plus attendue')
    domains = list(DOMAINS)
    for item in extra:
        name = _domain(item)
        if name not in domains: domains.append(name)
    out = {'domains': domains}
    if 'title_data' in value: out['title_data'] = _title_data(value['title_data'])
    if 'cloudscript' in value: out['cloudscript'] = _cloudscript(value['cloudscript'])
    return out


def domains_in(data: bytes) -> list[str]:
    """PlayFab domains named in a game file, PlayFab's own first."""
    # 13/12/2026 (Storm Chasers 0.8.0): a .NET assembly keeps its string literals in UTF-16 (« p\0l\0a\0y\0… »).
    narrow = bytes(data).replace(b'\0', b'') if b'.\0c\0o\0m\0' in data else b''
    found = sorted({match.decode() for source in (data, narrow) for match in DOMAIN_PATTERN.findall(source)})
    return [*[d for d in DOMAINS if d in found], *[d for d in found if d not in DOMAINS]]


# --- Certificates ------------------------------------------------------------------------------------------------------

def _openssl() -> str:
    found = shutil.which('openssl')
    if not found: raise ValueError(OPENSSL_MISSING)
    return found


def _run(args: list[str]):
    done = subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=60)
    if done.returncode != 0:
        raise ValueError('PlayFab local : certificat impossible à créer (' + done.stderr.decode(errors='replace')[-160:] + ')')


def authority(home: Path) -> tuple[Path, Path]:
    """This console's authority (created once, kept): (certificate, key). Its key never leaves the console."""
    folder = Path(home) / CA_DIR
    cert, key = folder / 'ca.crt', folder / 'ca.key'
    if cert.is_file() and key.is_file(): return cert, key
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    tool = _openssl()
    _run([tool, 'req', '-x509', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:prime256v1', '-nodes', '-keyout', str(key),
          '-out', str(cert), '-days', str(CA_DAYS), '-subj', '/CN=SplitDeck local PlayFab authority',
          '-addext', 'basicConstraints=critical,CA:TRUE', '-addext', 'keyUsage=critical,keyCertSign,cRLSign'])
    os.chmod(key, 0o600)
    return cert, key


def leaf(folder: Path, home: Path, domains: list[str]) -> tuple[Path, Path]:
    """A certificate for the session's PlayFab domains (each and its wildcard), signed by the authority."""
    ca_cert, ca_key = authority(home)
    folder.mkdir(parents=True, exist_ok=True)
    key, request, cert, extensions = (folder / name for name in ('playfab.key', 'playfab.csr', 'playfab.crt', 'playfab.ext'))
    names = ','.join(f'DNS:{name}' for domain in domains for name in (domain, f'*.{domain}'))
    extensions.write_text(f'subjectAltName={names}\nbasicConstraints=CA:FALSE\nextendedKeyUsage=serverAuth\n'
                          'keyUsage=digitalSignature\n', encoding='utf-8')
    tool = _openssl()
    _run([tool, 'req', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:prime256v1', '-nodes', '-keyout', str(key),
          '-out', str(request), '-subj', f'/CN={domains[0]}'])
    _run([tool, 'x509', '-req', '-in', str(request), '-CA', str(ca_cert), '-CAkey', str(ca_key), '-CAcreateserial',
          '-out', str(cert), '-days', str(LEAF_DAYS), '-extfile', str(extensions)])
    os.chmod(key, 0o600)
    return cert, key


def system_bundle(candidates=None) -> str:
    return next((path for path in (SYSTEM_BUNDLES if candidates is None else candidates) if os.path.isfile(path)), '')


def write_bundle(folder: Path, home: Path, system: str) -> Path:
    """The console's authorities plus this one, mounted over the system bundle in each sandbox."""
    ca_cert, _ = authority(home)
    target = folder / 'ca-bundle.crt'
    text = (Path(system).read_text(encoding='utf-8', errors='replace') if system else '').rstrip('\n')
    target.write_text((text + '\n' if text else '') + ca_cert.read_text(encoding='utf-8'), encoding='utf-8')
    return target


def session(network: dict, home: Path, players: list[str], settings: dict, system: str | None = None) -> dict:
    """The plan's ``network['playfab']``: address, files and the players' names by address."""
    subnet = ipaddress.IPv4Network(network['subnet'])
    address = str(subnet.network_address + ADDRESS_HOST)
    folder = Path(network['dir']) / 'playfab'
    cert, key = leaf(folder, home, settings['domains'])
    system = system_bundle() if system is None else system
    bundle = write_bundle(folder, home, system)
    return {'address': address, 'domains': settings['domains'], 'title_data': dict(settings.get('title_data') or {}),
            'cloudscript': dict(settings.get('cloudscript') or {}), 'cert': str(cert), 'key': str(key),
            'bundle': str(bundle), 'system_bundle': os.path.realpath(system) if system else '',
            'upstream_dns': network['dns'], 'log': str(Path(network['dir']).parent / LOG),
            'names': {row: name for row, name in zip(network['players'], players)}}


def mounts(config: dict) -> list[tuple[str, str]]:
    """Read-only in each sandbox: the bundle with this console's authority, over the system's (its real path: on SteamOS
    and Arch the usual name is a link)."""
    return [(config['bundle'], config['system_bundle'])] if config.get('system_bundle') else []


# --- Answers -----------------------------------------------------------------------------------------------------------

def player_id(name: str) -> str:
    return hashlib.sha256(('splitdeck-playfab:' + (name or 'Player')).encode()).hexdigest()[:16].upper()


def _now() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')


def _selected(data: dict, keys) -> dict:
    """``data`` restricted to the requested ``keys`` when the request names some (PlayFab's ``Keys``), else all of it."""
    if not isinstance(keys, list) or not keys: return dict(data)
    return {key: data[key] for key in keys if isinstance(key, str) and key in data}


def answer(path: str, body: dict, name: str, title_data: dict | None = None, cloudscript: dict | None = None) -> dict:
    """The ``data`` of PlayFab's reply to ``path`` (``/Client/LoginWithSteam``…) for the player ``name``;
    ``title_data`` is the handler's (empty by default)."""
    route = path.split('?', 1)[0].rstrip('/').rsplit('/', 1)[-1]
    title_data = title_data or {}
    pid = player_id(name)
    entity = {'Id': pid, 'Type': 'title_player_account', 'TypeString': 'title_player_account'}
    token = {'EntityToken': f'splitdeck-{pid}', 'TokenExpiration': '2099-01-01T00:00:00.000Z', 'Entity': entity}
    profile = {'PlayerId': pid, 'DisplayName': name, 'TitleId': '', 'PublisherId': ''}
    parameters = body.get('InfoRequestParameters') if isinstance(body.get('InfoRequestParameters'), dict) else {}
    # 25/12/2026 (Dungeon Defenders: Going Rogue, UE4 PlayFab SDK): the login handler reads AccountInfo.PrivateInfo
    # without checking it is there (null read at 0x10); a linked Steam account and the title account fill the usual shape.
    created = '2020-01-01T00:00:00.000Z'
    account = {'PlayFabId': pid, 'Created': created, 'Username': name, 'PrivateInfo': {'Email': ''},
               'SteamInfo': {'SteamId': str(body.get('SteamId') or pid), 'SteamName': name, 'SteamCountry': 'US',
                             'SteamCurrency': 'USD', 'SteamActivationStatus': 'ActivatedSteam'},
               'TitleInfo': {'DisplayName': name, 'Created': created, 'FirstLogin': created, 'LastLogin': _now(),
                             'isBanned': False, 'TitlePlayerAccount': {'Id': pid, 'Type': 'title_player_account'}}}
    payload = {'AccountInfo': account, 'PlayerProfile': profile,
               'UserData': {}, 'UserReadOnlyData': {}, 'TitleData': _selected(title_data, parameters.get('TitleDataKeys')),
               'PlayerStatistics': [], 'UserInventory': [],
               'UserVirtualCurrency': {}, 'UserDataVersion': 0}
    if route == 'GetPlayerCombinedInfo': return {'PlayFabId': pid, 'InfoResultPayload': payload}
    if route.startswith('LoginWith'):
        return {'SessionTicket': f'{pid}-splitdeck', 'PlayFabId': pid, 'NewlyCreated': False,
                'SettingsForUser': {'NeedsAttribution': False, 'GatherDeviceInfo': False, 'GatherFocusInfo': False},
                'LastLoginTime': _now(), 'EntityToken': token,
                'InfoResultPayload': payload}
    if route == 'GetEntityToken': return token
    if route == 'GetPhotonAuthenticationToken': return {'PhotonCustomAuthenticationToken': f'splitdeck-{pid}'}
    if route == 'GetTime': return {'Time': _now()}
    if route == 'GetTitleData': return {'Data': _selected(title_data, body.get('Keys')), 'DataVersion': 0}
    if route in ('GetUserData', 'GetUserReadOnlyData', 'GetUserPublisherData', 'GetPublisherData',
                 'GetTitleInternalData', 'GetUserInternalData'):
        return {'Data': {}, 'DataVersion': 0}
    if route == 'GetTitleNews': return {'News': []}
    if route == 'GetPlayerStatistics': return {'Statistics': []}
    if route.startswith('GetLeaderboard'): return {'Leaderboard': [], 'Version': 0}
    if route == 'GetUserInventory': return {'Inventory': [], 'VirtualCurrency': {}, 'VirtualCurrencyRechargeTimes': {}}
    if route in ('GetCatalogItems', 'GetStoreItems'): return {'Catalog': [], 'Store': []}
    if route == 'GetPlayerProfile': return {'PlayerProfile': profile}
    if route == 'GetAccountInfo': return {'AccountInfo': account}
    if route == 'UpdateUserTitleDisplayName': return {'DisplayName': str(body.get('DisplayName') or name)}
    if route == 'GetFriendsList': return {'Friends': []}
    if route in ('ExecuteCloudScript', 'ExecuteFunction'):
        # 13/12/2026 (Clone Drone 1.12.1.7): a script result without « FunctionResult » stopped the login chain; an
        # empty result object lets a game read its own defaults (missing fields, false flags).
        result = (cloudscript or {}).get(str(body.get('FunctionName') or ''), {})
        return {'FunctionName': str(body.get('FunctionName') or ''), 'FunctionResult': json.loads(json.dumps(result)), 'Logs': [],
                'ExecutionTimeSeconds': 0, 'MemoryConsumedBytes': 0, 'APIRequestsIssued': 0, 'HttpRequestsIssued': 0}
    return {}


# --- Servers (run by netiso.py in the session's router namespace) -------------------------------------------------------

# 25/12/2026: one line per request, every session appending to the same file: past this size it becomes « .1 ».
LOG_LIMIT = 1 << 20


def _log(config: dict, line: str):
    try:
        try:
            if os.path.getsize(config['log']) > LOG_LIMIT: os.replace(config['log'], config['log'] + '.1')
        except FileNotFoundError:
            pass
        with open(config['log'], 'a', encoding='utf-8') as out:
            out.write(time.strftime('%H:%M:%S ') + line + '\n')
    except OSError:
        pass


def handle_http(config: dict, method: str, path: str, raw: bytes, client: str) -> tuple[int, bytes]:
    name = (config.get('names') or {}).get(client, 'Player')
    try:
        body = json.loads(raw.decode('utf-8')) if raw else {}
        if not isinstance(body, dict): body = {}
    except (ValueError, UnicodeDecodeError):
        body = {}
    data = answer(path, body, name, config.get('title_data'), config.get('cloudscript'))
    # 24/12/2026 (You Suck at Parking 1.11.12): the match start polled ExecuteFunction thousands of times; the script's
    # name tells which answer a game waits for. Only the name is written, never its arguments.
    function = body.get('FunctionName') if isinstance(body.get('FunctionName'), str) else ''
    function = re.sub(r'[^A-Za-z0-9_.-]', '', function)[:64]
    _log(config, f'{client} {method} {path.split("?", 1)[0][:120]}' + (f' {function}' if function else ''))
    return 200, json.dumps({'code': 200, 'status': 'OK', 'data': data}).encode()


HTTP_TIMEOUT = 30


def _http_server(config: dict):
    import gzip
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'
        # 25/12/2026: the TLS handshake runs here, in this connection's own thread and bounded (below), not in the
        # server's accept loop, where one client that never sent its hello held every other player.
        timeout = HTTP_TIMEOUT

        def _reply(self):
            length = int(self.headers.get('Content-Length') or 0)
            raw = self.rfile.read(min(length, 1 << 20)) if length else b''
            if (self.headers.get('Content-Encoding') or '').lower() == 'gzip':
                try: raw = gzip.decompress(raw)
                except OSError: raw = b''
            status, payload = handle_http(config, self.command, self.path, raw, self.client_address[0])
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        do_POST = do_GET = do_PUT = _reply

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer((config['address'], int(config.get('https_port', 443))), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(config['cert'], config['key'])
    server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    return server


def _matches(name: str, domains: list[str]) -> bool:
    name = name.rstrip('.').casefold()
    return any(name == domain or name.endswith('.' + domain) for domain in domains)


def dns_question(packet: bytes) -> tuple[str, int, int]:
    """(name, type, end offset of the question) of a standard query; ValueError otherwise."""
    if len(packet) < 12 or struct.unpack('>H', packet[4:6])[0] != 1: raise ValueError('question')
    labels, offset = [], 12
    while True:
        if offset >= len(packet): raise ValueError('name')
        size = packet[offset]
        offset += 1
        if size == 0: break
        if size & 0xC0 or offset + size > len(packet): raise ValueError('name')
        labels.append(packet[offset:offset + size].decode('ascii', errors='replace'))
        offset += size
    if offset + 4 > len(packet): raise ValueError('question')
    qtype = struct.unpack('>H', packet[offset:offset + 2])[0]
    return '.'.join(labels), qtype, offset + 4


def dns_answer(packet: bytes, address: str) -> bytes:
    """A reply to ``packet``: one A record (``address``) for an A question, no answer for any other type."""
    name, qtype, end = dns_question(packet)
    flags = 0x8180 | (packet[2] & 0x01) << 8  # response, recursion desired copied, recursion available, no error
    answers = 1 if qtype == 1 else 0
    header = packet[:2] + struct.pack('>HHHHH', flags, 1, answers, 0, 0)
    record = (b'\xc0\x0c' + struct.pack('>HHIH', 1, 1, 60, 4) + socket.inet_aton(address)) if answers else b''
    return header + packet[12:end] + record


def _dns_loop(config: dict, sock: socket.socket):
    upstream = (config['upstream_dns'], int(config.get('upstream_port', 53)))
    while True:
        try:
            packet, client = sock.recvfrom(2048)
        except OSError:
            return
        try:
            name, _, _ = dns_question(packet)
        except ValueError:
            continue
        if _matches(name, config['domains']):
            try: sock.sendto(dns_answer(packet, config['address']), client)
            except (OSError, ValueError): pass
            continue
        threading.Thread(target=_relay, args=(packet, client, upstream, sock), daemon=True).start()


def _relay(packet: bytes, client, upstream, sock: socket.socket):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
        out.settimeout(5)
        try:
            out.sendto(packet, upstream)
            reply, _ = out.recvfrom(4096)
            sock.sendto(reply, client)
        except OSError:
            pass


def start(config: dict) -> list:
    """Called in the router namespace once ``config['address']`` is on the bridge: the DNS and HTTPS servers, in
    threads of the router (which keeps the namespace). Returns what to keep alive."""
    dns = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    dns.bind((config['address'], int(config.get('dns_port', 53))))
    threading.Thread(target=_dns_loop, args=(config, dns), daemon=True).start()
    server = _http_server(config)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _log(config, f"PlayFab local prêt sur {config['address']} ({', '.join(config['domains'])})")
    return [dns, server]
