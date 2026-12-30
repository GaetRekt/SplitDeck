"""Which controller interfaces a Windows game can read, from its executables' import tables and strings.

Many older games, most RTS and 4X games among them (Supreme Commander 2, Battle Realms, Civilization), read no
controller at all: their menus and play only take the mouse and keyboard. A Windows game reads a controller through
XInput (``xinput1_1``..``xinput1_4``, ``xinput9_1_0``), Windows.Gaming.Input or GameInput, SDL, DirectInput
(``dinput8``, ``dinput``) or WinMM's joystick calls (``joyGetPosEx``). XInput is often loaded by name at run time
(``LoadLibrary("xinput1_4.dll")``: SDL, GLFW, most engines), so the strings of the files are read as well as their
import tables (and delay-load tables).

``support`` answers for one game: ``xinput`` (a controller is read the modern way), ``dinput`` (only DirectInput or the
WinMM joystick: an older controller path, which may or may not serve), ``none`` (no controller interface anywhere in the
game's executables and libraries) or ``unknown`` (a file could not be read). Only the executable's folder and its
``bin``/``binaries`` sub-folders are read, bounded in count and size; nothing is written or executed.

19/12/2026: ``unity_support`` and ``unreal_support`` answer for the engines that read controllers themselves, from the
game's own code, input settings and libraries (see below)."""
from __future__ import annotations

import mmap
import re
import struct
from pathlib import Path

SCAN_MAX = 64 * 1024 * 1024
SCAN_FILES = 32
XINPUT_IMPORT = re.compile(r'xinput(?:1_[1-4]|9_1_0|uap)\.dll|gameinput\.dll|sdl[23]\.dll')
DINPUT_IMPORT = re.compile(r'dinput8?\.dll')


def _spellings(*names: str) -> tuple[bytes, ...]:
    """The usual spellings of each name (lower, upper, as written), in ASCII and UTF-16LE. Literal searches: a
    case-insensitive regular expression took 9 s over a 60 MB executable, these take about one second."""
    out = []
    for name in names:
        for text in dict.fromkeys((name.lower(), name.upper(), name)):
            out += [text.encode(), text.encode('utf-16-le')]
    return tuple(dict.fromkeys(out))


# What a game names when it loads a controller interface at run time.
XINPUT_STRINGS = _spellings('XInput1_', 'XInput9_1_0', 'XInputUap', 'Windows.Gaming.Input', 'GameInput.dll')
DINPUT_STRINGS = _spellings('DInput8.dll', 'DINPUT8.dll', 'DInput.dll', 'DINPUT.dll', 'joyGetPosEx')


def imports(data) -> list[str]:
    """Lower-case names of the libraries a PE file imports, delay-loaded ones included ([] when not a PE file)."""
    try:
        if len(data) < 64 or data[:2] != b'MZ': return []
        offset = struct.unpack_from('<I', data, 60)[0]
        if data[offset:offset + 4] != b'PE\0\0': return []
        count, = struct.unpack_from('<H', data, offset + 6)
        optional_size, = struct.unpack_from('<H', data, offset + 20)
        optional = offset + 24
        magic, = struct.unpack_from('<H', data, optional)
        directories = optional + {0x10B: 96, 0x20B: 112}.get(magic, -1)
        if directories < optional: return []
        listed, = struct.unpack_from('<I', data, directories - 4)
        sections = []
        table = optional + optional_size
        for index in range(min(count, 96)):
            virtual_size, address, raw_size, raw = struct.unpack_from('<IIII', data, table + 40 * index + 8)
            sections.append((address, max(virtual_size, raw_size), raw))

        def position(rva: int):
            for address, size, raw in sections:
                if address <= rva < address + size: return raw + rva - address
            return None

        names = []
        for index, size, field in ((1, 20, 12), (13, 32, 4)):
            if listed <= index: continue
            rva, _ = struct.unpack_from('<II', data, directories + 8 * index)
            start = position(rva) if rva else None
            if start is None: continue
            for entry in range(256):
                row = data[start + entry * size:start + (entry + 1) * size]
                if len(row) < size or not any(row): break
                at = position(struct.unpack_from('<I', row, field)[0])
                if at is None: continue
                end = data.find(b'\0', at, at + 260)
                if end > at: names.append(bytes(data[at:end]).decode('ascii', 'replace').lower())
        return names
    except (struct.error, ValueError, IndexError):
        return []


