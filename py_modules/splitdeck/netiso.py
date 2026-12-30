#!/usr/bin/env python3
"""A network of their own for each player, without root (``splitdeck_isolated_network``).

Some games listen on a fixed port (Saints Row: The Third, UDP 4200). On the console's shared network stack only the
first instance can open it: the second one never sees the first one's game. With this key, each player's game runs in a
network namespace of its own, with its own address on a private subnet of the session:

    player 1  10.77.0.11 ─┐
    player 2  10.77.0.12 ─┼─ bridge ─ slirp4netns 10.77.0.2 (Internet, the console and its loopback), DNS 10.77.0.3
    player 3  10.77.0.13 ─┘

The players reach each other directly and receive each other's broadcasts (LAN game lists, the Steam emulator's
discovery on 47584/47585). Everything else goes through slirp4netns, a user-mode TCP/IP stack (GPL-2.0-or-later,
github.com/rootless-containers/slirp4netns) that SplitDeck downloads from upstream at a pinned release and checks by
fingerprint; nothing is bundled.

No root, no host interface, no firewall rule. bubblewrap creates the session's user namespace (the one program allowed
to do so on distributions that restrict unprivileged user namespaces, Ubuntu's AppArmor policy included); this helper
joins it from outside with setns(), which gives the capabilities needed to build the bridge, the links and the player
namespaces inside it. Every namespace disappears with its last process: an interrupted session leaves nothing behind.

Run by the session runner:
    netiso.py serve <session-plan.json>              the session's network, until SIGTERM
    netiso.py enter <state.json> <slot> -- <command>  runs a player's sandbox in that player's namespace
"""
from __future__ import annotations

import ctypes
import hashlib
import ipaddress
import json
import os
import platform
import select
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

try:
    from . import tls
except ImportError:  # run as a plain script by the runner: the helpers below never download
    tls = None
try:
    from . import playfab
except ImportError:  # run as a plain script: playfab.py sits beside this file
    import playfab

RELEASE = 'v1.3.8'
UPSTREAM = 'https://github.com/rootless-containers/slirp4netns'
LICENSE = 'GPL-2.0-or-later'
# Static builds published with the release (SHA256SUMS of v1.3.8).
ASSETS = {'x86_64': ('slirp4netns-x86_64', 'ceb1be636223078d3f7bac59ac65dc316b4d8b04291ba2781553c52b8199309a'),
          'aarch64': ('slirp4netns-aarch64', '10e7e8e39dd0a88b6d867b3167a98b5fb84209ba5262ad4e33ba49a389ae8d05')}
ASSET_MAX_BYTES = 8 << 20
BINARY = 'slirp4netns'
_LOCK = threading.Lock()

# Session subnet: the first of these that no route of the console uses.
CANDIDATES = tuple(f'10.77.{n}.0/24' for n in range(32))
GATEWAY_HOST, DNS_HOST, FIRST_PLAYER_HOST = 2, 3, 11
MTU = 1500
BRIDGE, TAP, PEER = 'sdbr0', 'sdtap0', 'eth0'
DIR_NAME = 'network'
STATE, SOCKET, RESOLV = 'state.json', 'slirp.sock', 'resolv.conf'
READY_TIMEOUT = 20.0

CLONE_NEWUSER, CLONE_NEWNET = 0x10000000, 0x40000000
PR_SET_PDEATHSIG = 1


# --- Installation (like Luxon in photon.py) --------------------------------------------------------------------------

def machine() -> str:
    return platform.machine()


def root(home: Path) -> Path:
    return Path(home) / '.local/share/splitdeck/slirp4netns' / RELEASE


def binary(home: Path) -> Path:
    return root(home) / BINARY


def status(home: Path) -> dict:
    supported = machine() in ASSETS
    installed = supported and binary(home).is_file()
    return {'installed': installed, 'supported': supported, 'release': RELEASE, 'upstream': UPSTREAM, 'license': LICENSE,
            'path': str(binary(home)) if installed else ''}


def parse(value) -> bool:
    if value is None: return False
    if type(value) is not bool: raise ValueError('splitdeck_isolated_network doit être un booléen')
    return value


