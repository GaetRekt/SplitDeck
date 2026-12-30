"""Steam store categories of a game, for the automatic setup's « native split screen » hint (23 December 2026).

Slip & Skid (App ID 2651350) and WheelMates (3905450) offer « Play Locally » / « Play Local », yet their text sits in
compressed Unreal IoStore packs that the file scan cannot read. The Steam store lists them under « Shared/Split
Screen ». When the App ID is known, the public store API is asked once for that game's categories:

    https://store.steampowered.com/api/appdetails?appids=<App ID>&filters=categories

Only the App ID leaves the console, with a generic User-Agent; nothing else is sent. One request per App ID, 5 s at
most, a 256 KiB answer at most. The answer is kept in ``steam-categories.json`` in SplitDeck's data folder with its
date and is not asked again; a failed request is retried after a day at the earliest. A failure is silent: one log
line, no notice, and the hint is simply absent.

Turned off by ``"enabled": false`` in ``steam-categories.json``, or by ``SPLITDECK_STEAM_CATEGORIES=0`` in the
environment of Decky's backend.

24 December 2026: the same answer also gives « VR Only » (category 54), which blocks the automatic setup, and « VR
Supported » (53, 31), a notice only; no extra request."""
from __future__ import annotations

import http.client
import json
import logging
import os
import threading
import time
import urllib.request
from pathlib import Path

try:
    from . import tls
except ImportError:
    import tls

CACHE_FILE = 'steam-categories.json'
URL = 'https://store.steampowered.com/api/appdetails?appids={appid}&filters=categories'
USER_AGENT = 'Mozilla/5.0 (X11; Linux x86_64)'
TIMEOUT = 5.0
ANSWER_LIMIT = 256 * 1024
RETRY_AFTER = 24 * 3600.0
ENV_SWITCH = 'SPLITDECK_STEAM_CATEGORIES'
# Steam's category ids, named in English whatever the store's language.
SPLIT_SCREEN = {24: 'Shared/Split Screen', 39: 'Shared/Split Screen Co-op', 37: 'Shared/Split Screen PvP'}
# 24/12/2026, Beyond Sandbox: a 9 GB install reached a flat hub with no controls. Read from the same cached answer.
VR_ONLY = {54: 'VR Only'}
VR_SUPPORTED = {53: 'VR Supported', 31: 'VR Support'}
# 26/12/2026: the store's controller categories, from the same cached answer: 28 « Full controller support », 18
# « Partial Controller Support ». Neither means the store page names no controller support.
CONTROLLER_FULL, CONTROLLER_PARTIAL = 28, 18
# Spacewar, the id that Steam emulators and fixes show to Steam: never a game's own.
IGNORED_APPIDS = (480,)
APPS_LIMIT = 4096

_LOCK = threading.Lock()
_LOGGER = logging.getLogger('splitdeck.steam_categories')


def enabled(data_dir: Path | None, environ=None) -> bool:
    environ = os.environ if environ is None else environ
    if str(environ.get(ENV_SWITCH, '')).strip().casefold() in ('0', 'false', 'no', 'off', 'non'): return False
    return data_dir is not None and _load(Path(data_dir)).get('enabled', True) is not False


def _load(data_dir: Path) -> dict:
    try:
        value = json.loads((data_dir / CACHE_FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _save(data_dir: Path, value: dict):
    path = data_dir / CACHE_FILE
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + '.tmp')
        temporary.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True), encoding='utf-8')
        os.replace(temporary, path)
    except OSError:
        pass


def _ask(appid: int, opener) -> list[int]:
    """Category ids of ``appid`` from the store ([] for an App ID the store does not know); raises on any failure."""
    request = urllib.request.Request(URL.format(appid=appid), headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'})
    with opener(request, timeout=TIMEOUT) as response:
        raw = response.read(ANSWER_LIMIT + 1)
    if len(raw) > ANSWER_LIMIT: raise ValueError('answer too large')
    entry = json.loads(raw.decode('utf-8')).get(str(appid))
    if not isinstance(entry, dict): raise ValueError('answer without the App ID')
    if entry.get('success') is not True: return []
    data = entry.get('data')
    rows = data.get('categories') if isinstance(data, dict) else []
    return sorted({row['id'] for row in rows or [] if isinstance(row, dict) and type(row.get('id')) is int})


def _default_opener(request, timeout):
    return tls.opener().open(request, timeout=timeout)


def categories(appid, data_dir, opener=None, now: float | None = None, environ=None) -> list[int] | None:
    """The store's category ids for ``appid``, from the cache or one bounded request; None when unknown (disabled,
    no App ID, no data folder, or a failed request)."""
    if type(appid) is not int or not 0 < appid < 2 ** 31 or appid in IGNORED_APPIDS: return None
    if data_dir is None or not enabled(Path(data_dir), environ): return None
    data_dir, now = Path(data_dir), time.time() if now is None else now
    with _LOCK:
        cache = _load(data_dir)
        apps = cache.get('apps') if isinstance(cache.get('apps'), dict) else {}
        kept = apps.get(str(appid))
        if isinstance(kept, dict) and isinstance(kept.get('categories'), list):
            return [item for item in kept['categories'] if type(item) is int]
        if isinstance(kept, dict) and isinstance(kept.get('failed'), (int, float)) and now - kept['failed'] < RETRY_AFTER:
            return None
        try:
            found = _ask(appid, opener or _default_opener)
        except (OSError, ValueError, TypeError, AttributeError, http.client.HTTPException) as error:
            _LOGGER.warning('Steam store categories unavailable for App ID %s (%s)', appid, type(error).__name__)
            apps[str(appid)] = {'failed': now}
            found = None
        else:
            apps[str(appid)] = {'categories': found, 'checked': time.strftime('%Y-%m-%d', time.gmtime(now)), 'at': now}
        while len(apps) > APPS_LIMIT: apps.pop(next(iter(apps)))
        _save(data_dir, {**cache, 'apps': apps})
        return found


def split_screen(appid, data_dir, opener=None, now: float | None = None, environ=None) -> list[str]:
    """Names of the « Shared/Split Screen » categories the store lists for ``appid``, most general first."""
    found = categories(appid, data_dir, opener, now, environ) or []
    return [name for number, name in SPLIT_SCREEN.items() if number in found]


def vr_only(appid, data_dir, opener=None, now: float | None = None, environ=None) -> bool:
    """True when the store lists ``appid`` as « VR Only » (24 December 2026); False when unknown."""
    return 54 in (categories(appid, data_dir, opener, now, environ) or [])


def vr_supported(appid, data_dir, opener=None, now: float | None = None, environ=None) -> list[str]:
    """Names of the « VR Supported » categories the store lists for ``appid`` (24 December 2026)."""
    found = categories(appid, data_dir, opener, now, environ) or []
    return [name for number, name in VR_SUPPORTED.items() if number in found]


def controller(appid, data_dir, opener=None, now: float | None = None, environ=None) -> str:
    """``full``, ``partial`` or ``none`` as the store lists controller support for ``appid`` (26 December 2026); '' when
    the answer is unknown (no App ID, disabled, failed request, or a game the store does not know)."""
    found = categories(appid, data_dir, opener, now, environ)
    if not found: return ''
    return 'full' if CONTROLLER_FULL in found else 'partial' if CONTROLLER_PARTIAL in found else 'none'
