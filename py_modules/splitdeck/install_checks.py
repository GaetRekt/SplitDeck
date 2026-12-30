"""What the game folder says about the installation itself, before any session (12 December 2026).

GameDeck sometimes hands over an installation that cannot be played as delivered; SplitDeck reads the folder, never
writes in it, and says why instead of trying recipes that cannot help:

- a demonstration or test build delivered as the full game (Redneck Rampage RuTracker « full »: everything under
  ``DEMO/``; Quake III Arena RuTracker: only ``q3test*.exe`` and ``q3DemoTEST(1.09).exe``, no ``baseq3/pak0.pk3``):
  notice before the session, low confidence (``demo``);
- an executable registered in a side folder (Hexen II GOG ``splash/SPLASH.EXE`` beside ``h2.exe``; Rush Rally 3
  ``Crack/RushRally3.exe`` beside ``Rush Rally 3/RushRally3.exe``; Dying Light 2 ``DevTools/bin/*_rwe.exe`` beside the
  ``OnlineFix.ini`` folder): the main executable instead (``side_folder``);
- the main archive left unextracted beside a near empty folder (Rush Rally 3 ``Rush Rally 3.7z`` 119 MB beside
  ``Crack/``; Mall: Tidy Up Together, a 1.28 GB ``.zip`` beside the extracted ``Online Fix.rar``): incomplete
  installation (``unextracted_archive``);
- an Inno installation stopped before the copy (Din's Curse, Descent 2 on the test machine: only ``.gamedeck-inno-job.json``;
  Desynced, Drox, UnEpic: ``unins000.*`` without the game): incomplete installation (``inno_unfinished``);
- the publisher's online service refusing the login (Conan Unconquered 1.143.703634,
  ``log/LogFile_0.txt``: ``login_v2`` answered 401 by the Petroglyph coordinator): the network variants stop there
  for this edition (``service_auth``).
"""
from __future__ import annotations

import re
from pathlib import Path

# ------------------------------------------------------------------------------------------- R6: demonstration build
DEMO_DIR = re.compile(r'(?i)(?:^|/)(?:demo|shareware|trial|q3test)(?:/|$)')
# « Demolition.exe » is not a demo: the word stands alone in the name, or « q3test », « q3DemoTEST(1.09) ».
DEMO_NAME = re.compile(r'(?i)(?:^|[^a-z])(?:demo|shareware|trial)(?:test)?(?:[^a-z]|$)|q\d?test')
DEMO_NOTICE = 'Édition de démonstration ou de test livrée comme jeu complet : la partie à deux risque de manquer, choisir une autre source dans le catalogue ; fichiers : '
DEMO_FACTOR = 0.4


def demo(files: list[str], exe_rel: str, not_game, title: str = '') -> list[str]:
    """The demonstration or test executables that make the edition a demo: every game executable is one, or the
    chosen executable lies in a ``DEMO/`` folder; [] otherwise. ``not_game`` is autoprofile.NOT_GAME; a game whose own
    folder name carries the word (``title``) is left alone, as autoprofile._skip_words does."""
    if DEMO_NAME.search(title or ''): return []
    exes = [path for path in files if path.lower().endswith('.exe') and not not_game.search(Path(path).name)]
    def hit(path: str) -> bool:
        folder = path.rsplit('/', 1)[0] if '/' in path else ''
        return bool(DEMO_DIR.search(folder) or DEMO_NAME.search(Path(path).stem))
    hits = [path for path in exes if hit(path)]
    folder = exe_rel.rsplit('/', 1)[0] if '/' in exe_rel else ''
    if exes and (len(hits) == len(exes) or DEMO_DIR.search(folder)):
        return (hits or [exe_rel])[:4]
    return []


# ----------------------------------------------------------------------------------------------- R7: side folder
SIDE_DIR = re.compile(r'(?i)(?:^|/)(splash|registration|regcard|devtools|editor|sdk|tools|crack|bonus|redist|'
                      r'__support|__redist|_redist|_commonredist|commonredist)(?:/|$)')