def install(home: Path, opener=None) -> dict:
    if not _LOCK.acquire(blocking=False):
        return {'ok': False, 'error': 'Installation du réseau isolé déjà en cours'}
    try:
        return _install(Path(home), opener)
    finally:
        _LOCK.release()


def _install(home: Path, opener=None) -> dict:
    if status(home)['installed']: return {'ok': True, 'already': True, **status(home)}
    if machine() not in ASSETS: return {'ok': False, 'error': f'Réseau isolé indisponible sur cette architecture ({machine()})'}
    asset, digest = ASSETS[machine()]
    opener = opener or tls.urlopen
    final = root(home)
    final.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.install-', dir=final.parent))
    try:
        data = bytearray()
        with opener(f'{UPSTREAM}/releases/download/{RELEASE}/{asset}', timeout=120) as response:
            while True:
                chunk = response.read(1 << 16)
                if not chunk: break
                data += chunk
                if len(data) > ASSET_MAX_BYTES: raise ValueError('Téléchargement plus gros qu’annoncé')
        if hashlib.sha256(data).hexdigest() != digest: raise ValueError(f'Empreinte inattendue pour {asset}')
        files = stage / 'files'
        files.mkdir()
        (files / BINARY).write_bytes(bytes(data))
        os.chmod(files / BINARY, 0o755)
        (files / 'SOURCE.txt').write_text(f'slirp4netns {RELEASE}\n{UPSTREAM}\n{LICENSE} — sources: {UPSTREAM}/releases/tag/{RELEASE}\n'
                                          f'{asset} sha256 {digest}\n', encoding='utf-8')
        if final.exists(): shutil.rmtree(final)
        os.replace(files, final)
        return {'ok': True, **status(home)}
    except (OSError, ValueError) as error:
        return {'ok': False, 'error': f'Installation du réseau isolé impossible : {str(error)[:160]}'}
    finally:
        shutil.rmtree(stage, ignore_errors=True)


# --- Session plan ----------------------------------------------------------------------------------------------------

def host_networks(route_text: str) -> list:
    """The IPv4 networks of the console's routes (``/proc/net/route``), default route excluded."""
    found = []
    for line in route_text.splitlines()[1:]:
        fields = line.split()
        if len(fields) < 8: continue
        try:
            destination = ipaddress.IPv4Address(struct.pack('<I', int(fields[1], 16)))
            mask = ipaddress.IPv4Address(struct.pack('<I', int(fields[7], 16)))
            if int(mask) == 0: continue
            found.append(ipaddress.IPv4Network(f'{destination}/{mask}', strict=False))
        except (ValueError, struct.error):
            continue
    return found


def choose_subnet(route_text: str) -> str:
    used = host_networks(route_text)
    for candidate in CANDIDATES:
        network = ipaddress.IPv4Network(candidate)
        if not any(network.overlaps(other) for other in used): return candidate
    raise ValueError('Réseau isolé : aucun sous-réseau privé libre sur cette console')


def console_routes(path: str = '/proc/net/route') -> str:
    try:
        return Path(path).read_text(encoding='ascii', errors='replace')
    except OSError:
        return ''


def directory(data_dir: Path) -> Path:
    return Path(data_dir) / DIR_NAME


def state_path(data_dir: Path) -> Path:
    return directory(data_dir) / STATE


def resolv_text(dns: str, system: Path = Path('/etc/resolv.conf')) -> str:
    """The console's search domains and options, with the session's DNS forwarder as the only server."""
    try:
        lines = Path(system).read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        lines = []
    kept = [line for line in lines if line.split()[:1] in (['search'], ['domain'], ['options'])]
    return '\n'.join(['# SplitDeck: this player’s network (slirp4netns DNS forwarder)', f'nameserver {dns}', *kept, ''])


def resolv_target(system: str = '/etc/resolv.conf') -> str:
    """Where the sandbox's resolv.conf really is (often a link into /run/systemd/resolve)."""
    real = os.path.realpath(system)
    return real if os.path.isfile(real) else ''


