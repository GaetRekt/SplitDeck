#!/usr/bin/env python3
"""SplitDeck session runner, started by the session's Steam shortcut (« Jeu à deux »).

``runner.py session <plan>``: starts a nested KWin as large as the screen (Steam shows it like a game), which runs
``runner.py inner <plan>``: the optional LAN server, then one gamescope window per player, placed by a KWin script
generated for this session (each window is matched by the process id of its gamescope). The session ends when every
player's game has ended, or when the shortcut is stopped from Steam."""
from __future__ import annotations

import json
import fcntl
import hashlib
import os
import secrets
import select
import shutil
import signal
import subprocess
import sys
import time
import tempfile
import shlex
from pathlib import Path, PureWindowsPath

if __package__:
    from . import profile_saves, file_overrides, steamemu, prefix_setup, game_overlay, decklink, netiso, ini_values
else:
    import profile_saves, file_overrides, steamemu, prefix_setup, game_overlay, decklink, netiso, ini_values
if __package__:  # 12/12/2026: old games (DirectPlay in the prefix, an edition's files for the HOME)
    from . import prefix_components, profile_seed
else:
    import prefix_components, profile_seed
if __package__:  # 13/12/2026: an installer's registry values in the player's prefix
    from . import registry
else:
    import registry
if __package__:  # 20/12/2026: console lines typed in the game (Ground Branch)
    from . import console_typer
else:
    import console_typer
if __package__:  # 29/12/2026: guests join player 1's EOS lobby through EOS Reimagined's control broker (Everwind)
    from . import eosr_control
else:
    import eosr_control
if __package__:  # 22/12/2026: video memory while the games run
    from . import vram_watch
else:
    import vram_watch
if __package__:  # 23/12/2026: a clipboard shared by the players' displays
    from . import clipboard_relay
else:
    import clipboard_relay
if __package__:  # 27/12/2026: text typed with a player's controller
    from . import pad_text_entry
else:
    import pad_text_entry
if __package__:  # 30/12/2026: each player's controller found again when the shortcut replays the plan
    from . import devices
else:
    import devices
if __package__:  # 30/12/2026: display sockets left behind, Steam's performance overlay
    from . import runtime_files
else:
    import runtime_files

HERE = Path(__file__).resolve()
KWINRC = """[org.kde.kdecoration2]
NoPlugin=true

[Plugins]
blurEnabled=false
contrastEnabled=false
kwin4_effect_translucencyEnabled=false
overviewEnabled=false
windowviewEnabled=false

[Windows]
Placement=Smart
FocusPolicy=FocusFollowsMouse
"""


LOG_LIMIT = 512 * 1024
# Game and server output: Wine/DXVK can be verbose for hours, so each file keeps its newest part.
OUTPUT_LIMIT = 8 * 1024 * 1024
OUTPUT_KEEP = 1024 * 1024
OUTPUT_MARK = b'\n[SplitDeck] older output removed to bound this file\n'


def output_file(path: Path):
    """An emptied log opened in append mode: children keep writing at its end after a trim."""
    path.write_bytes(b'')
    return open(path, 'ab')


def trim_output(path: Path, limit: int = OUTPUT_LIMIT, keep: int = OUTPUT_KEEP) -> bool:
    """Keep only the newest ``keep`` bytes once ``path`` exceeds ``limit``; True when trimmed."""
    try:
        if path.is_symlink() or path.stat().st_size <= limit: return False
        with path.open('r+b') as stream:
            stream.seek(-keep, os.SEEK_END)
            tail = stream.read()
            stream.seek(0)
            stream.truncate(0)
            stream.write(OUTPUT_MARK + tail)
        return True
    except OSError:
        return False


def trim_outputs(data_dir: Path, names) -> None:
    for name in names: trim_output(data_dir / name)


LOG_GENERATIONS = 3


