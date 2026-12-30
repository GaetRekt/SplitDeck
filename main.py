"""SplitDeck backend: local split-screen sessions for games that play together over LAN or online."""
from __future__ import annotations

import asyncio
import threading
import json
import re
import os
import shutil
import signal
import sys
import urllib.parse
import time
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PLUGIN_DIR / 'py_modules'))

from splitdeck import prefix_components  # noqa: E402  12/12/2026: old games (DirectPlay)
from splitdeck import autoprofile, engine_logs, eosr, galaxy_lan, photon, netiso, qualified, decklink, devices, handlers, installations, layouts, plan, steamemu, update, phone_entry, catalog, community  # noqa: E402
from splitdeck import runner as session_runner  # noqa: E402
from splitdeck import profile_usage  # noqa: E402  0.3.316: profiles' size in the settings
from splitdeck import image  # noqa: E402  13/12/2026: the players' picture choice
from splitdeck import installer_busy  # noqa: E402  20/12/2026: no session while GameDeck installs
from splitdeck import anticheat  # noqa: E402  19/12/2026: Proton's EasyAntiCheat runtime after « eac-runtime »
from splitdeck import parent_watch  # noqa: E402  20/12/2026: leave with the Decky that started this backend
from splitdeck import background  # noqa: E402  22/12/2026: blocking calls in daemon threads, never joined at exit
from splitdeck import editions  # noqa: E402  30/12/2026: the installed edition against the profile (SpeedRunners)

try:
    import decky  # type: ignore
except ImportError:  # tests
    decky = None

# Decky kills a plugin 5 s after asking it to stop, and the process must still exit after the unload: the unload's own
# steps are waited for this long at most (22/12/2026: was 4.5 s, the rest of the five seconds was then left to the exit).
UNLOAD_SECONDS = 0.6
# The backend's own helper processes (a download's 7-Zip, a prefix setup) get SIGTERM, then SIGKILL after this long.
CHILD_GRACE = 0.3
# Once Decky is gone: the plugin's own stop (phone page, running session) is waited for this long, then its children end.
PARENT_GONE_SECONDS = 2.5
# 27/12/2026: on Decky's SIGTERM, the plugin's own stop is waited for this long, then the process leaves (Decky's SIGKILL
# comes 5 s after the SIGTERM).
SIGTERM_STOP_SECONDS = 2.5


# Every blocking call of the RPC methods runs here rather than on asyncio's default executor, whose threads are joined
# when the process ends (background.py): one call that never returned kept the backend alive after its stop.
_CALLS = background.DaemonExecutor()


async def _to_thread(func, /, *args, **kwargs):
    return await background.to_thread(_CALLS, func, *args, **kwargs)


def _real_decky() -> bool:
    """The module Decky Loader provides (a file), not a stand-in from the tests."""
    return isinstance(decky, type(sys)) and bool(getattr(decky, '__file__', None))


def _log_warning(message: str) -> None:
    logger = getattr(decky, 'logger', None)
    if logger is not None:
        try: logger.warning(message)
        except Exception: pass


def _log_info(message: str) -> None:
    logger = getattr(decky, 'logger', None)
    if logger is not None:
        try: logger.info(message)
        except Exception: pass

VERSION = json.loads((PLUGIN_DIR / 'plugin.json').read_text(encoding='utf-8')).get('version', '0')
TOOLS = ('gamescope', 'kwin_wayland', 'bwrap', 'dbus-run-session', 'dbus-send')
SYSTEM_PYTHON = '/usr/bin/python3'


def _home() -> Path:
    return Path(os.environ.get('DECKY_USER_HOME') or os.environ.get('HOME') or '~').expanduser()


def _data_dir() -> Path:
    base = os.environ.get('DECKY_PLUGIN_RUNTIME_DIR') or str(_home() / '.local/share/splitdeck')
    return Path(base)


def find_proton(home: Path, preferred: str = '') -> str:
    """A Proton to run Windows games: GE-Proton first, then UMU-Proton, then Steam's Proton Experimental."""
    candidates = []
    for base in (home / '.local/share/Steam/compatibilitytools.d', home / '.steam/root/compatibilitytools.d'):
        try: candidates += [path for path in base.iterdir() if (path / 'proton').is_file()]
        except OSError: pass
    if preferred:
        for path in candidates:
            if path.name == preferred: return str(path)
        for library in handlers.steam_libraries(home):
            path = library / 'common' / preferred
            if path.name == preferred and (path / 'proton').is_file(): return str(path)
        return ''  # A qualified version must not silently switch to another runtime.
    # 30/12/2026: newest first inside each family. Names were compared as text, so the oldest GE-Proton won (11-12 before
    # 11-20) and « GE-Proton9 » ranked after « GE-Proton10 ».
    def rank(path):
        numbers = tuple(-int(part) for part in re.findall(r'\d+', path.name))
        return (0 if path.name.startswith('GE-Proton') else 1 if 'UMU' in path.name else 2, numbers, path.name)
    for path in sorted(candidates, key=rank):
        return str(path)
    for library in handlers.steam_libraries(home):
        path = library / 'common/Proton - Experimental'
        if (path / 'proton').is_file(): return str(path)
    return ''


_GAME_CACHE = catalog.SnapshotCache()


def _games(home: Path) -> list[dict]:
    return _GAME_CACHE.get((str(PLUGIN_DIR), str(home), str(_data_dir())), lambda: _load_games(home))


def _fresh_games(home: Path) -> list[dict]:
    _GAME_CACHE.clear()
    return _games(home)


def _load_games(home: Path) -> list[dict]:
    rows = installations.read(_data_dir())
    games = [installations.apply(game, rows) if not game.get('error') else game
             for game in handlers.load_all(PLUGIN_DIR, home)]
    for game in games:
        if game.get('community_launcher') and game.get('installed') and not game.get('error'):
            try: community.resolve(game, home, Path(game['game_root']))
            except ValueError as error: game['error'] = str(error)
    eosr.write_catalog(home, games)
    qualified.write(home, games)
    return games


def _edition_fields(game: dict) -> dict:
    """The installed edition against the profile (editions.py): the reason a session would be refused, and whether a
    Linux edition sits there instead."""
    if game.get('error'): return {'edition_error': '', 'linux_edition': ''}
    found = editions.check(game)
    return {'edition_error': found.get('error', ''), 'linux_edition': found.get('linux', '')}


AUTO_ATTEMPT = 'auto-attempt.json'
LOG_TAIL = 65536
# Windows message boxes (Wine's « msgbox » channel, plan.WINE_MESSAGE_BOXES) open at launch; a long session pushes them
# out of the tail, so they are looked for in the whole log (at most runner.OUTPUT_LIMIT, the size a log is trimmed to).
MESSAGE_BOX_LINES = 20
MESSAGE_BOX_SCAN = 8 * 1024 * 1024