def session(data_dir: Path, home: Path, players: int, forwards=(), route_text: str | None = None) -> dict:
    """The plan's ``network`` entry. ``forwards``: ``(protocol, port, slot)`` reachable on the console's addresses."""
    if not status(home)['installed']: raise ValueError('Réseau isolé par joueur : composant slirp4netns non installé')
    subnet = ipaddress.IPv4Network(choose_subnet(console_routes() if route_text is None else route_text))
    address = lambda offset: str(subnet.network_address + offset)
    folder = directory(data_dir)
    return {'dir': str(folder), 'state': str(folder / STATE), 'socket': str(folder / SOCKET), 'resolv': str(folder / RESOLV),
            'binary': str(binary(home)), 'subnet': str(subnet), 'prefix': subnet.prefixlen,
            'broadcast': str(subnet.broadcast_address), 'gateway': address(GATEWAY_HOST), 'dns': address(DNS_HOST),
            'players': [address(FIRST_PLAYER_HOST + slot) for slot in range(players)],
            'forwards': [{'proto': proto, 'port': int(port), 'slot': int(slot)} for proto, port, slot in forwards]}


def write_resolv(network: dict, system: Path = Path('/etc/resolv.conf')) -> Path:
    target = Path(network['resolv'])
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix('.tmp')
    # 13/12/2026: with the local PlayFab (playfab.py), the players ask its DNS, which relays every other name.
    resolver = (network.get('playfab') or {}).get('address') or network['dns']
    temporary.write_text(resolv_text(resolver, system), encoding='utf-8')
    os.replace(temporary, target)
    return target


def readonly(network: dict, target: str | None = None) -> list[tuple[str, str]]:
    """Read-only in a player's sandbox: the session's resolv.conf over the console's."""
    target = resolv_target() if target is None else target
    return [(network['resolv'], target)] if target else []


def binds(private_tmp: bool, folder: str = '/tmp/.X11-unix') -> list[tuple[str, str]]:
    """X11's abstract sockets belong to the console's network namespace: a player's game reaches its gamescope
    through the socket files only, which a private /tmp would hide. That folder is bound back."""
    return [(folder, folder)] if private_tmp and os.path.isdir(folder) else []


def broadcasts(network: dict, slot: int) -> str:
    """The Steam emulator's custom_broadcasts.txt: the other players' addresses, besides its own broadcasts."""
    return ''.join(f'{address}\n' for index, address in enumerate(network['players']) if index != slot)


def prefix(network: dict, slot: int) -> list[str]:
    """Placed right before ``bwrap`` in a player's command."""
    return ['python3', str(Path(__file__).resolve()), 'enter', network['state'], str(slot), '--']


def supervisor_command(plan_path: Path) -> list[str]:
    return ['python3', str(Path(__file__).resolve()), 'serve', str(plan_path)]


# --- Netlink (the few rtnetlink requests needed; no ``ip`` binary, whose capabilities would end at exec) ------------

NETLINK_ROUTE = 0
RTM_NEWLINK, RTM_NEWADDR, RTM_NEWROUTE = 16, 20, 24
NLMSG_ERROR = 2
NLM_F_REQUEST, NLM_F_ACK, NLM_F_EXCL, NLM_F_CREATE = 0x1, 0x4, 0x200, 0x400
IFLA_IFNAME, IFLA_MTU, IFLA_MASTER, IFLA_LINKINFO, IFLA_NET_NS_FD = 3, 4, 10, 18, 28
IFLA_INFO_KIND, IFLA_INFO_DATA, VETH_INFO_PEER = 1, 2, 1
IFA_ADDRESS, IFA_LOCAL, IFA_BROADCAST = 1, 2, 4
RTA_OIF, RTA_GATEWAY = 4, 5
IFF_UP = 0x1
RT_TABLE_MAIN, RTPROT_BOOT, RT_SCOPE_UNIVERSE, RTN_UNICAST = 254, 3, 0, 1


