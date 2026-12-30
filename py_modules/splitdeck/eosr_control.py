"""Automatic guest join through EOS Reimagined's local control broker (29 December 2026, Everwind).

Some EOS games only join by an invite code typed by hand or through the Epic overlay. EOS Reimagined (eosr.py) opens a
control broker in every game that loads it: loopback only, on the first free TCP port of 55830..55839, logged as
``control_broker: listening on 127.0.0.1:NNNNN``. A local client asks a GUEST's broker for the rooms of the peers it
knows, then accepts one of them; the guest's game then receives EOS's JoinLobbyAccepted, as from an overlay invite.

Protocol v1 (upstream ``src/control/control_protocol.h``): a 20-byte header ``b'EORC'``, version u16 = 1, command u16,
nonce u64, body length u32 (little-endian); strings are a LEB128 length then UTF-8 bytes. ``hello`` (1) answers the
product id, PUID, Epic id, display name and the run's nonce, which every later command must carry; ``list`` (2) the
join candidates (candidate, PUID, Epic id, name, route); ``rooms`` (4) the joinable rooms (token, route, candidate,
owner name, bucket, players, max, permission); ``join`` (3) with a candidate or room token answers accepted (u8) and a
reason; ``error`` (0) a reason, then the broker closes the connection.

``start`` runs one background thread per guest: it finds each player's broker port (the TCP port its game process
listens on, else the line of its game log, else the display name answered by ``hello``), waits until the guest's broker
lists a lobby (route 1) owned by player 1, then joins it. Every wait is bounded; nothing is sent when a session is
stopped. A session with a network per player (``splitdeck_isolated_network``) is refused at validation: the brokers
only listen on each player's own loopback there."""
from __future__ import annotations

import os
import re
import socket
import struct
import threading
import time
from pathlib import Path

MAGIC = b'EORC'
VERSION = 1
HEADER = struct.Struct('<4sHHQI')
MAX_BODY = 65536
CMD_ERROR, CMD_HELLO, CMD_LIST, CMD_JOIN, CMD_ROOMS = 0, 1, 2, 3, 4
ROUTE_LOBBY = 1
PORTS = range(55830, 55840)
LISTENING = re.compile(r'control_broker: listening on 127\.0\.0\.1:(\d{4,5})')
# Answers that only mean the guest's game is not ready for a join yet: asked again, a few times.
NOT_READY = ('the game does not listen for joins', 'the peer did not answer', 'no room open to you at that peer')
JOIN_TRIES = 4
DEFAULT_TIMEOUT = 600
STEP = 3.0
PATTERN_MAX = 200
LOG_MAX = 300
LOG_TAIL = 4 * 1024 * 1024


class BrokerError(Exception):
    """The broker refused a command, closed the connection or did not answer in time."""


# ---- framing -------------------------------------------------------------------------------------------------------

def varint(number: int) -> bytes:
    out = bytearray()
    while number >= 0x80:
        out.append((number & 0x7f) | 0x80)
        number >>= 7
    out.append(number)
    return bytes(out)


def string(text: str) -> bytes:
    data = text.encode('utf-8')
    return varint(len(data)) + data


def frame(command: int, nonce: int, body: bytes = b'') -> bytes:
    return HEADER.pack(MAGIC, VERSION, command, nonce, len(body)) + body


class Reader:
    def __init__(self, data: bytes):
        self.data, self.at = data, 0

    def _take(self, count: int) -> bytes:
        if self.at + count > len(self.data): raise BrokerError('réponse tronquée')
        part = self.data[self.at:self.at + count]
        self.at += count
        return part

    def varint(self) -> int:
        number = shift = 0
        while True:
            byte = self._take(1)[0]
            number |= (byte & 0x7f) << shift
            if not byte & 0x80: return number
            shift += 7
            if shift > 63: raise BrokerError('entier invalide')

    def string(self) -> str:
        return self._take(self.varint()).decode('utf-8', 'replace')

    def u8(self) -> int: return self._take(1)[0]
    def u32(self) -> int: return struct.unpack('<I', self._take(4))[0]
    def u64(self) -> int: return struct.unpack('<Q', self._take(8))[0]


