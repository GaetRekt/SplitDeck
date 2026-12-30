"""What the games themselves wrote during an automatic session (12 December 2026).

The session log and Wine's output (``playerN.log``) do not hold the engines' own errors: Unity writes them in
``AppData/LocalLow/<Company>/<Product>/Player.log`` of each player's prefix (Dumb Ways to Build, Last Pirates Die
Together: Photon Fusion « CustomAuthenticationFailed », « Authentication type 'None' not supported »; Ghost Exile
« Max CCU »; Void Crew « UserId already joined »; Happy's Humble Burger Cult « Steamworks is not initialized »; Hover
« Windows mono path not found »), Unreal in ``Saved/Crashes/*/CrashContext.runtime-xml`` (Blazing Sails, Return to
Moria « 0xc06d007e »; Trail & Error « ObjectSerializationError »), the local Photon server in the session's
``server.log``. Only files written since the session started are read, each from its end and within a bound, and every
line that could carry a ticket or a token is dropped before it is kept anywhere."""
from __future__ import annotations

import os
import re
import stat
from pathlib import Path

TAIL = 64 * 1024
MAX_LINES = 200
LINE_MAX = 400
CRASHES_PER_PLAYER = 4
SEARCH_DEPTH = 4
# Lines never kept: Steam or Photon tickets, tokens.
SECRET = re.compile(r'ticket\s*[=:]|token', re.I)
# Long hexadecimal runs (session tickets, keys) are masked, the rest of the line kept: Clone Drone 1.12.1.7
# (13/12/2026) wrote PlayFab's refusal and the ticket on the same line, and dropping it hid the reason.
HEX = re.compile(r'[0-9a-f]{32,}|(?<=ticket )[0-9a-f]{8,}', re.I)
# 19/12/2026: web tokens (JWT « eyJ… », « Bearer … ») and long base64 runs are masked the same way.
OPAQUE = re.compile(r'\beyJ[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]+){0,2}|(?<=Bearer )\S+|[A-Za-z0-9_-]{48,}|'
                    r'[A-Za-z0-9+/]{40,}={1,2}')
# 19/12/2026: error names that contain « token » but carry none (Unreal's EOS « ExternalTokenValidationFailed »): the
# line is dropped as usual, only the name itself is kept.
SAFE_MARKERS = ('ExternalTokenValidationFailed',)
USERS = 'pfx/drive_c/users/steamuser'


def safe_lines(data: bytes, limit: int = MAX_LINES) -> list[str]:
    """Decoded lines of ``data``, hexadecimal runs and opaque tokens masked, the secret ones dropped (a known error
    name on such a line kept alone), each cut to ``LINE_MAX``; the last ``limit``."""
    out = []
    for raw in data.decode('utf-8', 'replace').splitlines():
        raw = OPAQUE.sub('…', HEX.sub('…', raw))
        if not raw.strip(): continue
        if SECRET.search(raw):
            marker = next((name for name in SAFE_MARKERS if name.casefold() in raw.casefold()), '')
            if marker: out.append(marker)
            continue
        out.append(raw.rstrip('\r')[:LINE_MAX])
    return out[-limit:]


def _regular(path: Path, started: float) -> bool:
    """A regular file, not a link, written since ``started``."""
    try:
        info = path.lstat()
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and info.st_mtime >= started


def tail(path: Path, started: float, size: int = TAIL) -> list[str]:
    """The end of ``path`` (at most ``size`` bytes), filtered; nothing for a link or a file older than the session."""
    if not _regular(path, started): return []
    try:
        with open(path, 'rb') as stream:
            end = stream.seek(0, os.SEEK_END)
            start = max(0, end - size)
            stream.seek(start)
            data = stream.read(size)
    except OSError:
        return []
    if start: data = data.partition(b'\n')[2]
    return safe_lines(data)


def unity_names(game_root: Path) -> list[tuple[str, str]]:
    """Company and product of each ``<Game>_Data/app.info`` in the game folder (two lines: company, product)."""
    names = []
    # The game folder or one level below it: GameDeck often installs « <Title>/<Title>/<Game>_Data » (Roadside Research,
    # 12 December 2026: the Player.log carrying « CustomAuthenticationFailed » was never read).
    folders = []
    try: children = sorted(Path(game_root).iterdir())[:64]
    except OSError: return []
    for child in children:
        try:
            if child.is_symlink() or not child.is_dir(): continue
            if child.name.endswith('_Data'): folders.append(child); continue
            folders += sorted(path for path in child.iterdir()
                              if path.name.endswith('_Data') and path.is_dir() and not path.is_symlink())[:4]
        except OSError:
            continue
    for folder in folders[:4]:
        info = folder / 'app.info'
        try:
            if info.is_symlink() or info.stat().st_size > 4096: continue
            lines = info.read_text(encoding='utf-8', errors='replace').splitlines()
        except OSError:
            continue
        if len(lines) >= 2 and lines[0].strip() and lines[1].strip():
            company, product = lines[0].strip(), lines[1].strip()
            if '/' in company + product or company in ('.', '..') or product in ('.', '..'): continue
            names.append((company, product))
    return names