def attribute(kind: int, payload: bytes) -> bytes:
    length = 4 + len(payload)
    return struct.pack('=HH', length, kind) + payload + b'\0' * (-length % 4)


def text(value: str) -> bytes:
    return value.encode() + b'\0'


def ifinfo(index: int = 0, flags: int = 0, change: int = 0) -> bytes:
    return struct.pack('=BxHiII', socket.AF_UNSPEC, 0, index, flags, change)


def create_link(name: str, kind: str, mtu: int = MTU, peer: str = '', peer_netns: int | None = None) -> tuple[int, int, bytes]:
    data = b''
    if kind == 'veth':
        peer_body = ifinfo() + attribute(IFLA_IFNAME, text(peer)) + attribute(IFLA_MTU, struct.pack('=I', mtu))
        if peer_netns is not None: peer_body += attribute(IFLA_NET_NS_FD, struct.pack('=I', peer_netns))
        data = attribute(IFLA_INFO_DATA, attribute(VETH_INFO_PEER, peer_body))
    body = (ifinfo() + attribute(IFLA_IFNAME, text(name)) + attribute(IFLA_MTU, struct.pack('=I', mtu))
            + attribute(IFLA_LINKINFO, attribute(IFLA_INFO_KIND, text(kind)) + data))
    return RTM_NEWLINK, NLM_F_CREATE | NLM_F_EXCL, body


def set_link(index: int, up: bool = True, master: int | None = None, mtu: int | None = None) -> tuple[int, int, bytes]:
    body = ifinfo(index, IFF_UP if up else 0, IFF_UP)
    if master is not None: body += attribute(IFLA_MASTER, struct.pack('=I', master))
    if mtu is not None: body += attribute(IFLA_MTU, struct.pack('=I', mtu))
    return RTM_NEWLINK, 0, body


def add_address(index: int, address: str, prefix_length: int, broadcast: str) -> tuple[int, int, bytes]:
    packed = socket.inet_aton(address)
    body = (struct.pack('=BBBBI', socket.AF_INET, prefix_length, 0, 0, index) + attribute(IFA_LOCAL, packed)
            + attribute(IFA_ADDRESS, packed) + attribute(IFA_BROADCAST, socket.inet_aton(broadcast)))
    return RTM_NEWADDR, NLM_F_CREATE | NLM_F_EXCL, body


def add_default_route(index: int, gateway: str) -> tuple[int, int, bytes]:
    body = (struct.pack('=BBBBBBBBI', socket.AF_INET, 0, 0, 0, RT_TABLE_MAIN, RTPROT_BOOT, RT_SCOPE_UNIVERSE, RTN_UNICAST, 0)
            + attribute(RTA_GATEWAY, socket.inet_aton(gateway)) + attribute(RTA_OIF, struct.pack('=I', index)))
    return RTM_NEWROUTE, NLM_F_CREATE | NLM_F_EXCL, body


class Netlink:
    """rtnetlink in the network namespace current when it is created."""

    def __init__(self, sock=None):
        self.sock = sock or socket.socket(socket.AF_NETLINK, socket.SOCK_RAW | socket.SOCK_CLOEXEC, NETLINK_ROUTE)
        if sock is None: self.sock.bind((0, 0))
        self.seq = 0

    def close(self):
        self.sock.close()

    @staticmethod
    def index(name: str) -> int:
        return socket.if_nametoindex(name)

    def request(self, message: tuple[int, int, bytes], what: str):
        kind, flags, body = message
        self.seq += 1
        self.sock.send(struct.pack('=IHHII', 16 + len(body), kind, NLM_F_REQUEST | NLM_F_ACK | flags, self.seq, 0) + body)
        while True:
            data = self.sock.recv(65536)
            offset = 0
            while offset + 16 <= len(data):
                length, reply, _, seq, _ = struct.unpack_from('=IHHII', data, offset)
                if length < 16: raise OSError(0, f'réponse netlink invalide ({what})')
                if reply == NLMSG_ERROR and seq == self.seq:
                    code = struct.unpack_from('=i', data, offset + 16)[0]
                    if code: raise OSError(-code, f'{what} : {os.strerror(-code)}')
                    return
                offset += (length + 3) & ~3


