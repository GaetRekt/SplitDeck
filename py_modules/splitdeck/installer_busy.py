"""Is a GameDeck installation running on this console? (20 December 2026)

Two Warden's Will instances started while GameDeck was unpacking a FitGirl repack of Ground Branch.
Its decompressor (``cls-magic2_x64``, 4.7 GB) was killed by the kernel for lack of memory and, as it lived in Decky's
own unit, took the whole loader down with it; the installation had to start again. A session waits for the
installation instead: SplitDeck refuses to prepare one while a process works from GameDeck's staging folder
(``…/GameDeck/TorrentStaging/<job>/``) or runs one of the known unpackers. Read only, bounded, never kills anything.
"""
from __future__ import annotations

import os
from pathlib import Path

STAGING = '/gamedeck/torrentstaging/'
# Unpackers of repacks and archives, by their process name (``/proc/<pid>/comm``, 15 characters at most).
UNPACKERS = ('cls-magic', 'cls-srep', 'cls-lolz', 'unarc', 'isdone', 'quickbms')
# GameDeck's downloads (``aria2c``, started through ``runuser … env …``) name the staging folder too, and
# every running download refused sessions as « installation en cours (bus) ». A download is network-bound and small in
# memory. A wrapper (runuser, env, sudo) of a download is skipped too; a shell running an installer script still counts.
DOWNLOADERS = ('aria2c', 'curl', 'wget', 'qbittorrent', 'qbittorrent-nox')
WRAPPERS = ('runuser', 'env', 'sudo', 'su')
LIMIT = 4000


def _read(path: Path, size: int = 4096) -> str:
    try:
        with open(path, 'rb') as handle:
            return handle.read(size).replace(b'\0', b' ').decode('utf-8', 'replace')
    except OSError:
        return ''


def running(proc: str | Path = '/proc') -> str:
    """A short description of the installation at work (« setup.exe », « cls-magic2_x64. »), '' when none."""
    root = Path(proc)
    try: entries = os.listdir(root)
    except OSError: return ''
    for count, name in enumerate(entries):
        if count >= LIMIT: break
        if not name.isdigit(): continue
        comm = _read(root / name / 'comm', 64).strip()
        if comm.casefold().startswith(UNPACKERS): return comm
        if comm.casefold() in DOWNLOADERS: continue
        command = _read(root / name / 'cmdline')
        if comm.casefold() in WRAPPERS and any('/' + tool + ' ' in command for tool in DOWNLOADERS): continue
        if STAGING in command.replace('\\', '/').casefold():
            # The file run from the staging folder names the installation (« setup.exe », « Quake.sh »).
            for token in command.split():
                token = token.replace('\\', '/')
                if STAGING in token.casefold():
                    return token.rstrip('/').rsplit('/', 1)[-1][:60] or comm
            return comm
    return ''


# The refusal shown to the player; the installer's name ends it (the panel translates the fixed part).
BUSY = 'Installation de jeu en cours : la session attendra sa fin, pour ne pas manquer de mémoire ; installeur : '


def refusal(proc: str | Path = '/proc') -> str:
    """The message a session preparation returns while GameDeck installs, '' when nothing is being installed."""
    what = running(proc)
    if not what: return ''
    return BUSY + what
