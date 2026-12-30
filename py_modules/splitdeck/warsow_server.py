"""Seed the native Warsow 2.1 server's private configuration in its isolated HOME (same engine family as Warfork)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

if __package__:
    from . import profile_saves
else:
    import profile_saves

CONFIG = '''set sv_hostname "SplitDeck"
set sv_public "0"
set masterservers ""
set sv_maxclients "4"
set sv_port "44400"
set sv_port6 "44400"
set sv_http "0"
set g_gametype "dm"
set g_numbots "0"
set g_challengers_queue "0"
set logconsole "splitdeck-server.log"
set logconsole_flush "1"
'''


def command(home: Path, executable: str) -> list[str]:
    base = home / '.local/share/warsow-2.1/basewsw'
    profile_saves.seed_configs(base, {'dedicated_autoexec.cfg': CONFIG})
    # Early +set values override the installed defaults before network startup; the home directory keeps the
    # server's writes out of the installed game.
    return [executable, '+set', 'fs_basepath', str(Path(executable).parent), '+set', 'fs_usehomedir', '1',
            '+set', 'sv_public', '0', '+set', 'masterservers', '', '+set', 'sv_http', '0',
            '+map', 'wdm1']


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Expected installed Warsow server executable')
    args = command(Path.home(), sys.argv[1])
    os.execv(args[0], args)