# --- Kernel calls (replaced by fakes in the tests) -------------------------------------------------------------------

_libc = None


def _call(name: str, *args):
    global _libc
    _libc = _libc or ctypes.CDLL(None, use_errno=True)
    if getattr(_libc, name)(*args) != 0:
        number = ctypes.get_errno()
        raise OSError(number, os.strerror(number))


class System:
    def fork(self) -> int: return os.fork()
    def pipe(self): return os.pipe()
    def setns(self, fd: int, kind: int):
        if hasattr(os, 'setns'): os.setns(fd, kind)
        else: _call('setns', fd, kind)
    def unshare(self, kind: int):
        if hasattr(os, 'unshare'): os.unshare(kind)
        else: _call('unshare', kind)
    def open_ns(self, pid, kind: str) -> int: return os.open(f'/proc/{pid}/ns/{kind}', os.O_RDONLY | os.O_CLOEXEC)
    def inode(self, fd: int) -> int: return os.fstat(fd).st_ino
    def netlink(self) -> Netlink: return Netlink()
    def die_with_parent(self): _call('prctl', PR_SET_PDEATHSIG, signal.SIGKILL, 0, 0, 0)
    def spawn(self, command, **kwargs): return subprocess.Popen(command, **kwargs)
    def pause(self):
        while True: signal.pause()
    def exit(self, code: int): os._exit(code)


def read_line(fd: int, timeout: float, what: str) -> bytes:
    """One line from a pipe, or an error naming the step that did not answer."""
    deadline, data = time.monotonic() + timeout, b''
    while not data.endswith(b'\n'):
        left = deadline - time.monotonic()
        if left <= 0 or not select.select([fd], [], [], left)[0]: raise TimeoutError(f'{what} : pas de réponse')
        chunk = os.read(fd, 4096)
        if not chunk: raise ConnectionError(f'{what} : arrêté avant de répondre')
        data += chunk
    return data


def send(fd: int, value: dict):
    os.write(fd, json.dumps(value).encode() + b'\n')


# --- Inside the session's user namespace -----------------------------------------------------------------------------

def holder(system: System, ready: int):
    """A player's network namespace lives as long as this process (and the player's game)."""
    try:
        system.die_with_parent()
        system.unshare(CLONE_NEWNET)
        os.write(ready, b'1\n')
        os.close(ready)
        system.pause()
    finally:
        system.exit(0)


def build(system: System, network: dict, own_net: int) -> list[dict]:
    """In the router namespace (slirp4netns's tap is already there): the bridge, then one namespace per player linked
    to it, with the player's address and the default route through slirp4netns."""
    nl = system.netlink()
    try:
        nl.request(set_link(nl.index('lo')), 'interface de boucle locale')
        nl.request(create_link(BRIDGE, 'bridge'), 'création du pont réseau')
        bridge = nl.index(BRIDGE)
        nl.request(set_link(bridge), 'activation du pont réseau')
        nl.request(set_link(nl.index(TAP), master=bridge, mtu=MTU), 'raccordement de slirp4netns au pont')
        players = []
        for slot, address in enumerate(network['players']):
            what = f'joueur {slot + 1}'
            read_end, write_end = system.pipe()
            pid = system.fork()
            if pid == 0:
                os.close(read_end)
                holder(system, write_end)
            os.close(write_end)
            try:
                read_line(read_end, 10, f'espace réseau du {what}')
            finally:
                os.close(read_end)
            net = system.open_ns(pid, 'net')
            host_side = f'sdp{slot + 1}'
            nl.request(create_link(host_side, 'veth', peer=PEER, peer_netns=net), f'liaison du {what}')
            nl.request(set_link(nl.index(host_side), master=bridge), f'raccordement du {what} au pont')
            system.setns(net, CLONE_NEWNET)
            inner = system.netlink()
            try:
                inner.request(set_link(inner.index('lo')), f'boucle locale du {what}')
                peer = inner.index(PEER)
                inner.request(add_address(peer, address, network['prefix'], network['broadcast']), f'adresse du {what}')
                inner.request(set_link(peer), f'interface du {what}')
                inner.request(add_default_route(peer, network['gateway']), f'route du {what}')
            finally:
                inner.close()
                system.setns(own_net, CLONE_NEWNET)
            players.append({'slot': slot, 'pid': pid, 'address': address, 'net': system.inode(net)})
            os.close(net)
        return players
    finally:
        nl.close()