def rotate_log(data_dir: Path):
    try:
        with open(data_dir / '.session-log.lock', 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            path = data_dir / 'session.log'
            if path.exists():
                # 0.3.174: a session that stopped on its own was followed by two relaunches; with a
                # single generation, its log was gone. The last three sessions are kept: .1 (latest) to .3.
                for n in range(LOG_GENERATIONS - 1, 0, -1):
                    older = data_dir / f'session.log.{n}'
                    if older.exists(): os.replace(older, data_dir / f'session.log.{n + 1}')
                os.replace(path, data_dir / 'session.log.1')
    except OSError: pass


def log(data_dir: Path, text: str):
    try:
        with open(data_dir / '.session-log.lock', 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            path = data_dir / 'session.log'
            line = (time.strftime('%H:%M:%S ') + text[:4096] + '\n').encode('utf-8', errors='replace')
            if path.exists() and path.stat().st_size + len(line) > LOG_LIMIT:
                os.replace(path, data_dir / 'session.log.1')
            with path.open('ab') as stream: stream.write(line)
    except OSError: pass


def tail_log(data_dir: Path, lines: int = 40) -> str:
    try:
        with (data_dir / 'session.log').open('rb') as stream:
            size = stream.seek(0, os.SEEK_END)
            start = max(0, size - 64 * 1024)
            stream.seek(start)
            data = stream.read(64 * 1024)
        if start: data = data.partition(b'\n')[2]
        return '\n'.join(data.decode('utf-8', errors='replace').splitlines()[-max(1, min(int(lines), 200)):])
    except OSError: return ''


def _write_status(data_dir: Path, value: dict):
    """Atomic replacement; caller holds .session.lock."""
    target = data_dir / 'session.json'
    try: previous = target.stat()
    except FileNotFoundError: previous = None
    fd, temporary = tempfile.mkstemp(prefix='.session-', suffix='.tmp', dir=data_dir)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            if previous is not None:
                created = os.fstat(stream.fileno())
                if (created.st_uid, created.st_gid) != (previous.st_uid, previous.st_gid):
                    os.fchown(stream.fileno(), previous.st_uid, previous.st_gid)
                os.fchmod(stream.fileno(), previous.st_mode & 0o777)
            json.dump(value, stream)
        os.replace(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)


def status(data_dir: Path, fresh: bool = False, **values):
    """Updates session.json; ``fresh`` starts it again (a new session keeps nothing of the previous one)."""
    try:
        with open(data_dir / '.session.lock', 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            current = read_status(data_dir) if not fresh else {}
            current.update(values, updated=time.time())
            _write_status(data_dir, current)
    except OSError: pass


def read_status(data_dir: Path) -> dict:
    try:
        value = json.loads((data_dir / 'session.json').read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError): return {}


def oom_kills(proc: Path = Path('/proc')):
    """Kernel OOM kills since boot (``/proc/vmstat`` ``oom_kill``), or None when unreadable. When the OOM killer
    stops one game process, systemd stops the whole Steam launch scope, runner included (Icarus):
    a higher count than at session start is the only trace left of that cause."""
    try:
        for line in (proc / 'vmstat').read_text().splitlines():
            name, _, value = line.partition(' ')
            if name == 'oom_kill': return int(value)
    except (OSError, ValueError): pass
    return None


SEED_PARTS = ('AppData', 'Documents', 'Saved Games')
SEED_SKIP = {'temp', 'd3dscache', 'microsoft', 'nvidia', 'shader_cache', 'gpucache', 'crashes', 'webcache', 'cache'}


def row_prefix(row: dict) -> Path:
    """This player's Proton prefix (``STEAM_COMPAT_DATA_PATH``); plans older than 0.3.193 always used ``pfx``."""
    return Path(row['prefix']) if row.get('prefix') else Path(row['profile']) / 'pfx'


# Room left on the disk after each copied file: a save copy never fills the disk the game itself needs.
SEED_SPARE = 256 << 20
SEED_CHECKED = 'sizes checked'


def _seed_files(source: Path):
    """(origin, relative path) of the Windows user data ``seed_prefix`` copies."""
    for part in SEED_PARTS:
        top = source / part
        if not top.is_dir() or top.is_symlink(): continue
        for folder, dirs, files in os.walk(top):
            dirs[:] = [name for name in dirs if name.casefold() not in SEED_SKIP and not os.path.islink(os.path.join(folder, name))]
            relative = Path(folder).relative_to(source)
            for name in files:
                origin = Path(folder) / name
                if origin.is_symlink() or not origin.is_file(): continue
                yield origin, relative / name


def _free_bytes(path: Path) -> int:
    while not path.exists() and path != path.parent: path = path.parent
    return shutil.disk_usage(path).free


def seed_check(source: Path, target: Path, marker: Path, limit_files: int = 20000) -> list[str]:
    """Once per prefix seeded before 0.3.322 (copies were written under their final name): the files shorter than their
    original, which an interrupted copy may have cut. Only reported, never replaced: the game may have rewritten them."""
    shorter = []
    try:
        for count, (origin, relative) in enumerate(_seed_files(source)):
            if count >= limit_files: break
            destination = target / relative
            try:
                if (not destination.is_symlink() and destination.is_file()
                        and destination.stat().st_size < origin.stat().st_size):
                    shorter.append(str(relative))
            except OSError: continue
        with marker.open('a', encoding='utf-8') as stream: stream.write(SEED_CHECKED + '\n')
    except OSError: pass
    return shorter


def seed_prefix(source: Path, target: Path, limit_files: int = 20000, limit_bytes: int = 4 << 30,
                cancellation=None, free=_free_bytes) -> int:
    """Fill a new versioned prefix with the player's Windows user data (saves, settings) from ``pfx`` once,
    before Proton creates it; Proton only adds its default files where none exist. Links, caches and temporary
    folders are left out; nothing already in the target is replaced. Each file is copied under a temporary name, then
    put in place: an interrupted copy never leaves a cut save under the real name. The prefix is marked as seeded only
    when every file was copied (a limit reached, a full disk or a stop leaves it unmarked: the next session goes on).
    Returns the number of files copied."""
    marker = target.parents[3] / '.splitdeck-seeded' if len(target.parents) > 3 else None
    if marker is None or marker.exists() or not source.is_dir() or source.is_symlink(): return 0
    count = size = 0
    complete = True
    for origin, relative in _seed_files(source):
        if cancellation is not None: cancellation.check()
        destination = target / relative
        if destination.exists() or destination.is_symlink(): continue
        length = origin.stat().st_size
        if count >= limit_files or size + length > limit_bytes or free(target) < length + SEED_SPARE:
            complete = False
            break
        if profile_saves.copy_new(origin, destination):
            count += 1; size += length
    if complete:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(f'{count} files from {source}\n{SEED_CHECKED}\n', encoding='utf-8')
    return count


def prepare_windata_dirs(profile: Path, items, prefix: Path | None = None) -> list:
    """Folders a game expects in the player's Windows user folder but never creates itself (Len's Island:
    « LocalLow/Flow Studio/Len's Island/Steam/<Steam id> »). ``$STEAMID`` is this player's emulated Steam id;
    an entry that needs it is skipped while the id is unknown. Never through a link, never outside the profile."""
    base = ((prefix or profile / 'pfx') / 'pfx/drive_c/users/steamuser').resolve()
    steam_id = steamemu.profile_steam_id(profile)
    made = []
    for item in items:
        if '$STEAMID' in item and steam_id is None: continue
        relative = item.replace('$STEAMID', str(steam_id))
        target = base
        for part in relative.split('/'):
            target = target / part
            if target.is_symlink(): raise ValueError('Dossier du profil : lien symbolique refusé')
        if base not in target.resolve().parents: raise ValueError('Dossier du profil hors du profil')
        target.mkdir(parents=True, exist_ok=True)
        made.append(str(target))
    return made


def read_plan(plan_path: Path) -> dict:
    try:
        value = json.loads(Path(plan_path).read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError): return {}


# ---- 30/12/2026: the « Jeu à deux » Steam shortcut replays the last plan as it was prepared, with the node paths Linux
# had given the controllers that day. After a restart or a re-plug, a missing node stopped the session at once and a
# renumbered one gave a pad to the wrong player, with no clear message. Each player's pad is now found again by its
# identity (devices.resolve) and its nodes rewritten in the plan before anything starts; a pad that cannot be found
# stops the session with one line that says what to do.
PAD_RETRY = 'repassez par Jeu à deux › Lancer'


def _nodes(item: dict) -> list[str]:
    return [item.get('event') or '', *(item.get('js') or []), *(item.get('hidraw') or [])]


def _rewrite_nodes(value, holders: dict, fresh: list[dict], renamed: dict):
    """``value`` with the controllers' nodes replaced. A bubblewrap ``--dev-bind`` of a prepared node (exposed to the
    player, or hidden behind /dev/null) is rebuilt from the player's current nodes, whose jsN and hidrawN may also
    differ in number; any other occurrence of a prepared node takes its new path (``renamed``)."""
    if isinstance(value, dict):
        return {key: _rewrite_nodes(item, holders, fresh, renamed) for key, item in value.items()}
    if isinstance(value, str):
        return renamed.get(value, value)
    if not isinstance(value, list):
        return value
    out, at, exposed, hidden = [], None, [], []
    index = 0
    while index < len(value):
        item = value[index]
        if (item == '--dev-bind' and index + 2 < len(value) and isinstance(value[index + 1], str)
                and value[index + 2] in holders and value[index + 1] in (value[index + 2], '/dev/null')):
            player = holders[value[index + 2]]
            group = exposed if value[index + 1] == value[index + 2] else hidden
            if player not in group: group.append(player)
            if at is None: at = len(out)
            index += 3
            continue
        out.append(_rewrite_nodes(item, holders, fresh, renamed))
        index += 1
    if at is not None:
        binds = []
        for player in exposed:
            for node in [fresh[player]['event'], *fresh[player]['js']]: binds += ['--dev-bind', node, node]
        kept = {node for player in exposed for node in fresh[player]['hidraw']}
        for player in hidden:
            for node in fresh[player]['hidraw']:
                if node not in kept: binds += ['--dev-bind', '/dev/null', node]
        out[at:at] = binds
    return out


def resolve_controllers(plan: dict, current: list[dict] | None = None, exists=os.path.exists):
    """Finds each player's controller again before a session starts. Returns (log lines, problem, changed): ``problem``
    is the status error when a pad cannot be found (its log line comes first in the lines); ``changed`` says the plan
    was rewritten in place with the current nodes. A plan from before 0.3.327 (no ``controllers``) runs as prepared
    while its nodes exist."""
    stored = plan.get('controllers')
    if not isinstance(stored, list) or not stored or not all(isinstance(item, dict) for item in stored):
        for row in plan.get('instances') or []:
            node = row.get('controller') if isinstance(row, dict) else None
            if isinstance(node, str) and node and not exists(node):
                slot = int(row.get('slot') or 0) + 1
                name = str(row.get('controller_name') or '')
                return ([f"manette du joueur {slot} introuvable ({(name + ', ') if name else ''}préparée sur {node}) : {PAD_RETRY}"],
                        f'Manette du joueur {slot} introuvable : {PAD_RETRY}', False)
        return [], None, False
    stored = [devices.identity(item) for item in stored]
    found = devices.resolve(stored, devices.list_controllers() if current is None else current, exists)
    for index, row in enumerate(found):
        if row is None:
            want = stored[index]
            label = want['name'] or want['ident'] or 'manette'
            return ([f"manette du joueur {index + 1} introuvable ({label}, préparée sur {want['event']}) : {PAD_RETRY}"],
                    f'Manette du joueur {index + 1} introuvable : {PAD_RETRY}', False)
    fresh = [devices.identity(row) for row in found]
    if all(_nodes(old) == _nodes(new) for old, new in zip(stored, fresh)):
        return [], None, False
    holders = {node: index for index, old in enumerate(stored) for node in _nodes(old) if node}
    renamed = {}
    for old, new in zip(stored, fresh):
        renamed[old['event']] = new['event']
        for kind in ('js', 'hidraw'):
            renamed.update(zip(old[kind], new[kind]))
    plan['instances'] = _rewrite_nodes(plan.get('instances') or [], holders, fresh, renamed)
    by_event = {new['event']: new for new in fresh}
    for row in plan['instances']:
        if isinstance(row, dict) and row.get('controller') in by_event and by_event[row['controller']]['name']:
            row['controller_name'] = by_event[row['controller']]['name']
    plan['controllers'] = fresh
    lines = [f"manette du joueur {index + 1} retrouvée sur {new['event']} (préparée sur {old['event']})"
             for index, (old, new) in enumerate(zip(stored, fresh)) if old['event'] != new['event']]
    return lines or ['nœuds des manettes mis à jour depuis la préparation'], None, True


def write_plan(plan: dict, plan_path: Path) -> None:
    """Replaces the plan file atomically, readable by its user only, as plan.write does."""
    temporary = plan_path.with_name('.' + plan_path.name + '.tmp')
    temporary.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding='utf-8')
    os.chmod(temporary, 0o600)
    os.replace(temporary, plan_path)


def clear_leftovers(plan: dict) -> None:
    """What a session whose inner runner could not clean up leaves behind: the per-player game copies (mountinfo decides)
    and the players' network folder."""
    rows = [row for row in plan.get('instances') or [] if isinstance(row, dict) and isinstance(row.get('game_overlay'), dict)
            and isinstance(row['game_overlay'].get('mount'), str)]
    try: game_overlay.unmount_all(rows)
    except (OSError, KeyError, TypeError, subprocess.SubprocessError): pass
    # 25/12/2026: the players' network folder too (its state file and socket).
    network = plan.get('network')
    if isinstance(network, dict) and isinstance(network.get('dir'), str):
        try: netiso.clear(network)
        except OSError: pass


def clear_session_files(data_dir: Path, only_ended: bool = True) -> list[str]:
    """Removes the display sockets and locks recorded by the last session that nothing live uses, once (30/12/2026).
    ``only_ended``: from the backend (plugin load), never while that session is still starting or running."""
    try:
        with open(data_dir / '.session.lock', 'r+') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            current = read_status(data_dir)
            saved = current.get('runtime_files')
            if not isinstance(saved, dict) or saved.get('cleaned'): return []
            if only_ended and current.get('state') in ('starting', 'running'): return []
            removed = runtime_files.clear_session(saved)
            current['runtime_files'] = {**saved, 'cleaned': True}
            _write_status(data_dir, current)
            return removed
    except OSError:
        return []


def session_tags(state: dict) -> set:
    return {tag for tag in state.get('process_tags') or [] if isinstance(tag, str) and len(tag) == 32}


def reconcile_status(data_dir: Path, script: Path, plan_path: Path) -> dict:
    """Persist an observed runner disappearance without guessing its cause or exit codes."""
    current = read_status(data_dir)
    if current.get('state') in ('starting', 'running'):
        try:
            # The runner creates this lock. Do not create a root-owned lock from the
            # backend before the desktop user's first session can start.
            with open(data_dir / '.session.lock', 'r+') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                current = read_status(data_dir)
                if current.get('state') in ('starting', 'running') and not is_session_runner(current, script, plan_path):
                    observed = time.time()
                    kills, before = oom_kills(), current.get('oom_kills')
                    memory = isinstance(before, int) and isinstance(kills, int) and kills > before
                    # A stop asked from the page goes through Steam's reaper, which can end the runner
                    # before it writes its own end line: the request it recorded first is the reason.
                    requested = not memory and bool(current.get('stop_requested'))
                    reason = 'out_of_memory' if memory else 'stopped' if requested else 'runner_disappeared'
                    current.update(state='ended', active_players=0, updated=observed,
                                   end_observed=observed, end_reason=reason)
                    tags = {tag for tag in current.pop('process_tags', None) or [] if isinstance(tag, str) and len(tag) == 32}
                    _write_status(data_dir, current)
                    # Its games and Wine helpers would otherwise stay behind, and Steam keeps saying « already running ».
                    end_tagged_processes(tags)
                    # A per-player game copy left mounted by a dead fuse-overlayfs refuses the next launch.
                    clear_leftovers(read_plan(plan_path))
                    # 30/12/2026: and the display sockets and locks of its dead compositors.
                    saved = current.get('runtime_files')
                    if isinstance(saved, dict) and not saved.get('cleaned'):
                        try: runtime_files.clear_session(saved)
                        except OSError: pass
                        current['runtime_files'] = {**saved, 'cleaned': True}
                        _write_status(data_dir, current)
                    if (data_dir / 'session.log').is_file():
                        log(data_dir, {'out_of_memory': 'session arrêtée par le système : mémoire insuffisante (OOM du noyau)',
                                       'stopped': 'session terminée (arrêt demandé, fin des processus par Steam)',
                                       'runner_disappeared': 'session terminée sans résultat : exécuteur disparu'}[reason])
        except OSError:
            # Read-only/legacy data still reports the live observation through RPC.
            if current.get('state') in ('starting', 'running') and not is_session_runner(current, script, plan_path):
                current['state'] = 'ended'
    if current.get('state') == 'ended': current['active_players'] = 0
    return current or {'state': 'idle'}


def process_identity(pid: int, proc: Path = Path('/proc')) -> dict:
    """Identify a process across PID reuse and reboot without retaining its command line."""
    try:
        fields = (proc / str(pid) / 'stat').read_text().rsplit(')', 1)[1].split()
        return {'boot_id': (proc / 'sys/kernel/random/boot_id').read_text().strip(),
                'start_ticks': fields[19]}
    except (OSError, ValueError, IndexError): return {}


def is_session_runner(state: dict, script: Path, plan_path: Path, proc: Path = Path('/proc')) -> bool:
    try:
        pid = int(state.get('runner') or 0)
        if pid <= 0: return False
        args = (proc / str(pid) / 'cmdline').read_bytes().split(b'\0')
        # The only supported launch is python runner.py session <plan>.
        if len(args) != 5 or args[-1] != b'': return False
        if args[1:4] != [os.fsencode(script), b'session', os.fsencode(plan_path)]: return False
        identity = state.get('runner_identity')
        return not identity or identity == process_identity(pid, proc)
    except (OSError, TypeError, ValueError): return False


def end_groups(groups: list[int], grace: float = 3.0):
    """SIGTERM to each process group, SIGKILL to those still there after ``grace`` seconds."""
    for group in groups:
        try: os.killpg(group, signal.SIGTERM)
        except OSError: pass

    deadline = time.monotonic() + grace
    while time.monotonic() < deadline:
        alive = []
        for group in groups:
            try: os.killpg(group, 0); alive.append(group)
            except OSError: pass
        if not alive: return
        time.sleep(0.2)
    for group in groups:
        try: os.killpg(group, signal.SIGKILL)
        except OSError: pass


def _group_members(leaders: set[int], proc: Path = Path('/proc')) -> list[int]:
    """Processes of these process groups other than their gamescope (leader, reaper) and its Xwayland."""
    found = []
    try: entries = list(proc.iterdir())
    except OSError: return found
    for entry in entries:
        if not entry.name.isdigit() or int(entry.name) in leaders: continue
        try:
            text = (entry / 'stat').read_text(encoding='utf-8', errors='replace')
            comm = text[text.index('(') + 1:text.rindex(')')]
            fields = text[text.rindex(')') + 2:].split()
            group = int(fields[2])
        except (OSError, ValueError, IndexError): continue
        if fields[0] == 'Z': continue  # already ended, waiting for its parent
        if group in leaders and comm != 'Xwayland' and not comm.startswith('gamescope'):
            found.append(int(entry.name))
    return found


def end_games_first(leaders: list[int], grace: float = 1.5, proc: Path = Path('/proc')) -> None:
    """SIGTERM to the games of these players' groups, then up to ``grace`` seconds for them to go. Their gamescope
    is left to quit by itself when its game ends; ``end_groups`` remains the bound."""
    leaders = {int(pid) for pid in leaders if int(pid or 0) > 0}
    if not leaders: return
    games = _group_members(leaders, proc)
    if not games: return
    for pid in games:
        try: os.kill(pid, signal.SIGTERM)
        except OSError: pass
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline and _group_members(leaders, proc):
        time.sleep(.1)


PROCESS_TAG = 'SPLITDECK_PROCESS_TAG'


def _process_environ(entry: Path) -> set:
    """A process's environment entries. A Wine game whose main thread has exited stays a zombie leader while its
    other threads wait forever (Shape of Dreams, Jump Space on the test machine): its own ``environ`` reads empty,
    so the tag is read from a thread still alive. Steam's reaper otherwise waits on it and refuses the next launch
    (« Game already running »)."""
    try:
        own = (entry / 'environ').read_bytes()
    except OSError:
        own = b''
    if own: return set(own.split(b'\0'))
    try:
        for task in sorted((entry / 'task').iterdir(), key=lambda item: item.name):
            if task.name == entry.name: continue
            try:
                data = (task / 'environ').read_bytes()
            except OSError:
                continue
            if data: return set(data.split(b'\0'))
    except OSError:
        pass
    return set()


def end_tagged_processes(tags: set[str], grace: float = .5):
    """Close this launch's detached helpers, without matching game names or prefixes.

    Wine helpers can leave their original process group and be adopted by Steam's
    reaper. An inherited, per-launch tag identifies them; pidfds keep signalling
    safe if a PID disappears or is reused while cleanup runs.
    """
    if not tags: return
    expected = {os.fsencode(PROCESS_TAG + '=' + tag) for tag in tags}
    handles = []
    try:
        for entry in Path('/proc').iterdir():
            if not entry.name.isdigit() or int(entry.name) <= 1 or int(entry.name) == os.getpid(): continue
            fd = None
            try:
                if entry.stat().st_uid != os.getuid(): continue
                fd = os.pidfd_open(int(entry.name))
                if not expected.intersection(_process_environ(entry)): continue
                handles.append(fd)
                fd = None
            except (OSError, ValueError): pass
            finally:
                if fd is not None: os.close(fd)
        pending = select.poll()
        alive = set()
        for fd in handles:
            try:
                signal.pidfd_send_signal(fd, signal.SIGTERM)
                pending.register(fd, select.POLLIN)
                alive.add(fd)
            except OSError: pass
        deadline = time.monotonic() + grace
        while alive and time.monotonic() < deadline:
            for fd, _ in pending.poll(max(0, min(100, int((deadline - time.monotonic()) * 1000)))):
                alive.discard(fd)
                pending.unregister(fd)
        for fd in alive:
            try: signal.pidfd_send_signal(fd, signal.SIGKILL)
            except OSError: pass
    except OSError: pass
    finally:
        for fd in handles: os.close(fd)


class SessionStopped(Exception):
    """Cooperative cancellation, raised only outside process registration and file writes."""


class Cancellation:
    def __init__(self):
        self.requested = False
        self.previous = {}

    def __enter__(self):
        def request(*_): self.requested = True
        for sig in (signal.SIGTERM, signal.SIGINT):
            self.previous[sig] = signal.signal(sig, request)
        return self

    def __exit__(self, *_):
        for sig, handler in self.previous.items(): signal.signal(sig, handler)

    def check(self):
        if self.requested: raise SessionStopped()

    def sleep(self, seconds):
        deadline = time.monotonic() + seconds
        while True:
            self.check()
            remaining = deadline - time.monotonic()
            if remaining <= 0: return
            time.sleep(min(.1, remaining))


class Processes:
    def __init__(self, data_dir: Path, cancellation: Cancellation):
        self.data_dir, self.cancellation = data_dir, cancellation
        self.owned = []
        self.tags = {}

    def publish(self):
        status(self.data_dir,
               pids=[p.pid for p, role in self.owned if role == 'player'],
               startup_pids=[p.pid for p, role in self.owned if role == 'first'],
               server=next((p.pid for p, role in self.owned if role == 'server'), 0),
               # A runner killed outright (SIGKILL) cannot clean up: these tags let the backend do it.
               process_tags=sorted(set(self.tags.values())))

    def spawn(self, command, role, **kwargs):
        self.cancellation.check()
        tag = secrets.token_hex(16)
        # 30/12/2026: a player's gamescope starts from a folder of its own, so that it does not share Game Mode's
        # mangoapp message queue (runtime_files.MANGOAPP_QUEUE_DIR). The game's own folder is set by bubblewrap.
        if 'cwd' not in kwargs and command and os.path.basename(str(command[0])) == 'gamescope':
            queue = runtime_files.mangoapp_queue_dir(self.data_dir)
            if queue: kwargs['cwd'] = str(queue)
        kwargs['env'] = {**(kwargs.get('env') if kwargs.get('env') is not None else os.environ), PROCESS_TAG: tag}
        child = subprocess.Popen(command, start_new_session=True, **kwargs)
        # A signal received during Popen only sets a flag. Register before observing it.
        self.owned.append((child, role))
        self.tags[child.pid] = tag
        self.publish()
        self.cancellation.check()
        return child

    def release(self, child):
        end_groups([child.pid], grace=.3)
        tag = self.tags.pop(child.pid, None)
        end_tagged_processes({tag} if tag else set())
        self.owned = [(p, role) for p, role in self.owned if p is not child]
        self.publish()

    def ended_support(self) -> list:
        """(role, exit code) of the session's server and player networks that ended on their own, each released once.
        25/12/2026: nobody waited for them, so a dead server stayed a zombie and was still announced."""
        ended = []
        for child, role in list(self.owned):
            if role in ('server', 'network'):
                code = child.poll()
                if code is not None:
                    ended.append((role, code))
                    self.release(child)
        return ended

    def close(self):
        # 30/12/2026: the games first, so that each gamescope ends by itself when its game is gone (it aborted when
        # it and its Xwayland were signalled at once, and left its sockets); then the groups as before.
        end_games_first([p.pid for p, role in self.owned if role in ('player', 'first') and p.poll() is None])
        end_groups([p.pid for p, _ in self.owned])
        end_tagged_processes(set(self.tags.values()))
        for child, _ in self.owned:
            try: child.wait(timeout=1)
            except subprocess.TimeoutExpired: pass
        self.owned.clear()
        self.tags.clear()
        self.publish()


def tiling_script(placements: dict[int, dict]) -> str:
    """KWin script: the window of each gamescope (by process id) gets its cell, without border, never full screen."""
    table = json.dumps({str(pid): cell for pid, cell in placements.items()})
    return """// SplitDeck: place each player's window in its cell.
const cells = %s;
function place(window) {
  const cell = cells[String(window.pid)];
  if (!cell || !window.normalWindow) return;
  window.noBorder = true;
  if (window.fullScreen) window.fullScreen = false;
  window.frameGeometry = { x: cell.x, y: cell.y, width: cell.width, height: cell.height };
}
function placeAll() { for (const window of workspace.windowList()) place(window); }
workspace.windowAdded.connect((window) => { place(window); window.frameGeometryChanged.connect(() => {
  const cell = cells[String(window.pid)];
  if (cell && (window.frameGeometry.x !== cell.x || window.frameGeometry.y !== cell.y || window.frameGeometry.width !== cell.width || window.frameGeometry.height !== cell.height)) place(window);
}); });
placeAll();
""" % table


def unload_kwin_script(name: str) -> None:
    try:
        subprocess.run(['dbus-send', '--session', '--print-reply', '--dest=org.kde.KWin', '/Scripting',
                        'org.kde.kwin.Scripting.unloadScript', f'string:{name}'], capture_output=True, timeout=2)
    except (OSError, subprocess.SubprocessError): pass


def load_kwin_script(path: Path, name: str) -> bool:
    # The table changes as players start: the previous copy goes first, or KWin keeps the old cells.
    unload_kwin_script(name)
    try:
        out = subprocess.run(['dbus-send', '--session', '--print-reply', '--dest=org.kde.KWin', '/Scripting',
                              'org.kde.kwin.Scripting.loadScript', f'string:{path}', f'string:{name}'],
                             capture_output=True, text=True, timeout=2).stdout
        script_id = next((line.split()[-1] for line in out.splitlines() if 'int32' in line), '')
        if not script_id: return False
        result = subprocess.run(['dbus-send', '--session', '--print-reply', '--dest=org.kde.KWin', f'/Scripting/Script{script_id}',
                                'org.kde.kwin.Script.run'], capture_output=True, timeout=2)
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def exit_result(instance_codes: list[int], compositor_code: int, stopped: bool = False) -> int:
    """KWin can return success after an inner gamescope abort; preserve the actual failure."""
    if stopped: return 0
    code = next((code for code in instance_codes if code), compositor_code)
    return 128 - code if code < 0 else code


def tracked_groups(state: dict) -> list[int]:
    return [int(pid) for pid in [*(state.get('pids') or []), *(state.get('startup_pids') or []),
                                 state.get('server') or 0] if int(pid or 0) > 0]


def request_inner_stop(state: dict, plan_path: Path) -> bool:
    """Only signal the inner runner recorded by this session, never a reused PID."""
    try:
        pid = int(state.get('inner') or 0)
        if pid <= 0 or state.get('inner_identity') != process_identity(pid): return False
        args = Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')
        if args[1:4] != [os.fsencode(HERE), b'inner', os.fsencode(plan_path)]: return False
        os.kill(pid, signal.SIGTERM)
        return True
    except (OSError, ValueError, TypeError): return False


INHIBIT_WHY = 'Session à deux en cours'
# How long a refused lock takes to end (logind answers at once); a lock still held after it was accepted.
INHIBIT_GRACE = 0.5
# 21/12/2026: written in the data folder once logind has refused « sleep:idle », so the next sessions ask « idle »
# directly. The backend removes it when it starts (main._main): it lasts as long as the plugin process, and a reload
# tries « sleep:idle » again (after a change of polkit rules, for instance).
IDLE_ONLY_MARK = 'sleep-lock-idle-only'


def forget_refused_sleep_lock(data_dir: Path) -> None:
    """Called when the backend starts: the next session asks « sleep:idle » again."""
    try: (Path(data_dir) / IDLE_ONLY_MARK).unlink()
    except OSError: pass


def hold_sleep_inhibitor(data_dir: Path, owner: int | None = None, which=shutil.which):
    """Keeps the console awake (no sleep, no idle) while the session runs: a ``systemd-inhibit`` lock held by a child
    that waits for this runner to end (``tail --pid``), so a runner killed outright never leaves it behind. None when
    systemd-inhibit is missing, does not start or is refused. One log line in every case."""
    inhibit = which('systemd-inhibit')
    if not inhibit:
        log(data_dir, 'veille non bloquée : systemd-inhibit introuvable')
        return None
    tail = which('tail')
    holder = ([tail, f'--pid={owner or os.getpid()}', '-f', '/dev/null'] if tail else
              [which('sleep') or 'sleep', 'infinity'])
    # 19/12/2026: logind refuses « sleep » to a plugin that is not root (polkit, « Access denied as
    # the requested operation requires interactive authentication ») and the whole lock fails, « idle » included; the
    # consoles then never see the session. « idle » alone is accepted: tried when « sleep:idle » ends at once.
    mark = Path(data_dir) / IDLE_ONLY_MARK
    remembered = mark.exists()
    refusals: list[str] = []
    for what in (('idle',) if remembered else ('sleep:idle', 'idle')):
        try:
            child = subprocess.Popen([inhibit, f'--what={what}', '--who=SplitDeck', f'--why={INHIBIT_WHY}', '--mode=block',
                                      *holder], start_new_session=True, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as error:
            log(data_dir, f'veille non bloquée : {error}')
            return None
        try: refused = child.wait(timeout=INHIBIT_GRACE)
        except subprocess.TimeoutExpired: refused = None
        if refused is None or refused == 0 and what == 'idle':
            break
        refusals.append(f'« {what} » {refused}')
        if what == 'sleep:idle':
            try: mark.write_text(f'{refused}\n', encoding='utf-8')
            except OSError: pass
    else:
        log(data_dir, 'verrou de veille refusé par le système (' + ', '.join(refusals) + ')')
        return None
    if what == 'sleep:idle':
        log(data_dir, 'veille bloquée pendant la session')
    elif refusals:
        log(data_dir, f'inactivité bloquée pendant la session : verrou {refusals[0]} refusé par le système, mise en veille '
                      'seulement retardée (idle)')
    else:
        log(data_dir, 'inactivité bloquée pendant la session (« sleep:idle » déjà refusé depuis le démarrage du plugin)')
    return child


def release_sleep_inhibitor(child, data_dir: Path) -> None:
    """Ends the lock taken by ``hold_sleep_inhibitor``; says when logind had refused it."""
    if child is None: return
    refused = child.poll()
    if refused is not None and refused != 0:
        log(data_dir, f'verrou de veille refusé par le système ({refused})')
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try: os.killpg(child.pid, sig)
        except OSError: pass
        try:
            child.wait(timeout=2)
            break
        except subprocess.TimeoutExpired:
            continue


def outer(plan_path: Path) -> int:
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    data_dir = Path(plan['data_dir'])
    with Cancellation() as cancellation:
        config = data_dir / 'kwin-config'
        config.mkdir(parents=True, exist_ok=True)
        rotate_log(data_dir)
        (config / 'kwinrc').write_text(KWINRC, encoding='utf-8')
        env = dict(os.environ, XDG_CONFIG_HOME=str(config))
        env.pop('WAYLAND_DISPLAY', None)
        width, height = plan['screen']
        # 30/12/2026: what a previous session killed outright left (sockets, locks), before this one records its own.
        previous_files = clear_session_files(data_dir, only_ended=False)
        status(data_dir, fresh=True, state='starting', game=plan['game'], players=plan.get('players', len(plan['instances'])),
               active_players=0, runner=os.getpid(), runner_identity=process_identity(os.getpid()), oom_kills=oom_kills(),
               pids=[], startup_pids=[], server=0, inner=0,
               handler=plan.get('handler', ''), layout=plan.get('layout', ''), lan=plan.get('lan'), guest_of=plan.get('guest_of'),
               started=time.time(), plan_created=plan.get('created'))
        log(data_dir, f"session {plan['game']} · {plan.get('players', len(plan['instances']))} joueur(s) · {plan['layout']} · {width}x{height}"
                      + (f" · invité de {plan['guest_of']['address']}:{plan['guest_of']['port']}" if plan.get('guest_of') else ''))
        for notice in plan.get('notices') or []: log(data_dir, 'attention : ' + str(notice))
        if previous_files: log(data_dir, f'prises d’affichage laissées par une session précédente retirées : {len(previous_files)}')
        # 13/12/2026: the players' picture choice (resolution and scaling), one line per player.
        for row in plan.get('instances') or []:
            if (row.get('image') or {}).get('log'): log(data_dir, str(row['image']['log']))
        # 30/12/2026: the controllers found again by identity (the Steam shortcut replays an older plan); the inner
        # runner reads the plan file, so a rewritten plan is saved before the compositor starts.
        lines, problem, changed = resolve_controllers(plan)
        for line in lines: log(data_dir, line)
        if changed and not problem:
            try: write_plan(plan, plan_path)
            except OSError as error:
                problem = f'Plan de session non mis à jour : {error}'
                log(data_dir, f'plan de session non mis à jour ({error}) : {PAD_RETRY}')
        if problem:
            status(data_dir, state='ended', error=problem[:300], active_players=0, code=1,
                   stop_requested=False, pids=[], startup_pids=[], server=0, process_tags=[])
            log(data_dir, 'session terminée (1)')
            return 1
        # 30/12/2026: KWin took the default socket « wayland-0 », which Game Mode's apps fall back to, and left it dead
        # (RetroArch Flatpak closed at once afterwards). It gets a name of its own when it accepts one.
        socket_name = runtime_files.kwin_socket_name(os.getpid()) if runtime_files.kwin_accepts_socket(env=env) else ''
        if not socket_name: log(data_dir, 'KWin sans option --socket : prise d’affichage par défaut (wayland-N)')
        status(data_dir, runtime_files=runtime_files.record(runtime_files.runtime_dir(env), socket_name))
        command = ['dbus-run-session', '--', 'kwin_wayland', '--x11-display', env.get('DISPLAY', ':0'), '--xwayland',
                   *(['--socket', socket_name] if socket_name else []),
                   '--no-lockscreen', '--no-global-shortcuts', '--width', str(width), '--height', str(height),
                   '--exit-with-session', shlex.join([sys.executable, str(HERE), 'inner', str(plan_path)])]
        process, finished, compositor_code = None, False, 1
        inhibitor = hold_sleep_inhibitor(data_dir)
        try:
            cancellation.check()
            process = subprocess.Popen(command, env=env, start_new_session=True)
            while True:
                cancellation.check()
                try:
                    compositor_code = process.wait(timeout=.2)
                    finished = True
                    break
                except subprocess.TimeoutExpired: pass
        except SessionStopped:
            status(data_dir, stop_requested=True)
            log(data_dir, 'arrêt de la session demandé')
            if process:
                state = read_status(data_dir)
                # Give the inner runner time to close all groups, including a first-run process.
                if not request_inner_stop(state, plan_path):
                    try: os.killpg(process.pid, signal.SIGTERM)
                    except OSError: pass
                try:
                    # 8 s (6 before 30/12/2026): the inner runner now gives the games 1.5 s before the groups.
                    compositor_code = process.wait(timeout=8)
                    finished = True
                except subprocess.TimeoutExpired: pass
        except OSError as error:
            status(data_dir, error=str(error)[:300])
            log(data_dir, f'lancement de session impossible : {error}')
        finally:
            # Also handles an unexpected compositor exit before the inner cleanup completed.
            end_groups(tracked_groups(read_status(data_dir)))
            if process and not finished:
                end_groups([process.pid])
                compositor_code = process.wait()
            release_sleep_inhibitor(inhibitor, data_dir)
            # 25/12/2026: an inner runner that died with the compositor leaves its tagged processes (the
            # players' network among them, which no process group above names), its game copies and network files.
            leftover = session_tags(read_status(data_dir))
            if leftover:
                log(data_dir, f'nettoyage après l’exécuteur interne : {len(leftover)} groupe(s) de processus restant(s)')
                end_tagged_processes(leftover)
            clear_leftovers(plan)
            removed = clear_session_files(data_dir, only_ended=False)
            if removed: log(data_dir, f'prises d’affichage de la session retirées : {len(removed)} (' +
                            ', '.join(os.path.basename(path) for path in removed[:8]) + ')')
            runtime_files.restart_failed_mangoapp(lambda text: log(data_dir, text))
        final = read_status(data_dir)
        stopped = cancellation.requested or final.get('stop_requested', False)
        code = exit_result(final.get('instance_codes') or [], final.get('inner_code') or compositor_code, stopped)
        status(data_dir, state='ended', active_players=0, code=code, compositor_code=compositor_code,
               stop_requested=bool(stopped), pids=[], startup_pids=[], server=0, process_tags=[])
        log(data_dir, f'session terminée ({code})')
        return code


# ---- 29/12/2026, Everwind: a read-only default stayed in the prefix after the session that wrote it. The generic
# players (« Lea », « Tom ») keep their prefix from one game variant to the next: the `@ipnet` variant's Engine.ini
# (bIsUsingP2PSockets=False, 13/12) was still there, locked, when the `api+eosr` variant needed EOS P2P sockets, and
# every join failed with AddressResolutionFailed. Each locked default is recorded with the digest of what SplitDeck
# wrote; the next session that does not declare it removes it if untouched, or only unlocks it if it changed.
READONLY_MANIFEST = '.splitdeck-readonly-defaults.json'


def _readonly_manifest(row: dict) -> Path:
    return row_prefix(row) / READONLY_MANIFEST


def _read_readonly_manifest(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return {name: digest for name, digest in value.items() if isinstance(name, str) and isinstance(digest, str)} \
        if isinstance(value, dict) else {}


def _write_readonly_manifest(path: Path, value: dict) -> None:
    if not value:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, indent=1, sort_keys=True), encoding='utf-8')
    os.replace(temporary, path)


def _readonly_target(row: dict, name: str) -> Path | None:
    """The default's file under the player's Windows home, never outside it."""
    relative = Path(name)
    if relative.is_absolute() or '..' in relative.parts or not relative.parts: return None
    return row_prefix(row) / 'pfx/drive_c/users/steamuser' / relative


def forget_readonly_defaults(row: dict, data_dir: Path) -> None:
    """Remove the read-only defaults an earlier session left that this session no longer declares."""
    manifest = _readonly_manifest(row)
    recorded = _read_readonly_manifest(manifest)
    if not recorded: return
    current = set(row.get('proton_defaults_readonly') or []) if row.get('proton_defaults') else set()
    player = int(row.get('slot') or 0) + 1
    kept = {}
    for name, digest in recorded.items():
        if name in current:
            kept[name] = digest
            continue
        target = _readonly_target(row, name)
        if target is None or target.is_symlink() or not target.is_file(): continue
        try:
            target.chmod(0o644)
            if hashlib.sha256(target.read_bytes()).hexdigest() == digest:
                target.unlink()
                log(data_dir, f'joueur {player} : ancien réglage en lecture seule retiré : {name}')
            else:
                log(data_dir, f'joueur {player} : ancien réglage en lecture seule modifié depuis, rendu modifiable : {name}')
        except OSError as error:
            log(data_dir, f'joueur {player} : ancien réglage en lecture seule non retiré ({error}) : {name}')
            kept[name] = digest
    if kept != recorded: _write_readonly_manifest(manifest, kept)


def remember_readonly_defaults(row: dict) -> None:
    """Record each read-only default this session wrote, with the digest of its content."""
    manifest = _readonly_manifest(row)
    recorded = _read_readonly_manifest(manifest)
    for name in row.get('proton_defaults_readonly') or []:
        target = _readonly_target(row, name)
        if target is None or target.is_symlink() or not target.is_file(): continue
        recorded[name] = hashlib.sha256(target.read_bytes()).hexdigest()
    _write_readonly_manifest(manifest, recorded)


def prepare_files(row: dict, data_dir: Path, cancellation=None):
    """The player's folders, then what the Steam emulator needs: settings files, links, copies of its libraries."""
    if row.get('prefix_seed') and row.get('windows'):
        target = row_prefix(row) / 'pfx/drive_c/users/steamuser'
        copied = seed_prefix(Path(row['prefix_seed']), target, cancellation=cancellation)
        marker = row_prefix(row) / '.splitdeck-seeded'
        if copied:
            done = marker.is_file()
            log(data_dir, f"joueur {int(row.get('slot') or 0) + 1} : {copied} fichier(s) de sauvegarde repris dans le nouveau préfixe"
                          + ('' if done else ' (copie incomplète : limite ou place disque, reprise à la prochaine session)'))
        elif not marker.is_file() and Path(row['prefix_seed']).is_dir():
            log(data_dir, f"joueur {int(row.get('slot') or 0) + 1} : sauvegardes non reprises dans le nouveau préfixe "
                          '(limite ou place disque), reprise à la prochaine session')
        try: checked = SEED_CHECKED in marker.read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError): checked = True
        if not checked:
            shorter = seed_check(Path(row['prefix_seed']), target, marker)
            if shorter:
                log(data_dir, f"attention : joueur {int(row.get('slot') or 0) + 1}, {len(shorter)} fichier(s) du nouveau préfixe plus courts "
                              f"que dans pfx, peut-être coupés par une copie interrompue (originaux intacts dans pfx) : "
                              + ', '.join(shorter[:5]))
    if row.get('file_overrides'):
        file_overrides.mounts(Path(row['profile_game_root']), row['file_overrides'])
    if row.get('ini_values'):
        ini_values.prepare(Path(row['ini_values']['root']), Path(row['profile']), row['ini_values']['values'])
    if row.get('steam_internet_appid') is not None:
        if not row.get('steam_emulator') or not row.get('windows'):
            raise ValueError('Configuration réseau étendue incompatible avec ce plan')
        steamemu.prepare_connectivity(Path(row['profile']), row['steam_internet_appid'])
    if row.get('steam_overlay_appid') is not None:
        if not row.get('steam_emulator') or not row.get('windows'):
            raise ValueError('Overlay local incompatible avec ce plan')
        steamemu.prepare_overlay(Path(row['profile']), row['steam_overlay_appid'])
    if row.get('steam_build') is not None:
        if not row.get('steam_emulator'):
            raise ValueError('Build Steam incompatible avec ce plan')
        steamemu.prepare_build(Path(row['profile']), **row['steam_build'])
    if row.get('steam_input'):
        if not row.get('steam_emulator') or not row.get('windows'):
            raise ValueError('Steam Input incompatible avec ce plan')
        steamemu.prepare_steam_input(Path(row['profile']), Path(row['steam_input']))
    for folder in row.get('dirs', []):
        if folder: Path(folder).mkdir(parents=True, exist_ok=True)
    for source, target in row.get('profile_copies') or []:
        profile_saves.copy_missing(Path(source), Path(target))
    if row.get('profile_defaults'):
        profile_saves.seed_configs(Path(row['profile']) / 'home', row['profile_defaults'])
    if row.get('prefix') or row.get('profile'):
        forget_readonly_defaults(row, data_dir)
    if row.get('proton_defaults'):
        if not row.get('windows'): raise ValueError('Réglages Proton sans exécutable Windows')
        # 12/12/2026: a default naming the session's server is written again (Descent's DOSBox guest config).
        for name in row.get('proton_defaults_refresh') or []:
            if name not in row['proton_defaults']: continue
            stale = row_prefix(row) / 'pfx/drive_c/users/steamuser' / name
            if stale.is_file() and not stale.is_symlink(): stale.unlink()
        profile_saves.seed_configs(row_prefix(row) / 'pfx/drive_c/users/steamuser', row['proton_defaults'])
        # 13/12/2026: defaults the game would delete (Abiotic Factor's Engine.ini) stay read-only.
        for name in row.get('proton_defaults_readonly') or []:
            target = row_prefix(row) / 'pfx/drive_c/users/steamuser' / name
            if target.is_file() and not target.is_symlink(): target.chmod(0o444)
        remember_readonly_defaults(row)
    if row.get('profile_seed'):  # 12/12/2026: the edition's files for the player's HOME (Soldier of Fortune Gold)
        seeded = profile_seed.seed(Path(row['profile_seed']['root']), Path(row['profile_seed']['home']), row['profile_seed']['entries'])
        if seeded: log(data_dir, f"joueur {row['slot'] + 1} : {seeded} fichier(s) du jeu copiés dans son HOME")
    if row.get('profile_dirs'):
        profile_saves.prepare(Path(row['profile_game_root']), Path(row['profile']), row['profile_dirs'])
    if row.get('profile_config_append'):
        profile_saves.append_configs(Path(row['profile_game_root']), Path(row['profile']),
                                     row.get('profile_dirs', []), row['profile_config_append'])
    if row.get('profile_workdir') is not None:
        profile_saves.prepare_workdir(Path(row['profile_game_root']), Path(row['profile']), row['profile_workdir'])
    files = dict(row.get('files') or {})
    initial_files = dict(row.get('initial_files') or {})
    profile_dir = Path(row['profile']).resolve() if row.get('profile') else None
    for path in row.get('absent_files') or []:
        target = Path(path)
        # Only a file of this player's own profile, never through a link.
        if profile_dir and not target.is_symlink() and profile_dir in target.resolve().parents:
            target.unlink(missing_ok=True)
    # Plans prepared by older versions must also keep the identity generated by gbe.
    if row.get('steam_emulator') and row.get('profile'):
        settings = str(Path(row['profile']) / 'steam/settings/configs.user.ini')
        if settings in files: initial_files.setdefault(settings, files.pop(settings))
    for path, text in initial_files.items():
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=target.parent, delete=False) as out:
                temporary = Path(out.name)
                out.write(text)
            try: os.link(temporary, target)
            except FileExistsError: pass
        finally:
            if temporary is not None: temporary.unlink(missing_ok=True)
    if row.get('steam_emulator') and row.get('profile') and row.get('steam_language'):
        steamemu.sync_language(Path(row['profile']) / 'steam/settings/configs.user.ini', row['steam_language'])
    if row.get('windata_dirs') and row.get('profile'):
        prepare_windata_dirs(Path(row['profile']), row['windata_dirs'], row_prefix(row))
    if row.get('steam_emulator') and row.get('windows') and row.get('profile'):
        # A key left by another edition's loader names a client library that is not there (How to Fish: « Failed to
        # load original steamclient. Error code: 126 »); lsteamclient, which would rewrite it, stays off with the emulator.
        fixed = steamemu.repair_registry(row_prefix(row) / 'pfx/user.reg')
        if fixed:
            log(data_dir, f"joueur {int(row.get('slot') or 0) + 1} : registre Steam du préfixe ramené sur l’émulateur ("
                          + ', '.join(name.rsplit('\\', 1)[-1] for name in fixed) + ')')
    for path, text in files.items():
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(text, encoding='utf-8')
    for path, target in (row.get('links') or {}).items():
        link = Path(path)
        link.parent.mkdir(parents=True, exist_ok=True)
        if link.is_symlink():
            if os.readlink(link) == target: continue
            link.unlink()
        elif link.exists():
            log(data_dir, f'{link} existe déjà et n’est pas un lien : laissé tel quel'); continue
        link.symlink_to(target)
    for path, source in (row.get('copies') or {}).items():
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, path)


