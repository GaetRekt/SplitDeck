"""Run the installed Freeciv server with private, persistent local settings."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

if __package__:
    from . import profile_saves
else:
    import profile_saves

CONFIG = '''set aifill 0
set maxplayers 4
set minplayers 2
set size 2
set timeout 0
'''


def command(home: Path, executable: str) -> list[str]:
    base = home / '.local/share/splitdeck-freeciv'
    profile_saves.seed_configs(base, {'server.serv': CONFIG, 'saves/.keep': 'Freeciv saves\n'})
    # Freeciv reuses turn-based autosave names: a new game must not replace an old world.
    saves = tempfile.mkdtemp(prefix='session-', dir=base / 'saves')
    # No metaserver registration; -A none disables LAN multicast announcements.
    return [executable, '-p', '5556', '-A', 'none', '-r', str(base / 'server.serv'),
            '-s', saves]


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Expected installed Freeciv server executable')
    args = command(Path.home(), sys.argv[1])
    os.execv(args[0], args)