def _crash_folders(base: Path, depth: int = SEARCH_DEPTH, inner: str = 'Crashes') -> list[Path]:
    """``Saved/Crashes`` folders (``Saved/<inner>``) under ``base``, links not followed, at most ``depth`` levels down."""
    found, level = [], [base]
    for _ in range(depth + 1):
        following = []
        for folder in level:
            crashes = folder / 'Saved' / inner
            if crashes.is_dir() and not crashes.is_symlink() and not (folder / 'Saved').is_symlink():
                found.append(crashes)
            try: children = [child for child in folder.iterdir() if child.is_dir() and not child.is_symlink()]
            except OSError: continue
            following += sorted(children)[:64]
        level = following[:512]
    return found


def unreal_crashes(bases: list[Path], started: float) -> list[str]:
    """The error message of each Unreal crash report written since ``started`` (newest first, a few per player)."""
    reports = []
    for base in bases:
        for crashes in _crash_folders(base):
            try: reports += [path for path in crashes.glob('*/CrashContext.runtime-xml') if _regular(path, started)]
            except OSError: continue
    def written(path: Path) -> float:
        try: return path.lstat().st_mtime
        except OSError: return 0.0
    reports.sort(key=written, reverse=True)
    lines = []
    for report in reports[:CRASHES_PER_PLAYER]:
        try:
            with open(report, 'rb') as stream: data = stream.read(TAIL)
        except OSError:
            continue
        text = data.decode('utf-8', 'replace')
        found = re.findall(r'<(ErrorMessage|CrashType|BuildConfiguration)>([^<]{0,600})</\1>', text)
        lines += safe_lines('\n'.join(f'{name}: {value}' for name, value in found).encode())
    return lines


# 19/12/2026 (P10): Unreal's own log, « Saved/Logs/<Project>.log » under AppData/Local of each player's prefix (or in the
# player's copy of the game folder). The join is tried in the first minutes, so a long log is read at both ends: its head
# keeps only the lines worth knowing, its end is kept whole. The players quit host first, so the guest's log normally ends
# with a lost or timed-out connection: once the guest was welcomed by the host, or the game began to exit, the join
# failure lines that follow are dropped (they do not say why the players did not meet).
UNREAL_LOGS_PER_PLAYER = 2
UNREAL_LOG_HEAD = 512 * 1024
UNREAL_NOTEWORTHY_LINES = 120
UNREAL_LAST_LINES = 60
UNREAL_NOTEWORTHY = re.compile(r'PendingConnectionFailure|TravelFailure|NetworkFailure|Welcomed by server|Join succeeded|'
                               r'NetDriverEOS|SE_HOST_NOT_FOUND|ExternalTokenValidationFailed|EOS_|LogExit|Fatal error|'
                               r'Error:', re.I)
UNREAL_MET = re.compile(r'Welcomed by server|Join succeeded', re.I)
UNREAL_EXIT = re.compile(r'LogExit:|RequestExit', re.I)
UNREAL_JOIN_LINE = re.compile(r'PendingConnectionFailure|TravelFailure|NetworkFailure|ConnectionTimeout|ConnectionLost|'
                              r'SE_HOST_NOT_FOUND', re.I)


def _newest(paths: list[Path], started: float, count: int) -> list[Path]:
    """The ``count`` newest regular files of ``paths`` written since ``started``."""
    def written(path: Path) -> float:
        try: return path.lstat().st_mtime
        except OSError: return 0.0
    return sorted((path for path in paths if _regular(path, started)), key=written, reverse=True)[:count]


def unreal_log_lines(path: Path, started: float) -> list[str]:
    """The lines of one Unreal log that matter (see above), filtered like every engine log."""
    if not _regular(path, started): return []
    try:
        with open(path, 'rb') as stream:
            size = stream.seek(0, os.SEEK_END)
            stream.seek(0)
            if size <= UNREAL_LOG_HEAD + TAIL:
                lines = safe_lines(stream.read(size), limit=1 << 30)
            else:
                head = stream.read(UNREAL_LOG_HEAD).rpartition(b'\n')[0]
                stream.seek(size - TAIL)
                end = stream.read(TAIL).partition(b'\n')[2]
                lines = [line for line in safe_lines(head, limit=1 << 30) if UNREAL_NOTEWORTHY.search(line)]
                lines += safe_lines(end, limit=1 << 30)
    except OSError:
        return []
    kept, over = [], False
    for line in lines:
        if over and UNREAL_JOIN_LINE.search(line): continue
        kept.append(line)
        if UNREAL_MET.search(line) or UNREAL_EXIT.search(line): over = True
    noteworthy = [index for index, line in enumerate(kept) if UNREAL_NOTEWORTHY.search(line)][:UNREAL_NOTEWORTHY_LINES]
    chosen = sorted({*noteworthy, *range(max(0, len(kept) - UNREAL_LAST_LINES), len(kept))})
    return [kept[index] for index in chosen]


