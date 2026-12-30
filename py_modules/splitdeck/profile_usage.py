"""Disk space taken by the players' profiles (``<data>/profiles``): their homes, Proton prefixes and game copies.

Read-only and bounded: the settings show the total, nothing is removed here. Counted like ``du``: allocated blocks,
a file with several hard links once, symbolic links never followed, other file systems (a mounted game copy) left out.
"""
from __future__ import annotations

import os
import stat
import time
from pathlib import Path

ENTRY_LIMIT = 400_000
TIME_LIMIT = 8.0


def usage(root: Path, entry_limit: int = ENTRY_LIMIT, time_limit: float = TIME_LIMIT, clock=time.monotonic) -> dict:
    """{'ok', 'bytes', 'files', 'complete'}: ``complete`` is False when the walk stopped at its entry or time bound,
    and ``bytes`` is then a lower bound."""
    try:
        top = os.lstat(root)
    except FileNotFoundError:
        return {'ok': True, 'bytes': 0, 'files': 0, 'complete': True}
    except OSError as error:
        return {'ok': False, 'error': f'Profils illisibles : {error.strerror or error}', 'bytes': 0, 'files': 0, 'complete': False}
    if not stat.S_ISDIR(top.st_mode):
        return {'ok': True, 'bytes': 0, 'files': 0, 'complete': True}
    deadline = clock() + max(0.1, float(time_limit))
    total, files, entries, seen = 0, 0, 0, set()
    pending = [str(root)]
    while pending:
        folder = pending.pop()
        try:
            with os.scandir(folder) as listing:
                for entry in listing:
                    entries += 1
                    if entries > entry_limit or (entries % 512 == 0 and clock() > deadline):
                        return {'ok': True, 'bytes': total, 'files': files, 'complete': False}
                    try: info = entry.stat(follow_symlinks=False)
                    except OSError: continue
                    if info.st_dev != top.st_dev: continue
                    if stat.S_ISDIR(info.st_mode):
                        pending.append(entry.path)
                    elif info.st_nlink > 1:
                        if (info.st_dev, info.st_ino) in seen: continue
                        seen.add((info.st_dev, info.st_ino))
                    if not stat.S_ISDIR(info.st_mode): files += 1
                    total += info.st_blocks * 512
        except OSError:
            continue
    return {'ok': True, 'bytes': total, 'files': files, 'complete': True}
