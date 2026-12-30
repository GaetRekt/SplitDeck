"""EOS Reimagined (GPL-3.0, github.com/anishgoyal1108/EOS-Reimagined): a free Epic Online Services library that
plays over the local network, without accounts or Epic servers. SplitDeck ships its own build of it
(``vendor/eos-reimagined``: upstream ``v0.1.0-alpha.2`` plus seven fixes, license, patch and build steps beside it),
copies it once into the player data folder after checking its fingerprint, and mounts it read-only over a game's
``EOSSDK-Win64-Shipping.dll`` for one session. Each player's Wine prefix holds its own EOSR profile key, so every
player is a distinct Epic identity.

The fixes kept on ``v0.1.0-alpha.2`` (``vendor/eos-reimagined/SOURCE.md``): a player who joined the mesh before logging
in is introduced to the host (``LobbyNotOwner``: Nomad Drive, S.O.N.A.R.); a public lobby takes a join by its id without
``bEnableJoinById`` (Nomad Drive); PlayerDataStorage keeps each player's files in its own EOSR data folder (Species:
Unknown listed its files after joining, then never opened P2P); session invites travel over the mesh (Species: Unknown,
Redpoint EOS: the host invites the lobby member into the game session); each player's external account is its Epic
account, so an Epic account id maps to its ProductUserId (Just Die Already, Unreal Engine 4.25: the game resolved each
new mesh friend that way and crashed on a null ProductUserId); ``EOSR_MESH_FRIENDS=0`` keeps peers off the friends list;
a full trace is flushed before each callback.
Since ``splitdeck.8`` (28 December 2026) upstream covers the other earlier fixes: the join completes once the host's
lobby state has arrived, empty sanctions, the host hears a member's own attribute change, a kept lobby details handle
follows the lobby, a pending connection asks a returning peer again. Upstream keeps a silent peer 30 s; SplitDeck sets
``EOSR_PEER_TIMEOUT_SECONDS`` to 60 (an Unreal Engine game stops ticking for 13 s while it loads a level).

First verified: Shape of Dreams, Online-Fix edition with ``[EOSAuthWrapper]``. The
guest saw the host's lobby, joined it, and both started the same run; nine Epic editions had failed before."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import threading
from pathlib import Path

try:
    from . import file_overrides
except ImportError:  # loaded as a plain module by the runner
    import file_overrides

RELEASE = 'v0.1.0-alpha.2-splitdeck.8'
UPSTREAM_TAG = 'v0.1.0-alpha.2'
UPSTREAM = 'https://github.com/anishgoyal1108/EOS-Reimagined'
BUNDLED = Path(__file__).resolve().parent / 'vendor' / 'eos-reimagined'
DLL_SHA256 = 'f24270378f40b400cf0361b1d04a851afdfccc66e32198466b670c0fcc513240'
LIBRARY = 'EOSSDK-Win64-Shipping.dll'
OVERRIDE = 'EOSSDK-Win64-Shipping=n'
PEER_TIMEOUT_SECONDS = 60
_LOCK = threading.Lock()


def root(home: Path) -> Path:
    return Path(home) / '.local/share/splitdeck/eos-emulator' / RELEASE


def library(home: Path) -> Path:
    return root(home) / LIBRARY


def status(home: Path) -> dict:
    installed = library(home).is_file()
    return {'installed': installed, 'release': RELEASE, 'upstream': UPSTREAM, 'license': 'GPL-3.0',
            'path': str(library(home)) if installed else ''}


def parse(value):
    """``splitdeck_eos_paths``: the game's own ``EOSSDK-Win64-Shipping.dll`` files, relative to the game folder."""
    if value is None: return []
    if not isinstance(value, list) or len(value) > 4 or len(set(value)) != len(value):
        raise ValueError('Émulateur EOS : liste de quatre chemins distincts maximum attendue')
    for name in value:
        if not isinstance(name, str): raise ValueError('Émulateur EOS : chemin relatif attendu')
        file_overrides.parse({name: '__splitdeck_eos_source__'})
        if Path(name).name.casefold() != LIBRARY.casefold():
            raise ValueError(f'Émulateur EOS : {LIBRARY} attendu')
    return list(value)