SIDE_FACTOR = 0.8


def _side_word(root: Path, files: list[str], relative: str) -> str:
    """The side folder holding ``relative``, unless it is the game's own: in the game folder's name, or a Unity game
    with its data beside it (CRACK ships in CRACK/CRACK.exe with CRACK/CRACK_Data)."""
    folder = relative.rsplit('/', 1)[0] if '/' in relative else ''
    found = SIDE_DIR.search(folder)
    if not found: return ''
    word = found.group(1).casefold()
    data = f'{folder}/{Path(relative).stem}_data/'.casefold()
    if word in root.name.casefold() or any(path.casefold().startswith(data) for path in files): return ''
    return word


def side_folder(root: Path, files: list[str], exe_rel: str, not_game, score) -> tuple[str, str]:
    """(executable, reason) when ``exe_rel`` lies in a side folder: the same file name outside it, else the one beside
    ``OnlineFix.ini``, else the best game executable outside side folders (``score``: autoprofile._score_exe with the
    known paths). ('', reason) when nothing better exists, ('', '') when the executable is not in a side folder."""
    word = _side_word(root, files, exe_rel)
    if not word: return '', ''
    name = Path(exe_rel).name.casefold()
    of_dirs = {path.rsplit('/', 1)[0] if '/' in path else '' for path in files if Path(path).name.casefold() == 'onlinefix.ini'}
    rows = []
    for path in files:
        if not path.lower().endswith('.exe') or path == exe_rel or not_game.search(Path(path).name): continue
        if SIDE_DIR.search(path.rsplit('/', 1)[0] if '/' in path else ''): continue
        same = Path(path).name.casefold() == name
        beside_fix = (path.rsplit('/', 1)[0] if '/' in path else '') in of_dirs
        value = score(path)
        if same or beside_fix or value > 0: rows.append((-int(same), -int(beside_fix), -value, path))
    if rows:
        chosen = sorted(rows)[0][3]
        return chosen, f'« {exe_rel} » est dans un dossier annexe ({word}) : « {chosen} » lancé à sa place'
    return '', (f'« {exe_rel} » est dans un dossier annexe ({word}) et aucun autre exécutable de jeu n’a été trouvé : '
                'vérifier l’exécutable choisi dans le catalogue')


# ------------------------------------------------------------------------------------- R8: archive left unextracted
ARCHIVE_SUFFIXES = ('.7z', '.zip', '.rar')
ARCHIVE_MIN = 50 * 1024 * 1024
ARCHIVE_RATIO = 3
DATA_MIN = 20 * 1024 * 1024
CODE_SUFFIXES = ('.exe', '.dll', '.bat', '.cmd')
SIZE_LIMIT = 20000
ARCHIVE_BLOCKED = 'Installation incomplète : le jeu est resté dans l’archive, relancer l’installation depuis le catalogue ; archive : '


def _size(path: Path) -> int:
    try: return path.lstat().st_size
    except OSError: return 0


def _archive(root: Path, files: list[str]) -> tuple[str, int, int]:
    """(archive, its size, size of the other files) for the largest archive at depth 0 or 1 that is over ARCHIVE_MIN
    and over ARCHIVE_RATIO times everything else; ('', 0, 0) otherwise."""
    archives = [path for path in files if path.count('/') <= 1 and path.lower().endswith(ARCHIVE_SUFFIXES)]
    sized = sorted(((_size(root / path), path) for path in archives), reverse=True)
    if not sized or sized[0][0] < ARCHIVE_MIN: return '', 0, 0
    size, archive = sized[0]
    others = 0
    for path in files[:SIZE_LIMIT]:
        if path != archive: others += _size(root / path)
        if others * ARCHIVE_RATIO >= size: return '', 0, 0
    return archive, size, others


