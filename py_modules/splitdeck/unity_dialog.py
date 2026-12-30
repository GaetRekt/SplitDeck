"""Unity's « Display Resolution Dialog », answered inside each player's Wine prefix.

Unity players from 4.x to 2019.2 built with « Display Resolution Dialog: Enabled » open a Windows dialog before the game,
« <Product> Configuration » (Graphics and Input tabs, resolution, a « Windowed » box, buttons « Play! » and « Quit »), and
wait for a click. Such builds ship its banner as ``<Game>_Data/ScreenSelector.bmp`` (``.png`` from Unity 5). Unity has no
argument that skips it: ``-show-screen-selector`` only forces it, and ``-screen-width``, ``-screen-height`` and
``-screen-fullscreen`` did not stop it either (TerraTech, Online-Fix 1.5.1, Unity 2018.4). What
the dialog saves under ``HKCU\\Software\\<Company>\\<Product>`` only sets its defaults.

The dialog is answered from the Windows side, in Win32 messages, with nothing typed through X11. The swap from the
dialog to the game's window made gamescope 3.16.20 abort (upstream #2391): the automatic setup pairs this key with
splitdeck_keep_window. ``program()`` builds a small 64-bit Windows
program, written here as bytes so that nothing has to be compiled. Started by Proton in place of the game
(``proton run unity-dialog.exe Z:\\…\\Game.exe <arguments>``), it:

1. starts the rest of its command line (the game and its arguments) with ``CreateProcessW``, in the same folder, with
   the same environment;
2. every half second, looks for a visible top-level dialog (class ``#32770``) owning a « Play! » button, waits one more
   second the first time, ticks « Windowed » (in the dialog or in the pages of its tab control) if it is not ticked
   (``BM_CLICK``), then sends the dialog the
   « Play! » command (``WM_COMMAND``, as the button's own click does); at most four times, and only for 300 s;
3. then waits for the game and returns its exit code.

Only this player's prefix is searched (one wineserver per prefix); no window is created, no key is sent.

The same program also answers other launch dialogs (``splitdeck_launch_dialog``, ``program(spec)``): a renderer or
resolution picker that waits for « OK » before the game, such as Total War: SHOGUN 2's « DirectX 9 / DirectX11 » choice
(Warscape engine, 9 December 2026). Then a visible top-level ``#32770`` of the prefix is answered only when it has no
edit field (``Edit`` child) and, unless the handler names the button, when it is a choice: at least one radio button or
combo box, at most two push buttons, and the button pressed is IDOK, else the default push button, never IDCANCEL. A
message box (a text and buttons) is never a choice, so error boxes are left alone. An optional title substring
(case-insensitive) narrows the search further. Nothing is ticked: the choice preselected by the game is kept.

``choice_dialog()`` finds such a dialog among an executable's own resources (RT_DIALOG), for the automatic setup."""
from __future__ import annotations

import hashlib
import json
import os
import struct
import tempfile
from pathlib import Path

BANNERS = ('screenselector.bmp', 'screenselector.png')
FILE_NAME = 'unity-dialog.exe'
LAUNCH_FILE_NAME = 'launch-dialog.exe'
ROUNDS = 600          # half-second rounds: 300 s for the dialog to appear (a new prefix takes up to 3 min)
CLICKS = 4           # « Play! » sent at most four times, two seconds apart
IMAGE_BASE = 0x140000000
SECTION_RVA = 0x1000
FILE_ALIGN = 0x200
IMPORTS = (('KERNEL32.dll', ('GetCommandLineW', 'CreateProcessW', 'WaitForSingleObject', 'GetExitCodeProcess',
                             'ExitProcess')),
           ('USER32.dll', ('FindWindowExW', 'IsWindowVisible', 'GetDlgCtrlID', 'SendMessageTimeoutW')))
LAUNCH_USER32 = ('FindWindowExW', 'IsWindowVisible', 'GetDlgCtrlID', 'SendMessageTimeoutW', 'GetWindowLongW')
BUTTON_MAX, TITLE_MAX = 64, 120

# Win32 values used by the program.
WM_COMMAND, BM_GETCHECK, BM_CLICK = 0x111, 0xF0, 0xF5
GWL_STYLE, IDOK, IDCANCEL = -16, 1, 2
BS_DEFPUSHBUTTON, BS_RADIOBUTTON, BS_AUTORADIOBUTTON, BS_TYPEMASK = 1, 4, 9, 0x0F
TITLE_BUFFER = 256    # characters of the dialog's title read for ``title``
SMTO_ABORTIFHUNG, SEND_TIMEOUT = 2, 2000
WAIT_TIMEOUT, INFINITE = 0x102, 0xFFFFFFFF
STARTUPINFOW_SIZE, PROCESS_INFORMATION_SIZE = 104, 24

