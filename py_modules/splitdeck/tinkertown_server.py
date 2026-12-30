"""Tinkertown 1.0 dedicated server and a loopback route for the second local TCP client.

The game's Windows port scan cannot see the other Wine prefix's connections.
Using one loopback and one LAN endpoint avoids its fixed local-port collision.
No game files or packets are changed. Worlds live in this server's own prefix.
"""
from __future__ import annotations

import fcntl
import os
from pathlib import Path
import pwd
import select
import shutil
import signal
import socket
import subprocess
import sys
import threading


class LoopbackRelay:
    def __init__(self, target: tuple[str, int], port: int = 8102):
        self.target = target
        self.stopped = threading.Event()
        self.lock = threading.Lock()
        self.sockets: set[socket.socket] = set()
        self.listener = socket.socket()
        try:
            self.listener.bind(('127.0.0.1', port))
            self.listener.listen(4)
            self.listener.settimeout(.2)
        except BaseException:
            self.listener.close()
            raise
        self.address = self.listener.getsockname()
        self.thread = threading.Thread(target=self._accept, daemon=True)
        self.thread.start()

    def _accept(self):
        while not self.stopped.is_set():
            try:
                client, _ = self.listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with self.lock:
                self.sockets.add(client)
            threading.Thread(target=self._copy, args=(client,), daemon=True).start()

    def _copy(self, client):
        upstream = None
        try:
            upstream = socket.create_connection(self.target, timeout=5)
            client.settimeout(5)
            with self.lock:
                self.sockets.add(upstream)
            reading = [client, upstream]
            while reading and not self.stopped.is_set():
                for source in select.select(reading, [], [], .2)[0]:
                    destination = upstream if source is client else client
                    data = source.recv(65536)
                    if data:
                        destination.sendall(data)
                    else:
                        reading.remove(source)
                        destination.shutdown(socket.SHUT_WR)
        except (OSError, ValueError):
            pass
        finally:
            for sock in (client, upstream):
                if sock is not None:
                    with self.lock:
                        self.sockets.discard(sock)
                    sock.close()

    def close(self):
        self.stopped.set()
        self.listener.close()
        self.thread.join(timeout=1)
        with self.lock:
            for sock in self.sockets:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                sock.close()


def command(game: Path, proton: Path) -> list[str]:
    executable = game / 'Server/TinkertownServer.exe'
    if not executable.is_file() or not (proton / 'proton').is_file():
        raise ValueError('Tinkertown dedicated server or selected Proton is missing')
    return [sys.executable, str(proton / 'proton'), 'run', str(executable),
            '-batchmode', '-nographics', '-protocol', 'socket', '-neoPort', '8100',
            '-seed', '113', '-mapName', 'SplitDeck']


def start_display():
    executable = shutil.which('Xvfb')
    if not executable:
        raise ValueError('Tinkertown server requires Xvfb; install it before starting this handler')
    read_fd, write_fd = os.pipe()
    process = None
    try:
        process = subprocess.Popen([executable, '-displayfd', str(write_fd), '-screen', '0', '640x480x24',
                                    '-nolisten', 'tcp'], pass_fds=(write_fd,))
        if not select.select([read_fd], [], [], 5)[0]:
            raise RuntimeError('Xvfb did not provide a display within five seconds')
        display = os.read(read_fd, 32).strip()
        if not display.isdigit():
            raise RuntimeError('Xvfb returned an invalid display')
        return process, ':' + display.decode('ascii')
    except BaseException:
        if process is not None:
            process.terminate()
            process.wait(timeout=5)
        raise
    finally:
        os.close(read_fd)
        os.close(write_fd)


def stop_process(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def run(game: Path, home: Path, proton: Path) -> int:
    args = command(game, proton)
    home.mkdir(parents=True, exist_ok=True)
    with (home / '.server.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(('192.0.2.1', 9))  # Route lookup only; no packet sent.
            address = probe.getsockname()[0]
        if address.startswith('127.') or address == '0.0.0.0':
            raise ValueError('Tinkertown needs a LAN address for its dedicated server')
        # Refuse a port already occupied by another application.
        with socket.socket() as probe:
            probe.bind((address, 8100))
        prefix = home / 'proton'
        prefix.mkdir(exist_ok=True)
        steam = Path(pwd.getpwuid(os.getuid()).pw_dir) / '.steam/root'
        if not steam.is_dir():
            raise ValueError('Steam client installation is missing')
        stopped = threading.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: stopped.set())
        display = server = relay = None
        env = dict(os.environ, STEAM_COMPAT_DATA_PATH=str(prefix), STEAM_COMPAT_CLIENT_INSTALL_PATH=str(steam),
                   SteamAppId='1276660', SteamGameId='1276660', PROTON_USE_XALIA='0')
        try:
            display, env['DISPLAY'] = start_display()
            relay = LoopbackRelay((address, 8100))
            server = subprocess.Popen(args, cwd=str(game / 'Server'), env=env)
            print(f'Tinkertown: player 1 joins 127.0.0.1:8102; player 2 joins {address}:8100', flush=True)
            while server.poll() is None and not stopped.wait(.2):
                pass
            return server.returncode if server.returncode is not None else 0
        finally:
            if relay is not None:
                relay.close()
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