def write_server_files(plan: dict, data_dir: Path):
    """What a server loading the Steam emulator reads (app id, interface versions), only inside SplitDeck's data."""
    for path, text in (plan.get('server_files') or {}).items():
        target = Path(path)
        if data_dir not in target.parents: raise ValueError('Fichier du serveur hors du dossier de données')
        if target.is_symlink(): raise ValueError('Fichier du serveur remplacé par un lien')
        target.parent.mkdir(parents=True, exist_ok=True); target.write_text(text, encoding='utf-8')


def server_env(data_dir: Path, base: dict | None = None) -> dict:
    """The game server gets a home of its own: SuperTuxKart writes its config there, never in the player's own."""
    home = data_dir / 'server-home'
    for folder in (home / '.config', home / '.local/share'): folder.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ if base is None else base)
    env.update(HOME=str(home), XDG_CONFIG_HOME=str(home / '.config'), XDG_DATA_HOME=str(home / '.local/share'))
    env.pop('WAYLAND_DISPLAY', None)
    return env


def memory_line(meminfo: str = '/proc/meminfo') -> str:
    """« 5.1 Gio de RAM · 1.9 Gio de swap » (available memory), '' when unknown."""
    try:
        values = {line.split(':')[0]: int(line.split()[1]) for line in open(meminfo, encoding='ascii') if ':' in line}
        return f"{values['MemAvailable'] / 1048576:.1f} Gio de RAM · {values.get('SwapFree', 0) / 1048576:.1f} Gio de swap"
    except (OSError, ValueError, KeyError, IndexError):
        return ''