def _exactly(sock, count: int) -> bytes:
    data = b''
    while len(data) < count:
        chunk = sock.recv(count - len(data))
        if not chunk: raise BrokerError('connexion fermée')
        data += chunk
    return data


def read_frame(sock) -> tuple[int, int, bytes]:
    magic, version, command, nonce, length = HEADER.unpack(_exactly(sock, HEADER.size))
    if magic != MAGIC or version != VERSION or length > MAX_BODY: raise BrokerError('réponse hors protocole')
    return command, nonce, _exactly(sock, length)


class Client:
    """One connection to a broker; ``hello`` first (the other commands carry its nonce)."""

    def __init__(self, port: int, timeout: float = 10.0, host: str = '127.0.0.1'):
        try:
            self.sock = socket.create_connection((host, port), timeout=timeout)
        except OSError as error:
            raise BrokerError(f'port {port} injoignable : {error}') from None
        self.nonce = 0

    def close(self):
        try: self.sock.close()
        except OSError: pass

    def __enter__(self): return self
    def __exit__(self, *_): self.close()

    def _ask(self, command: int, body: bytes = b'', timeout: float | None = None) -> Reader:
        try:
            if timeout is not None: self.sock.settimeout(timeout)
            self.sock.sendall(frame(command, self.nonce, body))
            answer, nonce, data = read_frame(self.sock)
        except (OSError, struct.error) as error:
            raise BrokerError(str(error) or type(error).__name__) from None
        reader = Reader(data)
        if answer == CMD_ERROR: raise BrokerError(reader.string()[:200])
        if answer != command: raise BrokerError(f'réponse {answer} à la commande {command}')
        if command == CMD_HELLO: self.nonce = nonce
        return reader

    def hello(self) -> dict:
        reader = self._ask(CMD_HELLO)
        out = {'product': reader.string(), 'puid': reader.string(), 'epic': reader.string(), 'name': reader.string()}
        self.nonce = reader.u64()
        return out

    def candidates(self) -> list[dict]:
        reader = self._ask(CMD_LIST)
        return [{'candidate': reader.string(), 'puid': reader.string(), 'epic': reader.string(), 'name': reader.string(),
                 'route': reader.u8()} for _ in range(min(reader.varint(), 1024))]

    def rooms(self, timeout: float = 30.0) -> list[dict]:
        reader = self._ask(CMD_ROOMS, timeout=timeout)
        reader.varint(); reader.varint()  # silent peers, total rooms
        return [{'token': reader.string(), 'route': reader.u8(), 'candidate': reader.string(), 'owner': reader.string(),
                 'bucket': reader.string(), 'players': reader.u32(), 'max': reader.u32(), 'permission': reader.u8()}
                for _ in range(min(reader.varint(), 256))]

    def join(self, token: str, timeout: float = 45.0) -> tuple[bool, str]:
        reader = self._ask(CMD_JOIN, string(token), timeout=timeout)
        return bool(reader.u8()), reader.string()[:200]


# ---- handler key ---------------------------------------------------------------------------------------------------

def _pattern(raw: dict, key: str) -> str:
    value = raw.get(key, '')
    if not isinstance(value, str) or len(value) > PATTERN_MAX or '\0' in value:
        raise ValueError(f'splitdeck_eosr_auto_join : {key} invalide')
    try: re.compile(value)
    except re.error: raise ValueError(f'splitdeck_eosr_auto_join : {key} n’est pas une expression valide') from None
    return value


def parse(raw) -> dict | None:
    """``splitdeck_eosr_auto_join``: ``true``, or ``{log?, host_log_pattern?, guest_ready_pattern?, timeout?}``."""
    if raw is None or raw is False: return None
    if raw is True: raw = {}
    if not isinstance(raw, dict): raise ValueError('splitdeck_eosr_auto_join : booléen ou objet attendu')
    unknown = set(raw) - {'log', 'host_log_pattern', 'guest_ready_pattern', 'timeout'}
    if unknown: raise ValueError(f'splitdeck_eosr_auto_join : clé inconnue {sorted(unknown)[0]}')
    log = raw.get('log', '')
    if (not isinstance(log, str) or len(log) > LOG_MAX or '\0' in log or '\\' in log or log.startswith('/')
            or any(part in ('', '.', '..') for part in log.split('/')) and log):
        raise ValueError('splitdeck_eosr_auto_join : log, chemin relatif au dossier de l’utilisateur Wine attendu')
    host_pattern, guest_pattern = _pattern(raw, 'host_log_pattern'), _pattern(raw, 'guest_ready_pattern')
    if (host_pattern or guest_pattern) and not log:
        raise ValueError('splitdeck_eosr_auto_join : host_log_pattern et guest_ready_pattern exigent log')
    timeout = raw.get('timeout', DEFAULT_TIMEOUT)
    if type(timeout) is not int or not 30 <= timeout <= 1800:
        raise ValueError('splitdeck_eosr_auto_join : timeout entre 30 et 1800 s')
    return {'log': log, 'host_log_pattern': host_pattern, 'guest_ready_pattern': guest_pattern, 'timeout': timeout}


