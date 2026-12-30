"""Use the already installed GameDeck community client; never download or authenticate."""
from pathlib import Path

PLUTONIUM = Path('.local/share/gamedeck/tools/community-plutonium/prefix/pfx/drive_c/users/steamuser/AppData/Local/Plutonium')
LAUNCHER = 'plutonium-t4sp'
LAUNCHERS = {LAUNCHER: 'codwaw.exe', 'plutonium-t5sp': 'blackops.exe'}


def validate(handler: dict):
    value = handler.get('community_launcher', '')
    if value == '':
        return
    if not isinstance(value, str) or value not in LAUNCHERS:
        raise ValueError('Lanceur communautaire inconnu')
    if (handler.get('exec', '').lower() != LAUNCHERS[value]
            or not handler.get('windows') or handler.get('workdir', '.') != '.'
            or any(handler.get(k) for k in ('use_goldberg', 'share_steam_client', 'native_split', 'server',
                                          'join', 'host_args', 'first_run_args', 'prefix_setup', 'profile_dirs',
                                          'file_overrides', 'steam_api_paths', 'profile_config_append'))
            or handler.get('profile_workdir') is not None):
        raise ValueError('Configuration incompatible avec ce lanceur Plutonium')


def resolve(handler: dict, home: Path, game_root: Path) -> tuple[Path, Path]:
    validate(handler)
    launcher = handler.get('community_launcher')
    if launcher not in LAUNCHERS:
        raise ValueError('Lanceur Plutonium requis')
    root = home / PLUTONIUM
    try:
        canonical = root.resolve()
    except (OSError, RuntimeError) as error:
        raise ValueError('Client Plutonium : dossier illisible') from error
    exe = root / 'bin/plutonium-bootstrapper-win32.exe'
    # Keep the executable and mutable storage inside the managed client, without following a redirected tree.
    if canonical != root.absolute() or exe.is_symlink() or not exe.is_file() or not (root / 'storage').is_dir():
        raise ValueError('Client Plutonium absent ou invalide : le préparer depuis le catalogue, puis réessayer')
    if (root / 'bin').is_symlink() or (root / 'storage').is_symlink():
        raise ValueError('Client Plutonium : dossier redirigé refusé')
    required = ('patch.ff',) if launcher == LAUNCHER else ('patch.ff', 'common_zombie.ff', 'zombie_theater.ff')
    zone = 'english' if launcher == LAUNCHER else 'common'
    for filename in required:
        if not (game_root / 'zone' / zone / filename).is_file():
            raise ValueError(f'Base incomplète : zone/{zone}/{filename} manque')
    windows_path(game_root)
    return root, exe


def windows_path(path: Path) -> str:
    value = str(path.resolve())
    if any(c in value for c in ('\\', ':', '\n', '\r', '\0')):
        raise ValueError('Dossier du jeu incompatible avec un chemin Windows')
    return 'Z:' + value.replace('/', '\\')


def arguments(game_root: Path, name: str, slot: int, count: int, settings: list[str] | None = None,
              launcher: str = LAUNCHER) -> list[str]:
    """Prepare local Zombies arguments; T5 hosts start the native private lobby."""
    if launcher not in LAUNCHERS:
        raise ValueError('Lanceur communautaire inconnu')
    t5 = launcher == 'plutonium-t5sp'
    args = ['t5sp' if t5 else 't4sp', windows_path(game_root), '-lan', '-name', name,
            '+set', 'net_port', str((3071 if t5 else 28961) + slot), '+set', 'monkeytoy', '0']
    if not t5:
        args += ['+exec', 'default_controller.cfg']
    args += ['+set', 'gpad_enabled', '1', *(settings or [])]
    if slot == 0:
        args += ['+set', 'sp_minplayers', str(count)]
        # T5's direct map command starts solo. The host must create/start the
        # native Zombies private lobby; only the guest has a Back shortcut.
        if not t5:
            args += ['+set', 'sdstart', 'map nazi_zombie_prototype']
    else:
        # Join the host game socket; the separate DW socket does not accept this connection.
        args += ['+set', 'sdstart', 'connect 127.0.0.1:3071' if t5 else 'connect 127.0.0.1:28961']
    return args