def available_gib(meminfo: str = '/proc/meminfo') -> float:
    try:
        for line in open(meminfo, encoding='ascii'):
            if line.startswith('MemAvailable:'): return int(line.split()[1]) / 1048576
    except (OSError, ValueError, IndexError): pass
    return -1.0


def wait_for_memory(minimum: float, timeout: float, meminfo: str = '/proc/meminfo', step: float = 1.0, cancellation=None) -> bool:
    """Creating a Proton prefix takes about 16 GiB for a few seconds (21 GiB, no swap: two at once froze
    the machine). The next player starts once memory is back, or after ``timeout``."""
    deadline = time.monotonic() + timeout
    while True:
        if cancellation: cancellation.check()
        value = available_gib(meminfo)
        if value < 0 or value >= minimum: return True
        if time.monotonic() >= deadline: return False
        cancellation.sleep(step) if cancellation else time.sleep(step)


def wait_for_file(path: Path, timeout: float, child=None, step: float = 1.0, cancellation=None) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cancellation: cancellation.check()
        if path.is_file(): return True
        if child is not None and child.poll() is not None: return False
        cancellation.sleep(step) if cancellation else time.sleep(step)
    return path.is_file()


def setup_prefix(row: dict, data_dir: Path, timeout: float = 300.0, processes=None) -> bool:
    """The redistributables Steam installs with the game, once in this player's own prefix (handler
    ``splitdeck_prefix_setup``). A failure is logged and the game still starts; the profile is marked only on success."""
    codes = []
    for index, command in enumerate(row['prefix_setup']):
        code = _run_once(command, data_dir / f"player{row['slot'] + 1}-prefix-setup-{index + 1}.log", timeout, processes)
        if code is None:
            log(data_dir, f"préparation du préfixe du joueur {row['slot'] + 1} impossible"); return False
        codes.append(code)
    done = prefix_setup.succeeded(codes)
    if done: Path(row['prefix_setup_marker']).write_text(time.strftime('%Y-%m-%d %H:%M:%S\n'), encoding='utf-8')
    log(data_dir, f"préfixe du joueur {row['slot'] + 1} « {row['name']} » : redistribuables {'installés' if done else f'en échec {codes}'}")
    return done


