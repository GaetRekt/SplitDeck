"""Windows components SplitDeck itself installs in each player's own Proton prefix (handler
``splitdeck_prefix_components``), 12 December 2026. Two families: Microsoft DirectPlay, and (13 December 2026) Microsoft's
D3DX9 libraries, one per version (``d3dx9_24`` to ``d3dx9_42``).

Wine and GE-Proton can neither create nor join a DirectPlay session: their ``dpwsockx`` answers ``DPERR_UNSUPPORTED``
(Stronghold Crusader HD, GTA 2, DethKarz, Racer, System Shock 2, Jedi Knight). Every DirectPlay game qualified on the test machine
ran in two prefixes where Microsoft's DLLs had been put by hand (winetricks ``directplay``). This does the same thing,
once in each player's prefix: the DirectX redistributable of February 2010 is downloaded once (pinned fingerprint,
nothing bundled), the eight DirectPlay files of its ``dxnt.cab`` are extracted with 7-Zip (or cabextract) into
SplitDeck's data, then copied into the prefix's 32-bit system folder, set to native, and registered with ``regsvr32``,
as winetricks' ``load_directplay`` does.

D3DX9, 13/12/2026: Age of Empires III Complete (FitGirl, ``bin/age3y.exe``, 32-bit DirectX 9) rendered every 3D scene
black with DXVK and with WineD3D. Its executable imports ``d3dx9_25.dll`` and compiles HLSL text shaders at run time
(``D3DXCompileShader``, ``D3DXCreateEffectCompiler``, ``D3DXAssembleShader``), which Wine's builtin cannot (Wine bugs 27104,
24931); the repack ships no D3DX9 library. The same redistributable holds Microsoft's, one cabinet per version and
architecture (``Apr2005_d3dx9_25_x86.cab``…). Each version wanted is extracted once into SplitDeck's data (32 and 64 bits),
then copied into the player's prefix, but NOT set to native there: a player's prefix serves all their games, so the session
that needs it sets ``d3dx9_NN=n,b`` in its own ``WINEDLLOVERRIDES`` (plan.py), and other games keep Wine's builtin (Wine
loads the builtin first for a library of the system folder unless told otherwise). Unlike the ``@d3dx`` variant of the
automatic setup, which runs the game's own DXSETUP.exe when the edition ships one, this needs nothing from the game.

June 2010, 24/12/2026: Force of Nature 1.1.20 (SlimDX, ``ForceOfNatureDX11.exe``) stopped before its title on
« E5017: Unsupported assignment type for state VertexShader », then ``E_NOTIMPL`` from ``D3DCompiler``: Wine's
``d3dcompiler_43`` cannot compile its effects. ``d3dx9_43`` and ``d3dcompiler_43`` first shipped in the June 2010
redistributable, a second download handled the same way (``JUNE2010``). Microsoft re-signed that file after 2010: the copy on
its site and the archived one differ, their cabinets do not; the cabinets' own fingerprints are what is checked."""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

try:
    from . import tls
except ImportError:  # loaded as a plain module by the runner
    import tls

COMPONENTS = ('directplay',)
# 13/12/2026: the D3DX9 cabinets of the February 2010 redistributable, by version: their real names, listed from the
# pinned file (the dates' case varies). d3dx9_43 first shipped in June 2010: not in this redistributable, so not offered.
D3DX9_CABINETS = {24: 'Feb2005', 25: 'Apr2005', 26: 'Jun2005', 27: 'Aug2005', 28: 'Dec2005', 29: 'Feb2006', 30: 'Apr2006',
                  31: 'OCT2006', 32: 'DEC2006', 33: 'APR2007', 34: 'JUN2007', 35: 'AUG2007', 36: 'Nov2007', 37: 'Mar2008',
                  38: 'JUN2008', 39: 'Aug2008', 40: 'Nov2008', 41: 'Mar2009', 42: 'Aug2009'}
