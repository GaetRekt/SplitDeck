"""EasyAntiCheat and BattlEye in a game folder: what SplitDeck says before the session, and what it refuses.

Both need their official service, started by the vendor's launcher and checked by the game's servers. Proton only runs
them for games whose publisher turned that on, through Steam's own runtime (« Proton EasyAntiCheat Runtime »,
« Proton BattlEye Runtime »), which a SplitDeck session, with an emulated or shared Steam per player, never starts.

- The launcher itself (``start_protected_game.exe``, ``<Game>_EAC.exe``, ``<Game>_BE.exe``, ``<game>battleye.exe``)
  only waits for that service: the session is refused at once, with the game's own executable to choose instead
  (EasyAntiCheat's ``Settings.json`` names it). An Online-Fix edition is let through: its fix may answer the launcher.
- The game's own executable runs without the anti-cheat; its official servers refuse such players, its LAN or an
  edition's fix can still bring them together (Night of the Dead OF 1.0.1.4, EasyAntiCheat, 5 December 2026).
- A game that ships the anti-cheat's Linux module (``EasyAntiCheat/easyanticheat_x64.so``, ``BattlEye/BEClient_x64.so``)
  was enabled for Proton by its publisher. Wine's own loader (``ntdll.so``, any Proton build) then loads Proton's
  runtime when ``PROTON_EAC_RUNTIME`` / ``PROTON_BATTLEYE_RUNTIME`` name it: the game runs with its anti-cheat and its
  players meet on a server one of them hosts (Blazing Sails OF 21062022, two players, 12 December 2026)."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

EAC_DIR, BE_DIR = 'easyanticheat', 'battleye'
EAC_FILES = ('easyanticheat_x64.dll', 'easyanticheat_x86.dll', 'easyanticheat_eos_setup.exe', 'easyanticheat_setup.exe')
BE_FILES = ('beclient_x64.dll', 'beclient.dll', 'beservice_x64.exe', 'beservice.exe')
EAC_LAUNCHER = re.compile(r'^(?:start_protected_game|easyanticheat_launcher|eaclauncher|(?P<stem>.+)_eac)\.exe$', re.I)
BE_LAUNCHER = re.compile(r'^(?P<stem>.+?)(?:_be|battleye)\.exe$', re.I)
ONLINE_FIX = ('onlinefix.ini', 'onlinefix64.dll', 'onlinefix.dll')
# The anti-cheat's Linux module beside its Windows one: the publisher enabled it for Proton.
EAC_SO = ('easyanticheat_x64.so', 'easyanticheat_x86.so', 'easyanticheat.so')
BE_SO = ('beclient_x64.so', 'beclient.so')
# Proton's runtimes: Steam tools free for every account (kind: appid, folder in steamapps/common, variable, a file
# a complete install has).
RUNTIMES = {
    'eac': (1826330, 'Proton EasyAntiCheat Runtime', 'PROTON_EAC_RUNTIME', 'v2/lib64/easyanticheat_x64.so'),
    'battleye': (1161040, 'Proton BattlEye Runtime', 'PROTON_BATTLEYE_RUNTIME', ''),
}
RUNTIME_NAMES = {'eac': 'EasyAntiCheat', 'battleye': 'BattlEye'}
SETTINGS_MAX = 64 * 1024
# One literal: the panel's translation table (src/i18n.ts) is checked against the backend's text.
LAUNCHER_BLOCKED = 'Lanceur anti-triche (EasyAntiCheat ou BattlEye) : il attend le service officiel, absent d’une session en écran partagé ; choisir l’exécutable du jeu'
NOTICE = ('Anti-triche (EasyAntiCheat ou BattlEye) présent : le jeu est lancé sans lui ; les serveurs officiels protégés '
          'refusent ces joueurs, seul le LAN du jeu ou le correctif de l’édition peut les réunir')
RUNTIME_NOTICE = 'Anti-triche pris en charge par Proton (activé par l’éditeur) : le jeu tourne avec lui, les joueurs se retrouvent sur une partie hébergée par l’un d’eux'
# One literal each: the panel's translation table (src/i18n.ts) is checked against the backend's text.
RUNTIME_MISSING = {
    'eac': 'Ce jeu demande l’outil Steam gratuit « Proton EasyAntiCheat Runtime » pour son anti-triche : l’installer depuis Steam, puis relancer',
    'battleye': 'Ce jeu demande l’outil Steam gratuit « Proton BattlEye Runtime » pour son anti-triche : l’installer depuis Steam, puis relancer',
}


def _folders(root: Path, folder: Path) -> list[Path]:
    """``folder`` and its parents up to the game folder included."""
    out = [folder]
    while folder != root and root in folder.parents:
        folder = folder.parent
        out.append(folder)
    return out


def _names(folder: Path) -> dict[str, Path]:
    try:
        return {entry.name.casefold(): Path(entry.path) for entry in os.scandir(folder)}
    except OSError:
        return {}


def _inside(root: Path, path: Path) -> str:
    """``path`` relative to the game folder when it is one of its regular files, else ''."""
    try:
        if path.is_symlink() or not path.is_file(): return ''
        resolved = path.resolve()
    except OSError:
        return ''
    return resolved.relative_to(root).as_posix() if resolved.is_relative_to(root) else ''


def _settings_executable(root: Path, folder: Path, settings: Path) -> str:
    """The game EasyAntiCheat's bootstrapper starts (``EasyAntiCheat/Settings.json``, key ``executable``)."""
    try:
        if settings.is_symlink() or not settings.is_file() or settings.stat().st_size > SETTINGS_MAX: return ''
        value = json.loads(settings.read_text(encoding='utf-8-sig', errors='replace')).get('executable')
    except (OSError, ValueError, AttributeError):
        return ''
    if not isinstance(value, str) or not value or '..' in value.replace('\\', '/').split('/'): return ''
    return _inside(root, folder / value.replace('\\', '/'))