RAX, RCX, RDX, RBX, RSP, RBP, RSI, RDI, R8, R9, R10, R11, R12, R13, R14, R15 = range(16)


def banner(files: list[str], exe_rel: str) -> str:
    """The dialog's banner next to the executable (``<exe folder>/<stem>_Data/ScreenSelector.bmp|png``), relative
    path as listed in ``files``, or ''."""
    folder = str(Path(exe_rel).parent)
    prefix = '' if folder == '.' else folder + '/'
    data = f'{prefix}{Path(exe_rel).stem}_Data/'.casefold()
    for path in files:
        lower = path.casefold()
        if lower.startswith(data) and lower[len(data):] in BANNERS: return path
    return ''


def dos_path(path) -> str:
    """The Windows name of an absolute Linux path through Proton's ``Z:`` drive (``/``)."""
    text = str(path)
    if not text.startswith('/'): raise ValueError('Chemin absolu attendu')
    return 'Z:' + text.replace('/', '\\')


class _Asm:
    """Just the x86-64 instructions the program needs. Every 32-bit displacement ends its instruction, so that
    RIP-relative addresses and jumps are both « target - end of field »."""

    def __init__(self):
        self.code = bytearray()
        self.labels: dict[str, int] = {}
        self.fixups: list[tuple[int, str]] = []

    def label(self, name: str):
        if name in self.labels: raise ValueError(f'label {name} defined twice')
        self.labels[name] = len(self.code)

    def emit(self, *parts):
        for part in parts: self.code += bytes(part) if isinstance(part, (bytes, bytearray, list)) else bytes([part])

    def rel32(self, name: str):
        self.fixups.append((len(self.code), name))
        self.code += b'\0\0\0\0'

    @staticmethod
    def _rex(w: bool, reg: int = 0, base: int = 0) -> list:
        value = 0x40 | (8 if w else 0) | (4 if reg >= 8 else 0) | (1 if base >= 8 else 0)
        return [value] if value != 0x40 else []

    # register to register
    def mov(self, dst: int, src: int):                       # mov dst64, src64
        self.emit(self._rex(True, src, dst), 0x89, 0xC0 | (src & 7) << 3 | (dst & 7))

    def mov32(self, dst: int, src: int):                     # mov dst32, src32
        self.emit(self._rex(False, src, dst), 0x89, 0xC0 | (src & 7) << 3 | (dst & 7))

    def cmp(self, left: int, right: int):                   # cmp left64, right64
        self.emit(self._rex(True, right, left), 0x39, 0xC0 | (right & 7) << 3 | (left & 7))

    def zero(self, reg: int):                                # xor reg32, reg32
        self.emit(self._rex(False, reg, reg), 0x31, 0xC0 | (reg & 7) << 3 | (reg & 7))

    def test(self, reg: int, wide: bool = True):             # test reg, reg
        self.emit(self._rex(wide, reg, reg), 0x85, 0xC0 | (reg & 7) << 3 | (reg & 7))

    def imm32(self, reg: int, value: int):                   # mov reg32, imm32 (zero-extended)
        self.emit(self._rex(False, 0, reg), 0xB8 | (reg & 7), struct.pack('<I', value & 0xFFFFFFFF))

    def cmp_eax(self, value: int):                           # cmp eax, imm
        if -128 <= value < 128: self.emit(0x83, 0xF8, value & 0xFF)
        else: self.emit(0x3D, struct.pack('<I', value))

    def and_eax(self, value: int):                           # and eax, imm8
        self.emit(0x83, 0xE0, value & 0xFF)

    def cmp8(self, reg: int, value: int):                    # cmp reg32, imm8
        self.emit(self._rex(False, 0, reg), 0x83, 0xF8 | (reg & 7), value & 0xFF)

    def add8(self, reg: int, value: int):                    # add reg64, imm8
        self.emit(self._rex(True, 0, reg), 0x83, 0xC0 | (reg & 7), value & 0xFF)

    def inc(self, reg: int):                                 # inc reg32
        self.emit(self._rex(False, 0, reg), 0xFF, 0xC0 | (reg & 7))

    def dec(self, reg: int):                                 # dec reg32
        self.emit(self._rex(False, 0, reg), 0xFF, 0xC8 | (reg & 7))

    def load_word(self, base: int):                          # movzx eax, word [base] (base: rsi or rdi)
        if base not in (RSI, RDI): raise ValueError('base register')
        self.emit(0x0F, 0xB7, base)

    # memory through RIP
    def lea(self, reg: int, name: str):                      # lea reg64, [rip + name]
        self.emit(self._rex(True, reg), 0x8D, 0x05 | (reg & 7) << 3)
        self.rel32(name)

    def load(self, reg: int, name: str, wide: bool = True):  # mov reg, [rip + name]
        self.emit(self._rex(wide, reg), 0x8B, 0x05 | (reg & 7) << 3)
        self.rel32(name)

    def store(self, name: str, reg: int):                    # mov [rip + name], reg64
        self.emit(self._rex(True, reg), 0x89, 0x05 | (reg & 7) << 3)
        self.rel32(name)

    def call(self, name: str):                               # call [rip + import]
        self.emit(0xFF, 0x15)
        self.rel32('iat:' + name)

    # stack arguments of the Windows x64 convention
    def arg(self, offset: int, value: int):                  # mov qword [rsp + offset], imm32
        self.emit(0x48, 0xC7, 0x44, 0x24, offset, struct.pack('<i', value))

    def arg_reg(self, offset: int, reg: int):                # mov [rsp + offset], reg64
        self.emit(self._rex(True, reg), 0x89, 0x44 | (reg & 7) << 3, 0x24, offset)

    # flow
    def jump(self, name: str, condition: str = ''):
        if not condition:
            self.emit(0xE9)
        else:
            self.emit(0x0F, {'e': 0x84, 'ne': 0x85, 'b': 0x82, 'a': 0x87}[condition])
        self.rel32(name)


