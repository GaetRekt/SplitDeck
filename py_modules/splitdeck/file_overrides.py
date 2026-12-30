"""Read-only substitutions between existing files of one game, only inside its session."""
from pathlib import Path


def parse(value):
    if not isinstance(value, dict) or len(value) > 16:
        raise ValueError('Substitutions de fichiers : objet de 16 entrées maximum attendu')
    for target, source in value.items():
        for name in (target, source):
            if (not isinstance(name, str) or not name or len(name) > 400 or '\0' in name
                    or '\\' in name or ':' in name or Path(name).is_absolute()
                    or any(part in ('', '.', '..') for part in name.split('/'))):
                raise ValueError('Chemin de substitution de fichier invalide')
        if target == source:
            raise ValueError('Substitution de fichier sur lui-même')
    # Chained mounts would make the source depend on mount order.
    if set(value) & set(value.values()):
        raise ValueError('Substitutions de fichiers chaînées interdites')
    return dict(value)


def mounts(root: Path, value):
    root = root.resolve(strict=True)
    result = []
    for target, source in parse(value).items():
        paths = []
        for relative in (source, target):
            path = root
            for part in relative.split('/'):
                path = path / part
                if path.is_symlink():
                    raise ValueError('Substitution de fichier : lien symbolique interdit')
            if not path.is_file():
                raise ValueError(f'Fichier requis pour la substitution introuvable : {relative}')
            paths.append(str(path))
        result.append(tuple(paths))
    return result


def overlay_mounts(root: Path, overlay: str, limit: int = 256):
    """PartyDeck's handler ``overlay/`` folder: its files replace the game's, read-only and only in the session.
    Only files the game already has can be replaced: a bind on a missing target would create it in the game folder."""
    if not overlay: return []
    base = Path(overlay)
    root = root.resolve(strict=True)
    result = []
    for path in sorted(base.rglob('*')):
        if path.is_symlink(): raise ValueError('Dossier overlay du handler : lien symbolique interdit')
        if path.is_dir(): continue
        relative = path.relative_to(base)
        target = root
        for part in relative.parts:
            target = target / part
            if target.is_symlink(): raise ValueError('Dossier overlay du handler : lien symbolique dans le jeu')
        if not target.is_file():
            raise ValueError(f'Dossier overlay du handler : {relative.as_posix()} absent du jeu (seuls les fichiers existants sont remplacés)')
        result.append((str(path), str(target)))
        if len(result) > limit: raise ValueError('Dossier overlay du handler : trop de fichiers')
    return result
