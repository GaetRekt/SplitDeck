"""Start the native OpenTTD server with its own persistent world and exit save."""
from __future__ import annotations

import hashlib
import os
import stat
import sys
import tempfile
from pathlib import Path

if __package__:
    from . import profile_saves
else:
    import profile_saves

CONFIG = '''[network]
server_name = SplitDeck
server_game_type = local
server_port = 3979
min_active_clients = 1
autoclean_companies = false
[game_creation]
map_x = 8
map_y = 8
[gui]
autosave_on_exit = true
threaded_saves = false
autosave_interval = 5
'''


def command(home: Path, executable: str) -> list[str]:
    base = home / '.local/share/splitdeck-openttd'
    profile_saves.seed_configs(base, {'server.cfg': CONFIG})
    save = base / 'save/autosave/exit.sav'
    profile_saves._directory(save.parent)
    args = [executable, '-D', '0.0.0.0:3979', '-c', str(base / 'server.cfg'),
            '-x', '-I', 'OpenGFX', '-s', 'null', '-m', 'null']
    if save.is_symlink(): raise ValueError('OpenTTD save symlink refused')
    if save.exists():
        if not stat.S_ISREG(save.stat().st_mode) or not 8 <= save.stat().st_size <= 64 * 1024 * 1024:
            raise ValueError('OpenTTD save is not a regular bounded file; preserved for recovery')
        payload = save.read_bytes()
        if payload[:4] not in (b'OTTN', b'OTTZ', b'OTTX', b'OTTD'):
            raise ValueError('Unrecognized OpenTTD save header; preserved for recovery')
        backups = base / 'backups'
        profile_saves._directory(backups)
        backups.mkdir(exist_ok=True)
        target = backups / (hashlib.sha256(payload).hexdigest() + '.sav')
        with tempfile.NamedTemporaryFile(dir=backups, prefix='.backup-', delete=False) as out:
            temporary = Path(out.name)
            try:
                out.write(payload); out.flush(); os.fsync(out.fileno())
                try: os.link(temporary, target)
                except FileExistsError: pass
            finally:
                temporary.unlink(missing_ok=True)
        args += ['-g', str(save)]
    return args


if __name__ == '__main__':
    if len(sys.argv) != 2: raise SystemExit('Expected installed OpenTTD executable')
    args = command(Path.home(), sys.argv[1])
    # No child wrapper: SIGTERM reaches OpenTTD, which writes exit.sav natively.
    os.execv(args[0], args)