D3DX9 = tuple(f'd3dx9_{version}' for version in D3DX9_CABINETS)
# 24/12/2026: the libraries of the June 2010 redistributable, by name: their cabinet (without ``_x86.cab``/``_x64.cab``).
JUNE2010 = {'d3dx9_43': 'Jun2010_d3dx9_43', 'd3dcompiler_43': 'Jun2010_D3DCompiler_43'}
# Every library copied into the prefix and set to native by the session (plan.py), whichever redistributable holds it.
LIBRARIES = D3DX9 + tuple(JUNE2010)
ARCHES = ('x86', 'x64')
MAX = 6
# Microsoft's own link (gone since 2021) first, then the archive of that same link that winetricks uses; the fingerprint
# is the one winetricks pins, checked again on 12/12/2026 (109,072,752 bytes).
REDIST = 'directx_feb2010_redist.exe'
REDIST_URLS = (
    'https://download.microsoft.com/download/E/E/1/EE17FF74-6C45-4575-9CF4-7FC2597ACD18/directx_feb2010_redist.exe',
    'https://web.archive.org/web/20100205000000id_/https://download.microsoft.com/download/E/E/1/'
    'EE17FF74-6C45-4575-9CF4-7FC2597ACD18/directx_feb2010_redist.exe',
)
REDIST_SHA256 = 'f6d191e89a963d7cca34f169d30f49eab99c1ed3bb92da73ec43617caaa1e93f'
REDIST_MAX_BYTES = 128 << 20
# 24/12/2026: the June 2010 redistributable (100 MB). Two signed copies are known, the one on Microsoft's site
# (100,275,120 bytes) and the archived one (100,273,008 bytes); both hold the same cabinets, pinned below.
JUNE2010_REDIST = 'directx_Jun2010_redist.exe'
JUNE2010_URLS = (
    'https://download.microsoft.com/download/8/4/A/84A35BF1-DAFE-4AE8-82AF-AD2AE20B6B14/directx_Jun2010_redist.exe',
    'https://web.archive.org/web/2010id_/https://download.microsoft.com/download/8/4/A/'
    '84A35BF1-DAFE-4AE8-82AF-AD2AE20B6B14/directx_Jun2010_redist.exe',
)
JUNE2010_SHA256 = ('053f76dcbb28802e23341b6a787e3b0791c0fa5c8d4d011b1044172dbf89c73b',
                   '8c35296f330c0c4e431a7cf155013f3e4abec4a74efd68bb6bfcd76f08c46193')
JUNE2010_CABINETS_SHA256 = {
    'Jun2010_d3dx9_43_x86.cab': 'fcc6cf0966b4853d6fa3d32ab299cde5a9824feaecb0d4f34ea452fb9fd1c867',
    'Jun2010_d3dx9_43_x64.cab': '9b98a1269af7f3a0007bfdc73206a47a6ee158d34ba8a87009396c18186bb06a',
    'Jun2010_D3DCompiler_43_x86.cab': '417eebd5b19f45c67c94c2d2ba8b774c0fc6d958b896d7b1ac12cf5a0ea06e0e',
    'Jun2010_D3DCompiler_43_x64.cab': '213ad66ab9e469db1e6a49a646d082bfc3700db94172984e7e36801612af50c6',
}
CABINET = 'dxnt.cab'
DIRECTPLAY_FILES = ('dplaysvr.exe', 'dplayx.dll', 'dpmodemx.dll', 'dpnet.dll', 'dpnhpast.dll', 'dpnhupnp.dll',
                    'dpnsvr.exe', 'dpwsockx.dll')
DIRECTPLAY_REGISTER = ('dplayx.dll', 'dpnet.dll', 'dpnhpast.dll', 'dpnhupnp.dll')
FILE_MAX_BYTES = 8 << 20
# Bumped when what is put in a prefix changes: prefixes marked with an older revision get it again.
REVISION = 1
NO_EXTRACTOR = 'Composants Microsoft (DirectPlay, D3DX9) : 7z ou cabextract est nécessaire pour extraire le redistribuable DirectX (paquet p7zip ou cabextract)'
# dxnt.cab is 13 264 168 bytes: the DLL limit refused it once extracted.
CABINET_MAX_BYTES = 64 * 1024 * 1024
_LOCK = threading.Lock()
# The panel translates these (src/i18n.ts): a family name, not the versions.
BUSY = {'directplay': 'Installation de DirectPlay déjà en cours', 'd3dx9': 'Installation de D3DX9 déjà en cours'}
FAILED = {'directplay': 'Installation de DirectPlay impossible : ', 'd3dx9': 'Installation de D3DX9 impossible : '}