def unreal_logs(bases: list[Path], started: float) -> list[str]:
    """The Unreal logs written since ``started`` under ``bases`` (newest first, a few per player)."""
    found = []
    for base in bases:
        for folder in _crash_folders(base, inner='Logs'):
            try: found += list(folder.glob('*.log'))[:64]
            except OSError: continue
    lines = []
    for path in _newest(found, started, UNREAL_LOGS_PER_PLAYER): lines += unreal_log_lines(path, started)
    return lines


# 19/12/2026 (P10): Godot's log, « app_userdata/<Project>/logs/godot.log » under AppData/Roaming/Godot (or the project's
# own folder there when it sets a custom user folder).
GODOT_LOGS = ('AppData/Roaming/Godot/app_userdata/*/logs/godot.log', 'AppData/Roaming/*/logs/godot.log')


def godot_logs(users: Path, started: float) -> list[str]:
    found = []
    for pattern in GODOT_LOGS:
        try: found += sorted(users.glob(pattern))[:16]
        except OSError: continue
    lines = []
    for path in _newest(found, started, 1): lines += tail(path, started)
    return lines


def collect(plan: dict, started: float, data_dir: Path) -> str:
    """The engines' logs of every player of ``plan`` and the session's server log, written since ``started``."""
    out = []
    game_root = Path(str(plan.get('game_root') or ''))
    names = unity_names(game_root) if plan.get('game_root') else []
    for row in plan.get('instances') or []:
        try: slot = int(row.get('slot', 0)) + 1
        except (TypeError, ValueError): slot = 0
        profile = Path(str(row.get('profile') or ''))
        prefix = Path(str(row.get('prefix') or profile / 'pfx'))
        users = prefix / USERS
        for company, product in names:
            # 13/12/2026 (Storm Chasers 0.8.0): Unity up to 2018 names its log « output_log.txt » in the same folder.
            for path in (users / 'AppData/LocalLow' / company / product / 'Player.log',
                         users / 'AppData/LocalLow' / company / product / 'output_log.txt',
                         profile / 'home/.config/unity3d' / company / product / 'Player.log'):
                out += [f'[Unity J{slot}] {line}' for line in tail(path, started)]
        bases = [users / 'AppData/Local']
        overlay = row.get('game_overlay') or {}
        if isinstance(overlay, dict) and overlay.get('upper'): bases.append(Path(str(overlay['upper'])))
        out += [f'[Unreal J{slot}] {line}' for line in unreal_crashes(bases, started)]
        # 19/12/2026 (P10): the engines' running logs, Unreal's Saved/Logs and Godot's godot.log.
        out += [f'[Unreal log J{slot}] {line}' for line in unreal_logs(bases, started)]
        out += [f'[Godot J{slot}] {line}' for line in godot_logs(users, started)]
    # 12/12/2026: logs the engine writes in the game folder (Conan Unconquered log/LogFile_0.txt, below).
    if plan.get('game_root'): out += [f'[Jeu] {line}' for line in folder_logs(game_root, plan, started)]
    out += [f'[Serveur] {line}' for line in tail(Path(data_dir) / 'server.log', started)]
    return '\n'.join(out)


# 12/12/2026: Petroglyph engines write their log in the game folder, not in the player's profile (Conan Unconquered
# 1.143.703634, 11/12/2026: log/LogFile_0.txt held the coordinator's « login_v2 » answered 401). Read in the
# game folder and in each player's copy of it (game_overlay upper layer), only when written since the session started.
FOLDER_LOGS = ('log/LogFile_*.txt',)
FOLDER_LOG_FILES = 4


def folder_logs(game_root: Path, plan: dict, started: float) -> list[str]:
    bases = [Path(game_root)]
    for row in plan.get('instances') or []:
        overlay = row.get('game_overlay') or {}
        if isinstance(overlay, dict) and overlay.get('upper'): bases.append(Path(str(overlay['upper'])))
    lines = []
    for base in bases:
        try:
            if base.is_symlink() or (base / 'log').is_symlink(): continue
            found = sorted(path for pattern in FOLDER_LOGS for path in base.glob(pattern))[:FOLDER_LOG_FILES]
        except OSError:
            continue
        for path in found: lines += tail(path, started)
    return lines[-MAX_LINES:]