def local_services(system: System, network: dict) -> tuple[list, list[str]]:
    """In the router namespace, once the bridge exists: the services of the session that the players reach on an
    address of their network (13/12/2026: the local PlayFab, playfab.py). A failure is a warning, never fatal."""
    config = network.get('playfab')
    if not config: return [], []
    try:
        nl = system.netlink()
        try:
            nl.request(add_address(nl.index(BRIDGE), config['address'], network['prefix'], network['broadcast']),
                       'adresse du PlayFab local')
        finally:
            nl.close()
        return playfab.start(config), []
    except (OSError, ValueError, KeyError) as error:
        return [], [f'PlayFab local indisponible : {str(error)[:160]}']


def router(system: System, network: dict, user: int, net: int, control: int, report: int):
    """Forked by the supervisor: joins the session's namespaces (capabilities come with the user namespace), waits for
    slirp4netns's tap, builds the network, reports it, and keeps the player namespaces until the supervisor goes."""
    code = 1
    try:
        system.die_with_parent()
        system.setns(user, CLONE_NEWUSER)
        system.setns(net, CLONE_NEWNET)
        read_line(control, READY_TIMEOUT, 'slirp4netns')
        players = build(system, network, net)
        keep, warnings = local_services(system, network)
        send(report, {'players': players, 'warnings': warnings})
        while os.read(control, 64): pass  # end of file: the supervisor is gone or stops the session
        code = 0
    except BaseException as error:  # reported, never raised past the fork
        try: send(report, {'error': str(error)[:300]})
        except OSError: pass
    finally:
        system.exit(code)


# --- Supervisor, in the console's namespaces -------------------------------------------------------------------------

def api(path: str, request: dict, timeout: float = 5.0) -> dict:
    """One request to slirp4netns's API socket."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(timeout)
        client.connect(path)
        client.sendall(json.dumps(request).encode())
        client.shutdown(socket.SHUT_WR)
        data = b''
        while True:
            chunk = client.recv(4096)
            if not chunk: break
            data += chunk
    reply = json.loads(data.decode() or '{}')
    if 'error' in reply: raise OSError(0, str(reply['error'].get('desc') if isinstance(reply['error'], dict) else reply['error'])[:200])
    return reply.get('return') or {}


def forward(path: str, proto: str, port: int, guest: str, host: str = '0.0.0.0') -> dict:
    return api(path, {'execute': 'add_hostfwd', 'arguments': {'proto': proto, 'host_addr': host, 'host_port': port,
                                                              'guest_addr': guest, 'guest_port': port}})


def clear(network: dict):
    """What a session leaves in its network folder (an earlier one killed outright included)."""
    for name in (STATE, SOCKET):
        (Path(network['dir']) / name).unlink(missing_ok=True)


def reset(network: dict):
    Path(network['dir']).mkdir(parents=True, exist_ok=True)
    clear(network)


def write_state(network: dict, value: dict):
    target = Path(network['state'])
    temporary = target.with_suffix('.tmp')
    temporary.write_text(json.dumps(value), encoding='utf-8')
    os.chmod(temporary, 0o600)
    os.replace(temporary, target)


def namespace_command(info_fd: int) -> list[str]:
    """bubblewrap creates the session's user namespace and the router's network namespace, then reads its standard
    input until the supervisor closes it. On Ubuntu 26.04 a ``sleep`` there outlived its bwrap
    despite --die-with-parent: the end of that pipe is what ends the holder, whatever stops the supervisor."""
    return ['bwrap', '--unshare-user', '--unshare-net', '--die-with-parent', '--dev-bind', '/', '/', '--info-fd', str(info_fd),
            '--', 'cat']


def read_json(fd: int, timeout: float, what: str) -> dict:
    """bubblewrap's --info-fd output: a JSON object over several lines."""
    deadline, data = time.monotonic() + timeout, b''
    while True:
        left = deadline - time.monotonic()
        if left <= 0 or not select.select([fd], [], [], left)[0]: raise TimeoutError(f'{what} : pas de réponse')
        chunk = os.read(fd, 4096)
        if not chunk: raise ConnectionError(f'{what} : arrêté avant de répondre')
        data += chunk
        if data.rstrip().endswith(b'}'):
            try: return json.loads(data)
            except ValueError: continue