def parse(value) -> list[str]:
    if value in (None, []): return []
    if (not isinstance(value, list) or len(value) > MAX or any(item not in COMPONENTS + LIBRARIES for item in value)
            or len(set(value)) != len(value)):
        raise ValueError('splitdeck_prefix_components : liste parmi ' + ', '.join(COMPONENTS)
                         + f', {D3DX9[0]} à {D3DX9[-1]}, ' + ', '.join(JUNE2010) + ' attendue')
    return list(value)


def d3dx9_names(components) -> list[str]:
    """The DirectX libraries among a handler's components (D3DX9, and the June 2010 ones), copied and set to native."""
    return [name for name in components or [] if name in LIBRARIES]


def d3dx9_cabinet(name: str, arch: str) -> str:
    if name in JUNE2010: return f'{JUNE2010[name]}_{arch}.cab'
    return f'{D3DX9_CABINETS[int(name.rsplit("_", 1)[1])]}_{name}_{arch}.cab'


def _download(url_list, name: str, digests, stage: Path, opener) -> Path:
    """``name`` from the first of ``url_list`` whose content has one of ``digests``."""
    target, error = stage / name, None
    for url in url_list:
        digest, size = hashlib.sha256(), 0
        try:
            with opener(url, timeout=300) as response, open(target, 'wb') as out:
                while True:
                    chunk = response.read(1 << 16)
                    if not chunk: break
                    size += len(chunk)
                    _PROGRESS['bytes'] += len(chunk)
                    if size > REDIST_MAX_BYTES: raise ValueError('Téléchargement plus gros qu’annoncé')
                    digest.update(chunk)
                    out.write(chunk)
        except (OSError, ValueError) as failure:
            error = failure
            continue
        if digest.hexdigest() in digests: return target
        error = ValueError(f'Empreinte inattendue pour {name}')
    raise error or ValueError(f'{name} introuvable')


def _check_cabinets(folder: Path, cabinets):
    """The June 2010 cabinets against their pinned fingerprints."""
    for cabinet in cabinets:
        expected = JUNE2010_CABINETS_SHA256.get(cabinet)
        if expected is None: continue
        if hashlib.sha256((folder / cabinet).read_bytes()).hexdigest() != expected:
            raise ValueError(f'Empreinte inattendue pour {cabinet}')


def label(components) -> str:
    """What the logs and messages name: « DirectPlay Microsoft », « D3DX9 Microsoft (d3dx9_25) »."""
    parts = ['DirectPlay Microsoft'] if 'directplay' in (components or []) else []
    if d3dx9_names(components): parts.append(f"D3DX9 Microsoft ({', '.join(d3dx9_names(components))})")
    return ' et '.join(parts) or 'Composants Microsoft'


def _family(components) -> str:
    return 'directplay' if 'directplay' in components else 'd3dx9'


def root(home: Path) -> Path:
    """SplitDeck's cache of Microsoft components (named after the first one, kept for the installs already made)."""
    return Path(home) / '.local/share/splitdeck/directplay'


def files_dir(home: Path) -> Path:
    return root(home) / 'feb2010'


def d3dx9_dir(home: Path) -> Path:
    """``x86/d3dx9_NN.dll`` and ``x64/d3dx9_NN.dll``, each version extracted when a game first needs it."""
    return root(home) / 'feb2010-d3dx9'


def _regular(path: Path) -> bool:
    return path.is_file() and not path.is_symlink()


def missing(home: Path, components=('directplay',)) -> list[str]:
    """The components not yet in SplitDeck's cache."""
    out = []
    for name in components:
        if name == 'directplay':
            ready = all(_regular(files_dir(home) / file) for file in DIRECTPLAY_FILES)
        else:
            ready = all(_regular(d3dx9_dir(home) / arch / f'{name}.dll') for arch in ARCHES)
        if not ready: out.append(name)
    return out