def _code(asm: _Asm, spec: dict | None = None):
    """The program; ``spec`` None answers Unity's dialog, else a launch dialog (``{'button', 'title'}``)."""
    a = asm
    a.label('start')
    a.emit(0x48, 0x83, 0xEC, 0x68)                     # sub rsp, 0x68: shadow space and six stack arguments, aligned
    # The game's command line: this program's own command line without its first word.
    a.call('GetCommandLineW')
    a.mov(RSI, RAX)
    a.label('blank0')
    a.load_word(RSI); a.cmp_eax(0x20); a.jump('blank0_next', 'e'); a.cmp_eax(0x09); a.jump('first', 'ne')
    a.label('blank0_next')
    a.add8(RSI, 2); a.jump('blank0')
    a.label('first')
    a.cmp_eax(0x22); a.jump('plain', 'ne')
    a.add8(RSI, 2)
    a.label('quoted')
    a.load_word(RSI); a.test(RAX, False); a.jump('rest', 'e'); a.add8(RSI, 2); a.cmp_eax(0x22); a.jump('quoted', 'ne')
    a.jump('blank1')
    a.label('plain')
    a.load_word(RSI); a.test(RAX, False); a.jump('rest', 'e')
    a.cmp_eax(0x20); a.jump('blank1', 'e'); a.cmp_eax(0x09); a.jump('blank1', 'e')
    a.add8(RSI, 2); a.jump('plain')
    a.label('blank1')
    a.load_word(RSI); a.cmp_eax(0x20); a.jump('blank1_next', 'e'); a.cmp_eax(0x09); a.jump('rest', 'ne')
    a.label('blank1_next')
    a.add8(RSI, 2); a.jump('blank1')
    a.label('rest')
    a.load_word(RSI); a.test(RAX, False); a.jump('create', 'ne')
    a.imm32(RCX, 2); a.call('ExitProcess')            # nothing to start
    # CreateProcessW(NULL, command line, NULL, NULL, FALSE, 0, NULL, NULL, &startup, &process)
    a.label('create')
    a.zero(RCX); a.mov(RDX, RSI); a.zero(R8); a.zero(R9)
    a.arg(0x20, 0); a.arg(0x28, 0); a.arg(0x30, 0); a.arg(0x38, 0)
    a.lea(RAX, 'startup'); a.arg_reg(0x40, RAX)
    a.lea(RAX, 'process'); a.arg_reg(0x48, RAX)
    a.call('CreateProcessW')
    a.test(RAX, False); a.jump('started', 'ne')
    a.imm32(RCX, 3); a.call('ExitProcess')            # the game could not start
    a.label('started')
    a.load(R12, 'process')                            # hProcess
    a.imm32(R14, ROUNDS)
    a.zero(R13)                                       # « Play! » commands sent
    a.zero(RBP)                                       # the dialog was seen once
    a.label('round')
    a.zero(RBX)
    a.label('next_dialog')
    # FindWindowExW(NULL, previous, L"#32770", NULL): the next top-level dialog
    a.zero(RCX); a.mov(RDX, RBX); a.lea(R8, 'dialog_class'); a.zero(R9)
    a.call('FindWindowExW')
    a.test(RAX); a.jump('none', 'e')
    a.mov(RBX, RAX)
    if spec is None:
        # FindWindowExW(dialog, NULL, L"Button", L"Play!")
        a.mov(RCX, RBX); a.zero(RDX); a.lea(R8, 'button_class'); a.lea(R9, 'play_text')
        a.call('FindWindowExW')
        a.test(RAX); a.jump('next_dialog', 'e')
        a.mov(RDI, RAX)
        a.mov(RCX, RBX); a.call('IsWindowVisible')
        a.test(RAX, False); a.jump('next_dialog', 'e')
    else:
        _launch_dialog(a, spec)
    a.test(RBP, False); a.jump('found', 'ne')
    a.imm32(RBP, 1)                                   # first sight: one more second for the dialog to settle
    a.mov(RCX, R12); a.imm32(RDX, 1000); a.call('WaitForSingleObject')
    a.cmp_eax(WAIT_TIMEOUT); a.jump('ended', 'ne')
    a.jump('round')
    a.label('found')
    if spec is None: _windowed(a)
    a.label('play')
    # SendMessageTimeoutW(dialog, WM_COMMAND, MAKEWPARAM(id of the button, BN_CLICKED), button, ...)
    a.mov(RCX, RDI); a.call('GetDlgCtrlID')
    a.mov32(R8, RAX)
    a.mov(RCX, RBX); a.imm32(RDX, WM_COMMAND); a.mov(R9, RDI)
    a.arg(0x20, SMTO_ABORTIFHUNG); a.arg(0x28, SEND_TIMEOUT); a.lea(RAX, 'result'); a.arg_reg(0x30, RAX)
    a.call('SendMessageTimeoutW')
    a.inc(R13)
    a.mov(RCX, R12); a.imm32(RDX, 2000); a.call('WaitForSingleObject')
    a.cmp_eax(WAIT_TIMEOUT); a.jump('ended', 'ne')
    a.cmp8(R13, CLICKS); a.jump('round', 'b')
    a.jump('wait')                                    # four commands: the dialog is left to the players
    a.label('none')
    a.test(R13, False); a.jump('wait', 'ne')          # answered and gone
    a.mov(RCX, R12); a.imm32(RDX, 500); a.call('WaitForSingleObject')
    a.cmp_eax(WAIT_TIMEOUT); a.jump('ended', 'ne')
    a.dec(R14); a.jump('round', 'ne')
    a.label('wait')
    a.mov(RCX, R12); a.imm32(RDX, INFINITE); a.call('WaitForSingleObject')
    a.label('ended')
    a.mov(RCX, R12); a.lea(RDX, 'exit_code'); a.call('GetExitCodeProcess')
    a.load(RCX, 'exit_code', wide=False); a.call('ExitProcess')