class Supervisor:
    def __init__(self, network: dict, system: System | None = None, log=None):
        self.network, self.system = network, system or System()
        self.log = log or (lambda text: print(text, file=sys.stderr, flush=True))
        self.children, self.fds = [], []

    def _fd(self, fd: int) -> int:
        self.fds.append(fd)
        return fd

    def start(self) -> dict:
        network, system = self.network, self.system
        reset(network)
        info_read, info_write = system.pipe()
        keep_read, keep_write = system.pipe()
        namespaces = system.spawn(namespace_command(info_write), pass_fds=(info_write,), stdin=keep_read,
                                  stdout=subprocess.DEVNULL)
        self.children.append(namespaces)
        os.close(info_write); os.close(keep_read)
        self.keep = self._fd(keep_write)
        try:
            info = read_json(info_read, 10, 'bubblewrap')
        finally:
            os.close(info_read)
        pid = int(info['child-pid'])
        user, net = self._fd(system.open_ns(pid, 'user')), self._fd(system.open_ns(pid, 'net'))
        control_read, control_write = system.pipe()
        report_read, report_write = system.pipe()
        router_pid = system.fork()
        if router_pid == 0:
            for fd in (control_write, report_read, self.keep): os.close(fd)
            router(system, network, user, net, control_read, report_write)
        os.close(control_read); os.close(report_write)
        self.control, self.report, self.router = self._fd(control_write), self._fd(report_read), router_pid
        ready_read, ready_write = system.pipe()
        exit_read, exit_write = system.pipe()
        slirp = system.spawn([network['binary'], '--mtu', str(MTU), '--cidr', network['subnet'], '--api-socket', network['socket'],
                              '--ready-fd', str(ready_write), '--exit-fd', str(exit_read), str(pid), TAP],
                             pass_fds=(ready_write, exit_read), stdin=subprocess.DEVNULL)
        self.children.append(slirp)
        os.close(ready_write); os.close(exit_read)
        self.exit_fd = self._fd(exit_write)
        try:
            read_line_or_byte(ready_read, 10, 'slirp4netns')
        finally:
            os.close(ready_read)
        os.write(self.control, b'tap\n')
        report = json.loads(read_line(self.report, READY_TIMEOUT, 'construction du réseau'))
        if report.get('error'): raise RuntimeError(report['error'])
        warnings = []
        for item in network.get('forwards') or []:
            guest = network['players'][item['slot']]
            try:
                forward(network['socket'], item['proto'], item['port'], guest)
            except OSError as error:
                warnings.append(f"port {item['proto'].upper()} {item['port']} non redirigé : {error.strerror or error}")
        warnings += report.get('warnings') or []
        state = {'ok': True, 'supervisor': os.getpid(), 'subnet': network['subnet'], 'gateway': network['gateway'],
                 'dns': network['dns'], 'players': report['players'], 'user': system.inode(user), 'warnings': warnings}
        write_state(network, state)
        return state

    def alive(self) -> bool:
        if any(child.poll() is not None for child in self.children): return False
        readable = select.select([self.report], [], [], 0)[0]
        return not readable  # the router writes nothing more: readable means it ended

    def stop(self, keep_state: bool = False):
        for fd in self.fds:
            try: os.close(fd)
            except OSError: pass
        self.fds.clear()
        for child in self.children:
            if child.poll() is None: child.terminate()
        for child in self.children:
            try: child.wait(timeout=2)
            except subprocess.TimeoutExpired: child.kill()
        if getattr(self, 'router', 0) > 0:
            try:
                os.kill(self.router, signal.SIGKILL)
                os.waitpid(self.router, 0)
            except (ChildProcessError, ProcessLookupError): pass
        for name in (SOCKET,) if keep_state else (STATE, SOCKET):
            (Path(self.network['dir']) / name).unlink(missing_ok=True)