def detect(root, exe) -> dict | None:
    """``{'names', 'launcher', 'direct', 'online_fix', 'evidence'}`` when an anti-cheat ships with the game, else None.
    ``direct``: the game's own executable, relative to the game folder, when ``exe`` is the launcher and it is known."""
    root, exe = Path(root).resolve(), Path(exe)
    exe = exe if exe.is_absolute() else root / exe
    names, evidence, direct, online_fix = [], [], '', False
    proton = {'eac': False, 'battleye': False}
    eac = EAC_LAUNCHER.match(exe.name)
    battleye = None if eac else BE_LAUNCHER.match(exe.name)
    for folder in _folders(root, exe.parent.resolve()):
        listing = _names(folder)
        online_fix = online_fix or any(name in listing for name in ONLINE_FIX)
        for kind, folder_name, files in (('EasyAntiCheat', EAC_DIR, EAC_FILES), ('BattlEye', BE_DIR, BE_FILES)):
            found = [listing[name].name for name in (folder_name, *files) if name in listing]
            if found:
                if kind not in names: names.append(kind)
                evidence += [Path(folder, item).relative_to(root).as_posix() if folder.is_relative_to(root) else item
                             for item in found]
        for kind, folder_name, modules in (('eac', EAC_DIR, EAC_SO), ('battleye', BE_DIR, BE_SO)):
            if folder_name in listing and any(name in _names(listing[folder_name]) for name in modules):
                proton[kind] = True
        settings = listing.get(EAC_DIR)
        if eac and settings is not None:
            # The older launcher keeps its settings in Launcher/ (Blazing Sails).
            for relative in ('Settings.json', 'Launcher/Settings64.json', 'Launcher/Settings.json'):
                if direct: break
                direct = _settings_executable(root, folder, settings / relative)
    if eac and 'EasyAntiCheat' not in names: names.append('EasyAntiCheat')
    if battleye and 'BattlEye' not in names: names.append('BattlEye')
    if not names: return None
    launcher = bool(eac or battleye)
    stem = (eac or battleye).group('stem') if launcher else None
    if launcher and not direct and stem:
        for suffix in ('.exe', '_x64.exe', '_x86.exe', '64.exe'):
            candidate = _inside(root, exe.parent / (stem + suffix))
            if candidate and Path(candidate).name.casefold() != exe.name.casefold():
                direct = candidate
                break
    return {'names': names, 'launcher': launcher, 'direct': direct, 'online_fix': online_fix, 'evidence': evidence[:8],
            'proton': proton}


def runtime_path(libraries: list, kind: str) -> str:
    """Where Proton's ``kind`` runtime is installed among the Steam libraries, '' when it is not."""
    appid, folder, _variable, marker = RUNTIMES[kind]
    for library in libraries:
        path = Path(library) / 'steamapps/common' / folder
        if not path.is_dir(): path = Path(library) / 'common' / folder
        try:
            if marker and (path / marker).is_file(): return str(path)
            if not marker and path.is_dir() and any(path.iterdir()): return str(path)
        except OSError:
            continue
    return ''


def runtime_link(data_dir: Path, kind: str, path: str) -> str:
    """A link without spaces to ``path`` (handlers' ``env`` field splits words); ``path`` itself when it fails."""
    link = Path(data_dir) / 'runtimes' / kind
    try:
        link.parent.mkdir(parents=True, exist_ok=True)
        if link.is_symlink() and os.readlink(link) == path: return str(link)
        if link.is_symlink() or not link.exists():
            if link.is_symlink(): link.unlink()
            link.symlink_to(path, target_is_directory=True)
            return str(link)
    except OSError:
        pass
    return path


def runtime_env(found: dict | None, libraries: list, data_dir: Path, mode: str = 'auto') -> dict:
    """``{variable: path}`` for the runtimes the game needs. Raises ValueError when one is not installed.

    ``mode``: 'auto' follows the game's Linux modules, 'eac' / 'battleye' force one, 'off' turns them all off."""
    if mode == 'off': return {}
    kinds = [kind for kind in ('eac', 'battleye') if mode == kind or (mode == 'auto' and found and found['proton'][kind])]
    env = {}
    for kind in kinds:
        appid, folder, variable, _marker = RUNTIMES[kind]
        path = runtime_path(libraries, kind)
        if not path: raise ValueError(RUNTIME_MISSING[kind])
        env[variable] = runtime_link(data_dir, kind, path)
    return env


def launcher_message(found: dict) -> str:
    return LAUNCHER_BLOCKED + (f' : « {found["direct"]} »' if found.get('direct') else '')