# ---- 12/12/2026: old games. Microsoft DirectPlay in the player's own prefix (handler splitdeck_prefix_components): Wine's
# cannot host or join a DirectPlay session; every DirectPlay game qualified on the test machine ran in prefixes where it had been put
# by hand (Stronghold Crusader HD, GTA 2, DethKarz, Racer, System Shock 2).
# 13/12/2026: Microsoft's D3DX9 too (Age of Empires III: Wine's cannot compile the HLSL shaders it builds at run time);
# copied only, the session's own WINEDLLOVERRIDES sets it to native (plan.py).
def _component_names(item: dict) -> list[str]:
    return list(item.get('names') or ['directplay'])


def components_needed(row: dict) -> bool:
    item = row['prefix_components']
    return (not Path(item['marker']).exists()
            or not prefix_components.in_place(row_prefix(row) / 'pfx', Path(item['source']), _component_names(item),
                                              item.get('d3dx9_source')))


def install_components(row: dict, data_dir: Path, timeout: float = 300.0, processes=None) -> bool:
    """The prefix is created, the files copied, the overrides imported, the libraries registered. A failure is logged and
    the game still starts; the prefix is marked only on success."""
    item, player = row['prefix_components'], row['slot'] + 1
    names = _component_names(item)
    pfx = row_prefix(row) / 'pfx'
    logs = lambda step: data_dir / f'player{player}-prefix-components-{step}.log'
    try:
        if not (pfx / 'system.reg').is_file():
            code = _run_once(item['boot'], logs('boot'), timeout, processes)
            if code is None or not (pfx / 'system.reg').is_file():
                raise ValueError(f'préfixe non créé ({code})')
        prefix_components.copy_files(pfx, Path(item['source']), names, item.get('d3dx9_source'))
        if 'directplay' in names:  # D3DX9 needs no registry entry: the session's WINEDLLOVERRIDES chooses it
            reg = pfx / 'drive_c' / prefix_components.REG_FILE
            reg.parent.mkdir(parents=True, exist_ok=True)
            reg.write_text(prefix_components.overrides_reg(), encoding='ascii')
            codes = [_run_once(item['regedit'], logs('regedit'), timeout, processes)]
            for index, command in enumerate(prefix_components.register_commands(item, pfx)):
                codes.append(_run_once(command, logs(f'regsvr32-{index + 1}'), timeout, processes))
            if None in codes or not prefix_setup.succeeded(codes): raise ValueError(f'enregistrement en échec {codes}')
    except (OSError, ValueError) as error:
        what = prefix_components.label(names)
        failed = 'DirectPlay Microsoft non installé' if what == 'DirectPlay Microsoft' else f'{what} non installé'
        log(data_dir, f"préfixe du joueur {player} : {failed} ({str(error)[:160]})")
        return False
    Path(item['marker']).write_text(time.strftime('%Y-%m-%d %H:%M:%S\n'), encoding='utf-8')
    log(data_dir, f"préfixe du joueur {player} « {row['name']} » : {prefix_components.label(names)} installé")
    return True