# 19/12/2026 (P14): libraries whose name says they read controllers (SDL, SharpDX's and the .NET XInput wrappers),
# looked for among every library the scan considers, before its cut; and the names that often mark an input library,
# scanned first so that the cut leaves out others. GLFW and LWJGL stay to the scan of their strings (a Java game with
# LWJGL that reads no controller, Alchemist's Awakening, keeps its translation).
PAD_LIBRARY = re.compile(r'(?:sdl[23]|sharpdx\.xinput|xinputdotnetpure|xinputinterface(?:32|64)?)\.dll', re.I)
LIKELY_PAD = re.compile(r'input|pad|joy|controller|sdl|glfw', re.I)


def _files(exe_rel: str, files: list[str]) -> tuple[list[str], list[str]]:
    """(the executable, then the libraries in its folder and in its bin/binaries sub-folders, bounded; the libraries left
    out by the bound). 19/12/2026: those whose name suggests input come first."""
    folder = exe_rel.rsplit('/', 1)[0] + '/' if '/' in exe_rel else ''
    out = []
    for path in files:
        lower = path.casefold()
        if not lower.startswith(folder.casefold()) or not lower.endswith('.dll'): continue
        rest = lower[len(folder):]
        if '/' not in rest or re.fullmatch(r'(?:bin|binaries)[^/]*/(?:[^/]+/)?[^/]+', rest):
            out.append(path)
    out = [exe_rel, *sorted(out, key=lambda path: not LIKELY_PAD.search(Path(path).name))]
    return out[:SCAN_FILES], out[SCAN_FILES:]


