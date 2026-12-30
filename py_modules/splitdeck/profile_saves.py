"""Per-profile save mounts and working directories; original data is never replaced."""
from __future__ import annotations

import fcntl
import hashlib
import os
import shutil
import stat
import tempfile
from pathlib import Path


def relatives(value) -> list[str]:
    if not isinstance(value, list) or len(value) > 8:
        raise ValueError('Dossiers de sauvegarde : liste de huit chemins maximum attendue')
    paths = []
    for item in value:
        if (not isinstance(item, str) or not item or len(item) > 200 or '\0' in item
                or '\\' in item or Path(item).is_absolute()
                or any(part in ('', '.', '..') for part in item.split('/'))):
            raise ValueError('Dossier de sauvegarde relatif invalide')
        path = Path(item)
        if any(path == other or path in other.parents or other in path.parents for other in paths):
            raise ValueError('Dossiers de sauvegarde imbriqués ou dupliqués')
        paths.append(path)
    return [str(path) for path in paths]


def _directory(path: Path):
    for part in [path, *path.parents]:
        if part.is_symlink() or (part.exists() and not part.is_dir()):
            raise ValueError('Dossier de sauvegarde : lien ou fichier refusé')


def defaults(value) -> dict[str, str]:
    """Small first-run configuration files, relative to the isolated HOME."""
    if not isinstance(value, dict) or len(value) > 8:
        raise ValueError('Réglages initiaux : objet de huit fichiers maximum attendu')
    relatives(list(value))
    for text in value.values():
        if not isinstance(text, str) or not text or '\0' in text or len(text.encode('utf-8')) > 8192:
            raise ValueError('Réglage initial invalide')
    return dict(value)


def seed_configs(home: Path, value):
    """Publish a complete default once; keep all existing regular files verbatim."""
    for name, text in defaults(value).items():
        target = home / name
        _directory(target.parent)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise ValueError('Réglage initial : lien ou fichier spécial refusé')
        if target.exists(): continue
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', prefix='.splitdeck-default-',
                                             dir=target.parent, delete=False) as out:
                temporary = Path(out.name)
                out.write(text)
                out.flush()
                os.fsync(out.fileno())
            try: os.link(temporary, target)
            except FileExistsError: pass  # A concurrently created configuration wins.
        finally:
            if temporary is not None: temporary.unlink(missing_ok=True)


def mounts(root: Path, profile: Path, paths: list[str]) -> list[tuple[str, str]]:
    root = root.resolve()
    key = hashlib.sha256(os.fsencode(root)).hexdigest()[:16]
    result = []
    for relative in relatives(paths):
        target = root / relative
        destination = profile / 'game-saves' / key / relative
        _directory(target)
        _directory(destination)
        result.append((str(destination), str(target)))
    return result


def _tree(path: Path) -> int:
    """Never follow a save symlink or copy devices, sockets and named pipes."""
    total = 0
    for parent, folders, files in os.walk(path, followlinks=False):
        for name in [*folders, *files]:
            item = Path(parent) / name
            mode = item.lstat().st_mode
            if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                raise ValueError('Sauvegarde : lien ou fichier spécial refusé')
            if stat.S_ISREG(mode): total += item.stat().st_size
    return total