# ---- end of the 12/12/2026 block


def write_registry(row: dict, data_dir: Path, timeout: float = 120.0, processes=None) -> bool:
    """The handler's registry values (``splitdeck_registry``) imported into this player's prefix by Wine's regedit,
    under both views of ``HKLM\\Software`` in a 64-bit prefix (registry.py). A failure is logged and the game still
    starts; the prefix is marked only on success, with the file's fingerprint."""
    item, player = row['registry'], row['slot'] + 1
    pfx = row_prefix(row) / 'pfx'
    logs = lambda step: data_dir / f'player{player}-registry-{step}.log'
    try:
        if not (pfx / 'system.reg').is_file():
            code = _run_once(item['boot'], logs('boot'), timeout, processes)
            if code is None or not (pfx / 'system.reg').is_file():
                raise ValueError(f'préfixe non créé ({code})')
        text = registry.reg_text(item['entries'], registry.wow64(pfx))
        reg = pfx / 'drive_c' / registry.REG_FILE
        reg.parent.mkdir(parents=True, exist_ok=True)
        reg.write_text(text, encoding='utf-16')
        code = _run_once(item['regedit'], logs('regedit'), timeout, processes)
        if code != 0: raise ValueError(f'regedit en échec ({code})')
    except (OSError, ValueError) as error:
        log(data_dir, f"préfixe du joueur {player} : valeurs de registre non écrites ({str(error)[:160]})")
        return False
    for old in pfx.glob('.splitdeck-registry-*'): old.unlink(missing_ok=True)
    (pfx / registry.marker_name(text)).write_text(time.strftime('%Y-%m-%d %H:%M:%S\n'), encoding='utf-8')
    log(data_dir, f"préfixe du joueur {player} « {row['name']} » : {len(item['entries'])} valeur(s) de registre écrite(s)")
    return True


