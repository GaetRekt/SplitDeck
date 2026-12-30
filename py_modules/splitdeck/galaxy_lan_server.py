"""UniverseLAN's server for one session, under the selected Proton's Wine, without a window.

``proton run`` opens a Wine console window on the desktop, over the players' windows; Proton's own ``wine`` binary
with no display runs the console server headless and its log goes to stdout (the session's server.log). It reads
``UniverseLAN.ini`` and ``UniverseLANServerData/`` from its working directory, the session folder SplitDeck writes.
The prefix is SplitDeck's own, never a game's or Steam's; its wineserver is stopped at the end."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
from pathlib import Path


def wine_binaries(proton: Path) -> tuple[Path, Path]:
    for folder in ('files', 'dist'):
        wine, wineserver = proton / folder / 'bin/wine', proton / folder / 'bin/wineserver'
        if wine.is_file() and wineserver.is_file(): return wine, wineserver
    raise ValueError('UniverseLAN : wine introuvable dans le Proton choisi')


def environment(prefix: Path, base: dict | None = None) -> dict:
    env = {key: value for key, value in (os.environ if base is None else base).items()
           if key not in ('DISPLAY', 'WAYLAND_DISPLAY', 'LD_PRELOAD')}
    # No Mono or Gecko installer on the first boot of the prefix: a console server needs neither.
    env.update(WINEPREFIX=str(prefix), WINEDEBUG='-all', WINEDLLOVERRIDES='mscoree=;mshtml=')
    return env


def run(server: Path, prefix: Path, proton: Path) -> int:
    wine, wineserver = wine_binaries(proton)
    if not server.is_file(): raise ValueError('UniverseLAN : serveur introuvable')
    prefix.mkdir(parents=True, exist_ok=True)
    env = environment(prefix)
    stopped = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stopped.set())
    child = None
    try:
        print(f'UniverseLAN : serveur {server.parent.name} sur UDP 19486', flush=True)
        child = subprocess.Popen([str(wine), str(server)], cwd=os.getcwd(), env=env, stdin=subprocess.DEVNULL)
        while child.poll() is None and not stopped.wait(.2):
            pass
        return child.returncode if child.returncode is not None else 0
    finally:
        if child is not None and child.poll() is None:
            child.terminate()
            try: child.wait(timeout=3)
            except subprocess.TimeoutExpired: child.kill()
        try:
            subprocess.run([str(wineserver), '-k'], env=env, timeout=5, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass


if __name__ == '__main__':
    if len(sys.argv) != 4:
        raise SystemExit('Expected server executable, Wine prefix and Proton directory')
    raise SystemExit(run(*(Path(value) for value in sys.argv[1:])))