def support(root, exe_rel: str, files: list[str]) -> dict:
    """``{'kind': 'xinput' | 'dinput' | 'none' | 'unknown', 'evidence': [...]}`` for one game folder."""
    root = Path(root)
    found = {'xinput': [], 'dinput': []}
    scanned, left_out = _files(exe_rel, files)
    # 19/12/2026 (P14): a library named for controllers, even one the bound leaves out.
    named = [Path(path).name for path in [*scanned, *left_out] if PAD_LIBRARY.fullmatch(Path(path).name)]
    if named: return {'kind': 'xinput', 'evidence': [f'{name} présent' for name in named[:3]]}
    # Libraries the bound left out may read a controller: without any found, the answer stays unknown, never « none ».
    unreadable = bool(left_out)
    for relative in scanned:
        name = Path(relative).name
        path = root / relative
        try:
            if path.is_symlink() or not path.is_file(): continue
            size = path.stat().st_size
            if size > SCAN_MAX: unreadable = True; continue
            if size == 0: continue
            with open(path, 'rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                for library in imports(data):
                    kind = 'xinput' if XINPUT_IMPORT.fullmatch(library) else 'dinput' if DINPUT_IMPORT.fullmatch(library) else ''
                    if kind: found[kind].append(f'{name} importe {library}')
                if found['xinput']: break
                for kind, needles in (('xinput', XINPUT_STRINGS), ('dinput', DINPUT_STRINGS)):
                    hit = next((needle for needle in needles if data.find(needle) >= 0), None)
                    if hit is not None:
                        text = hit.replace(b'\0', b'').decode('ascii', 'replace')
                        found[kind].append(f'{name} : « {text} »')
                        if kind == 'xinput': break
        except (OSError, ValueError):
            unreadable = True
        if found['xinput']: break
    if found['xinput']: return {'kind': 'xinput', 'evidence': found['xinput'][:3]}
    if found['dinput']: return {'kind': 'dinput', 'evidence': list(dict.fromkeys(found['dinput']))[:3]}
    return {'kind': 'unknown' if unreadable else 'none', 'evidence': []}


# ---- 19/12/2026 (P14): Unity and Unreal. Their engines read controllers themselves (UnityPlayer.dll; every Unreal
# executable imports XInput), so import tables say nothing; whether the game itself uses a controller is in its own code,
# its input settings and its input libraries. Field data of 19/12/2026: War Mongrels (Unreal 4) showed keyboard
# prompts and ignored the virtual pad although its store page claims full controller support, and its files show nothing
# either way; Over the Hill (Unity), 63 Days, Sugar Shack and Astro Colony (Unreal) read the pad natively. So the answer is
# « none » only on positive evidence that the game binds no controller; a store page's claims never enter it, and any
# doubt leaves the answer « engine » (the recipes unchanged).

# Unity input libraries that read controllers (Managed or Plugins): Rewired, InControl, the XInput wrappers, SDL.
UNITY_PAD_LIBRARY = re.compile(r'(?:rewired[^/]*|incontrol[^/]*|xinputdotnetpure|xinputinterface(?:32|64)?|'
                               r'sharpdx\.xinput|sdl[23])\.dll', re.I)
# Steam Input action manifests shipped with the game.
STEAM_INPUT_FILE = re.compile(r'(?:game_actions_\d+|steam_input_manifest)\.vdf', re.I)
# The game's own assemblies (Managed): everything but the engine, the framework and common libraries without input.
UNITY_NOT_GAME_CODE = re.compile(r'(?:unityengine|unity\.|system|mono\.|mscorlib|netstandard|microsoft\.|newtonsoft|'
                                 r'dotween|demigiant)', re.I)
# What game code names when it reads a controller (any of them is enough to leave the game alone).
UNITY_PAD_STRINGS = _spellings('Rewired', 'InControl', 'XInput', 'Gamepad', 'GamePad', 'Joystick', 'SteamInput',
                               'DualShock', 'DualSense')
# The legacy input API (Input.GetAxis, Input.GetButton): with joystick entries in the InputManager, it reads the pad.
UNITY_LEGACY_CALLS = (b'GetAxis', b'GetButton')
# Input System bindings to a controller, in its action assets or in generated code (JSON, UTF-16 in an assembly).
UNITY_BINDINGS = _spellings('<Gamepad>', '<Joystick>', '<XInputController>', '<DualShockGamepad>', '<SwitchProControllerHID>')
UNITY_ASSETS = re.compile(r'(?:globalgamemanagers(?:\.assets)?|resources\.assets|sharedassets\d+\.assets|level\d+|maindata)',
                          re.I)
UNITY_CODE_MAX = 128 * 1024 * 1024
UNITY_ASSETS_MAX = 256 * 1024 * 1024
UNITY_FILES = 96


def _unknown() -> dict:
    """The engine reads controllers; whether the game binds one is not known: the recipes stay as they are."""
    return {'kind': 'engine', 'evidence': []}


def _find(path: Path, needles: tuple[bytes, ...]) -> bytes | None:
    """The first of ``needles`` found in ``path`` (None when none; OSError when it is not a readable regular file)."""
    if path.is_symlink() or not path.is_file(): raise OSError(f'not a regular file: {path}')
    if path.stat().st_size == 0: return None
    with open(path, 'rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        return next((needle for needle in needles if data.find(needle) >= 0), None)


def _text(needle: bytes) -> str:
    return needle.replace(b'\0', b'').decode('ascii', 'replace')


def unity_support(root, exe_rel: str, files: list[str], backend: str) -> dict:
    """``{'kind': 'engine' | 'none', 'evidence': [...]}`` for a Unity game: « none » when a Mono build's code, input
    settings and libraries show no controller at all; « engine » otherwise (a controller found, or not known)."""
    root = Path(root)
    folder = exe_rel.rsplit('/', 1)[0] + '/' if '/' in exe_rel else ''
    data = folder + exe_rel.rsplit('/', 1)[-1].rsplit('.', 1)[0] + '_Data/'
    inside = [path for path in files if path.casefold().startswith(data.casefold())]
    names = [Path(path).name for path in inside]
    library = next((name for name in names if UNITY_PAD_LIBRARY.fullmatch(name)), '')
    if library: return {'kind': 'engine', 'evidence': [f'{library} présent']}
    manifest = next((name for name in names if STEAM_INPUT_FILE.fullmatch(name)), '')
    if manifest: return {'kind': 'engine', 'evidence': [f'{manifest} présent (Steam Input)']}
    # IL2CPP keeps every assembly's names in one metadata file, the engine's own joystick calls included: not separable.
    if backend != 'mono': return _unknown()
    managed = (data + 'Managed/').casefold()
    code = [path for path in inside if path.casefold().startswith(managed) and path.casefold().endswith('.dll')
            and '/' not in path[len(managed):] and not UNITY_NOT_GAME_CODE.match(Path(path).name)]
    if not any(Path(path).name.casefold() == 'assembly-csharp.dll' for path in code) or len(code) > UNITY_FILES:
        return _unknown()
    settings = next((path for path in inside if path[len(data):].casefold() in ('globalgamemanagers', 'maindata')), '')
    if not settings: return _unknown()
    # A compressed build (data.unity3d) or asset bundles (Addressables) hide their content from a plain search.
    if any(name.casefold() == 'data.unity3d' or name.casefold().endswith('.bundle') for name in names): return _unknown()
    input_system = any(name.casefold() == 'unity.inputsystem.dll' for name in names)
    try:
        total, legacy = 0, False
        for relative in code:
            path = root / relative
            total += path.stat().st_size
            if total > UNITY_CODE_MAX: return _unknown()
            hit = _find(path, UNITY_PAD_STRINGS + UNITY_BINDINGS)
            if hit: return {'kind': 'engine', 'evidence': [f'{Path(relative).name} : « {_text(hit)} »']}
            legacy = legacy or _find(path, UNITY_LEGACY_CALLS) is not None
        if legacy and _find(root / settings, _spellings('joystick')):
            # Input.GetAxis/GetButton read the pad through the InputManager's joystick entries (Unity's defaults have
            # them: « joystick button 0 » for Fire1, Jump, Submit…).
            return {'kind': 'engine', 'evidence': ['axes « joystick » de l’InputManager lus par le jeu']}
        if input_system:
            assets = [path for path in inside if '/' not in path[len(data):] and UNITY_ASSETS.fullmatch(Path(path).name)]
            if len(assets) > UNITY_FILES: return _unknown()
            total = 0
            for relative in assets:
                path = root / relative
                total += path.stat().st_size
                if total > UNITY_ASSETS_MAX: return _unknown()
                hit = _find(path, UNITY_BINDINGS)
                if hit: return {'kind': 'engine', 'evidence': [f'{Path(relative).name} : liaison « {_text(hit)} »']}
    except (OSError, ValueError):
        return _unknown()
    evidence = ['Unity : ni Rewired, ni InControl, ni XInput, ni Steam Input',
                'Input System sans liaison manette' if input_system else
                'InputManager sans axe « joystick »' if legacy else 'aucun axe Unity lu par le code du jeu']
    return {'kind': 'none', 'evidence': evidence}


# Unreal: the loose input settings, when the game ships them outside its .pak (Unreal 4/5 « +ActionMappings »,
# « +AxisMappings »; Unreal 3 « Bindings=(Name=…) »). Controller keys: Gamepad_* (4/5), XboxTypeS_* (3), joysticks.
UNREAL_INPUT = re.compile(r'(?:^|/)config/defaultinput\.ini$', re.I)
UNREAL_MAPPING = re.compile(r'^\s*[+.]?(?:ActionMappings|AxisMappings|Bindings)\s*=', re.I | re.M)
UNREAL_PAD_KEY = re.compile(r'Gamepad_|XboxTypeS_|Joystick|MotionController|Steam_?Controller', re.I)
UNREAL_INPUT_MAX = 512 * 1024


def unreal_support(root, exe_rel: str, files: list[str]) -> dict:
    """``{'kind': 'engine' | 'none', 'evidence': [...]}`` for an Unreal game: « none » only when its loose
    DefaultInput.ini binds keys and none of them is a controller's. Settings packed in the .pak are not read (no cheap
    way): the answer then stays unknown."""
    root = Path(root)
    found = [path for path in files if UNREAL_INPUT.search(path) and not path.casefold().startswith('engine/')]
    if not found: return _unknown()
    mappings = 0
    for relative in found[:4]:
        path = root / relative
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > UNREAL_INPUT_MAX: return _unknown()
            text = path.read_text(encoding='utf-8-sig', errors='replace')
        except OSError:
            return _unknown()
        # Enhanced Input keeps its mappings in assets, not in this file.
        if re.search(r'EnhancedInput', text, re.I): return _unknown()
        key = UNREAL_PAD_KEY.search(text)
        if key: return {'kind': 'engine', 'evidence': [f'{relative} : touche « {key.group(0)}… »']}
        mappings += len(UNREAL_MAPPING.findall(text))
    if mappings < 2: return _unknown()
    return {'kind': 'none', 'evidence': [f'Unreal : {mappings} commandes dans {found[0]}, aucune à la manette']}