def for_slot(spec: dict | None, slot: int, name: str, user_dir: Path) -> dict | None:
    """What the runner needs for this player: role, EOSR display name and absolute game log ('' when undeclared)."""
    if not spec: return None
    return {'slot': slot, 'role': 'host' if slot == 0 else 'guest', 'name': str(name or '')[:16],
            'log': str(Path(user_dir) / spec['log']) if spec.get('log') else '',
            'pattern': spec['host_log_pattern'] if slot == 0 else spec['guest_ready_pattern'],
            'timeout': spec['timeout']}


# ---- finding each player's broker ----------------------------------------------------------------------------------

def _descendants(pid: int, proc: Path) -> list[int]:
    try:
        from . import console_typer
    except ImportError:  # loaded as a plain module by the runner
        import console_typer
    return console_typer.descendants(pid, proc)


def listening_port(pid: int, proc: Path = Path('/proc')) -> int | None:
    """The broker port a process under ``pid`` listens on (TCP LISTEN on 127.0.0.1, 55830..55839)."""
    inodes = {}
    for name in ('tcp', 'tcp6'):
        try: lines = (proc / 'net' / name).read_text(errors='replace').splitlines()[1:]
        except OSError: continue
        for line in lines:
            fields = line.split()
            if len(fields) < 10 or fields[3] != '0A': continue
            address, _, port = fields[1].rpartition(':')
            try: number = int(port, 16)
            except ValueError: continue
            if number in PORTS and address.upper() in ('0100007F', '0000000000000000FFFF00000100007F'):
                inodes[fields[9]] = number
    if not inodes: return None
    for child in [pid, *_descendants(pid, proc)]:
        try: fds = os.listdir(proc / str(child) / 'fd')
        except OSError: continue
        for fd in fds[:4096]:
            try: target = os.readlink(proc / str(child) / 'fd' / fd)
            except OSError: continue
            if target.startswith('socket:[') and target[8:-1] in inodes: return inodes[target[8:-1]]
    return None


def _log_text(path: str) -> str:
    if not path: return ''
    try:
        with open(path, 'rb') as handle:
            size = handle.seek(0, 2)
            handle.seek(max(0, size - LOG_TAIL))
            return handle.read().decode('utf-8', 'replace')
    except OSError:
        return ''


def logged_port(path: str) -> int | None:
    """The last broker port the game log names."""
    found = LISTENING.findall(_log_text(path))
    port = int(found[-1]) if found else None
    return port if port in PORTS else None


def named_port(name: str, connect=Client) -> int | None:
    """The port whose broker answers ``hello`` with this display name (when the process lookup sees nothing)."""
    if not name: return None
    for port in PORTS:
        try:
            with connect(port, timeout=2.0) as client:
                if client.hello()['name'] == name: return port
        except BrokerError:
            continue
    return None


def find_port(row: dict, pid: int, proc: Path = Path('/proc'), connect=Client) -> int | None:
    return listening_port(pid, proc) or logged_port(row.get('log', '')) or named_port(row.get('name', ''), connect)


# ---- choosing and joining the host's lobby -------------------------------------------------------------------------

def host_room(rooms: list[dict], candidates: list[dict], host: dict) -> dict | None:
    """Player 1's lobby among the rooms a guest's broker lists: the room whose candidate is the host's PUID, else whose
    owner is the host's display name (the broker shortens long names). None when the host has no lobby yet."""
    lobbies = [room for room in rooms if room.get('route') == ROUTE_LOBBY and room.get('token')]
    wanted = {row['candidate'] for row in candidates if host.get('puid') and row.get('puid') == host['puid']}
    for room in lobbies:
        if room.get('candidate') in wanted: return room
    name = host.get('name') or ''
    for room in lobbies:
        listed = room.get('owner') or ''
        if name and listed and (listed == name or (len(listed) >= 8 and name.startswith(listed))): return room
    return None