def install(home: Path, source: Path | None = None) -> dict:
    if not _LOCK.acquire(blocking=False):
        return {'ok': False, 'error': 'Installation de l’émulateur EOS déjà en cours'}
    try:
        return _install(Path(home), Path(source) if source else BUNDLED)
    finally:
        _LOCK.release()


def _install(home: Path, source: Path) -> dict:
    """The bundled library, checked, then copied with its license and source notice into the data folder."""
    if library(home).is_file(): return {'ok': True, 'already': True, **status(home)}
    final = root(home)
    final.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.install-', dir=final.parent))
    try:
        dll = (source / LIBRARY).read_bytes()
        if hashlib.sha256(dll).hexdigest() != DLL_SHA256: raise ValueError(f'Empreinte inattendue pour {LIBRARY}')
        files = stage / 'files'
        files.mkdir()
        (files / LIBRARY).write_bytes(dll)
        for name in ('LICENSE', 'SOURCE.md', 'splitdeck-fork.patch'):
            if (source / name).is_file(): shutil.copyfile(source / name, files / name)
        (files / 'SOURCE.txt').write_text(f'EOS Reimagined {RELEASE}\n{UPSTREAM}\nGPL-3.0 — sources: {UPSTREAM} (tag '
                                          f'{UPSTREAM_TAG}) + splitdeck-fork.patch\n{LIBRARY} sha256 {DLL_SHA256}\n',
                                          encoding='utf-8')
        if final.exists(): shutil.rmtree(final)
        os.replace(files, final)
        return {'ok': True, **status(home)}
    except (OSError, ValueError) as error:
        return {'ok': False, 'error': f'Installation de l’émulateur EOS impossible : {str(error)[:160]}'}
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def mounts(game_root: Path, home: Path, paths) -> list[tuple[str, str]]:
    """(EOSR library, game library) read-only binds for one instance; never through a link."""
    source = library(home)
    if not source.is_file() or source.is_symlink():
        raise ValueError('Émulateur EOS non installé')
    result = []
    for relative in parse(paths):
        target = Path(game_root)
        for part in relative.split('/'):
            target = target / part
            if target.is_symlink(): raise ValueError('Émulateur EOS : lien symbolique interdit')
        if not target.is_file(): raise ValueError(f'Bibliothèque EOS absente du jeu : {relative}')
        result.append((str(source), str(target)))
    return result


def environment(env: dict, profile_name: str) -> dict:
    """Load the mounted library instead of Wine's built-in stub, and name the player on the EOSR mesh."""
    overrides = env.get('WINEDLLOVERRIDES', '')
    parts = [part for part in overrides.split(';') if part and not part.casefold().startswith('eossdk-win64-shipping=')]
    env['WINEDLLOVERRIDES'] = ';'.join([OVERRIDE, *parts])
    env.setdefault('EOSR_DISPLAY_NAME', (profile_name or 'Player')[:16])
    # Upstream drops a peer after 30 s of silence; an Unreal Engine game loading a level stops ticking the platform, so
    # the mesh with it, for 13 s and more (Just Die Already). A handler's own value wins.
    env.setdefault('EOSR_PEER_TIMEOUT_SECONDS', str(PEER_TIMEOUT_SECONDS))
    return env


def write_catalog(home: Path, games: list[dict]) -> Path | None:
    """``~/.local/share/splitdeck/eos-games.json``: the handlers qualified with EOS Reimagined, for GameDeck. It
    replaces « this edition needs Epic » by « two players on this console: possible with SplitDeck » only for those
    games (format agreed with GameDeck, 7 December 2026). Rewritten only when its content changes."""
    rows = sorted(({'handler': game.get('id', ''), 'name': game.get('name', ''),
                    'steam_appid': game.get('steam_appid'),
                    'exec': Path(str(game.get('exec') or '')).name}
                   for game in games if game.get('eos_paths') and not game.get('error')
                   and game.get('source') == 'splitdeck'), key=lambda row: row['handler'])
    target = Path(home) / '.local/share/splitdeck/eos-games.json'
    text = json.dumps({'version': 1, 'eos_reimagined': RELEASE, 'games': rows}, indent=2, ensure_ascii=False) + '\n'
    try:
        if target.is_file() and target.read_text(encoding='utf-8') == text: return target
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix('.tmp')
        temporary.write_text(text, encoding='utf-8')
        os.replace(temporary, target)
        return target
    except OSError:
        return None