def _launch_dialog(a: _Asm, spec: dict):
    """A launch dialog (``spec``): RBX is a top-level dialog; leaves its button in RDI, or goes on to the next dialog.
    Visible, title containing ``spec['title']`` if any, no edit field; then the button named ``spec['button']``, or,
    without a name, a choice: a combo box or a radio button, at most two push buttons, IDOK else the default one."""
    a.mov(RCX, RBX); a.call('IsWindowVisible')
    a.test(RAX, False); a.jump('next_dialog', 'e')
    if spec.get('title'):
        # GetWindowTextW(dialog, buffer, 256), then StrStrIW(buffer, title): case-insensitive substring
        a.mov(RCX, RBX); a.lea(RDX, 'title_buffer'); a.imm32(R8, TITLE_BUFFER); a.call('GetWindowTextW')
        a.lea(RCX, 'title_buffer'); a.lea(RDX, 'title_text'); a.call('StrStrIW')
        a.test(RAX); a.jump('next_dialog', 'e')
    # FindWindowExW(dialog, NULL, L"Edit", NULL): a dialog that asks for text is never answered
    a.mov(RCX, RBX); a.zero(RDX); a.lea(R8, 'edit_class'); a.zero(R9)
    a.call('FindWindowExW')
    a.test(RAX); a.jump('next_dialog', 'ne')
    if spec.get('button'):
        a.mov(RCX, RBX); a.zero(RDX); a.lea(R8, 'button_class'); a.lea(R9, 'button_text')
        a.call('FindWindowExW')
        a.test(RAX); a.jump('next_dialog', 'e')
        a.mov(RDI, RAX)
        return
    a.mov(RCX, RBX); a.zero(RDX); a.lea(R8, 'combo_class'); a.zero(R9)
    a.call('FindWindowExW')
    a.store('choice', RAX)                            # a combo box: a choice
    a.zero(RAX); a.store('default_button', RAX)
    a.zero(RDI); a.zero(R15); a.zero(RSI)             # RDI: IDOK, R15: push buttons, RSI: the current button
    a.label('next_button')
    a.mov(RCX, RBX); a.mov(RDX, RSI); a.lea(R8, 'button_class'); a.zero(R9)
    a.call('FindWindowExW')
    a.test(RAX); a.jump('buttons_done', 'e')
    a.mov(RSI, RAX)
    a.mov(RCX, RSI); a.imm32(RDX, GWL_STYLE); a.call('GetWindowLongW')
    a.and_eax(BS_TYPEMASK)
    a.cmp_eax(BS_RADIOBUTTON); a.jump('radio', 'e')
    a.cmp_eax(BS_AUTORADIOBUTTON); a.jump('radio', 'e')
    a.cmp_eax(BS_DEFPUSHBUTTON); a.jump('next_button', 'a')   # check boxes, group boxes, owner-drawn: not counted
    a.inc(R15)
    a.cmp_eax(BS_DEFPUSHBUTTON); a.jump('default_push', 'e')
    a.mov(RCX, RSI); a.call('GetDlgCtrlID')
    a.cmp_eax(IDOK); a.jump('next_button', 'ne')
    a.mov(RDI, RSI); a.jump('next_button')
    a.label('default_push')
    a.mov(RCX, RSI); a.call('GetDlgCtrlID')
    a.cmp_eax(IDOK); a.jump('ok_button', 'e')
    a.cmp_eax(IDCANCEL); a.jump('next_button', 'e')   # never pressed, even when it holds the default
    a.store('default_button', RSI); a.jump('next_button')
    a.label('ok_button')
    a.mov(RDI, RSI); a.jump('next_button')
    a.label('radio')
    a.store('choice', RSI); a.jump('next_button')
    a.label('buttons_done')
    a.load(RAX, 'choice'); a.test(RAX); a.jump('next_dialog', 'e')
    a.cmp8(R15, 2); a.jump('next_dialog', 'a')
    a.test(RDI); a.jump('chosen', 'ne')
    a.load(RDI, 'default_button'); a.test(RDI); a.jump('next_dialog', 'e')
    a.label('chosen')