def status(home: Path, components=('directplay',)) -> dict:
    lacking = missing(home, components)
    path = files_dir(home) if 'directplay' in components else d3dx9_dir(home)
    return {'installed': not lacking, 'path': str(path) if not lacking else '', 'missing': lacking}


def extractor() -> tuple[str, str]:
    """('7z', path) or ('cabextract', path); ('', '') when neither is installed."""
    for name in ('7z', '7za', '7zz'):
        found = shutil.which(name)
        if found: return '7z', found
    found = shutil.which('cabextract')
    return ('cabextract', found) if found else ('', '')


def _extract(tool: tuple[str, str], archive: Path, out: Path, names: tuple[str, ...], limit: int = 0):
    """``names`` from ``archive`` into ``out``; every file of it when ``names`` is empty (a D3DX9 cabinet: one library,
    whose name's case the caller does not rely on)."""
    out.mkdir(parents=True, exist_ok=True)
    kind, path = tool
    if kind == '7z':
        runs = [[path, 'e', '-y', '-bd', f'-o{out}', str(archive), *names]]
    elif not names:
        runs = [[path, '-q', '-L', '-d', str(out), str(archive)]]
    else:
        runs = [[path, '-q', '-L', '-d', str(out), '-F', name, str(archive)] for name in names]
    for command in runs:
        # 7-Zip returns 1 for a warning (« There are data after the end of archive » on dxnt.cab).
        result = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=180)
        if result.returncode not in (0, 1):
            # 25/12/2026: the extractor's own last line (damaged archive, disk full), not only its exit code.
            said = [line.strip() for line in result.stderr.decode('utf-8', 'replace').splitlines() if line.strip()]
            raise ValueError(f'extraction de {archive.name} en échec ({result.returncode})'
                             + (f' : {said[-1][:120]}' if said else ''))
    for name in names:
        target = out / name
        if target.is_symlink() or not target.is_file() or not 0 < target.stat().st_size <= (limit or FILE_MAX_BYTES):
            raise ValueError(f'{name} absent de {archive.name}')


# 25/12/2026: the backend starts ``install`` in a thread and used to drop its result, so an offline
# console, a missing archive or a missing extractor answered « downloading » at every try. The last run is kept here:
# ``state`` idle, running, done or failed; ``bytes`` received so far; ``error`` of a failed run, reported once.
_PROGRESS = {'state': 'idle', 'bytes': 0, 'error': '', 'components': [], 'reported': True}


def progress() -> dict:
    return dict(_PROGRESS, components=list(_PROGRESS['components']))


def failure_to_report(components) -> str:
    """The error of the last run for these components, once: the next try downloads again."""
    if _PROGRESS['state'] != 'failed' or _PROGRESS['reported']: return ''
    if not set(components) & set(_PROGRESS['components']): return ''
    _PROGRESS['reported'] = True
    return _PROGRESS['error']


def install(home: Path, opener=None, tool: tuple[str, str] | None = None, components=('directplay',)) -> dict:
    """The components missing from SplitDeck's cache, from one download of the redistributable."""
    components = tuple(components or ('directplay',))
    if not _LOCK.acquire(blocking=False):
        return {'ok': False, 'error': BUSY[_family(components)]}
    try:
        _PROGRESS.update(state='running', bytes=0, error='', components=list(components), reported=True)
        try:
            result = _install(Path(home), opener, tool, components)
        except Exception as error:  # noqa: BLE001 - kept for the next try, never lost in the thread
            result = {'ok': False, 'error': FAILED[_family(components)] + str(error)[:160]}
        if result.get('ok'): _PROGRESS.update(state='done', error='')
        else: _PROGRESS.update(state='failed', error=str(result.get('error') or ''), reported=False)
        return result
    finally:
        _LOCK.release()


