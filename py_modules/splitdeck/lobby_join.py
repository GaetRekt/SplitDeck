"""A guest's game started straight into the host's Steam lobby, without any overlay or invitation.

When a friend picks « Join game » while the game is not running, Steam starts it with ``+connect_lobby <lobby id>``;
most games built on Steam lobbies read that argument at their start (gbe_fork's own ``lobby_connect`` tool relies on
it). With an emulated Steam per player, SplitDeck does the same for each guest: before the guest's game starts, a
short-lived emulated Steam client (gbe_fork's ``libsteam_api.so`` from the same release, with the guest's own identity,
settings and network) looks at the players of the same game; once the host's emulator announces a lobby, the guest's
game starts with ``+connect_lobby <id>``. The lobby id changes at every session: it is read live, never stored.

Schedule I (Online-Fix 0.4.7f12, 9 December 2026): its « + » button created the lobby while it was clicked, so the
invitation that gbe_fork sends from Steam's invite dialog had no lobby yet; the game reads ``+connect_lobby`` itself
(« Failed to join lobby from launch arguments. »).

Burglin' Gnomes (Online-Fix, Unity Mono, Facepunch.Steamworks, 12 December 2026) ignores ``+connect_lobby``: its guest
only joins « through the Steam friends list », i.e. on ``GameLobbyJoinRequested_t``. gbe_fork posts that callback when
its client receives a lobby invitation from a player it knows (``Steam_Friends::Callback``, ``Friend_Messages::
LOBBY_INVITE``), directly when its overlay is off or ``auto_accept_invite.txt`` accepts the sender. Its network takes
such a message from any UDP datagram whose ``source_id`` is set (``Networking::Run``), without a connection, and its
callbacks take it when ``dest_id`` is 0. With the ``invite`` mode, once the guest's game runs, a detached helper hands
the guest's emulator the host's invitation, the one gbe_fork's overlay sends on « Invite » (``Steam_Matchmaking::
InviteUserToLobby``): no client of its own, so no extra player nor lobby member anywhere.

Inside the guest's sandbox, with the game's environment already set (``GseSavePath``, ``GseAppPath``, ``SteamAppId``)::

    python3 lobby_join.py <libsteam_api.so> <appid> <host Steam id, 0: any player> <seconds> [mode] -- <game command…>

``mode``: ``connect`` (default, ``+connect_lobby``), ``invite`` or ``connect+invite``.

The search runs in a child process (``--probe``, same arguments, no command) that prints the lobby id: the emulated
client's sockets and threads are gone before the game's own emulator starts with the same identity. Without a lobby
within the delay, the game starts without the argument. Standard library only: the runner starts it by path."""
from __future__ import annotations

import ctypes
import os
import socket
import subprocess
import sys
import time

FRIEND_FLAG_ALL = 0xFFFF   # k_EFriendFlagAll: gbe_fork lists every player it discovered
ACCOUNT_TYPE_CHAT = 8      # k_EAccountTypeChat: the account type of a lobby's Steam id
APPID_MASK = 0xFFFFFF      # CGameID: the application id is in the low 24 bits
POLL = 0.2                 # seconds between two runs of the emulator's callbacks
MODES = ('connect', 'invite', 'connect+invite')
# gbe_fork's UDP socket: the first free port from 47584 on, up to 1000 further (network.h DEFAULT_PORT, Networking()).
GBE_PORT, GBE_PORTS = 47584, 1000
EMULATOR_WAIT = 600        # seconds the helper waits for the guest's emulator to open its socket
# When the invitation goes out, in seconds after the guest's emulator opened its socket. gbe_fork drops an invitation
# from a player it has not discovered yet, and the game only sees the callback once it listens for it; a game that has
# joined takes a later one as a new join request to the lobby it is in: Burglin' Gnomes (12 December 2026) joined on
# the first send, at 8 s, then broke its own connection on each later one (« Error starting client »). One send.
INVITE_AFTER = (15,)


class FriendGameInfo(ctypes.Structure):
    """FriendGameInfo_t (isteamfriends.h): 24 bytes, the same with the SDK's 4- and 8-byte packings."""
    _fields_ = [('game_id', ctypes.c_uint64), ('game_ip', ctypes.c_uint32), ('game_port', ctypes.c_uint16),
                ('query_port', ctypes.c_uint16), ('lobby', ctypes.c_uint64)]


def is_lobby(value) -> bool:
    """A Steam id whose account type is a chat room, which is what a lobby id is."""
    return type(value) is int and 0 < value < 1 << 64 and (value >> 52) & 0xF == ACCOUNT_TYPE_CHAT