def _run_once(command, log_path: Path, timeout: float, processes=None):
    """One program in the player's sandbox, waited for; its exit code, -1 after the timeout, None if it cannot start."""
    child = None
    try:
        with open(log_path, 'w') as out:
            child = (processes.spawn(command, 'first', stdout=out, stderr=subprocess.STDOUT) if processes else
                     subprocess.Popen(command, start_new_session=True, stdout=out, stderr=subprocess.STDOUT))
        deadline = time.monotonic() + timeout
        while True:
            if processes: processes.cancellation.check()
            try:
                code = child.wait(timeout=min(.2, max(.001, deadline - time.monotonic())))
                if processes: processes.cancellation.check()
                return code
            except subprocess.TimeoutExpired:
                if time.monotonic() >= deadline: return -1
    except OSError:
        return None
    finally:
        if child:
            if processes: processes.release(child)
            else: end_groups([child.pid], grace=.3)
            child.wait()


def first_run(row: dict, data_dir: Path, timeout: float = 90.0, processes=None) -> bool:
    """The game's first run for this player (handler ``splitdeck_first_run_args``), once per profile; the game waits for it."""
    child = None
    try:
        with open(data_dir / f"player{row['slot'] + 1}-first-run.log", 'w') as out:
            child = (processes.spawn(row['first_run'], 'first', stdout=out, stderr=subprocess.STDOUT) if processes else
                     subprocess.Popen(row['first_run'], start_new_session=True, stdout=out, stderr=subprocess.STDOUT))
        deadline = time.monotonic() + timeout
        while True:
            if processes: processes.cancellation.check()
            try:
                code = child.wait(timeout=min(.2, max(.001, deadline - time.monotonic())))
                if processes: processes.cancellation.check()
                break
            except subprocess.TimeoutExpired:
                if time.monotonic() >= deadline:
                    code = -1
                    break
    except OSError as error:
        log(data_dir, f"premier lancement du joueur {row['slot'] + 1} impossible : {error}"); return False
    finally:
        if child:
            if processes: processes.release(child)
            else: end_groups([child.pid], grace=.3)
            child.wait()
    if code == 0: Path(row['first_run_marker']).write_text(time.strftime('%Y-%m-%d %H:%M:%S\n'), encoding='utf-8')
    log(data_dir, f"premier lancement du joueur {row['slot'] + 1} « {row['name']} » : {'fait' if code == 0 else f'échec ({code})'}")
    return code == 0


def private_wine_prefixes(rows, data_dir):
    try:
        root = data_dir.resolve() / 'profiles'
        profiles = [Path(row['profile']).resolve(strict=True) for row in rows]
        prefixes = [(row_prefix(row) / 'pfx').resolve(strict=True) for row in rows]
        identities = {_prefix_identity(prefix) for prefix in prefixes}
    except (OSError, RuntimeError):
        return []
    if (len(set(profiles)) == len(identities) == len(rows)
            and all(profile != root and profile.is_relative_to(root) and prefix != profile
                    and prefix.is_relative_to(profile) and prefix.is_dir()
                    for profile, prefix in zip(profiles, prefixes))):
        return prefixes
    return []


def _prefix_identity(prefix):
    stat = prefix.stat()
    return stat.st_dev, stat.st_ino


def _pidfd_exited(fd):
    watcher = select.poll()
    watcher.register(fd, select.POLLIN)
    return any(events & select.POLLIN for _, events in watcher.poll(0))


def _uses_wine_prefix(env, expected_path, identity):
    # Proton adds a trailing slash. Check aliases by inode too: a foreign Wine client using an alias shares the server.
    for option in env:
        if not option.startswith(b'WINEPREFIX='): continue
        path = option[len(b'WINEPREFIX='):].rstrip(b'/')
        if path == expected_path: return True
        if path.startswith(b'/'):
            try:
                if _prefix_identity(Path(os.fsdecode(path))) == identity: return True
            except OSError:
                continue
    return False


DIRECTPLAY_BROKER = 'dplaysvr.exe'
# These Wine background processes can outlive a directly launched game. Unknown Windows processes in the prefix
# may be launchers or replacement games and keep the opt-in from signalling the broker.
WINE_BACKGROUND = {'explorer.exe', 'lsass.exe', 'plugplay.exe', 'rpcss.exe', 'services.exe',
                   'steam.exe', 'svchost.exe', 'tabtip.exe', 'winedevice.exe'}


def _directplay_processes(exe, tag, wine_prefix, identity):
    """Return owned live game/broker pidfds, or None when a candidate's identity is uncertain."""
    expected_tag = os.fsencode(f'{PROCESS_TAG}={tag}')
    expected_path = os.fsencode(wine_prefix)
    found = {exe: [], DIRECTPLAY_BROKER: []}
    complete = False
    try:
        for entry in Path('/proc').iterdir():
            if not entry.name.isdigit(): continue
            fd = None
            try:
                if entry.stat().st_uid != os.getuid(): continue
                fd = os.pidfd_open(int(entry.name))
                with (entry / 'cmdline').open('rb') as command:
                    argv0, separator, _ = command.read(4096).partition(b'\0')
                name = PureWindowsPath(os.fsdecode(argv0)).name.casefold()
                env = _process_environ(entry)
                if _pidfd_exited(fd): continue
                if not _uses_wine_prefix(env, expected_path, identity):
                    if not env and (not separator or name in found): return None
                    if name in found and expected_tag in env: return None
                    continue
                if expected_tag not in env or not argv0 or not separator: return None
                if name in found:
                    found[name].append(fd)
                    fd = None
                elif name.endswith('.exe') and name not in WINE_BACKGROUND:
                    return None
            except (FileNotFoundError, ProcessLookupError):
                continue
            finally:
                if fd is not None: os.close(fd)
        complete = True
        return found[exe], found[DIRECTPLAY_BROKER]
    except (OSError, ValueError):
        return None
    finally:
        if not complete:
            for fds in found.values():
                for fd in fds: os.close(fd)


class DirectPlayExit:
    def __init__(self, exe, tag):
        self.exe = exe.casefold()
        self.tag = tag
        self.game_fd = None
        self.prefix = None
        self.exited_at = None
        self.finished = False

    def close(self):
        if self.game_fd is not None:
            os.close(self.game_fd)
            self.game_fd = None
        self.finished = True

    def tick(self, wine_prefix, cancellation):
        if self.finished: return False
        try:
            identity = _prefix_identity(wine_prefix)
        except OSError:
            return False
        if self.prefix is not None and self.prefix != (wine_prefix, identity):
            self.close()
            return False
        if self.game_fd is not None:
            if not _pidfd_exited(self.game_fd): return False
            now = time.monotonic()
            if self.exited_at is None: self.exited_at = now
            if now - self.exited_at < 1: return False
        snapshot = _directplay_processes(self.exe, self.tag, wine_prefix, identity)
        if snapshot is None:
            if self.game_fd is not None: self.close()
            return False
        games, brokers = snapshot
        try:
            if self.game_fd is None:
                if len(games) == 1:
                    self.game_fd = games.pop()
                    self.prefix = wine_prefix, identity
                elif games:
                    self.close()
                return False
            self.close()  # A replacement game belongs to a different launch lifecycle.
            if games or len(brokers) != 1 or _prefix_identity(wine_prefix) != identity:
                return False
            cancellation.check()
            signal.pidfd_send_signal(brokers[0], signal.SIGTERM)
            return True
        except OSError:
            return False
        finally:
            for fd in (*games, *brokers): os.close(fd)


def wait_for_instances(children: list, plan: dict, data_dir: Path, processes=None) -> list[int]:
    """Report each exit while the other players continue; null means still running."""
    previous = None
    outputs = [f"player{index + 1}.log" for index in range(len(children))] + (['server.log'] if plan.get('server') else [])
    ticks = 0
    rows = plan.get('instances') or []
    watches = {}
    if (processes and len(rows) == len(children) and not plan.get('native_split')
            and hasattr(os, 'pidfd_open') and hasattr(signal, 'pidfd_send_signal')):
        for index, (child, row) in enumerate(zip(children, rows)):
            if row.get('directplay_exit_exe') and (tag := processes.tags.get(child.pid)):
                watches[index] = DirectPlayExit(row['directplay_exit_exe'], tag)
    # 22/12/2026: the card's use, sampled during a real session only (vram_watch.py).
    vram = vram_watch.VramWatch() if processes else None
    # 24/12/2026: when each instance ended, with the card's use at that moment (autoprofile.judge ``lone_exit``).
    ends = []
    try:
        while True:
            if processes: processes.cancellation.check()
            ticks += 1
            if ticks % 30 == 0: trim_outputs(data_dir, outputs)
            if vram:
                peak, line = vram.tick()
                if peak: status(data_dir, vram_peak=peak)
                if line: log(data_dir, line)
            codes = [child.poll() for child in children]
            if hasattr(processes, 'ended_support'):
                for role, code in processes.ended_support():
                    what = 'serveur de la partie' if role == 'server' else 'réseau isolé des joueurs'
                    log(data_dir, f'{what} arrêté pendant la partie (code {code}) : '
                                  + ('les amis ne peuvent plus la rejoindre' if role == 'server' else 'les joueurs ne se voient plus'))
                    status(data_dir, **{f'{role}_ended': {'code': code, 'at': time.time()}})
            if watches:
                prefixes = private_wine_prefixes(rows, data_dir)
                for index, watch in list(watches.items()):
                    if codes[index] is not None:
                        watches.pop(index).close()
                    elif prefixes and watch.tick(prefixes[index], processes.cancellation):
                        log(data_dir, f'joueur {index + 1} : SIGTERM envoyé à dplaysvr.exe après la fin du jeu')
            if codes != previous:
                active = sum(code is None for code in codes)
                players = int(plan['players']) if plan.get('native_split') and active else active
                status(data_dir, instance_codes=codes, active_players=players)
                ended = len(ends)
                for index, code in enumerate(codes):
                    if code is not None and (previous is None or previous[index] is None):
                        end = {'index': index, 'code': code, 'at': time.time()}
                        line = f'instance {index + 1} terminée (code {code})'
                        last = getattr(vram, 'last', None)
                        if last:
                            end.update(vram_used_mib=last['used_mib'], vram_total_mib=last['total_mib'])
                            line += (f" — mémoire vidéo {vram_watch.mib_text(last['used_mib'])} / "
                                     f"{vram_watch.mib_text(last['total_mib'])} Mio")
                        ends.append(end)
                        log(data_dir, line)
                        if processes: processes.release(children[index])
                if len(ends) > ended: status(data_dir, instance_ends=ends)
                previous = codes
            if all(code is not None for code in codes): return codes
            processes.cancellation.sleep(1) if processes else time.sleep(1)
    finally:
        for watch in watches.values():
            watch.close()
        if vram: vram.close()