def prepare(root: Path, profile: Path, paths: list[str]):
    for destination, original in mounts(root, profile, paths):
        dest, source = Path(destination), Path(original)
        dest.parent.mkdir(parents=True, exist_ok=True)
        lock = os.open(dest.parent / '.splitdeck-save.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            _directory(dest)
            _directory(source)
            if dest.exists():
                _tree(dest)
                source.mkdir(parents=True, exist_ok=True)
                continue  # A returning profile always keeps its own progress.
            size = _tree(source) if source.exists() else 0
            if shutil.disk_usage(dest.parent).free < size + 1024 * 1024:
                raise ValueError('Espace insuffisant pour copier les sauvegardes du profil')
            stage = Path(tempfile.mkdtemp(prefix='.splitdeck-save-', dir=dest.parent))
            try:
                if source.exists():
                    shutil.copytree(source, stage, dirs_exist_ok=True, symlinks=True)
                _tree(stage)
                _directory(dest)
                if dest.exists():
                    raise ValueError('Le dossier de sauvegarde du profil a changé pendant la copie')
                stage.rename(dest)
                source.mkdir(parents=True, exist_ok=True)  # Empty mountpoint for a first launch.
            finally:
                if stage.exists(): shutil.rmtree(stage)
        finally:
            os.close(lock)


def workdir(root: Path, profile: Path) -> Path:
    key = hashlib.sha256(os.fsencode(root.resolve())).hexdigest()[:16]
    destination = profile / 'game-workdirs' / key
    _directory(destination)
    return destination


def config_additions(value, directories: list[str]) -> dict[str, str]:
    """Small text additions must belong to an explicitly isolated save directory."""
    if not isinstance(value, dict) or len(value) > 8:
        raise ValueError('Configurations du profil : objet de huit fichiers maximum attendu')
    relatives(list(value))
    parents = [Path(item) for item in relatives(directories)]
    for name, text in value.items():
        if not any(parent in Path(name).parents for parent in parents):
            raise ValueError('Configuration hors des dossiers isolés du profil')
        if not isinstance(text, str) or not text or len(text.encode('utf-8')) > 8192 or '\0' in text:
            raise ValueError('Ajout de configuration invalide')
    return dict(value)


def append_configs(root: Path, profile: Path, directories: list[str], additions: dict[str, str]):
    """Append idempotently to private copies, with an exact backup before replacement."""
    additions = config_additions(additions, directories)
    private = mounts(root, profile, directories)
    for name, text in additions.items():
        original = root.resolve() / name
        destination = next(Path(dest) / original.relative_to(source)
                           for dest, source in private if Path(source) in original.parents)
        _directory(destination.parent)
        destination.parent.mkdir(parents=True, exist_ok=True)
        lock = os.open(destination.parent / '.splitdeck-config.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if destination.is_symlink():
                raise ValueError('Configuration : lien refusé')
            before = b''
            if destination.exists():
                fd = os.open(destination, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(fd, 'rb') as reader:
                    info = os.fstat(reader.fileno())
                    if not stat.S_ISREG(info.st_mode) or info.st_size > 1024 * 1024:
                        raise ValueError('Configuration : fichier régulier de 1 Mio maximum attendu')
                    before = reader.read(1024 * 1024 + 1)
                    if len(before) > 1024 * 1024:
                        raise ValueError('Configuration trop volumineuse')
            suffix = b'\n' + text.encode('utf-8').strip(b'\r\n') + b'\n'
            if before.endswith(suffix):
                continue
            backups = profile / 'config-backups'
            _directory(backups)
            backups.mkdir(parents=True, exist_ok=True)
            key = hashlib.sha256(os.fsencode(destination) + b'\0' + before).hexdigest()
            backup = backups / key
            try:
                with backup.open('xb') as writer: writer.write(before)
            except FileExistsError:
                if backup.is_symlink() or not backup.is_file() or backup.read_bytes() != before:
                    raise ValueError('Copie de sécurité de configuration invalide')
            fd, temporary = tempfile.mkstemp(prefix='.splitdeck-config-', dir=destination.parent)
            try:
                with os.fdopen(fd, 'wb') as writer: writer.write(before + suffix)
                os.replace(temporary, destination)
            finally:
                Path(temporary).unlink(missing_ok=True)
        finally:
            os.close(lock)


def prepare_workdir(root: Path, profile: Path, seeds: list[str]):
    """Seed selected regular files once, then keep all game writes in this profile.

    Only opt-in games that resolve their data from the current directory may use this.
    Publishing the entire directory atomically also supports games that rename saves.
    """
    paths = relatives(seeds)
    root = root.resolve()
    dest = workdir(root, profile)
    dest.parent.mkdir(parents=True, exist_ok=True)
    lock = os.open(dest.parent / '.splitdeck-workdir.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        _directory(dest)
        if dest.exists():
            _tree(dest)
            return
        sources = []
        for relative in paths:
            source = root / relative
            _directory(source.parent)
            if source.is_symlink():
                raise ValueError('Sauvegarde : lien refusé')
            if not source.exists():
                continue
            if not stat.S_ISREG(source.lstat().st_mode):
                raise ValueError('Sauvegarde : fichier régulier attendu')
            sources.append((source, relative))
        size = sum(source.stat().st_size for source, _ in sources)
        if shutil.disk_usage(dest.parent).free < size + 1024 * 1024:
            raise ValueError('Espace insuffisant pour copier les sauvegardes du profil')
        stage = Path(tempfile.mkdtemp(prefix='.splitdeck-workdir-', dir=dest.parent))
        try:
            for source, relative in sources:
                target = stage / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(fd, 'rb') as reader:
                    if not stat.S_ISREG(os.fstat(reader.fileno()).st_mode):
                        raise ValueError('Sauvegarde : fichier régulier attendu')
                    with target.open('xb') as writer:
                        shutil.copyfileobj(reader, writer)
            _directory(dest)
            if dest.exists():
                raise ValueError('Le dossier du profil a changé pendant la copie')
            stage.rename(dest)
        finally:
            if stage.exists(): shutil.rmtree(stage)
    finally:
        os.close(lock)


def copy_new(origin: Path, destination: Path) -> bool:
    """Copy ``origin`` to ``destination`` only if nothing is there, never leaving a partial file under the final name:
    the data goes to a temporary file of the same folder, then is linked into place (an interrupted copy, a full disk
    or a stopped session leaves at most a hidden temporary file, removed here). False when ``destination`` exists."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.splitdeck-copy-', suffix='.tmp', dir=destination.parent)
    try:
        with os.fdopen(fd, 'wb') as writer, open(origin, 'rb') as reader:
            shutil.copyfileobj(reader, writer, 1024 * 1024)
            writer.flush()
            os.fsync(writer.fileno())
        shutil.copystat(origin, temporary)
        try: os.link(temporary, destination)
        except FileExistsError: return False
        return True
    finally:
        Path(temporary).unlink(missing_ok=True)


def copy_missing(source: Path, target: Path, limit: int = 4096):
    """PartyDeck's ``profile_copy_home`` / ``profile_copy_windata``: copy the handler's files into the player's
    profile once; a file already there (the player's own) is never replaced. Links are refused."""
    count = 0
    for path in sorted(source.rglob('*')):
        if path.is_symlink(): raise ValueError('Copie initiale du profil : lien symbolique refusé')
        relative = path.relative_to(source)
        destination = target / relative
        current = target
        for part in relative.parts:
            current = current / part
            if current.is_symlink(): raise ValueError('Copie initiale du profil : lien symbolique dans le profil')
        if path.is_dir():
            destination.mkdir(parents=True, exist_ok=True)
            continue
        count += 1
        if count > limit: raise ValueError('Copie initiale du profil : trop de fichiers')
        if destination.exists(): continue
        copy_new(path, destination)