def _artwork_appid(artwork) -> int | None:
    """The Steam store App ID in a GameDeck artwork URL (…/steam/apps/<id>/…), when there is exactly one."""
    if not isinstance(artwork, dict): return None
    found = set()
    for value in artwork.values():
        if isinstance(value, str) and len(value) <= 1024:
            found.update(int(match) for match in re.findall(r'/steam/apps/(\d{1,9})/', value))
    return found.pop() if len(found) == 1 else None


def _library_row(row) -> dict:
    """A GameDeck library row for the automatic profile, checked like ``installations.wrapper_candidates``: absolute
    paths without « .. », the executable inside the game folder. Only what the detection needs is kept."""
    if not isinstance(row, dict): raise ValueError('Jeu de la bibliothèque invalide')
    # 12/12/2026: GameDeck's own installation state (Mysteries of the Sith, Chasm, MycoRelic, Hexen II
    # marked installed by the catalog while their folder was gone). Absent on older rows: nothing is assumed then.
    state = row.get('installation_state')
    if row.get('install_present') is False or (isinstance(state, str) and state not in ('', 'present')):
        raise ValueError('Installation absente : relancer l’installation depuis le catalogue')
    raw_root, raw_exe = row.get('install_dir'), row.get('executable')
    if not all(isinstance(value, str) and 0 < len(value) <= 4096 and '\0' not in value for value in (raw_root, raw_exe)):
        raise ValueError('Jeu de la bibliothèque invalide')
    root, exe = Path(raw_root), Path(raw_exe)
    if not root.is_absolute() or not exe.is_absolute() or '..' in root.parts or '..' in exe.parts or root not in exe.parents:
        raise ValueError('Jeu de la bibliothèque invalide')
    # GameDeck rc851 gives the store App ID (« store_appid »); « steam_appid » is the shortcut's id.
    appid = row.get('store_appid') if type(row.get('store_appid')) is int else row.get('steam_appid')
    if type(appid) is not int or not 0 < appid < 2 ** 31:
        # GameDeck's steam_appid is the shortcut's id (above 2**31); the catalog artwork names the store App ID
        # (Dungeon of the Endless, 9 December 2026: the folder's steam_appid.txt held another id).
        appid = _artwork_appid(row.get('artwork'))
    profile = row.get('onlinefix_profile') if isinstance(row.get('onlinefix_profile'), dict) else {}
    # GameDeck rc853: the edition it found at install or update time (« microsoft-store », « gog »...). Absent on older
    # rows: only a hint, the detection reads the files first.
    edition = row.get('delivered_edition')
    if not isinstance(edition, str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,31}', edition): edition = ''
    overrides = profile.get('dll_overrides')
    if not isinstance(overrides, list):
        overrides = row.get('dll_overrides', [])
    if not isinstance(overrides, list):
        overrides = []
    return {'title': str(row.get('title') or '')[:120], 'install_dir': str(root), 'executable': str(exe),
            'steam_appid': appid if type(appid) is int else None,
            'dll_overrides': [item for item in overrides if isinstance(item, str) and len(item) <= 64][:16],
            'steam_split_screen': row.get('steam_split_screen') is True,
            'delivered_edition': edition}


def _read_attempt() -> dict:
    try:
        value = json.loads((_data_dir() / AUTO_ATTEMPT).read_text(encoding='utf-8'))
        return value if isinstance(value, dict) and isinstance(value.get('row'), dict) else {}
    except (OSError, ValueError):
        return {}


def _write_attempt(value: dict | None):
    path = _data_dir() / AUTO_ATTEMPT
    if value is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    os.replace(temporary, path)


def _session_logs(status: dict | None = None) -> str:
    """The session log, the Windows message boxes of each player's log and its end, where a launch error may be written."""
    texts = [session_runner.tail_log(_data_dir(), 200)]
    # 12/12/2026: the engines' own logs in each player's profile (Unity Player.log, Unreal CrashContext) and the local
    # Photon server's log, written since the session started, their ticket and token lines dropped (engine_logs.py).
    if status and status.get('started'):
        try:
            session_plan = json.loads((_data_dir() / 'session-plan.json').read_text(encoding='utf-8'))
            texts.append(engine_logs.collect(session_plan, float(status['started']), _data_dir()))
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    for path in sorted(_data_dir().glob('player[0-9].log')):
        try:
            with open(path, 'rb') as stream:
                size = path.stat().st_size
                boxes = []
                for line in stream:
                    if stream.tell() > MESSAGE_BOX_SCAN or len(boxes) >= MESSAGE_BOX_LINES: break
                    # 19/12/2026: and Wine's « library not found » lines (autoprofile.IMPORT_DLL), written at launch too.
                    if b':msgbox:' in line or b'err:module:import_dll' in line:
                        boxes.append(line.decode('utf-8', 'replace').rstrip('\r\n')[:400])
                stream.seek(max(0, size - LOG_TAIL))
                texts += [*boxes, stream.read().decode('utf-8', 'replace')]
        except OSError:
            continue
    return '\n'.join(texts)


def _auto_brief(candidate: dict | None) -> dict | None:
    """What the page shows of a candidate: its name, confidence, reasons and what it needs installed."""
    if not candidate: return None
    handler = candidate['handler']
    return {'id': candidate['id'], 'label': candidate['label'], 'level': candidate['level'], 'confidence': candidate['confidence'],
            'when': candidate['when'], 'reasons': candidate['reasons'][:6], 'use_goldberg': bool(handler.get('use_goldberg')),
            'steam_api_paths': list(handler.get('splitdeck_steam_api_paths') or []),
            'steam_api_variant': handler.get('splitdeck_steam_api_variant', 'regular'),
            'eos': bool(handler.get('splitdeck_eos_paths')), 'photon': bool(handler.get('splitdeck_photon_server'))}


def _detect_auto(row: dict) -> dict:
    home = _home()
    hints = {'title': row['title'], 'steam_appid': row['steam_appid'], 'dll_overrides': row['dll_overrides'],
             'split_screen': row['steam_split_screen'], 'delivered_edition': row.get('delivered_edition', ''),
             'proton': autoprofile.PROTON if find_proton(home, autoprofile.PROTON) else '',
             # 26/12/2026: the Proton that plays Unreal's Media Foundation intro videos (Spanky!), when installed.
             'media_proton': autoprofile.media_proton(lambda name: find_proton(home, name)),
             # 23/12/2026: the store's « Shared/Split Screen » categories, cached here (steam_categories.py).
             'steam_categories_dir': str(_data_dir())}
    return autoprofile.detect(row['install_dir'], row['executable'], hints)