def _windowed(a: _Asm):
    """Unity: « Windowed » in the dialog itself, else in its pages (child dialogs of the dialog or of its tab
    control), ticked if it is not; then on to « play »."""
    a.mov(RCX, RBX); a.zero(RDX); a.lea(R8, 'button_class'); a.lea(R9, 'windowed_text')
    a.call('FindWindowExW')
    a.mov(RSI, RAX); a.test(RAX); a.jump('tick', 'ne')
    a.mov(R15, RBX)
    a.label('pages_of')
    a.zero(RSI)
    a.label('next_page')
    a.mov(RCX, R15); a.mov(RDX, RSI); a.lea(R8, 'dialog_class'); a.zero(R9)
    a.call('FindWindowExW')
    a.test(RAX); a.jump('pages_done', 'e')
    a.mov(RSI, RAX)
    a.mov(RCX, RSI); a.zero(RDX); a.lea(R8, 'button_class'); a.lea(R9, 'windowed_text')
    a.call('FindWindowExW')
    a.test(RAX); a.jump('next_page', 'e')
    a.mov(RSI, RAX); a.jump('tick')
    a.label('pages_done')
    a.cmp(R15, RBX); a.jump('play', 'ne')            # the tab control's pages were the last place
    a.mov(RCX, RBX); a.zero(RDX); a.lea(R8, 'tab_class'); a.zero(R9)
    a.call('FindWindowExW')
    a.test(RAX); a.jump('play', 'e')
    a.mov(R15, RAX); a.jump('pages_of')
    a.label('tick')
    a.imm32(RAX, 1); a.store('result', RAX)           # unknown state counts as ticked: never untick it
    a.mov(RCX, RSI); a.imm32(RDX, BM_GETCHECK); a.zero(R8); a.zero(R9)
    a.arg(0x20, SMTO_ABORTIFHUNG); a.arg(0x28, SEND_TIMEOUT); a.lea(RAX, 'result'); a.arg_reg(0x30, RAX)
    a.call('SendMessageTimeoutW')
    a.test(RAX, False); a.jump('play', 'e')
    a.load(RAX, 'result'); a.test(RAX); a.jump('play', 'ne')
    a.mov(RCX, RSI); a.imm32(RDX, BM_CLICK); a.zero(R8); a.zero(R9)
    a.arg(0x20, SMTO_ABORTIFHUNG); a.arg(0x28, SEND_TIMEOUT); a.lea(RAX, 'result'); a.arg_reg(0x30, RAX)
    a.call('SendMessageTimeoutW')


def _align(value: int, step: int) -> int:
    return (value + step - 1) // step * step


def _wide(text: str) -> bytes:
    return (text + '\0').encode('utf-16-le')


def _imports(spec: dict | None) -> tuple:
    """The libraries and functions the program calls: Unity's set, or the launch dialog's."""
    if spec is None: return IMPORTS
    titled = bool(spec.get('title'))
    user32 = ('USER32.dll', LAUNCH_USER32 + (('GetWindowTextW',) if titled else ()))
    return (IMPORTS[0], user32, ('SHLWAPI.dll', ('StrStrIW',))) if titled else (IMPORTS[0], user32)