def wait_for_server(plan: dict, server, data_dir: Path, cancellation, limit: float = 20.0, listening=None):
    """Players start once the server really listens, not after a fixed 1.5 s. Without a
    known port the old pause stays; a server that never listens no longer delays the players past ``limit``."""
    lan = plan.get('lan') if isinstance(plan.get('lan'), dict) else None
    if not lan: cancellation.sleep(1.5); return None
    listening = listening or decklink.port_listening
    started = time.monotonic()
    while time.monotonic() - started < limit:
        if listening(lan.get('port'), lan.get('protocol')):
            log(data_dir, f"serveur à l'écoute sur le port {lan.get('port')} ({lan.get('protocol')}) après {time.monotonic() - started:.1f} s")
            return True
        if server.poll() is not None:
            log(data_dir, f'serveur arrêté avant d’écouter (code {server.returncode})')
            return False
        cancellation.sleep(.25)
    log(data_dir, f"serveur pas encore à l'écoute sur le port {lan.get('port')} après {limit:.0f} s ; lancement des joueurs")
    return False


def start_network(plan: dict, plan_path: Path, processes, data_dir: Path, cancellation) -> dict:
    """The players' networks (netiso.py), up before any player command: prefix setup and first runs go through
    the same namespaces as the game."""
    netiso.reset(plan['network'])
    with output_file(data_dir / 'network.log') as out:
        child = processes.spawn(netiso.supervisor_command(plan_path), 'network', stdout=out, stderr=subprocess.STDOUT)
    state = netiso.wait_ready(plan['network'], child, cancellation.sleep)
    log(data_dir, f"réseau isolé par joueur prêt ({state['subnet']}) : "
                  + ', '.join(f"joueur {row['slot'] + 1} {row['address']}" for row in state['players']))
    for warning in state.get('warnings') or []: log(data_dir, warning)
    return state


def apply_tiling(path: Path, cancellation: Cancellation):
    for attempt in range(3):
        cancellation.check()
        if load_kwin_script(path, 'splitdeck-tiling'): return
        if attempt < 2: cancellation.sleep(1)
    raise RuntimeError('Impossible de placer les fenêtres après trois essais')


def inner(plan_path: Path) -> int:
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    data_dir = Path(plan['data_dir'])
    # gamescope replaces DISPLAY for its child; the mapper must never use this outer server.
    os.environ['SPLITDECK_INPUT_OUTER_DISPLAY'] = os.environ.get('DISPLAY', '')
    with Cancellation() as cancellation:
        processes = Processes(data_dir, cancellation)
        children, placements, code = [], {}, 1
        clipboard = (None, None)
        typing = []
        status(data_dir, inner=os.getpid(), inner_identity=process_identity(os.getpid()))
        try:
            for row in plan['instances']:
                cancellation.check()
                prepare_files(row, data_dir, cancellation)
            for row in plan['instances']:
                if row.get('game_overlay'):
                    game_overlay.mount(row['game_overlay'])
                    method = 'overlayfs du noyau, par bubblewrap' if row['game_overlay'].get('backend') == 'kernel' else 'fuse-overlayfs'
                    log(data_dir, f"copie du jeu du joueur {row['slot'] + 1} prête ({method}, modifications dans son profil)")
            if plan.get('network'):
                start_network(plan, plan_path, processes, data_dir, cancellation)
            if plan.get('server'):
                write_server_files(plan, data_dir)
                with output_file(data_dir / 'server.log') as out:
                    server = processes.spawn(plan['server'], 'server', cwd=plan.get('server_cwd') or plan['game_root'], env=server_env(data_dir),
                                             stdout=out, stderr=subprocess.STDOUT)
                log(data_dir, f"{'serveur Photon local (Luxon) démarré' if plan.get('photon_server') else 'serveur démarré'} ({server.pid})")
                wait_for_server(plan, server, data_dir, cancellation)
            log(data_dir, 'mémoire libre ' + memory_line())
            for row in plan['instances']:  # 12/12/2026: Microsoft DirectPlay, before the redistributables and the game
                if row.get('prefix_components') and components_needed(row):
                    install_components(row, data_dir, processes=processes)
            for row in plan['instances']:  # 13/12/2026: the installer's registry values (Earth 2160 GOG)
                if row.get('registry') and registry.needed(row_prefix(row) / 'pfx', row['registry']['entries']):
                    write_registry(row, data_dir, processes=processes)
            for row in plan['instances']:
                if row.get('prefix_setup') and not Path(row['prefix_setup_marker']).exists():
                    setup_prefix(row, data_dir, processes=processes)
            for row in plan['instances']:
                if row.get('first_run') and not Path(row['first_run_marker']).exists():
                    if not first_run(row, data_dir, processes=processes):
                        raise RuntimeError(f"Initialisation du joueur {row['slot'] + 1} échouée")
            for row in plan['instances']:
                if not wait_for_memory(3.0, 60, cancellation=cancellation):
                    log(data_dir, 'mémoire toujours basse après 1 min : ' + memory_line())
                prefix = row_prefix(row) / 'pfx'
                fresh_prefix = bool(row.get('windows')) and not (prefix / 'system.reg').is_file()
                with output_file(data_dir / f"player{row['slot'] + 1}.log") as out:
                    child = processes.spawn(row['command'], 'player', stdout=out, stderr=subprocess.STDOUT)
                children.append(child)
                placements[child.pid] = row['cell']
                has_more_players = len(children) < len(plan['instances'])
                if has_more_players:
                    # Place the players already started now, not after the last one. Player 1
                    # sat unplaced for up to three minutes while player 2's prefix was being created.
                    (data_dir / 'kwin-tiling.js').write_text(tiling_script(placements), encoding='utf-8')
                    load_kwin_script(data_dir / 'kwin-tiling.js', 'splitdeck-tiling')
                if fresh_prefix and (has_more_players or not row.get('waits_for_host_lobby')):
                    # Keep prefix creation sequential. The final guest waiting for a lobby only
                    # starts Proton after that search, so its prefix cannot hold up another player.
                    waited = wait_for_file(prefix / 'system.reg', 180, child, cancellation=cancellation)
                    log(data_dir, f"préfixe Proton du joueur {row['slot'] + 1} {'prêt' if waited else 'pas prêt après 3 min'} · {memory_line()}")
                log(data_dir, f"joueur {row['slot'] + 1} « {row['name']} » · {row['controller_name']} · pid {child.pid}"
                              + (' · émulateur Steam' if row.get('steam_emulator') else ''))
                # This delay separates players; delaying after the last one needlessly
                # hides the layout and the running status (up to two minutes).
                if has_more_players:
                    cancellation.sleep(float(plan.get('pause') or 0.5))
            script = data_dir / 'kwin-tiling.js'
            script.write_text(tiling_script(placements), encoding='utf-8')
            apply_tiling(script, cancellation)
            log(data_dir, 'disposition chargée')
            console_typer.start([(row.get('console'), child.pid) for row, child in zip(plan['instances'], children)],
                                lambda text: log(data_dir, text), lambda: cancellation.requested)
            eosr_control.start([(row.get('eosr_join'), child.pid) for row, child in zip(plan['instances'], children)],
                               lambda text: log(data_dir, text), lambda: cancellation.requested)
            clipboard = clipboard_relay.start([child.pid for child in children], lambda text: log(data_dir, text),
                                              lambda: cancellation.requested, enabled=plan.get('share_clipboard') is True)
            typing = pad_text_entry.start(
                [(row.get('text_entry') is True, row.get('controller'), child.pid, row['slot'] + 1,
                  lambda child=child: child.poll() is None) for row, child in zip(plan['instances'], children)],
                lambda text: log(data_dir, text), lambda: cancellation.requested)
            status(data_dir, state='running')
            codes = wait_for_instances(children, plan, data_dir, processes)
            log(data_dir, f'fin des instances {codes}')
            code = exit_result(codes, 0)
        except SessionStopped:
            code = 0
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            status(data_dir, error=str(error)[:300])
            log(data_dir, f'session interrompue : {error}')
        except Exception as error:  # 25/12/2026: a KeyError or TypeError was only a traceback on KWin's output
            status(data_dir, error=f'{type(error).__name__}: {error}'[:300])
            log(data_dir, f'session interrompue (erreur interne {type(error).__name__}) : {error}')
        finally:
            if cancellation.requested: status(data_dir, stop_requested=True)
            clipboard_relay.stop(*clipboard)
            pad_text_entry.stop(typing)
            processes.close()
            game_overlay.unmount_all(plan['instances'])
            for row in plan['instances']:
                if row.get('game_overlay'):
                    size = game_overlay.changed_bytes(Path(row['game_overlay']['upper']))
                    log(data_dir, f"copie du jeu du joueur {row['slot'] + 1} : {size / 1024 ** 2:.1f} Mio modifiés dans son profil")
            if plan.get('network'): netiso.clear(plan['network'])
            if cancellation.requested: code = 0
            status(data_dir, inner_code=code, active_players=0,
                   instance_codes=[child.poll() for child in children])
        return code


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] not in ('session', 'inner'):
        print('usage: runner.py session|inner <plan.json>', file=sys.stderr); sys.exit(2)
    sys.exit(outer(Path(sys.argv[2])) if sys.argv[1] == 'session' else inner(Path(sys.argv[2])))
