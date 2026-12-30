"""Run an already installed piqueserver with private, persistent server data."""
from pathlib import Path
import os
import pwd
import shutil
import subprocess
import tempfile


def executable():
    found = shutil.which('piqueserver')
    if found:
        return found
    local = Path(pwd.getpwuid(os.getuid()).pw_dir) / '.local/bin/piqueserver'
    if local.is_file() and os.access(local, os.X_OK):
        return str(local)
    raise RuntimeError('piqueserver is required: install it separately in PATH or ~/.local/bin/piqueserver')


def prepare(command, destination):
    destination = Path(destination)
    if destination.is_symlink():
        raise ValueError('Server data must not be a symbolic link')
    if destination.exists():
        if not destination.is_dir() or not (destination / 'maps').is_dir():
            raise ValueError('Existing server data is incomplete; preserve it and repair its maps directory')
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.piqueserver-', dir=destination.parent))
    try:
        subprocess.run([command, '--copy-config', '-d', str(stage)], check=True, timeout=30)
        if not (stage / 'maps').is_dir():
            raise ValueError('piqueserver did not provide its default maps')
        # A concurrently created directory must never be replaced.
        if destination.exists() or destination.is_symlink():
            raise ValueError('Server data changed during preparation')
        stage.rename(destination)
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def main():
    command = executable()
    # The session runner already provides a private HOME for its server.
    destination = Path.home() / '.local/share/splitdeck-openspades'
    prepare(command, destination)
    config = Path(__file__).with_name('server.toml')
    os.execv(command, [command, '-d', str(destination), '-c', str(config)])


if __name__ == '__main__':
    main()