def pick_host(players, appid: int, host: int = 0) -> tuple[int, int]:
    """The player whose lobby to join among ``players`` (Steam id, game id, lobby id), with that lobby: the host when
    its id is known, else the first player of the same game who is in a lobby; (0, 0) when there is none yet."""
    for steam_id, game_id, lobby in players:
        if host and steam_id != host: continue
        if game_id & APPID_MASK == appid and is_lobby(lobby): return steam_id, lobby
    return 0, 0


def pick(players, appid: int, host: int = 0) -> int:
    """The lobby to join among ``players``, as ``pick_host`` chooses it; 0 when there is none yet."""
    return pick_host(players, appid, host)[1]


class Emulator:
    """The few calls of the emulated Steam client's flat interface the search needs."""

    def __init__(self, library: str):
        lib = ctypes.CDLL(library)
        lib.SteamAPI_Init.restype = ctypes.c_bool
        lib.SteamAPI_SteamFriends_v017.restype = ctypes.c_void_p
        lib.SteamAPI_ISteamFriends_GetFriendCount.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.SteamAPI_ISteamFriends_GetFriendCount.restype = ctypes.c_int
        lib.SteamAPI_ISteamFriends_GetFriendByIndex.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        lib.SteamAPI_ISteamFriends_GetFriendByIndex.restype = ctypes.c_uint64
        lib.SteamAPI_ISteamFriends_GetFriendGamePlayed.argtypes = [ctypes.c_void_p, ctypes.c_uint64,
                                                                   ctypes.POINTER(FriendGameInfo)]
        lib.SteamAPI_ISteamFriends_GetFriendGamePlayed.restype = ctypes.c_bool
        self.lib, self.friends = lib, None

    def start(self) -> bool:
        if not self.lib.SteamAPI_Init(): return False
        self.friends = self.lib.SteamAPI_SteamFriends_v017()
        return bool(self.friends)

    def run_callbacks(self):
        self.lib.SteamAPI_RunCallbacks()

    def players(self):
        lib, friends = self.lib, self.friends
        for index in range(max(0, min(64, lib.SteamAPI_ISteamFriends_GetFriendCount(friends, FRIEND_FLAG_ALL)))):
            steam_id = lib.SteamAPI_ISteamFriends_GetFriendByIndex(friends, index, FRIEND_FLAG_ALL)
            info = FriendGameInfo()
            if lib.SteamAPI_ISteamFriends_GetFriendGamePlayed(friends, steam_id, ctypes.byref(info)):
                yield int(steam_id), int(info.game_id), int(info.lobby)


def probe_host(emulator, appid: int, host: int, seconds: float, clock=time.monotonic, sleep=time.sleep) -> tuple[int, int]:
    """Runs the emulator's callbacks (discovery of the other players) until a lobby of the game shows, or the delay
    ends: (lobby, its player), or (0, 0)."""
    if not emulator.start(): return 0, 0
    deadline = clock() + seconds
    while clock() < deadline:
        for _ in range(5):
            emulator.run_callbacks()
            sleep(POLL)
        steam_id, lobby = pick_host(emulator.players(), appid, host)
        if lobby: return lobby, steam_id
    return 0, 0


def probe(emulator, appid: int, host: int, seconds: float, clock=time.monotonic, sleep=time.sleep) -> int:
    """The lobby ``probe_host`` finds, or 0."""
    return probe_host(emulator, appid, host, seconds, clock, sleep)[0]


def parse(head: list[str]) -> tuple[str, int, int, float]:
    library, appid, host, seconds = head
    return library, int(appid), int(host), float(seconds)


def wait_for_host_lobby(head: list[str], seconds: float, run=subprocess.run) -> tuple[int, int]:
    """The lobby and its player the child search printed (« <lobby> <player> »), or (0, 0): no lobby, no emulator, a
    search that crashed or hung. The player is 0 when the search did not print it."""
    try:
        done = run([sys.executable, os.path.abspath(__file__), '--probe', *head], stdout=subprocess.PIPE,
                   stderr=subprocess.DEVNULL, timeout=seconds + 30, text=True)
    except (OSError, subprocess.SubprocessError):
        return 0, 0
    lines = (done.stdout or '').strip().splitlines()
    words = lines[-1].split() if lines else []
    try:
        lobby = int(words[0]) if words else 0
        player = int(words[1]) if len(words) > 1 else 0
    except ValueError:
        return 0, 0
    if not is_lobby(lobby): return 0, 0
    return lobby, player if 0 < player < 1 << 64 and not is_lobby(player) else 0


def wait_for_lobby(head: list[str], seconds: float, run=subprocess.run) -> int:
    """The lobby id the child search printed, or 0."""
    return wait_for_host_lobby(head, seconds, run)[0]