def _install(home: Path, opener=None, tool: tuple[str, str] | None = None, components=('directplay',)) -> dict:
    lacking = missing(home, components)
    if not lacking: return {'ok': True, 'already': True, **status(home, components)}
    tool = tool or extractor()
    if not tool[0]: return {'ok': False, 'error': NO_EXTRACTOR}
    opener = opener or tls.urlopen
    final = files_dir(home)
    final.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.install-', dir=final.parent))
    try:
        versions = d3dx9_names(lacking)
        february = [name for name in versions if name not in JUNE2010]
        june = [name for name in versions if name in JUNE2010]
        if 'directplay' in lacking or february:
            redist = _download(REDIST_URLS, REDIST, (REDIST_SHA256,), stage, opener)
            cabinets = ((CABINET,) if 'directplay' in lacking else ()) + tuple(
                d3dx9_cabinet(name, arch) for name in february for arch in ARCHES)
            _extract(tool, redist, stage / 'cab', cabinets, CABINET_MAX_BYTES)
            redist.unlink()
        if june:
            redist = _download(JUNE2010_URLS, JUNE2010_REDIST, JUNE2010_SHA256, stage, opener)
            cabinets = tuple(d3dx9_cabinet(name, arch) for name in june for arch in ARCHES)
            _extract(tool, redist, stage / 'cab', cabinets, CABINET_MAX_BYTES)
            _check_cabinets(stage / 'cab', cabinets)
            redist.unlink()
        if 'directplay' in lacking:
            files = stage / 'files'
            _extract(tool, stage / 'cab' / CABINET, files, DIRECTPLAY_FILES)
            for entry in list(files.iterdir()):
                if entry.name not in DIRECTPLAY_FILES: entry.unlink()
            (files / 'SOURCE.txt').write_text(f'Microsoft DirectX redistributable, February 2010 ({REDIST})\n{REDIST_URLS[0]}\n'
                                              f'sha256 {REDIST_SHA256}\nfiles from {CABINET}: {" ".join(DIRECTPLAY_FILES)}\n',
                                              encoding='utf-8')
            if final.exists(): shutil.rmtree(final)
            os.replace(files, final)
        if versions: _install_d3dx9(tool, stage, d3dx9_dir(home), versions)
        return {'ok': True, **status(home, components)}
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        return {'ok': False, 'error': FAILED[_family(lacking)] + str(error)[:160]}
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def _install_d3dx9(tool: tuple[str, str], stage: Path, target: Path, versions: list[str]):
    """Each version's library out of its two cabinets (already extracted into ``stage/cab``), into ``target/<arch>``.
    Every library is checked before any is put in place; each one replaces its file atomically."""
    ready = []
    for name in versions:
        for arch in ARCHES:
            out = stage / 'd3dx9' / name / arch
            _extract(tool, stage / 'cab' / d3dx9_cabinet(name, arch), out, ())
            found = [entry for entry in out.iterdir() if entry.name.casefold() == f'{name}.dll']
            if (len(found) != 1 or found[0].is_symlink() or not found[0].is_file()
                    or not 0 < found[0].stat().st_size <= FILE_MAX_BYTES):
                raise ValueError(f'{name}.dll absent de {d3dx9_cabinet(name, arch)}')
            ready.append((found[0], target / arch / f'{name}.dll'))
    for origin, destination in ready:
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(f'.{destination.name}.splitdeck')
        shutil.copyfile(origin, temporary)
        os.replace(temporary, destination)
    (target / 'SOURCE.txt').write_text(
        f'Microsoft DirectX redistributable, February 2010 ({REDIST})\n{REDIST_URLS[0]}\nsha256 {REDIST_SHA256}\n'
        f'Microsoft DirectX redistributable, June 2010 ({JUNE2010_REDIST})\n{JUNE2010_URLS[0]}\n'
        + ''.join(f'{arch}/{entry.name} from {d3dx9_cabinet(entry.stem, arch)}\n' for arch in ARCHES
                  for entry in sorted((target / arch).glob('*.dll')) if entry.stem in LIBRARIES), encoding='utf-8')


def marker_name(components: list[str]) -> str:
    """In the prefix folder (``STEAM_COMPAT_DATA_PATH``): a prefix for another Proton gets the components again."""
    return f".splitdeck-components-{'-'.join(sorted(components))}-r{REVISION}"


def system_dir(pfx: Path) -> Path:
    """Where 32-bit DLLs go: ``syswow64`` in a 64-bit prefix, ``system32`` in a 32-bit one."""
    windows = Path(pfx) / 'drive_c/windows'
    return windows / 'syswow64' if (windows / 'syswow64').is_dir() else windows / 'system32'