def read_line_or_byte(fd: int, timeout: float, what: str):
    """slirp4netns writes a single « 1 » without a new line once its tap is open."""
    if not select.select([fd], [], [], timeout)[0]: raise TimeoutError(f'{what} : pas de réponse')
    if not os.read(fd, 16): raise ConnectionError(f'{what} : arrêté avant de répondre')


def serve(plan_path: Path, system: System | None = None) -> int:
    network = json.loads(Path(plan_path).read_text(encoding='utf-8'))['network']
    supervisor = Supervisor(network, system)
    stop, failed = [], False
    for sig in (signal.SIGTERM, signal.SIGINT): signal.signal(sig, lambda *_: stop.append(True))
    try:
        state = supervisor.start()
        supervisor.log(f"réseau isolé prêt : {state['subnet']}, " + ', '.join(
            f"joueur {row['slot'] + 1} {row['address']}" for row in state['players']))
        for warning in state['warnings']: supervisor.log(warning)
        while not stop and supervisor.alive(): time.sleep(.5)
        if not stop:
            supervisor.log('réseau isolé interrompu')
            return 1
        return 0
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        message = str(error)[:300]
        supervisor.log(f'réseau isolé indisponible : {message}')
        failed = True
        try: write_state(network, {'ok': False, 'error': message})
        except OSError: pass
        return 1
    finally:
        # A failure stays readable by the runner; its next session starts with reset().
        supervisor.stop(keep_state=failed)


# --- Runner side -----------------------------------------------------------------------------------------------------

def wait_ready(network: dict, child, sleep=time.sleep, timeout: float = 30.0, clock=time.monotonic) -> dict:
    """The supervisor's state once the network is up; a French error for the session log otherwise."""
    started = clock()
    path = Path(network['state'])
    while clock() - started < timeout:
        try:
            state = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            state = None
        if state is not None:
            if state.get('ok'): return state
            raise RuntimeError(f"Réseau isolé par joueur indisponible : {state.get('error') or 'erreur inconnue'}")
        if child.poll() is not None:
            raise RuntimeError(f'Réseau isolé par joueur indisponible : arrêté au démarrage (code {child.returncode})')
        sleep(.1)
    raise RuntimeError('Réseau isolé par joueur indisponible : pas prêt après 30 s')


def enter(state_file: str, slot: int, command: list[str], system: System | None = None, execvp=os.execvp) -> int:
    """A player's sandbox in that player's namespace. The process joins the session's user namespace first; the
    sandbox started next drops the capabilities that come with it."""
    system = system or System()
    try:
        state = json.loads(Path(state_file).read_text(encoding='utf-8'))
        row = next(item for item in state['players'] if item['slot'] == slot)
        user, net = system.open_ns(row['pid'], 'user'), system.open_ns(row['pid'], 'net')
        if system.inode(net) != row['net'] or system.inode(user) != state['user']:
            raise RuntimeError('espace réseau du joueur introuvable')
        system.setns(user, CLONE_NEWUSER)
        system.setns(net, CLONE_NEWNET)
        os.close(user); os.close(net)
    except (OSError, ValueError, KeyError, StopIteration, RuntimeError) as error:
        print(f'SplitDeck : réseau isolé du joueur {slot + 1} indisponible ({error})', file=sys.stderr)
        return 1
    execvp(command[0], command)
    return 1


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[1] == 'serve':
        return serve(Path(argv[2]))
    if len(argv) >= 6 and argv[1] == 'enter' and argv[4] == '--':
        return enter(argv[2], int(argv[3]), argv[5:])
    print('usage: netiso.py serve <plan.json> | enter <state.json> <slot> -- <command>', file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