class Joiner:
    """One guest joining player 1's lobby. ``run`` blocks (call it in a thread)."""

    def __init__(self, host: tuple[dict, int], guest: tuple[dict, int], slot: int, log, stopped=lambda: False,
                 connect=Client, sleep=time.sleep, clock=time.monotonic, proc: Path = Path('/proc')):
        (self.host, self.host_pid), (self.guest, self.guest_pid) = host, guest
        self.slot, self.log, self.stopped, self.connect = slot, log, stopped, connect
        self.pause, self.clock, self.proc = sleep, clock, proc
        self.deadline = clock() + float(self.guest.get('timeout') or DEFAULT_TIMEOUT)

    def _left(self) -> bool:
        return not self.stopped() and self.clock() < self.deadline

    def _until(self, check):
        while self._left():
            value = check()
            if value: return value
            self.pause(STEP)
        return None

    def _seen(self, row: dict) -> bool:
        pattern = row.get('pattern')
        return not pattern or bool(re.search(pattern, _log_text(row.get('log', ''))))

    def _hello(self, port: int) -> dict | None:
        try:
            with self.connect(port, timeout=5.0) as client: return client.hello()
        except BrokerError:
            return None

    def _target(self, port: int, host: dict) -> dict | None:
        try:
            with self.connect(port, timeout=10.0) as client:
                client.hello()
                candidates = client.candidates()
                return host_room(client.rooms(), candidates, host)
        except BrokerError:
            return None

    def _join(self, port: int, token: str) -> tuple[bool, str]:
        try:
            with self.connect(port, timeout=10.0) as client:
                client.hello()
                return client.join(token)
        except BrokerError as error:
            return False, str(error)

    def _say(self, text: str):
        self.log(f'jonction EOS automatique du joueur {self.slot + 1} : {text}')

    def run(self) -> bool:
        host_port = self._until(lambda: find_port(self.host, self.host_pid, self.proc, self.connect))
        guest_port = host_port and self._until(lambda: find_port(self.guest, self.guest_pid, self.proc, self.connect))
        if not host_port or not guest_port:
            if not self.stopped(): self._say('port de contrôle EOS introuvable, rien envoyé')
            return False
        if not self._until(lambda: self._seen(self.host)) or not self._until(lambda: self._seen(self.guest)):
            if not self.stopped(): self._say('signal attendu absent du journal du jeu, rien envoyé')
            return False
        host = self._until(lambda: self._hello(host_port))
        if not host or not self._until(lambda: self._hello(guest_port)):
            if not self.stopped(): self._say('contrôle EOS muet, rien envoyé')
            return False
        for attempt in range(1, JOIN_TRIES + 1):
            room = self._until(lambda: self._target(guest_port, host))
            if not room:
                if not self.stopped(): self._say('salon du joueur 1 introuvable, rien envoyé')
                return False
            accepted, reason = self._join(guest_port, room['token'])
            if accepted:
                self._say(f'salon du joueur 1 rejoint ({reason or "accepted"}, port {guest_port})')
                return True
            if reason not in NOT_READY or attempt == JOIN_TRIES or not self._left():
                self._say(f'échec ({reason})')
                return False
            self.pause(10.0)
        return False


def start(rows: list[tuple[dict | None, int]], log, stopped) -> list[threading.Thread]:
    """One thread per guest when player 1 and at least one guest carry the key; [] otherwise."""
    if not rows or not rows[0][0] or rows[0][0].get('role') != 'host': return []
    threads = []
    for index, (row, pid) in enumerate(rows[1:], start=1):
        if not row or row.get('role') != 'guest': continue
        slot = int(row.get('slot', index))
        joiner = Joiner(rows[0], (row, pid), slot, log, stopped=stopped)
        thread = threading.Thread(target=joiner.run, name=f'eosr-join-{slot + 1}', daemon=True)
        thread.start(); threads.append(thread)
    return threads