# --- The host's invitation, handed to the guest's emulator ----------------------------------------------------------

def _varint(value: int) -> bytes:
    out = bytearray()
    while True:
        byte, value = value & 0x7F, value >> 7
        out.append(byte | (0x80 if value else 0))
        if not value: return bytes(out)


def lobby_invite_message(source: int, lobby: int, dest: int = 0) -> bytes:
    """gbe_fork's ``Common_Message`` (net.proto) carrying ``Friend_Messages { type: LOBBY_INVITE, lobby_id }`` from
    ``source``, serialized as protobuf does it: ``source_id`` (1), ``dest_id`` (2, left out at 0: a message to every
    callback), ``friend_messages`` (11) with ``lobby_id`` (2); ``type`` is LOBBY_INVITE, 0, proto3's default."""
    inner = b'\x10' + _varint(lobby)
    return (b'\x08' + _varint(source) + (b'\x10' + _varint(dest) if dest else b'')
            + b'\x5a' + _varint(len(inner)) + inner)


def udp_sockets(table: str) -> dict[int, int]:
    """Socket inode → local port of gbe_fork's range, from a ``/proc/net/udp`` table."""
    found = {}
    for line in table.splitlines()[1:]:
        fields = line.split()
        if len(fields) < 10 or ':' not in fields[1]: continue
        try: port, inode = int(fields[1].rsplit(':', 1)[1], 16), int(fields[9])
        except ValueError: continue
        if GBE_PORT <= port < GBE_PORT + GBE_PORTS and inode: found[inode] = port
    return found


def descendants(root: int, proc: str = '/proc') -> set[int]:
    """``root`` and every process below it (the game, Proton's and Wine's processes)."""
    children: dict[int, list[int]] = {}
    try: names = os.listdir(proc)
    except OSError: return {root}
    for name in names:
        if not name.isdigit(): continue
        try:
            with open(f'{proc}/{name}/stat', encoding='utf-8', errors='replace') as stream: stat = stream.read()
            parent = int(stat.rsplit(')', 1)[1].split()[1])
        except (OSError, IndexError, ValueError):
            continue
        children.setdefault(parent, []).append(int(name))
    found, todo = set(), [root]
    while todo:
        pid = todo.pop()
        if pid in found: continue
        found.add(pid)
        todo.extend(children.get(pid, ()))
    return found


def socket_inodes(pids, proc: str = '/proc') -> set[int]:
    inodes = set()
    for pid in pids:
        try: fds = os.listdir(f'{proc}/{pid}/fd')
        except OSError: continue
        for fd in fds:
            try: target = os.readlink(f'{proc}/{pid}/fd/{fd}')
            except OSError: continue
            if target.startswith('socket:[') and target.endswith(']'):
                try: inodes.add(int(target[8:-1]))
                except ValueError: pass
    return inodes


def emulator_ports(root: int, proc: str = '/proc') -> list[int]:
    """The UDP ports of gbe_fork's range open in the game started as ``root`` or one of its processes. Another
    player's emulator on the same network (no network per player) is not counted: its socket belongs to another
    process tree."""
    try:
        with open(f'{proc}/self/net/udp', encoding='ascii', errors='replace') as stream: table = udp_sockets(stream.read())
    except OSError:
        return []
    if not table: return []
    owned = socket_inodes(descendants(root, proc), proc)
    return sorted({port for inode, port in table.items() if inode in owned})


def adopted_ports(root: int, proc: str = '/proc', parent=os.getppid) -> list[int]:
    """``emulator_ports`` of ``root``, else of the reaper that adopted this helper. Wine starts the game in its own
    session and hands it to the player's reaper (Gamescope's), outside ``root``'s tree; this detached helper is
    adopted by the same reaper. A helper adopted by init (pid 1) looks no further: the whole system would include
    the other players' emulators."""
    found = emulator_ports(root, proc)
    if found: return found
    reaper = parent()
    return emulator_ports(reaper, proc) if reaper > 1 and reaper != root else []


def running(pid: int, proc: str = '/proc') -> bool:
    """The game's process still runs (a zombie waiting for its parent does not)."""
    try:
        with open(f'{proc}/{pid}/stat', encoding='utf-8', errors='replace') as stream:
            return stream.read().rsplit(')', 1)[1].split()[0] not in ('Z', 'X')
    except (OSError, IndexError):
        return False


def send_datagram(message: bytes, port: int):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.sendto(message, ('127.0.0.1', port))


def _log(text: str):
    try: print(text, file=sys.stderr, flush=True)
    except (OSError, ValueError): pass