def windows_dir(pfx: Path) -> str:
    return 'syswow64' if (Path(pfx) / 'drive_c/windows/syswow64').is_dir() else 'system32'


def placements(pfx: Path, source: Path, components=('directplay',), d3dx9_source: Path | str | None = None) -> list:
    """``(file in the cache, file in the prefix)`` for each component: DirectPlay and the 32-bit D3DX9 libraries in the
    32-bit system folder; in a 64-bit prefix, the 64-bit D3DX9 library in ``system32`` too."""
    pfx, out = Path(pfx), []
    if 'directplay' in components:
        out += [(Path(source) / name, system_dir(pfx) / name) for name in DIRECTPLAY_FILES]
    versions = d3dx9_names(components)
    if versions:
        if d3dx9_source is None: raise ValueError('Cache D3DX9 non indiqué')
        wow64 = windows_dir(pfx) == 'syswow64'
        for name in versions:
            out.append((Path(d3dx9_source) / 'x86' / f'{name}.dll', system_dir(pfx) / f'{name}.dll'))
            if wow64: out.append((Path(d3dx9_source) / 'x64' / f'{name}.dll', pfx / 'drive_c/windows/system32' / f'{name}.dll'))
    return out


def in_place(pfx: Path, source: Path, components=('directplay',), d3dx9_source: Path | str | None = None) -> bool:
    """Every file there as a regular file of the same size: Proton links its builtin DLLs into the prefix, and a Proton
    update may link them again."""
    try:
        return all(target.is_file() and not target.is_symlink() and target.stat().st_size == origin.stat().st_size
                   for origin, target in placements(pfx, source, components, d3dx9_source))
    except (OSError, ValueError):
        return False


def copy_files(pfx: Path, source: Path, components=('directplay',), d3dx9_source: Path | str | None = None) -> int:
    """The DLLs into the prefix. An existing entry is removed first, never written through: it is often a link to a file
    of the Proton installation itself."""
    rows = placements(pfx, source, components, d3dx9_source)
    for folder in {target.parent for _, target in rows}:
        if folder.is_symlink() or not folder.is_dir(): raise ValueError('Dossier système du préfixe introuvable')
    count = 0
    for origin, destination in rows:
        name, target = destination.name, destination.parent
        if origin.is_symlink() or not origin.is_file(): raise ValueError(f'{name} absent du cache des composants')
        temporary = target / f'.{name}.splitdeck'
        temporary.unlink(missing_ok=True)
        shutil.copyfile(origin, temporary)
        if destination.is_symlink() or destination.exists():
            if destination.is_dir() and not destination.is_symlink(): raise ValueError(f'{name} : dossier inattendu')
            destination.unlink()
        os.replace(temporary, destination)
        count += 1
    return count


def overrides_reg() -> str:
    """Native first for the eight files, as ``w_override_dlls native`` writes them."""
    names = ['dplaysvr.exe', 'dplayx', 'dpmodemx', 'dpnet', 'dpnhpast', 'dpnhupnp', 'dpnsvr.exe', 'dpwsockx']
    return 'REGEDIT4\r\n\r\n[HKEY_CURRENT_USER\\Software\\Wine\\DllOverrides]\r\n' + ''.join(
        f'"{name}"="native"\r\n' for name in names) + '\r\n'


REG_FILE = 'windows/temp/splitdeck-directplay.reg'


def commands(proton: str, base: list[str]) -> dict:
    """The Proton runs, in the player's sandbox: create the prefix, import the overrides, register the four libraries.
    ``regsvr32`` is the 32-bit one when the prefix has ``syswow64`` (chosen at run time by ``register_commands``)."""
    run = ['python3', str(Path(proton) / 'proton'), 'run']
    return {'boot': base + run + ['wineboot', '-u'],
            'regedit': base + run + ['regedit', '/S', 'C:\\' + REG_FILE.replace('/', '\\')],
            'register': base + run}


def register_commands(row_commands: dict, pfx: Path) -> list[list[str]]:
    regsvr32 = f'C:\\windows\\{windows_dir(pfx)}\\regsvr32.exe'
    return [row_commands['register'] + [regsvr32, '/s', name] for name in DIRECTPLAY_REGISTER]
