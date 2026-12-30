"""Start Tesseract with an isolated, initially private server configuration."""
from __future__ import annotations

import os
import sys
from pathlib import Path

if __package__:
    from . import profile_saves
else:
    import profile_saves

CONFIG = '''serverport 42000
serverip 0.0.0.0
maxclients 4
updatemaster 0
mastername ""
serverdesc "SplitDeck"
'''


def command(home: Path, executable: str) -> list[str]:
    base = home / '.local/share/splitdeck-tesseract'
    profile_saves.seed_configs(base, {'config/server-init.cfg': CONFIG})
    return [executable, '-u' + str(base)]


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Expected installed Tesseract server executable')
    args = command(Path.home(), sys.argv[1])
    os.execv(args[0], args)