def invite_loop(root: int, lobby: int, host: int, ports=emulator_ports, send=send_datagram, alive=running,
                clock=time.monotonic, sleep=time.sleep, wait=EMULATOR_WAIT, after=INVITE_AFTER, log=_log) -> int:
    """Waits for the guest's emulator in the game started as ``root``, then hands it the host's invitation to
    ``lobby`` at each delay of ``after``; stops with the game. Returns how many rounds went out."""
    deadline, found = clock() + wait, []
    while not found:
        if not alive(root) or clock() >= deadline: return 0
        found = ports(root)
        if not found: sleep(1)
    message, start, rounds = lobby_invite_message(host, lobby), clock(), 0
    for delay in after:
        while clock() < start + delay:
            if not alive(root): return rounds
            sleep(min(1.0, start + delay - clock()))
        targets = ports(root) or found
        for port in targets:
            try: send(message, port)
            except OSError: pass
        rounds += 1
        log(f'SplitDeck : invitation au salon Steam {lobby} de l’hôte remise à l’émulateur de l’invité '
            f'(port {", ".join(map(str, targets))}, {rounds}/{len(after)})')
    return rounds


def invite_after(text: str) -> tuple:
    """The send delay a handler chose (``SPLITDECK_INVITE_AFTER``, 5 to 300 s), else INVITE_AFTER. Still one send."""
    try: value = int(text)
    except (TypeError, ValueError): return INVITE_AFTER
    return (value,) if 5 <= value <= 300 else INVITE_AFTER


def spawn_detached(task) -> bool:
    """Runs ``task`` in a grandchild that outlives this process's exec into the game, and leaves no zombie behind:
    the child in between exits at once. False when no process could be made."""
    try: pid = os.fork()
    except OSError: return False
    if pid == 0:
        try:
            if os.fork() == 0:
                try: task()
                finally: os._exit(0)
        finally:
            os._exit(0)
    try: os.waitpid(pid, 0)
    except OSError: pass
    return True


def main(argv: list[str], run=subprocess.run, execvp=os.execvp, emulator_type=Emulator, spawn=spawn_detached) -> int:
    if argv[:1] == ['--probe']:
        try:
            library, appid, host, seconds = parse(argv[1:5])
            lobby, player = probe_host(emulator_type(library), appid, host, seconds)
        except (OSError, ValueError, AttributeError):
            lobby, player = 0, 0
        print(f'{lobby} {player}' if lobby else 0, flush=True)
        return 0
    if '--' not in argv or len(argv[argv.index('--') + 1:]) < 1:
        print('usage: lobby_join.py <libsteam_api.so> <appid> <host> <seconds> [mode] -- <game…>', file=sys.stderr)
        return 2
    head, game = argv[:argv.index('--')], argv[argv.index('--') + 1:]
    mode = head.pop() if len(head) == 5 else 'connect'
    try: _, _, _, seconds = parse(head)
    except ValueError: mode = ''
    if mode not in MODES:
        print('lobby_join.py : arguments invalides', file=sys.stderr)
        return 2
    print('SplitDeck : attente du salon Steam de l’hôte avant de lancer le jeu de l’invité', file=sys.stderr, flush=True)
    lobby, player = wait_for_host_lobby(head, seconds, run)
    if lobby and 'connect' in mode:
        print(f'SplitDeck : salon Steam de l’hôte {lobby}, jeu lancé avec +connect_lobby', file=sys.stderr, flush=True)
        game = [*game, '+connect_lobby', str(lobby)]
    if lobby and 'invite' in mode:
        # The invitation comes from the player whose lobby it is; without that id there is no one to invite from.
        sender = player or int(head[2])
        root = os.getpid()   # the game's process once this one has become it (exec keeps the pid)
        after = invite_after(os.environ.get('SPLITDECK_INVITE_AFTER', ''))
        if sender and spawn(lambda: invite_loop(root, lobby, sender, ports=adopted_ports, after=after)):
            print(f'SplitDeck : salon Steam de l’hôte {lobby}, invitation remise à l’émulateur de l’invité une fois '
                  'son jeu lancé', file=sys.stderr, flush=True)
        else:
            print('SplitDeck : invitation au salon de l’hôte impossible (joueur inconnu)', file=sys.stderr, flush=True)
    if not lobby:
        print('SplitDeck : aucun salon Steam de l’hôte annoncé, jeu lancé sans jonction', file=sys.stderr, flush=True)
    execvp(game[0], game)
    return 0


if __name__ == '__main__':
    code = main(sys.argv[1:])
    # The probe's emulated client keeps threads running: leave without waiting for them (its sockets close with it).
    if sys.argv[1:2] == ['--probe']: os._exit(code)
    sys.exit(code)