def _image(spec: dict | None = None) -> tuple[bytes, dict]:
    """(section bytes, layout): code, then data, then the import tables, all in one section at ``SECTION_RVA``."""
    asm = _Asm()
    _code(asm, spec)
    imports = _imports(spec)
    blob = asm.code
    labels = dict(asm.labels)

    def place(name: str, data: bytes, align: int = 8):
        while len(blob) % align: blob.append(0)
        labels[name] = len(blob)
        blob.extend(data)

    place('dialog_class', _wide('#32770'))
    place('button_class', _wide('Button'))
    if spec is None:
        place('play_text', _wide('Play!'))
        place('windowed_text', _wide('Windowed'))
        place('tab_class', _wide('SysTabControl32'))
    else:
        place('edit_class', _wide('Edit'))
        place('combo_class', _wide('ComboBox'))
        if spec.get('button'): place('button_text', _wide(spec['button']))
        if spec.get('title'):
            place('title_text', _wide(spec['title']))
            place('title_buffer', bytes(2 * TITLE_BUFFER))
        place('choice', bytes(8))
        place('default_button', bytes(8))
    place('result', bytes(8))
    place('exit_code', bytes(8))
    place('startup', struct.pack('<I', STARTUPINFOW_SIZE) + bytes(STARTUPINFOW_SIZE - 4))
    place('process', bytes(PROCESS_INFORMATION_SIZE))
    # Import tables: descriptors, then per library its lookup table, its address table, names.
    rva = lambda name: SECTION_RVA + labels[name]
    place('imports', bytes(20 * (len(imports) + 1)), 4)
    for index, (library, names) in enumerate(imports):
        place(f'lookup:{library}', bytes(8 * (len(names) + 1)))
        place(f'iat:{library}', bytes(8 * (len(names) + 1)))
        for position, name in enumerate(names):
            labels['iat:' + name] = labels[f'iat:{library}'] + 8 * position
            place(f'hint:{name}', b'\0\0' + name.encode('ascii') + b'\0', 2)
        place(f'name:{library}', library.encode('ascii') + b'\0', 2)
    for index, (library, names) in enumerate(imports):
        for table in ('lookup', 'iat'):
            for position, name in enumerate(names):
                struct.pack_into('<Q', blob, labels[f'{table}:{library}'] + 8 * position, rva(f'hint:{name}'))
        struct.pack_into('<IIIII', blob, labels['imports'] + 20 * index, rva(f'lookup:{library}'), 0, 0,
                         rva(f'name:{library}'), rva(f'iat:{library}'))
    for position, name in asm.fixups:
        struct.pack_into('<i', blob, position, labels[name] - (position + 4))
    iat_start = min(labels[f'iat:{library}'] for library, _ in imports)
    iat_end = max(labels[f'iat:{library}'] + 8 * (len(names) + 1) for library, names in imports)
    layout = {'entry': SECTION_RVA + labels['start'], 'code_size': len(asm.code),
              'imports': (rva('imports'), 20 * (len(imports) + 1)),
              'iat': (SECTION_RVA + iat_start, iat_end - iat_start), 'labels': labels}
    return bytes(blob), layout


def program(spec: dict | None = None) -> bytes:
    """The Windows program (PE32+, x86-64, GUI subsystem, no relocation, one read/write/execute section): Unity's
    dialog without ``spec``, else the launch dialog it describes (``parse``)."""
    section, layout = _image(spec)
    raw = _align(len(section), FILE_ALIGN)
    headers = FILE_ALIGN
    dos = bytearray(64)
    dos[0:2] = b'MZ'
    struct.pack_into('<I', dos, 0x3C, 64)
    coff = struct.pack('<HHIIIHH', 0x8664, 1, 0, 0, 0, 240, 0x0023)  # relocations stripped, executable, large addresses
    directories = [(0, 0)] * 16
    directories[1] = layout['imports']
    directories[12] = layout['iat']
    optional = struct.pack('<HBBIIIIIQIIHHHHHHIIIIHHQQQQII', 0x20B, 14, 0, raw, raw, 0, layout['entry'], SECTION_RVA,
                           IMAGE_BASE, 0x1000, FILE_ALIGN, 6, 0, 0, 0, 6, 0, 0,
                           _align(SECTION_RVA + len(section), 0x1000), headers, 0, 2, 0x8100,
                           0x100000, 0x1000, 0x100000, 0x1000, 0, 16)
    optional += b''.join(struct.pack('<II', *pair) for pair in directories)
    table = struct.pack('<8sIIIIIIHHI', b'.text', len(section), SECTION_RVA, raw, headers, 0, 0, 0, 0, 0xE0000060)
    head = bytes(dos) + b'PE\0\0' + coff + optional + table
    return head + bytes(headers - len(head)) + section + bytes(raw - len(section))