def _components_download(components: list) -> dict:
    """The answer while Microsoft's components are missing (25/12/2026): the last failure once, then a
    new try; the bytes received while a download runs; a missing extractor at once, before any download."""
    waiting = DIRECTPLAY_DOWNLOADING if 'directplay' in components else D3DX9_DOWNLOADING
    state = prefix_components.progress()
    if state['state'] == 'running':
        received = state['bytes'] // (1024 * 1024)
        return {'ok': False, 'error': waiting + (f' · {received} Mo reçus' if received else '')}
    failed = prefix_components.failure_to_report(components)
    if failed: return {'ok': False, 'error': failed}
    if not prefix_components.extractor()[0]: return {'ok': False, 'error': prefix_components.NO_EXTRACTOR}
    threading.Thread(target=prefix_components.install, args=(_home(),), kwargs={'components': components},
                     daemon=True).start()
    return {'ok': False, 'error': waiting}


DIRECTPLAY_DOWNLOADING = 'DirectPlay Microsoft en cours de téléchargement (109 Mo, une seule fois) : relancer la session dans quelques minutes'
D3DX9_DOWNLOADING = 'D3DX9 Microsoft en cours de téléchargement (109 Mo, une seule fois) : relancer la session dans quelques minutes'


class Plugin:
    async def _main(self):
        _data_dir().mkdir(parents=True, exist_ok=True)
        # 21/12/2026: a « sleep:idle » refusal is remembered by the sessions for the life of this backend only.
        session_runner.forget_refused_sleep_lock(_data_dir())
        # 30/12/2026: display sockets and locks of a session that ended without cleaning up (never a live one).
        try: await _to_thread(session_runner.clear_session_files, _data_dir())
        except Exception: pass
        self._phone = phone_entry.PhoneEntry()
        # Decky runs with KillMode=process: a restart could leave this backend behind. It watches the Decky that started it
        # (PID and start time) and leaves, with its own child processes, when that Decky is gone.
        if _real_decky() and getattr(self, '_parent_watch', None) is None:
            self._parent_watch = parent_watch.ParentWatch(self._parent_gone).start_thread()
        if _real_decky():
            self._install_sigterm_stop()

    def _install_sigterm_stop(self) -> bool:
        """27/12/2026: Decky stops a plugin with SIGTERM, then closes its socket. Its own SIGTERM handler is an event loop
        handler, run only when the loop turns; but once the socket is closed, Decky's read loop in this process gets an
        end of file at once, without ever suspending, and the loop never turns again: the unload never ran and Decky
        killed the backend 5 s later. A Python signal handler runs between bytecodes, even during that spin. It must be
        installed from the main thread (`_main` runs there); Decky's wakeup file descriptor stays in place."""
        if threading.current_thread() is not threading.main_thread(): return False
        try:
            signal.signal(signal.SIGTERM, self._on_sigterm)
        except (ValueError, OSError, RuntimeError) as error:
            _log_warning(f'SplitDeck: stop on SIGTERM not installed ({error})')
            return False
        return True

    def _on_sigterm(self, signum=None, frame=None):
        """Decky asked this backend to stop: the plugin's own stop runs in a daemon thread (the main thread, interrupted
        here, may hold a lock that stop needs), waited for SIGTERM_STOP_SECONDS at most, then the process leaves at once
        (no atexit, no executor join). A second SIGTERM during the stop is ignored."""
        if getattr(self, '_sigterm_stopping', False): return
        self._sigterm_stopping = True
        _log_info('SplitDeck: stop: SIGTERM, cleanup')
        started = time.monotonic()
        worker = self._start_steps([self._stop], 'splitdeck-sigterm-stop')
        worker.join(SIGTERM_STOP_SECONDS)
        if worker.is_alive():
            _log_warning(f'SplitDeck: stop: cleanup still running after {SIGTERM_STOP_SECONDS} s, exiting')
        else:
            _log_info(f'SplitDeck: stop: done in {time.monotonic() - started:.2f} s')
        os._exit(0)

    @staticmethod
    def _start_steps(steps, name: str) -> threading.Thread:
        """Run `steps` in order in their own thread (never the default executor, which a blocked step would hold). A step
        that fails does not stop the next ones."""
        def run():
            for step in steps:
                try: step()
                except Exception: pass
        worker = threading.Thread(target=run, name=name, daemon=True)
        worker.start()
        return worker

    def _parent_gone(self):
        """Decky is gone: close the phone page, then this backend's children, and leave. A running session belongs to Steam
        (its shortcut runs it) and keeps going: a Decky restart must never end the players' game."""
        _log_warning('SplitDeck: Decky Loader gone, this backend stops')
        self._start_steps([lambda: self._phone.stop() if hasattr(self, '_phone') else None],
                          'splitdeck-parent-gone').join(timeout=PARENT_GONE_SECONDS)
        parent_watch.stop_children(spare=(self._session_runner_pid(),))
        os._exit(0)

    async def _unload(self):
        """Returns within UNLOAD_SECONDS whatever is running, and leaves nothing that holds the process's exit (`_stop`).

        Decky Loader 4.0.0: once `_unload` yields, Decky may never resume it (an awaited sleep, even `sleep(0)` with
        cancelled calls pending, ended with the SIGKILL 5 s later). Nothing here awaits."""
        self._stop()

    def _stop(self):
        """The plugin's stop, shared by `_unload` and the SIGTERM handler; returns within UNLOAD_SECONDS.

        A running session belongs to Steam (its shortcut runs it, with its own sleep lock) and keeps going: it is never
        stopped here, and should it ever be a child of this backend, it is spared. In order: the parent watch stops, every
        blocking call still awaited is cancelled for its caller (its daemon thread ends with the process), then the phone
        page closes and this backend's own helper processes end, each in a daemon thread waited for a bounded time."""
        global _CALLS
        watch = getattr(self, '_parent_watch', None)
        if watch is not None: watch.stop()
        calls, _CALLS = _CALLS, background.DaemonExecutor()
        calls.shutdown(wait=False, cancel_futures=True)
        steps = [self._start_steps([lambda: self._phone.stop() if hasattr(self, '_phone') else None], 'splitdeck-unload')]
        if _real_decky():
            steps.append(self._start_steps([self._stop_helpers], 'splitdeck-unload-helpers'))
        # Decky Loader 4.0.0: once `_unload` yields, Decky may never resume it (an awaited sleep,
        # even `sleep(0)` with cancelled calls pending, ended with the SIGKILL 5 s later). Nothing here awaits: the
        # waits are bounded joins, and the cancelled calls hear it after `_unload` returns.
        deadline = time.monotonic() + UNLOAD_SECONDS
        for step in steps:
            step.join(max(0.0, deadline - time.monotonic()))
        if any(step.is_alive() for step in steps): _log_warning(f'SplitDeck: unload not finished after {UNLOAD_SECONDS} s')

    @staticmethod
    def _session_runner_pid() -> int:
        """The running session's runner, read without the session lock (a stop never waits for the runner)."""
        state = session_runner.read_status(_data_dir())
        try: return int(state.get('runner') or 0) if state.get('state') in ('starting', 'running') else 0
        except (TypeError, ValueError): return 0

    def _stop_helpers(self):
        parent_watch.stop_children(grace=CHILD_GRACE, spare=(self._session_runner_pid(),))

    async def get_state(self, library: list | None = None):
        return await _to_thread(self._get_state, library)

    def _get_state(self, library: list | None = None):
        home = _home()
        missing = [tool for tool in TOOLS if not shutil.which(tool)]
        if not Path(SYSTEM_PYTHON).is_file(): missing.append('python3')
        installation_error = ''
        try: games = installations.with_game_deck(_games(home), library)
        except ValueError as error:
            installation_error = str(error)
            games = [dict(game, installed=False) for game in handlers.load_all(PLUGIN_DIR, home)]
        proton_names = {game.get('proton_tool', '') for game in games if game.get('windows')} | {''}
        protons = {name: find_proton(home, name) for name in proton_names}
        java_missing = any(game.get('java_heap_mb') is not None for game in games) and not shutil.which('java')
        return {'ok': True, 'version': VERSION, 'missing': missing, 'proton': protons[''],
                'installation_error': installation_error,
                'games': [{key: game.get(key) for key in ('id', 'name', 'info', 'installed', 'error', 'min_players', 'max_players', 'notes', 'windows', 'source', 'use_goldberg', 'steam_api_paths', 'steam_api_variant', 'steam_appid', 'native_split', 'proton_tool', 'exec', 'game_root', 'gamedeck_executable', 'installation_bound', 'installation_error', 'installation_detected')}
                          | {'joinable': bool(game.get('join')), 'proton_missing': bool(game.get('windows') and not protons[game.get('proton_tool', '')]),
                             'java_missing': bool(game.get('java_heap_mb') is not None and java_missing),
                             # « Prêt à deux », read by other plugins through get_state (docs/HANDLERS.md).
                             'ready_for_two': qualified.ready_for_two(game),
                             # 30/12/2026 (console report): « Essayé à deux » and « souris nécessaire » before Lancer,
                             # the installed edition checked against the profile, the controller's text entry.
                             'tried_for_two': qualified.tried_for_two(game), 'needs_mouse': bool(game.get('needs_mouse')),
                             **_edition_fields(game),
                             'text_entry': bool(game.get('text_entry', True) is not False and not game.get('native_split')
                                                and game.get('input_map') != 'waw')}
                          for game in games],
                'text_entry_available': bool(shutil.which('xdotool')),
                'controllers': devices.list_controllers(), 'session': self._session(), 'steam_emulator': steamemu.status(home),
                'auto_attempt': self._auto_attempt()}

    @staticmethod
    def _auto_attempt():
        attempt = _read_attempt()
        if not attempt: return None
        return {'row': attempt['row'], 'candidate': str(attempt.get('candidate') or ''), 'label': str(attempt.get('label') or ''),
                'created': attempt.get('created') or 0}

    async def auto_detect(self, row: dict):
        """The automatic profile of a GameDeck game no handler covers: its candidates, reasons and confidence."""
        try: game = _library_row(row)
        except ValueError as error: return {'ok': False, 'error': str(error), 'candidates': []}
        result = await _to_thread(_detect_auto, game)
        return {'ok': result['ok'], 'error': result['blocked'], 'level': result['level'], 'reasons': result['reasons'][:8],
                'candidates': [_auto_brief(candidate) for candidate in result['candidates']],
                # 12/12/2026: said before any session (autoprofile install_notices: demonstration build).
                'notices': list((result.get('facts') or {}).get('install_notices') or [])[:4]}

    async def prepare_auto_session(self, row: dict, candidate_id: str, players: list, layout: str, width: int, height: int,
                                   image_choice: dict | None = None):
        """A session with one candidate of the automatic profile; the attempt is kept to ask the players afterwards."""
        if (await self._session_async()).get('state') in ('starting', 'running'):
            return {'ok': False, 'error': 'Une session est déjà en cours sur cette console'}
        try: game = _library_row(row)
        except ValueError as error: return {'ok': False, 'error': str(error)}
        result = await _to_thread(_detect_auto, game)
        candidate = autoprofile.variant(result, str(candidate_id or ''))
        if not candidate: return {'ok': False, 'error': result['blocked'] or 'Variante automatique inconnue'}
        folder = _data_dir() / 'auto' / autoprofile.slug(game['title'] or Path(game['executable']).stem, game['executable'])
        try: handler = handlers.parse(candidate['handler'], folder)
        except ValueError as error: return {'ok': False, 'error': str(error)}
        handler.update(game_root=result['facts']['game_root'], installed=True, source='auto',
                       auto={'candidate': candidate['id'], 'label': candidate['label'], 'level': candidate['level']})
        missing = await self._ensure_eos(handler)
        if missing: return missing
        # 12/12/2026 (optimisation): plan.build scans the game; off Decky's event loop, like _detect_auto above.
        prepared = await _to_thread(self._prepare, handler, players, layout, width, height, image_choice=image_choice)
        if prepared.get('ok'):
            previous = _read_attempt()
            tried = previous.get('tried') if previous.get('row', {}).get('executable') == game['executable'] else []
            _write_attempt({'row': game, 'candidate': candidate['id'], 'label': candidate['label'],
                            'tried': [*[str(item) for item in (tried or [])][-16:], candidate['id']], 'created': prepared['plan_created']})
        return prepared

    async def auto_session_result(self, answer: str):
        """After an automatic session: « joue » keeps the candidate as the players' handler; « rien » (no game),
        « image » (the game ran, its picture stayed black, white or frozen) and « separes » (the players did not meet)
        give the next candidate; « manette » keeps the variant and adds controller mapping; « coupee » (19/12/2026: the
        game's interface cut off) gives a taller render; « abandon » forgets the attempt."""
        return await _to_thread(self._auto_session_result, str(answer or ''))

    def _auto_session_result(self, answer: str):
        attempt = _read_attempt()
        if not attempt: return {'ok': False, 'error': 'Aucun essai automatique en cours'}
        if answer == 'abandon':
            _write_attempt(None)
            return {'ok': True, 'verdict': 'abandon', 'next': None}
        status = self._session()
        if status.get('state') in ('starting', 'running'): return {'ok': True, 'verdict': 'en_cours', 'next': None}
        plan_created = status.get('plan_created')
        attempt_created = float(attempt.get('created') or 0)
        matching = plan_created == attempt_created if plan_created is not None else float(status.get('started') or 0) >= attempt_created
        if not matching:
            return {'ok': False, 'error': 'La dernière session n’est pas cet essai automatique'}
        try: game = _library_row(attempt['row'])
        except ValueError as error:
            _write_attempt(None)
            return {'ok': False, 'error': str(error)}
        verdict = autoprofile.judge(status, _session_logs(status))
        if verdict['signature'] == 'vulkan-driver':
            _write_attempt(None)
            return {'ok': True, 'verdict': 'environment', 'reason': verdict['reason'], 'next': None}
        result = _detect_auto(game)
        # 19/12/2026: the first library Wine did not find, for an early exit (autoprofile.with_missing_dll).
        verdict = autoprofile.with_missing_dll(verdict, result)
        if answer == 'manette':
            mapped = autoprofile.variant(result, str(attempt.get('candidate') or '') + '@kbm')
            if not mapped and 'kbm' not in str(attempt.get('candidate') or '').split('@')[1:]:
                # 26/12/2026: the recipe itself maps the controller (Steam page without controller support, a game that
                # binds none): the game's own controller support instead. Never back after a « @kbm » the players chose.
                mapped = autoprofile.variant(result, str(attempt.get('candidate') or '') + '@pad')
            if not mapped:
                return {'ok': False, 'error': 'La conversion manette est déjà active ou indisponible pour ce réglage'}
            return {'ok': True, 'verdict': 'incertain', 'next': _auto_brief(mapped), 'row': game}
        if answer == 'joue':
            try: folder = autoprofile.save(_home(), result, str(attempt.get('candidate') or ''), verdict)
            except ValueError as error: return {'ok': False, 'error': str(error)}
            _write_attempt(None)
            _GAME_CACHE.clear()
            return {'ok': True, 'verdict': 'enregistre', 'saved': folder.name, 'next': None}
        failed = verdict['verdict'] == 'echec'
        if answer == 'rien' and not failed and verdict.get('hint') in autoprofile.NOT_STARTED_HINTS:
            # 19/12/2026, fourth batch: the log says why the game never showed itself (Rising World: its launcher could
            # not rewrite the mounted Steam API), not a launch dialog: that line becomes the outcome.
            verdict = {'verdict': 'echec', 'reason': verdict.get('hint_reason') or '', 'signature': verdict['hint']}
        elif answer == 'rien' and not failed:
            # The games ran, yet the players saw none: a launch dialog may have been waiting (autoprofile « @dialog »).
            verdict = {'verdict': 'echec', 'reason': 'Le jeu n’a pas démarré', 'signature': verdict.get('signature') or 'fenetre'}
        elif answer == 'coupee' and not failed:
            # 19/12/2026: the game's interface is cut off at the cell's size: a taller render (autoprofile « resolution »).
            verdict = {'verdict': 'echec', 'reason': autoprofile.CUT_INTERFACE_REASON, 'signature': 'resolution'}
        elif answer == 'image' and not failed:
            # The games ran but the picture stayed black, white or frozen: the graphics variants (autoprofile « image »).
            verdict = {'verdict': 'echec', 'reason': 'Image noire, blanche ou figée', 'signature': 'image'}
        elif answer == 'separes' and verdict.get('signature') == 'service-auth':
            # 12/12/2026 (Conan Unconquered): the publisher's coordinator refused the login (install_checks.py): kept.
            pass
        elif answer == 'separes' and verdict.get('signature') in autoprofile.ENGINE_JOIN_SIGNATURES:
            # 12/12/2026: the game's own log says why the players did not meet (Photon, identity, lobby): kept.
            pass
        elif answer == 'separes' and verdict.get('signature') in autoprofile.LATE_JOIN_SIGNATURES:
            # 19/12/2026: the same for an edition refused by the game's service, a web API ticket, a capped frame rate.
            pass
        elif answer == 'separes' and verdict.get('hint') in autoprofile.HINT_SIGNATURES:
            # 19/12/2026: a line written during a longer session (autoprofile.EARLY_LOG_SIGNATURES) tells why the players
            # did not meet: it becomes the outcome.
            verdict = {'verdict': 'echec', 'reason': verdict.get('hint_reason') or '', 'signature': verdict['hint']}
        elif answer == 'separes' and (gone := verdict.get('lone_exit')):
            # 24/12/2026: a player's game ended alone (Fuel Harvest Together, Inferno Protocol, Hand Simulator: Horror):
            # the memory ladder when the card was full then (autoprofile.with_vram_peak), another start recipe otherwise.
            verdict = {'verdict': 'echec', 'signature': 'instance-exit', 'lone_exit': gone,
                       'reason': autoprofile.INSTANCE_EXIT_REASON.format(player=gone.get('player'))}
        elif answer == 'separes':
            verdict = {'verdict': 'incertain', 'reason': 'Les joueurs ne se retrouvent pas', 'signature': '', 'apart': True}
        if verdict.get('signature') == 'eac-runtime' and 'eac' in ((result.get('facts') or {}).get('anticheat_runtime') or []) \
                and not anticheat.runtime_path(handlers.steam_libraries(_home()), 'eac'):
            # 19/12/2026: EasyAntiCheat enabled for Proton by the publisher, Proton's runtime not installed: no recipe
            # changes that, the player installs the free Steam tool. Otherwise « eac-runtime » follows the recipes.
            _write_attempt(None)
            return {'ok': True, 'verdict': 'environment', 'reason': anticheat.RUNTIME_MISSING['eac'], 'next': None}
        if verdict.get('signature') == 'eac-runtime':
            verdict = dict(verdict, reason=autoprofile.EAC_NOT_ENABLED_REASON)
        # 22/12/2026: a failure while the card was almost full takes the memory ladder (autoprofile.with_vram_peak).
        verdict = autoprofile.with_vram_peak(verdict, status)
        alternate = autoprofile.ALTERNATE_PROTON if find_proton(_home(), autoprofile.ALTERNATE_PROTON) else ''
        # 12/12/2026: Protons that really ship dxva2.dll for the game's bits, Proton - Experimental first (autoprofile.dxva2_protons).
        dxva2 = autoprofile.dxva2_protons(lambda name: find_proton(_home(), name), (result.get('facts') or {}).get('bits') or 64)
        following = autoprofile.next_candidate(result, [str(item) for item in attempt.get('tried') or []], verdict, alternate,
                                               dxva2_protons=dxva2)
        if following is None and verdict.get('signature') == 'memoire' and verdict.get('memory_kind') == 'ram':
            # 19/12/2026: still killed for memory once every lighter step was tried (autoprofile.next_candidate).
            verdict = dict(verdict, reason=autoprofile.TOO_HEAVY_REASON)
        return {'ok': True, 'verdict': verdict['verdict'], 'reason': verdict.get('reason', ''), 'next': _auto_brief(following),
                'row': attempt['row']}

    async def steam_emulator_status(self):
        return steamemu.status(_home())

    async def install_steam_emulator(self):
        """Downloads the pinned gbe_fork release (asked by the player on the page), checked by its SHA-256."""
        return await _to_thread(steamemu.install, _home())

    async def steam_handler_ids(self):
        games = await _to_thread(_games, _home())
        return sorted({game['steam_appid'] for game in games if not game.get('error') and game.get('steam_appid')})

    async def steam_page_info(self, appid: int, library: list | None = None):
        return await _to_thread(self._steam_page_info, appid, library)

    def _steam_page_info(self, appid: int, library: list | None = None):
        """The block on a game's Steam page: only for a game SplitDeck has a handler for."""
        try: appid = int(appid)
        except (TypeError, ValueError): return {'splitdeck': False}
        home = _home()
        matches = [item for item in _games(home) if not item.get('error') and item.get('steam_appid') == appid]
        if not matches: return {'splitdeck': False}
        matches = installations.with_game_deck(matches, library)
        game = next((item for item in matches if item.get('installed')), matches[0])
        missing = [tool for tool in TOOLS if not shutil.which(tool)]
        reason = ('Outils manquants : ' + ', '.join(missing)) if missing else ''
        if not reason and game.get('use_goldberg') and not steamemu.status(home)['installed']:
            reason = 'Émulateur Steam à installer dans « Jeu à deux »'
        if not reason and game.get('steam_api_paths') and not steamemu.status(home)['regular_api_ready']:
            reason = 'Installation de l’émulateur Steam à compléter dans « Jeu à deux »'
        if not reason and game.get('windows') and not find_proton(home, game.get('proton_tool', '')):
            reason = 'Proton introuvable' + (': ' + game['proton_tool'] if game.get('proton_tool') else '')
        if not reason and game.get('java_heap_mb') is not None and not shutil.which('java'):
            reason = 'Java introuvable : installer le runtime requis par ce jeu'
        return {'splitdeck': True, 'id': game['id'], 'name': game['name'], 'installed': bool(game.get('installed')),
                'min_players': game.get('min_players', 1), 'max_players': game.get('max_players', 4),
                'joinable': bool(game.get('join')), 'steam_emulator': bool(game.get('use_goldberg')),
                'ready': not reason, 'reason': reason}

    async def list_controllers(self):
        return await _to_thread(devices.list_controllers)

    async def set_game_installation(self, handler_id: str, executable: str):
        if (await self._session_async()).get('state') in ('starting', 'running'):
            return {'ok': False, 'error': 'Arrêter la session avant de changer son installation'}
        # 12/12/2026 (optimisation): loading every handler (~120 ms) and binding run off Decky's event loop.
        games = await _to_thread(handlers.load_all, PLUGIN_DIR, _home())
        game = next((item for item in games if item.get('id') == handler_id and not item.get('error')), None)
        if not game: return {'ok': False, 'error': 'Handler inconnu'}
        try:
            await _to_thread(installations.bind, _data_dir(), game, executable)
            await _to_thread(_GAME_CACHE.clear)
        except (ValueError, OSError) as error: return {'ok': False, 'error': str(error)}
        return {'ok': True}

    async def resolve_installation_wrappers(self, library: list):
        try:
            games = await _to_thread(handlers.load_all, PLUGIN_DIR, _home())
            rows = await _to_thread(installations.wrapper_candidates, games, library)
            return {'ok': True, 'rows': rows}
        except ValueError as error:
            return {'ok': False, 'rows': [], 'error': str(error)}

    async def layouts_for(self, players: int, game_id: str = '', width: int = 0, height: int = 0):
        """The layouts for ``players``; with a game and the screen's size, the one with the larger picture is marked
        ``preferred`` (image.preferred_layout), which the page selects until the players choose another."""
        rows = layouts.layouts_for(int(players))
        if not game_id: return rows
        def find():
            return next((game for game in _games(_home()) if game.get('id') == str(game_id) and not game.get('error')), None)
        try:
            game = await _to_thread(find)
            preferred = image.preferred_layout(int(players), game, int(width), int(height)) if game else ''
        except (ValueError, TypeError, OSError):
            preferred = ''
        return [dict(row, preferred=row['id'] == preferred) for row in rows]

    async def identify_controller(self, timeout: float = 10.0):
        """The controller a player presses A (or Start) on, within ``timeout`` seconds; cancel_identify ends the wait."""
        rows = await _to_thread(devices.list_controllers)
        cancel = threading.Event()
        previous = getattr(self, '_identify_cancel', None)
        if previous is not None: previous.set()
        self._identify_cancel = cancel
        try:
            found = await _to_thread(devices.wait_for_press, [row['event'] for row in rows], float(timeout), cancel=cancel)
        finally:
            if getattr(self, '_identify_cancel', None) is cancel: self._identify_cancel = None
        if cancel.is_set(): return {'ok': False, 'controller': None, 'cancelled': True}
        row = next((item for item in rows if item['event'] == found), None)
        return {'ok': bool(row), 'controller': row}

    async def cancel_identify(self):
        """Ends a running identify_controller wait (B on the page): it answers ``cancelled`` at once."""
        cancel = getattr(self, '_identify_cancel', None)
        if cancel is None: return {'ok': False}
        cancel.set()
        return {'ok': True}

    async def rumble_controller(self, device: str):
        """A short vibration of one controller (its ``id`` from list_controllers), so that a player recognises it."""
        row = next((item for item in devices.list_controllers() if device in (item['id'], item['event'])), None)
        if not row: return {'ok': False, 'error': 'Manette introuvable'}
        if not row.get('rumble'): return {'ok': False, 'error': devices.RUMBLE_UNSUPPORTED}
        return await _to_thread(devices.rumble, row['event'])

    async def image_settings(self, game_id: str = ''):
        """The players' picture choices: the general one, this game's own ('' follows the general one) and the one that
        applies to it (image.py)."""
        settings = image.load(_data_dir())
        own = settings['games'].get(str(game_id or ''), {'resolution': '', 'scaling': ''}) if game_id else None
        return {'ok': True, 'general': settings['general'], 'game': own, 'effective': image.effective(settings, str(game_id or '')),
                'fill_supported': 'fill' in await _to_thread(image.gamescope_scalers)}

    async def set_image_settings(self, game_id: str, resolution: str, scaling: str):
        """Stores a picture choice: the general one when ``game_id`` is empty, else this game's own."""
        try: settings = await _to_thread(image.choose, _data_dir(), str(game_id or ''), str(resolution or ''), str(scaling or ''))
        except OSError as error: return {'ok': False, 'error': str(error)}
        own = settings['games'].get(str(game_id or ''), {'resolution': '', 'scaling': ''}) if game_id else None
        return {'ok': True, 'general': settings['general'], 'game': own, 'effective': image.effective(settings, str(game_id or ''))}

    async def set_player_image_settings(self, game_id: str, slot: int, resolution: str, scaling: str):
        """Stores one window's picture (seat ``slot``, from 0) over the shared choice: in this game's setting, or the
        general one when ``game_id`` is empty; '' for both follows the shared choice again (19/12/2026)."""
        try: settings = await _to_thread(image.choose_player, _data_dir(), str(game_id or ''), int(slot or 0),
                                                str(resolution or ''), str(scaling or ''))
        except (OSError, ValueError, TypeError) as error: return {'ok': False, 'error': str(error)}
        own = settings['games'].get(str(game_id or ''), {'resolution': '', 'scaling': ''}) if game_id else None
        return {'ok': True, 'general': settings['general'], 'game': own, 'effective': image.effective(settings, str(game_id or ''))}

    async def profiles_usage(self):
        """The size of the players' profiles (bytes), for the settings; a bounded walk, never a cleanup."""
        return await _to_thread(profile_usage.usage, _data_dir() / 'profiles')

    async def _ensure_eos(self, game: dict):
        """EOS Reimagined (SplitDeck's build, shipped in vendor/) is copied once, checked by fingerprint, when a handler needs it."""
        if game.get('eos_paths') and not eosr.status(_home())['installed']:
            fetched = await _to_thread(eosr.install, _home())
            if not fetched.get('ok'): return {'ok': False, 'error': fetched.get('error') or 'Émulateur EOS non installé'}
        # Luxon Server, the same way, for games that play through Photon (8 December 2026).
        if game.get('photon_server') and not photon.status(_home())['installed']:
            fetched = await _to_thread(photon.install, _home())
            if not fetched.get('ok'): return {'ok': False, 'error': fetched.get('error') or 'Serveur Photon local non installé'}
        # 28/12/2026: UniverseLAN, the release built for the game's own Galaxy SDK version, the same way.
        if game.get('galaxy_lan') and game.get('game_root'):
            try:
                found = await _to_thread(galaxy_lan.libraries, Path(game['game_root']), game['galaxy_lan'])
            except (OSError, ValueError) as error:
                return {'ok': False, 'error': str(error)[:200]}
            if not galaxy_lan.status(_home(), found[0]['sdk'])['installed']:
                fetched = await _to_thread(galaxy_lan.install, _home(), found[0]['sdk'])
                if not fetched.get('ok'): return {'ok': False, 'error': fetched.get('error') or 'UniverseLAN non installé'}
        # slirp4netns, the same way, for games that get a network per player (9 December 2026).
        if game.get('isolated_network') and not netiso.status(_home())['installed']:
            fetched = await _to_thread(netiso.install, _home())
            if not fetched.get('ok'): return {'ok': False, 'error': fetched.get('error') or 'Réseau isolé par joueur non installé'}
        # 12/12/2026: Microsoft DirectPlay, the same way, for old games that host or join through it (prefix_components.py).
        # Its redistributable is 109 MB, often from web.archive.org (minutes): downloaded in the background, the session
        # refused until it is there, instead of a call that outlives the panel's wait (System Shock 2, 12/12/2026).
        # 13/12/2026: Microsoft's D3DX9 libraries come from the same redistributable, in the same download.
        components = list(game.get('prefix_components') or [])
        if components and not prefix_components.status(_home(), components)['installed']:
            return _components_download(components)
        return None

    async def prepare_session(self, handler_id: str, players: list, layout: str, width: int, height: int, library: list | None = None,
                              image_choice: dict | None = None):
        if (await self._session_async()).get('state') in ('starting', 'running'):
            return {"ok": False, "error": "Une session est déjà en cours sur cette console"}
        home = _home()
        def find_game():
            matches = [item for item in _fresh_games(home) if item.get('id') == handler_id and not item.get('error')]
            return next(iter(installations.with_game_deck(matches, library)), None)
        game = await _to_thread(find_game)
        if (await self._session_async()).get('state') in ('starting', 'running'):
            return {'ok': False, 'error': 'Une session est déjà en cours sur cette console'}
        if not game: return {'ok': False, 'error': 'Jeu inconnu'}
        missing = await self._ensure_eos(game)
        if missing: return missing
        return await _to_thread(self._prepare, game, players, layout, width, height,  # 12/12/2026: off the event loop
                                       image_choice=image_choice)

    async def get_decklink_activity(self):
        """The running session as DeckLink announces it (contract in py_modules/splitdeck/decklink.py)."""
        def read():
            session = self._session()
            return decklink.activity(session, VERSION, decklink.lan_address(), listening=decklink.port_listening,
                                     release=self._game_release(session))
        return await _to_thread(read)

    @staticmethod
    def _game_release(session: dict) -> dict | None:
        """30/12/2026: the version of the game the session plays (its Steam build), never SplitDeck's; None if unknown."""
        handler_id = str(session.get('handler') or '')
        if not handler_id or session.get('state') not in ('starting', 'running'): return None
        try:
            game = next((item for item in _games(_home()) if item.get('id') == handler_id), None)
            return decklink.game_release(game, handlers.steam_libraries(_home())) if game else None
        except (OSError, ValueError):
            return None

    async def prepare_join(self, lan: dict, players: list, width: int, height: int, image_choice: dict | None = None):
        """A session whose players join a friend's server (DeckLink's ``splitdeck:join``), checked again here."""
        if (await self._session_async()).get('state') in ('starting', 'running'):
            return {'ok': False, 'error': 'Une session est déjà en cours sur cette console'}
        try:
            target = decklink.read_join(lan)
            games = await _to_thread(_fresh_games, _home())
            game = decklink.match_handler(games, target)
        except ValueError as error:
            return {'ok': False, 'error': str(error)}
        if (await self._session_async()).get('state') in ('starting', 'running'):
            return {'ok': False, 'error': 'Une session est déjà en cours sur cette console'}
        seats = [seat for seat in (players if isinstance(players, list) else [])][:game.get('max_players', 4)]
        if not seats:
            pads = devices.list_controllers()
            if not pads: return {'ok': False, 'error': 'Aucune manette branchée'}
            seats = [{'name': 'Joueur 1', 'controller': pads[0]['id']}]
        layout = layouts.DEFAULT_FOR.get(len(seats), '1')
        missing = await self._ensure_eos(game)
        if missing: return missing
        return await _to_thread(self._prepare, game, seats, layout, width, height,  # 12/12/2026: off the event loop
                                       guest_of={'address': target['address'], 'port': target['port']}, image_choice=image_choice)

    def _prepare(self, game: dict, players: list, layout: str, width: int, height: int, guest_of: dict | None = None,
                 image_choice: dict | None = None):
        home = _home()
        busy = installer_busy.refusal()  # 20/12/2026: an installation and two games ran the console out of memory
        if busy: return {'ok': False, 'error': busy}
        controllers = {row['id']: row for row in devices.list_controllers()}
        seats = []
        for index, seat in enumerate(players if isinstance(players, list) else []):
            controller = controllers.get(str((seat or {}).get('controller') or ''))
            if not controller: return {'ok': False, 'error': f'Manette du joueur {index + 1} introuvable'}
            seats.append({'name': str((seat or {}).get('name') or f'Joueur {index + 1}')[:32], 'controller': controller})
        missing = [tool for tool in TOOLS if not shutil.which(tool)]
        if missing: return {'ok': False, 'error': 'Outils manquants : ' + ', '.join(missing)}
        if int(width) < 640 or int(height) < 360 or int(width) > 7680 or int(height) > 4320:
            return {'ok': False, 'error': f'Taille d’écran inattendue ({int(width)}x{int(height)})'}
        try:
            proton = find_proton(home, game.get('proton_tool', '')) if game.get('windows') else ''
            if game.get('windows') and game.get('proton_tool') and not proton:
                raise ValueError('Proton introuvable : ' + game['proton_tool'])
            built = plan.build(game, seats, str(layout), (int(width), int(height)), _data_dir(), home,
                               proton=proton, guest_of=guest_of, language=steamemu.steam_language(home),
                               # 13/12/2026: what the page sent, else the stored choice (general, or this game's own).
                               image_choice=image.resolve(_data_dir(), str(game.get('id') or ''), image_choice),
                               scalers=image.gamescope_scalers(),
                               steam_emulator=str(steamemu.root(home)) if game.get('use_goldberg') and steamemu.status(home)['installed'] else '')
        except ValueError as error:
            return {'ok': False, 'error': str(error)}
        path = plan.write(built, _data_dir())
        runner = PLUGIN_DIR / 'py_modules/splitdeck/runner.py'
        return {'ok': True, 'plan': str(path), 'exe': SYSTEM_PYTHON, 'start_dir': str(PLUGIN_DIR),
                'launch_options': f'"{runner}" session "{path}"', 'players': len(seats), 'game': game['name'],
                'layout': built['layout'], 'guest': bool(guest_of), 'notices': built.get('notices') or [], 'plan_created': built['created']}

    async def _session_async(self):
        """``_session`` off Decky's event loop (25/12/2026): reconciling a dead runner ends processes and unmounts."""
        return await _to_thread(self._session)

    def _session(self):
        return session_runner.reconcile_status(_data_dir(), PLUGIN_DIR / 'py_modules/splitdeck/runner.py',
                                               _data_dir() / 'session-plan.json')

    # 25/12/2026: the session RPCs below are polled by the page and the panel; reconciling a dead runner ends its
    # processes and unmounts its game copies. They run off Decky's event loop, like the other blocking calls.
    async def session_status(self):
        return await _to_thread(self._session_status)

    def _session_status(self):
        state = self._session()
        attempt = self._auto_attempt()
        return state | {'auto_attempt': attempt} if attempt else state

    async def stop_session(self):
        return await _to_thread(self._stop_session_sync)

    def _stop_session_sync(self):
        state = self._session()
        pid = int(state.get('runner') or 0)
        if state.get('state') not in ('starting', 'running') or pid <= 0: return {'ok': True, 'stopped': False}
        try: os.kill(pid, signal.SIGTERM)
        except OSError as error: return {'ok': False, 'error': str(error)}
        return {'ok': True, 'stopped': True}

    async def session_log(self, lines: int = 40):
        return await _to_thread(session_runner.tail_log, _data_dir(), lines)


    def _updater(self):
        config = _data_dir() / 'update-source.json'
        try: source = json.loads(config.read_text())['source']
        except (OSError, ValueError, KeyError): source = 'https://github.com/GaetRekt/SplitDeck'
        base, repo = self._source(source)
        return update.PluginUpdater(PLUGIN_DIR, _data_dir(), 'SplitDeck', repo, VERSION, base_url=base, allow_prerelease=False)

    @staticmethod
    def _source(value):
        parsed = urllib.parse.urlsplit(str(value).strip().rstrip('/'))
        repo = parsed.path.strip('/').removesuffix('.git')
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or not update._REPO.fullmatch(repo):
            raise ValueError('Adresse attendue : https://hôte/compte/dépôt')
        return f'https://{parsed.netloc}', repo

    async def update_status(self):
        return self._updater().status()

    async def configure_updates(self, source: str):
        self._source(source)
        path = _data_dir() / 'update-source.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps({'source': source.strip()})); os.chmod(tmp, 0o600); os.replace(tmp, path)
        self._updater()._save({})
        return self._updater().status()

    async def check_updates(self):
        return await _to_thread(self._updater().check)

    async def update_install_request(self, token: str):
        if (await self._session_async()).get('state') in ('starting', 'running'):
            raise ValueError('Arrêter la session avant la mise à jour')
        updater = self._updater()
        state = updater.status()
        import secrets
        if not state.get('confirmation_token') or not secrets.compare_digest(token, state['confirmation_token']) or time.time()-state['checked_at'] > update.PREVIEW_TTL:
            raise ValueError('Vérifier à nouveau les mises à jour')
        if not state['update_available'] or not state['asset_sha256']:
            raise ValueError('Aucune mise à jour vérifiée')
        return {'url': state['asset_url'], 'sha256': state['asset_sha256'], 'version': state['latest'].removeprefix('v'), 'name': 'SplitDeck'}

    async def phone_start(self):
        if not hasattr(self, '_phone'): self._phone = phone_entry.PhoneEntry()
        return self._phone.start('repository', decklink.lan_address())

    async def phone_status(self, sid: str):
        return self._phone.status(sid) if hasattr(self, '_phone') else {'status': 'none'}

    async def phone_stop(self, sid: str):
        return self._phone.stop(sid) if hasattr(self, '_phone') else {'stopped': False}
