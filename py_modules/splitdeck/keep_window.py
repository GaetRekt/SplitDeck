"""Optional launcher handover window, inside the same controller sandbox as the game.

Some nested Wayland gamescope versions abort when the launcher's last X11 window closes
before the game creates its own. A small background window keeps that transition mapped.
"""
from __future__ import annotations

import signal
import subprocess
import sys
import time


def close(child):
    if child is None or child.poll() is not None: return
    try:
        child.terminate()
        try: child.wait(timeout=2)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=2)
    except ProcessLookupError:
        pass


def run(command: list[str], xmessage: str) -> int:
    if not command: raise ValueError('Missing game command')
    window = subprocess.Popen([xmessage, '-geometry', '320x180', '-title', 'SplitDeck',
                               '-buttons', '', 'Starting game...'])
    game = None
    try:
        time.sleep(0.5)
        if window.poll() is not None:
            raise RuntimeError('The launcher handover window could not open')
        game = subprocess.Popen(command)
        code = game.wait()
        return 128 - code if code < 0 else code
    finally:
        try: close(game)
        finally: close(window)


def interrupted(signum, _frame):
    raise SystemExit(128 + signum)


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        if len(sys.argv) < 3: raise ValueError('Missing window tool or game command')
        sys.exit(run(sys.argv[2:], sys.argv[1]))
    except (OSError, ValueError, RuntimeError) as error:
        print(f'SplitDeck: {error}', file=sys.stderr)
        sys.exit(1)