def write(path, spec: dict | None = None) -> Path:
    """The program at ``path`` (replaced only when it differs), readable by the players' Proton."""
    target = Path(path)
    data = program(spec)
    try:
        if not target.is_symlink() and target.is_file() and target.read_bytes() == data: return target
    except OSError:
        pass
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.unity-dialog-', dir=target.parent)
    try:
        with os.fdopen(fd, 'wb') as stream: stream.write(data)
        os.chmod(name, 0o644)
        os.replace(name, target)
    finally:
        if os.path.exists(name): os.unlink(name)
    return target


def command(helper, exe) -> list[str]:
    """What Proton runs in place of the game's executable: the program, then the game by its Windows name."""
    return [str(helper), dos_path(exe)]


def parse(value) -> dict | None:
    """``splitdeck_launch_dialog``: ``true`` (a choice dialog answered by OK), or ``{"button": text, "title": text}``,
    both optional; ``false`` or absent: None. Raises ValueError with the reason."""
    if value is None or value is False: return None
    if value is True: return {'button': '', 'title': ''}
    if not isinstance(value, dict) or set(value) - {'button', 'title'}:
        raise ValueError('splitdeck_launch_dialog : true ou objet {"button", "title"} attendu')
    out = {}
    for key, limit, message in (('button', BUTTON_MAX, 'texte de bouton invalide (1 à 64 caractères)'),
                                ('title', TITLE_MAX, 'titre invalide (1 à 120 caractères)')):
        text = value.get(key, '')
        if not isinstance(text, str) or (key in value and not 1 <= len(text.strip()) <= limit) or '\0' in text:
            raise ValueError(f'splitdeck_launch_dialog : {message}')
        out[key] = text.strip()
    return out


def file_name(spec: dict | None) -> str:
    """The program's file in SplitDeck's data: one per kind of dialog, so that sessions never share a wrong one."""
    if spec is None: return FILE_NAME
    if not spec.get('button') and not spec.get('title'): return LAUNCH_FILE_NAME
    digest = hashlib.sha256(json.dumps([spec.get('button', ''), spec.get('title', '')]).encode()).hexdigest()[:10]
    return f'launch-dialog-{digest}.exe'


# ------------------------------------------------------------------------------------- dialogs in an executable

RT_DIALOG = 5
DIALOG_SCAN_MAX = 64 * 1024 * 1024    # executables larger than this are not read
RESOURCE_READ_MAX = 16 * 1024 * 1024  # nor resource sections larger than this
DIALOGS_MAX = 64
CLASS_BUTTON, CLASS_EDIT, CLASS_STATIC, CLASS_LISTBOX, CLASS_SCROLLBAR, CLASS_COMBOBOX = range(0x80, 0x86)


def _string(data: bytes, at: int) -> tuple[str, int]:
    end = at
    while data[end:end + 2] != b'\0\0':
        if end + 2 > len(data): raise ValueError('texte tronqué')
        end += 2
    return data[at:end].decode('utf-16-le', 'replace'), end + 2


def _name(data: bytes, at: int) -> tuple[object, int]:
    """A template's « sz_Or_Ord »: an ordinal, a text, or ''."""
    first = struct.unpack_from('<H', data, at)[0]
    if first == 0xFFFF: return struct.unpack_from('<H', data, at + 2)[0], at + 4
    if first == 0: return '', at + 2
    return _string(data, at)


def _template(data: bytes) -> list[dict]:
    """The controls of a dialog template (DLGTEMPLATE or DLGTEMPLATEEX): class, text, style, id."""
    extended = struct.unpack_from('<HH', data, 0) == (1, 0xFFFF)
    if extended:
        style, count = struct.unpack_from('<I', data, 12)[0], struct.unpack_from('<H', data, 16)[0]
        at = 26
    else:
        style, count = struct.unpack_from('<I', data, 0)[0], struct.unpack_from('<H', data, 8)[0]
        at = 18
    _, at = _name(data, at)                          # menu
    _, at = _name(data, at)                          # window class
    _, at = _string(data, at)                        # title
    if style & 0x40:                                 # DS_SETFONT: size (and weight, italic, charset), typeface
        at += 6 if extended else 2
        _, at = _string(data, at)
    controls = []
    for _ in range(min(count, 255)):
        at = (at + 3) & ~3
        if extended:
            style, control_id = struct.unpack_from('<I', data, at + 8)[0], struct.unpack_from('<I', data, at + 20)[0]
            at += 24
        else:
            style, control_id = struct.unpack_from('<I', data, at)[0], struct.unpack_from('<H', data, at + 16)[0]
            at += 18
        kind, at = _name(data, at)
        text, at = _name(data, at)
        extra = struct.unpack_from('<H', data, at)[0]
        at += 2 + extra
        controls.append({'class': kind.casefold() if isinstance(kind, str) else kind, 'text': text,
                         'style': style, 'id': control_id & 0xFFFF})
    return controls


