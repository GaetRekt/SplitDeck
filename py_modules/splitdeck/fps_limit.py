"""Per-process DXVK limit, preserving configuration inherited at game launch.

Gamescope still sets the nested display rate. Some nested Wayland combinations do
not throttle an unsynchronised DXVK game, so its own limiter complements it. The
legacy D3D9/DXGI keys and the newer unified key cover both DXVK configurations.
No game file, Wine registry or global environment is modified.
"""
from __future__ import annotations

import os
import sys


def environment(limit: int, inherited: dict) -> dict:
    if type(limit) is not int or not 15 <= limit <= 240:
        raise ValueError('Invalid FPS limit')
    env = dict(inherited)
    previous = env.get('DXVK_CONFIG', '').rstrip()
    prefix = previous + ('' if previous.endswith(';') else ';') if previous else ''
    env['DXVK_CONFIG'] = prefix + ' '.join(f'{key}.maxFrameRate = {limit};' for key in ('dxvk', 'dxgi', 'd3d9'))
    return env


def main() -> int:
    if len(sys.argv) < 4 or sys.argv[2] != '--':
        return 2
    try:
        limit = int(sys.argv[1])
        env = environment(limit, os.environ)
    except ValueError:
        return 2
    os.execvpe(sys.argv[3], sys.argv[3:], env)
    return 1


if __name__ == '__main__':
    sys.exit(main())