def _game_data(root: Path, files: list[str], exe_rel: str, archive: str) -> bool:
    """Unity data, ``.pak``, an Unreal ``Content/`` or a large data file beside the executable (its folder and below)."""
    folder = exe_rel.rsplit('/', 1)[0] + '/' if '/' in exe_rel else ''
    for path in files:
        if not path.startswith(folder) or path == archive: continue
        lower = path.casefold()
        if '_data/' in lower or lower.endswith('.pak') or '/content/' in '/' + lower: return True
        if not lower.endswith(CODE_SUFFIXES + ARCHIVE_SUFFIXES) and _size(root / path) >= DATA_MIN: return True
    return False


# 29/12/2026, Block Fortress 2 (FitGirl): the game reads its data from « assets/main.zip » (1.3 GB) and
# « assets/patch.zip », so the archive is the game itself. An Inno Setup uninstaller beside the game says the
# installer ran to its end: the archive was left on purpose, a warning is enough.
UNINSTALLER = re.compile(r'(?i)^unins\d{3}\.(dat|exe)$')


def unextracted_archive(root: Path, files: list[str], exe_rel: str = '') -> tuple[str, bool]:
    """(archive, blocking) for a main archive GameDeck did not extract; blocking when no game data is beside the
    executable (or no executable) and no installer's uninstaller sits at the top of the game folder. SplitDeck
    extracts nothing: that is GameDeck's installation."""
    archive, _, _ = _archive(root, files)
    if not archive: return '', False
    if exe_rel and any('/' not in path and UNINSTALLER.match(path) for path in files): return archive, False
    return archive, not exe_rel or not _game_data(root, files, exe_rel, archive)


# --------------------------------------------------------------------------------------------- R9: Inno unfinished
INNO_MARKERS = ('.gamedeck-inno-job.json',)
INNO_UNINSTALLER = re.compile(r'(?i)^unins\d*\.(?:exe|dat|msg)$')
INNO_BLOCKED = 'Installation incomplète : l’installeur Inno s’est arrêté avant la copie des fichiers, relancer l’installation depuis le catalogue'


def inno_unfinished(files: list[str], not_game) -> bool:
    """GameDeck's Inno job marker or Inno's uninstaller, and no game executable at all (Din's Curse, Descent 2:
    ``.gamedeck-inno-job.json`` alone; Desynced, Drox, UnEpic: ``unins000.*`` without the game)."""
    names = [Path(path).name for path in files]
    marked = any(name.casefold() in INNO_MARKERS for name in names) or any(INNO_UNINSTALLER.match(name) for name in names)
    games = [name for name in names if name.lower().endswith(('.exe', '.bat', '.cmd')) and not not_game.search(name)]
    return marked and not games


def missing_executable(root: Path, files: list[str], not_game) -> str:
    """Why GameDeck's executable is absent, when the folder tells it; '' otherwise."""
    archive, _ = unextracted_archive(root, files)
    if archive: return ARCHIVE_BLOCKED + archive
    if inno_unfinished(files, not_game): return INNO_BLOCKED
    return ''


# ---------------------------------------------------------------------------- R13: publisher's service refuses login
SERVICE_AUTH_REASON = 'Le service en ligne de l’éditeur a refusé la connexion (401) : variantes réseau de cette édition arrêtées, jonction par son compte uniquement'
# Conan Unconquered: « PUT http://conancoordbalancer-…:6530/Coordinator/…/login_v2/ … Finished, Code: 401 », then
# « Coordinator Session ID: 0 ». The coordinator or its login on the same line as the 401: a 401 elsewhere (Liars Bar's
# shop, while the table worked) is not this.
SERVICE_AUTH = re.compile(r'(?i)(?=.*(?:coordinator|login_v2))(?=.*(?:code:\s*401\b|\b401\s+unauthorized\b|status\s*401\b))')


def service_auth(text: str) -> bool:
    return any(SERVICE_AUTH.match(line) for line in (text or '').splitlines())