def _choice(controls: list[dict]) -> str:
    """'' unless the controls make the strict launch choice the automatic setup trusts: only buttons, statics and combo
    boxes, a radio button or a combo box, push buttons limited to IDOK and IDCANCEL with IDOK present. Returns the
    choices' texts and the OK button's, for the reasons shown to the players."""
    names = {'button': CLASS_BUTTON, 'static': CLASS_STATIC, 'combobox': CLASS_COMBOBOX}
    choices, pushes, ok = [], [], ''
    for control in controls:
        kind = names.get(control['class'], control['class'])
        if kind not in (CLASS_BUTTON, CLASS_STATIC, CLASS_COMBOBOX): return ''
        if kind == CLASS_COMBOBOX: choices.append('liste')
        if kind != CLASS_BUTTON: continue
        button = control['style'] & BS_TYPEMASK
        text = str(control['text'] or '').replace('&', '')
        if button in (BS_RADIOBUTTON, BS_AUTORADIOBUTTON): choices.append(text)
        elif button in (0, BS_DEFPUSHBUTTON):
            pushes.append(control['id'])
            if control['id'] == IDOK: ok = text
    if not choices or IDOK not in pushes or len(pushes) > 2 or set(pushes) - {IDOK, IDCANCEL}: return ''
    unique = list(dict.fromkeys(choice for choice in choices if choice))
    return ' / '.join(unique[:4]) + f' · {ok or "OK"}'


def _resources(path: Path) -> tuple[bytes, int]:
    """(resource section, its RVA) of a PE file, read by seeking: headers, then that section only."""
    with open(path, 'rb') as stream:
        head = stream.read(4096)
        if head[:2] != b'MZ': return b'', 0
        pe = struct.unpack_from('<I', head, 0x3C)[0]
        if head[pe:pe + 4] != b'PE\0\0': return b'', 0
        sections, optional_size = struct.unpack_from('<H', head, pe + 6)[0], struct.unpack_from('<H', head, pe + 20)[0]
        optional = pe + 24
        magic = struct.unpack_from('<H', head, optional)[0]
        directories = optional + (112 if magic == 0x20B else 96)
        rva, size = struct.unpack_from('<II', head, directories + 8 * 2)
        if not rva or not size: return b'', 0
        table = optional + optional_size
        for index in range(min(sections, 96)):
            vsize, start, raw_size, raw_offset = struct.unpack_from('<IIII', head, table + 40 * index + 8)
            if start <= rva < start + max(vsize, raw_size):
                length = min(raw_size, RESOURCE_READ_MAX)
                stream.seek(raw_offset)
                return stream.read(length), start
    return b'', 0


def _entries(section: bytes, offset: int) -> list[tuple[int, int]]:
    """(id or -1 for a name, offset with its « directory » bit) of a resource directory's entries."""
    named, ids = struct.unpack_from('<HH', section, offset + 12)
    out = []
    for index in range(min(named + ids, 512)):
        name, target = struct.unpack_from('<II', section, offset + 16 + 8 * index)
        out.append((-1 if name & 0x80000000 else name, target))
    return out


def choice_dialog(path) -> str:
    """The launch choice among an executable's own dialogs (``_choice``), or ''. Total War: SHOGUN 2's
    ``shogun2.exe`` holds « DirectX 9 / DirectX10 / DirectX11 » radio buttons and a single OK (IDOK, default)."""
    try:
        target = Path(path)
        if target.is_symlink() or not target.is_file() or target.stat().st_size > DIALOG_SCAN_MAX: return ''
        section, base = _resources(target)
        if not section: return ''
        found = 0
        for kind, types in _entries(section, 0):
            if kind != RT_DIALOG or not types & 0x80000000: continue
            for _, names in _entries(section, types & 0x7FFFFFFF):
                if not names & 0x80000000: continue
                for _, leaf in _entries(section, names & 0x7FFFFFFF):
                    if leaf & 0x80000000: continue
                    data_rva, size = struct.unpack_from('<II', section, leaf)
                    found += 1
                    if found > DIALOGS_MAX: return ''
                    start = data_rva - base
                    if start < 0 or size > 65536: continue
                    template = section[start:start + size]
                    if len(template) < size: continue
                    try: answer = _choice(_template(template))
                    except (struct.error, ValueError, IndexError): continue
                    if answer: return answer
    except (OSError, struct.error, ValueError, IndexError):
        return ''
    return ''
