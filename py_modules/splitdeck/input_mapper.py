"""Optional pad translation inside one player's gamescope and controller sandbox.

No global grab or virtual keyboard: XTest events target only this instance's X server.
Loss of the controller releases every held key/button; the game keeps running until the controller comes back.

The pointer only ever moves by relative motion (XTestFakeRelativeMotionEvent), which DirectInput and raw-input games
follow (Far Cry 2's menu cursor follows relative mouse motion only). A virtual uinput mouse would not help: the nested
compositors take their input from the session's compositor, so such a device would move every player's pointer, not
one. In a session every key and button stays down at least ``MIN_HOLD`` seconds: games that read the keyboard and
mouse state once per frame (DirectInput immediate mode) miss a press released within the same frame.

**Text entry chord** (27/12/2026). When the player's text entry mode is on (``pad_text_entry.py``, environment
``SPLITDECK_TEXT_ENTRY=1`` set by the plan, removed before the game starts) and the profile maps Back, Back's key is
deferred: it is sent when Back is released alone (held ``MIN_HOLD``), or at once when another button is pressed while
Back is held (Back as a modifier), or when Back is pressed while another button is already held. Y pressed while Back is
still deferred is the mode's combination: neither Back's nor Y's key is sent, until each is released. Before this, the
combination typed Y's key in the focused field (« e » with ``generic``) and Back's could move the focus away. A game
reading the controller natively (no translation) still sees Back and Y before the mode's grab: nothing can hold an event
the kernel already gave it.

**Mouse look at the edge** (27/12/2026, The Anomaly Project and Hospital 666 under Wine). A game in mouse look that
does not capture or recentre the pointer in the nested display leaves it pinned at the display edge, where XTest
relative motion is clamped: no motion reaches the game and the view stops turning. ``Recenter`` warps this player's
pointer back to the centre of their own display when the stick pushes it into an edge, then the relative motion goes on.
The warp is an ``XWarpPointer`` request: it produces no raw device motion, so the camera does not jump (checked on the test machine
with ``xdotool mousemove``, which warps the same way). Menus are left alone: the warp only happens while the cursor is
hidden (XFixes cursor image empty or fully transparent, read at most every ``Recenter.HIDDEN_TTL``). Without XFixes, it
happens only after the pointer has stayed pinned at the edge for ``Recenter.PINNED`` while the stick kept pushing; the
trade-off is that a visible menu cursor held against an edge that long jumps to the centre. A handler turns it off with
``"splitdeck_look_recenter": false`` (environment ``SPLITDECK_LOOK_RECENTER=0``, removed before the game starts).
"""
from __future__ import annotations

import ctypes as C
import ctypes.util
import errno
import fcntl
import os
import re
import select
import signal
import struct
import subprocess
import sys
import time

EVENT = struct.Struct('llHHi')
EV_SYN = 0
SYN_REPORT = 0
SYN_DROPPED = 3
# EVIOCGKEY(96): the 768 key bits (KEY_MAX 0x2ff) of the controller's current state.
KEY_BYTES = 96
EVIOCGKEY = (2 << 30) | (KEY_BYTES << 16) | (ord('E') << 8) | 0x18
EVIOCGABS = 0x80184540
# Three frames at 30 images/s: what a game polling once per frame needs to see a short tap.
MIN_HOLD = 0.1
BACK, BTN_Y = 314, 308
# A key pressed again while its short release is still held back is released at once, then pressed this much later,
# so that the game sees two presses (24/12/2026: two taps 95 ms apart made one).
REPRESS_GAP = 0.034
# The wait for controller events when nothing is held, moving or waiting: the mapper used to wake 60 times a second
# with the controller lying still. A stop or the game's end is still seen within this delay.
IDLE_WAIT = 0.5
BUTTONS = {304: 'space', 305: 'Control_L', 307: 'e', 308: 'Tab',
           310: 'Shift_L', 311: 'q', 314: 'Tab', 315: 'Escape'}
PROFILES = {
    # Native sticks/actions remain untouched. Back invokes the prepared local
    # session command in this player's console after the menu is ready.
    'waw': {},
    'muck': BUTTONS,
    # The Long Drive 2024.09.29: E + mouse opens doors, E seats the player;
    # I starts the engine, R selects reverse, Space toggles the handbrake.
    'longdrive': {**BUTTONS, 308: 'f', 311: 'i', 317: 'r', 318: 'g'},
    # PC bindings observed in Labyrinthine: E interacts, F picks up, 1 toggles light.
    'labyrinthine': {**BUTTONS, 308: 'f', 311: '1'},
    'openspades': {**BUTTONS, 307: 'r'},
    'opensoldat': {304: 'w', 305: 's', 307: 'r', 308: 'q',
                  310: 'x', 311: 'e', 314: 'F1', 315: 'Escape',
                  317: 'f', 318: 'Tab'},
    # Enter is bound to jump in the game, and confirms the native menus.
    'openarena': {**BUTTONS, 304: 'Return'},
    'freedm': {**BUTTONS, 304: 'Return', 308: 'y', 314: 'space'},
    'unvanquished': {**BUTTONS, 307: 'r', 308: 'q', 311: 'f', 317: '1'},
    'digordie': {304: 'space', 305: 'r', 307: 'e', 308: 'i',
                 310: 'Shift_L', 311: 'x', 314: 'Tab', 315: 'Escape',
                 317: 'Control_L', 318: 'Return'},
    'starbound': {304: 'space', 305: 'q', 307: 'e', 308: 'i',
                  310: 'Shift_L', 311: 'f', 314: 'Tab', 315: 'Escape'},
    # PULSAR's native Xbox trigger axes target a different platform layout.
    # Keep the game's Keyboard + Mouse profile enabled for this translation.
    'pulsar': {304: 'space', 305: 'mouse3', 307: 'r', 308: 'f',
               310: 'Shift_L', 311: 'z', 314: 'Escape', 315: 'Tab',
               317: 'mouse9', 318: 'e'},
    # Keep APICO's keyboard/mouse mode for its BeeNet setup as well as play.
    'apico': {304: 'mouse1', 305: 'Escape', 307: 'e', 308: 'g',
              310: 'mouse4', 311: 'mouse5', 314: 'Escape', 315: 'e'},
    'torchlight2': {304: 'mouse1', 305: 'mouse3', 307: '1', 308: '2',
                    310: 'Shift_L', 311: 'Alt_L', 314: 'i', 315: 'Escape'},
    # The game handles Start natively; translating it too toggles pause twice.
    'buckshot': {304: 'mouse1', 305: 'mouse3'},
    'liarsbar': {304: 'space', 305: 'x', 307: 'e', 308: 'Tab',
                 310: 'a', 311: 'd', 314: 'v', 315: 'Escape'},
    # Native analog movement/view work; the game's actions still use keys.
    'daledawson': {304: 'mouse1', 307: 'f', 308: 'g',
                    310: 'Shift_L', 314: 't', 315: 'Escape'},
    'lockdown': {304: 'space', 305: 'Control_L', 307: 'e', 308: 'q',
                 310: 'Shift_L', 314: 'z', 315: 'Escape'},
    # ATLYSS uses keyboard bindings even when native analog axes are enabled.
    'atlyss': {304: 'space', 305: 'e', 307: 'f', 308: 'q',
               310: 'Shift_L', 311: 'r', 314: 'Tab', 315: 'Escape',
               317: 'x', 318: 'h'},
    # In Silence 1.01 reads keyboard/mouse for movement and survivor actions.
    # Its native keybindings use C crouch, F flashlight, B flashbang and T stone.
    'insilence': {304: 'space', 305: 'c', 307: 'e', 308: 'f',
                  310: 'Shift_L', 311: 'b', 314: 'Tab', 315: 'Escape',
                  317: 't', 318: 'r'},
    'fastfood': {304: 'space', 305: 'Control_L', 307: 'e', 308: 'Alt_L',
                 310: 'Shift_L', 314: 'Return', 315: 'Escape'},
    # Six station keys plus swimming, belt actions and held object controls.
    # Use input_map_only to avoid simultaneous native pad events in this game.
    'murky': {304: 'space', 305: 'Control_L', 307: 'x', 308: 'c',
              310: 'q', 311: 'e', 315: 'Escape', 317: 'Shift_L', 318: 't'},
    # CUFFBUST exposes native sticks but its action/menu bindings use keys.
    # Hide the native pad with input_map_only to avoid duplicated movement.
    'cuffbust': {304: 'space', 305: 'Control_L', 307: 'e', 308: 'Tab',
                 310: 'Shift_L', 311: 'q', 314: 'g', 315: 'Escape',
                 317: '5', 318: 'v'},
    # Besiege 1.05: WASD camera, arrows for default machine wheels, Space simulation.
    'besiege': {304: 'space', 305: 'Escape', 307: 'Delete',
                310: 'mouse4', 311: 'mouse5', 314: 'Tab', 315: 'Escape',
                317: 'F1', 318: 'F3'},
    # Stormworks 1.9.4 Controls: Q/E hands, F seat/ladder, V equipment,
    # B secondary equipment, Tab camera. Hide the native pad to avoid overlap.
    'stormworks': {304: 'space', 305: 'Control_L', 307: 'q', 308: 'e',
                   310: 'Shift_L', 311: 'f', 314: 'Tab', 315: 'Escape',
                   317: 'v', 318: 'b'},
    # Carrier Command 2 (05052023) has no controller support in play: the right stick drives the pointer that clicks the
    # console screens and turns the view, A clicks, X opens doors and seats (E), Start/B pause (Escape).
    'carriercommand': {304: 'mouse1', 305: 'Escape', 307: 'e', 308: 'Tab',
                       310: 'Shift_L', 311: 'space', 314: 'Tab', 315: 'Escape',
                       317: 'Control_L', 318: 'mouse3'},
    # Avorion 2.0.11: WASD flight and mouse aim; LB holds Shift to free the pointer for the interface, A fires or clicks,
    # X interacts (F), Y opens the galaxy map (M), RB/LS Space and Ctrl climb and descend, Start/B Escape.
    'avorion': {304: 'mouse1', 305: 'Escape', 307: 'f', 308: 'm',
                310: 'Shift_L', 311: 'space', 314: 'Tab', 315: 'Escape',
                317: 'Control_L', 318: 'mouse3'},
    # Cosmoteer 0.23.3b is played with the mouse: right stick pointer, A left click (select), B right click (orders),
    # LB/RB the wheel (zoom out/in), left stick WASD (camera), X Space, Y Tab, Start Escape.
    'cosmoteer': {304: 'mouse1', 305: 'mouse3', 307: 'space', 308: 'Tab',
                  310: 'mouse5', 311: 'mouse4', 314: 'Tab', 315: 'Escape'},
    # Door Kickers 2 (Early Access 14.0) is planned with the mouse: right stick pointer, A left click (select, draw
    # paths), B right click (context orders), X Space (pause/play), LB/RB the wheel (zoom), left stick WASD (camera).
    'doorkickers2': {304: 'mouse1', 305: 'mouse3', 307: 'space', 308: 'Tab',
                     310: 'mouse5', 311: 'mouse4', 314: 'Tab', 315: 'Escape'},
    # Hammerting 1.0.12.0 is a mouse colony game: right stick pointer, A left click (select, order), B right click
    # (cancel), X Space (pause), LB/RB the wheel (zoom), left stick WASD (camera), Y Tab, Start Escape.
    'hammerting': {304: 'mouse1', 305: 'mouse3', 307: 'space', 308: 'Tab',
                   310: 'mouse5', 311: 'mouse4', 314: 'Tab', 315: 'Escape'},
    # From the Depths 4.2.1.1 (keyboard and mouse): left stick WASD, right stick look/pointer, A left click (place, fire),
    # B right click, X Space (up), Y Tab, LB/RB the wheel (block selection), Start Escape.
    'fromthedepths': {304: 'mouse1', 305: 'mouse3', 307: 'space', 308: 'Tab',
                      310: 'mouse5', 311: 'mouse4', 314: 'Tab', 315: 'Escape'},
    # Frozenheim 1.0.0.34 (mouse RTS): right stick pointer, A left click (select), B right click (orders), left stick
    # WASD (camera), LB/RB the wheel (zoom), X Space, Y Tab, Start Escape.
    'frozenheim': {304: 'mouse1', 305: 'mouse3', 307: 'space', 308: 'Tab',
                   310: 'mouse5', 311: 'mouse4', 314: 'Tab', 315: 'Escape'},
    # Garry's Mod (Source, keyboard and mouse): left stick WASD, right stick look, RB left click (fire, physgun grab),
    # LB right click, A Space (jump), B Ctrl (crouch), X E (use), Y Q (spawn menu), Back Tab (scoreboard), Start Escape.
    'garrysmod': {304: 'space', 305: 'Control_L', 307: 'e', 308: 'q',
                  310: 'mouse3', 311: 'mouse1', 314: 'Tab', 315: 'Escape'},
    # Out of Ore 0.34 (third person, keyboard and mouse): left stick WASD, right stick camera, A left click (use the
    # tool), B right click, X E, Y I (inventory), LB/RB the wheel (tool bar), Back M (map), Start Escape.
    'outofore': {304: 'mouse1', 305: 'mouse3', 307: 'e', 308: 'i',
                 310: 'mouse5', 311: 'mouse4', 314: 'm', 315: 'Escape'},
    # Godsworn (Early Access RTS, mouse): right stick pointer, A left click (select), B right click (orders), left stick
    # WASD camera (Recommended scheme), LB/RB the wheel, X Space, Y Tab, Start Escape.
    'godsworn': {304: 'mouse1', 305: 'mouse3', 307: 'space', 308: 'Tab',
                 310: 'mouse5', 311: 'mouse4', 314: 'Tab', 315: 'Escape'},
    'escapesim': {304: 'mouse1', 305: 'Control_L', 307: 'e', 308: 'Tab',
                  310: 'Shift_L', 311: 'q', 314: 't', 315: 'Escape', 317: 'Alt_L'},
    # Escape Memoirs: inspect/interact with mouse buttons, H hint vision,
    # Q/E turn book pages and the wheel zooms the inspected object.
    'memoirs': {304: 'mouse1', 305: 'Control_L', 307: 'h', 308: 'Tab',
                310: 'q', 311: 'e', 314: 'Tab', 315: 'Escape'},
    # Demonologist 2.1.4: E interaction, G drop, F light, J tablet,
    # V push-to-talk and P text-to-speech prompt; wheel selects equipment.
    'demonologist': {304: 'e', 305: 'Control_L', 307: 'g', 308: 'f',
                     310: 'Shift_L', 311: 'j', 314: 'Tab', 315: 'Escape',
                     317: 'v', 318: 'p'},
    # Saleblazers 0.10031 Controls: E interact, F grab, G throw,
    # Ctrl dash, C crouch, Tab inventory, M map; R/T rotate construction.
    'saleblazers': {304: 'space', 305: 'Control_L', 307: 'e', 308: 'Tab',
                    310: 'Shift_L', 311: 'f', 314: 'm', 315: 'Escape',
                    317: 'c', 318: 'g'},
    # Ghost Exile 28122023 Controls: E use, F place, Tab phone, N journal,
    # T flashlight, G drop, V/B voice/radio, Q voice-command list.
    'ghostexile': {304: 'e', 305: 'Control_L', 307: 'g', 308: 'f',
                   310: 'Shift_L', 311: 't', 314: 'Tab', 315: 'Escape',
                   317: 'v', 318: 'b'},
    'opendungeons': {304: 'mouse1', 305: 'mouse3', 307: 'F4', 308: 'F1',
                     310: 'Home', 311: 'End', 314: 'F3', 315: 'F10',
                     317: 't', 318: 'v'},
    'freeciv': {304: 'mouse1', 305: 'mouse3', 307: 'b', 308: 'w',
                310: 'Shift_L', 311: 'Return', 314: 'Tab', 315: 'Escape'},
    'boswars': {304: 'mouse1', 305: 'mouse3', 307: 's', 308: 'a',
                310: 'Shift_L', 311: 'Control_L', 314: 'Escape', 315: 'F10'},
    'lix': {304: 'mouse1', 305: 'mouse3', 307: 'a', 308: 'e',
            310: 'z', 311: 'w', 314: 'space', 315: 'Escape',
            317: 'x', 318: 'r'},
    'openra': {304: 'mouse1', 305: 'mouse3', 307: 'f', 308: 's',
               310: 'Shift_L', 311: 'Control_L', 314: 'Return', 315: 'Escape',
               317: 'q', 318: 'h'},
    # Keplerth 1.1.9 uses keyboard/mouse, including its direct-IP menus.
    'keplerth': {304: 'mouse1', 305: 'space', 307: 'mouse3', 308: 'b',
                 310: 'r', 311: 'f', 314: 'm', 315: 'Escape',
                 317: 'c', 318: 'g'},
    'necesse': {304: 'mouse1', 305: 'space', 307: 'mouse3', 308: 'e',
                310: 'Control_L', 311: 'q', 314: 'm', 315: 'Escape',
                317: 'r', 318: 'f'},
    # Hypersomnia (default_config.json): WASD, aim with the pointer, LMB/RMB fire, Space dash, R reload, E interact,
    # Q last weapon, Shift sprint, B buy menu, Tab scoreboard, C wield bomb, G drop. No native controller support.
    'hypersomnia': {304: 'space', 305: 'r', 307: 'e', 308: 'q',
                    310: 'Shift_L', 311: 'b', 314: 'Tab', 315: 'Escape',
                    317: 'c', 318: 'g'},
    # Killing Floor (User.ini defaults): Space jump, C crouch, R reload, Q quick heal, G grenade, E use, F flashlight,
    # middle button alternate fire, right button aims down the sights. The Linux edition reads no controller.
    'killingfloor': {304: 'space', 305: 'c', 307: 'r', 308: 'q',
                     310: 'g', 311: 'e', 314: 'Tab', 315: 'Escape',
                     317: 'f', 318: 'mouse2'},
    # Generic translation, given by the automatic setup to a game that reads no controller (pad_api): menus first, as
    # in most RTS/4X and older games (Supreme Commander 2, Battle Realms, Civilization). Right stick pointer, A left click,
    # B right click, left stick WASD, X Space, Y E, LB Shift, RB Ctrl, Back Tab, Start Escape, L3 Return, R3 R.
    'generic': {304: 'mouse1', 305: 'mouse3', 307: 'space', 308: 'e',
                310: 'Shift_L', 311: 'Control_L', 314: 'Tab', 315: 'Escape',
                317: 'Return', 318: 'r'},
}


class Mapping:
    def __init__(self, limits, values=None, profile='muck'):
        if profile not in PROFILES: raise ValueError('Invalid input mapping')
        self.profile = profile
        self.limits = limits
        self.axes = dict(values or {})
        self.buttons = set()
        self.fractions = [0.0, 0.0]
        self.console_start = None
        # After SYN_DROPPED the kernel's queue overflowed: events are ignored up to the next SYN_REPORT, then the whole
        # state is read again (linux/Documentation/input/event-codes.rst). It used to close the game (24/12/2026).
        self.dropping = False
        # Text entry chord (see the module docstring): Back's state, None, 'pending' (held, key not sent yet), 'active'
        # (key sent) or 'chord' (Back + Y, both swallowed); buttons swallowed until released; when Back was tapped alone.
        self.text_entry = False
        self.clock = time.monotonic
        self.back, self.swallowed, self.back_tap = None, set(), None

    def _back_deferred(self) -> bool:
        return self.text_entry and BACK in PROFILES.get(self.profile, {})

    def _chord(self, code, value):
        if value == 2: return   # autorepeat
        if code == BACK:
            if value:
                self.back = 'active' if self.buttons - {BACK} else 'pending'
            else:
                if self.back == 'pending': self.back_tap = self.clock()
                self.back = None
                self.swallowed.discard(BACK)
        elif value:
            if self.back == 'pending':
                if code == BTN_Y:
                    self.back = 'chord'
                    self.swallowed |= {BACK, BTN_Y}
                else:
                    self.back = 'active'
        else:
            self.swallowed.discard(code)

    def resynced(self):
        """After the buttons were read again: nothing swallowed or pending stays for a button no longer held."""
        self.swallowed &= self.buttons
        if BACK not in self.buttons: self.back = None
        elif self.back is None: self.back = 'active'

    def _tapped(self) -> bool:
        if self.back_tap is not None and self.clock() - self.back_tap >= MIN_HOLD: self.back_tap = None
        return self.back_tap is not None

    def event(self, kind, code, value):
        if kind == EV_SYN and code == SYN_DROPPED:
            self.dropping = True
            return
        if self.dropping: return
        if kind == 3: self.axes[code] = value
        if kind == 1:
            if self._back_deferred(): self._chord(code, value)
            if self.profile == 'waw' and code == 314 and value == 1 and self.console_start is None:
                self.console_start = time.monotonic()
            if value: self.buttons.add(code)
            else: self.buttons.discard(code)

    def axis(self, code, trigger=False):
        if code not in self.limits: return 0.0
        low, high = self.limits[code]
        if high <= low: return 0.0
        default = low if trigger else (low + high) / 2
        value = (self.axes.get(code, default) - low) / (high - low)
        return max(0, min(1, value)) if trigger else max(-1, min(1, 2 * value - 1))

    def desired(self):
        if self.profile == 'waw':
            if self.console_start is None: return set()
            # Fixed command, no game/user text or shell interpolation. Each key
            # has a release interval, including repeated letters. One use per run.
            sequence = ['grave', *'vstr', 'space', *'sdstart', 'Return', 'grave']
            elapsed = time.monotonic() - self.console_start
            index = int(elapsed / .16)
            return {sequence[index]} if 0 <= index < len(sequence) and elapsed % .16 < .08 else set()
        buttons = PROFILES[self.profile]
        held = self.buttons
        if self._back_deferred():
            held = held - self.swallowed
            if self.back != 'active': held = held - {BACK}
        keys = {buttons[b] for b in held if b in buttons}
        if self._back_deferred() and self._tapped(): keys.add(buttons[BACK])
        if self.profile == 'murky':
            if self.axis(5, True) > .5: keys.add('mouse1')
            if self.axis(2, True) > .5: keys.add('mouse3')
            for axis, negative, positive in ((0, 'a', 'd'), (1, 'w', 's')):
                if self.axis(axis) < -.35: keys.add(negative)
                if self.axis(axis) > .35: keys.add(positive)
            if 314 not in self.buttons:
                for axis, negative, positive in ((16, 'a', 'd'), (17, 'w', 's')):
                    if self.axes.get(axis, 0) < 0: keys.add(negative)
                    if self.axes.get(axis, 0) > 0: keys.add(positive)
            return keys
        if self.profile in ('daledawson', 'lockdown', 'fastfood'):
            if self.axis(5, True) > .5: keys.add('mouse1')
            if self.profile in ('lockdown', 'fastfood') and self.axis(2, True) > .5: keys.add('mouse3')
            return keys
        movement = () if self.profile in ('torchlight2', 'buckshot', 'liarsbar', 'openra', 'lix', 'opendungeons', 'boswars', 'freeciv') else ((0, 'a', 'd'), (1, 'w', 's'))
        for axis, negative, positive in movement:
            value = self.axis(axis)
            if value < -.35: keys.add(negative)
            if value > .35: keys.add(positive)
        if self.axis(5, True) > .5: keys.add('mouse1')
        if self.axis(2, True) > .5: keys.add('mouse3')
        if self.profile in ('buckshot', 'liarsbar'): return keys
        # Direct hotbar slots, no repeated scrolling while a direction is held.
        slots = (('Left', 'Right', 'Up', 'Down') if self.profile in ('openarena', 'freedm', 'opendungeons', 'boswars', 'freeciv', 'besiege') else
                 ('mouse4', 'mouse5', 'mouse4', 'mouse5') if self.profile in ('escapesim', 'memoirs', 'demonologist') else
                 ('r', 't', 'mouse4', 'mouse5') if self.profile == 'saleblazers' else
                 ('n', 'q', 'mouse4', 'mouse5') if self.profile == 'ghostexile' else
                 ('d', 't', 'q', 'g') if self.profile == 'lix' else
                 ('3', '4', '5', '6') if self.profile == 'torchlight2' else ('1', '2', '3', '4'))
        if self.axes.get(16, 0) < 0: keys.add(slots[0])
        if self.axes.get(16, 0) > 0: keys.add(slots[1])
        if self.axes.get(17, 0) < 0: keys.add(slots[2])
        if self.axes.get(17, 0) > 0: keys.add(slots[3])
        return keys

    def _dpad_motion(self, dt):
        """The d-pad pointer at 700 px/s. The fraction of a pixel left at each step is kept, as for the sticks: the
        whole part alone gave 660 px/s at 60 events a second and anything from 0 to 1000 otherwise."""
        result = []
        for index, axis in enumerate((16, 17)):
            value = max(-1, min(1, self.axes.get(axis, 0)))
            if not value:
                self.fractions[index] = 0.0
                result.append(0)
                continue
            total = self.fractions[index] + value * 700 * max(0, min(.05, dt))
            integer = int(total)
            self.fractions[index] = total - integer
            result.append(integer)
        return tuple(result)

    def moving(self) -> bool:
        """Whether ``motion`` or ``desired`` can change with time alone (a stick or d-pad held, the console line)."""
        if self.console_start is not None: return True
        if self.back_tap is not None: return True
        if any(self.axes.get(axis, 0) for axis in (16, 17)): return True
        return any(abs(self.axis(axis)) >= .2 for axis in (0, 1, 3, 4))

    def motion(self, dt):
        if self.profile == 'waw': return (0, 0)
        if self.profile == 'murky' and 314 in self.buttons:
            return self._dpad_motion(dt)
        if self.profile in ('daledawson', 'lockdown', 'fastfood'):
            # D-pad cursor while interacting or holding RB in a menu. Leave
            # both native analog sticks untouched, including camera motion.
            modifiers = (307, 311) if self.profile == 'daledawson' else (311,)
            if not self.buttons.intersection(modifiers):
                self.fractions = [0.0, 0.0]
                return (0, 0)
            return self._dpad_motion(dt)
        result = []
        axes, speed = (3, 4), 700
        if self.profile in ('torchlight2', 'buckshot', 'liarsbar', 'openra', 'lix', 'opendungeons', 'boswars', 'freeciv'):
            # Coarse cursor on the left stick, fine pointing on the right.
            axes, speed = ((0, 1), 700) if max(abs(self.axis(0)), abs(self.axis(1))) >= .2 else ((3, 4), 350)
        for index, code in enumerate(axes):
            value = self.axis(code)
            if abs(value) < .2:
                self.fractions[index] = 0.0
                result.append(0)
                continue
            total = self.fractions[index] + value * speed * max(0, min(.05, dt))
            integer = int(total)
            self.fractions[index] = total - integer
            result.append(integer)
        return tuple(result)


class Output:
    def __init__(self, sink, min_hold=0.0, clock=time.monotonic):
        self.sink, self.held = sink, set()
        self.min_hold, self.clock, self.pressed = min_hold, clock, {}
        self.deferred = set()   # released by the player, still held down for ``min_hold``
        self.waiting = {}       # pressed again during that time: name -> when its second press is sent

    def busy(self) -> bool:
        """Whether a later ``update`` has something to do with time alone."""
        return bool(self.held or self.waiting)

    def update(self, desired, force=False):
        now = self.clock()
        if force: self.waiting.clear()
        for name in sorted(self.held - desired):
            # A key released too soon stays down until the game has had a frame or two to read it.
            if not force and now - self.pressed.get(name, now) < self.min_hold:
                self.deferred.add(name)
                continue
            self.sink.key(name, False)
            self.held.remove(name)
            self.pressed.pop(name, None)
            self.deferred.discard(name)
        for name in sorted(self.held & desired & self.deferred):
            # Pressed again while its release was held back: release now (once the first press has lasted a frame),
            # press again shortly after.
            if not force and now - self.pressed.get(name, now) < REPRESS_GAP: continue
            self.sink.key(name, False)
            self.held.remove(name)
            self.pressed.pop(name, None)
            self.deferred.discard(name)
            self.waiting[name] = now + REPRESS_GAP
        for name in sorted(set(self.waiting) | (desired - self.held)):
            if name in self.held: continue
            due = self.waiting.get(name)
            if due is not None and now < due: continue
            # A second press is sent even if already let go: ``min_hold`` keeps it down long enough to be read.
            self.waiting.pop(name, None)
            self.sink.key(name, True)
            self.held.add(name)
            self.pressed[name] = now
        self.sink.flush()

    def release(self):
        self.update(set(), force=True)


def checked_display(env):
    display = env.get('DISPLAY', '')
    outer = env.get('SPLITDECK_INPUT_OUTER_DISPLAY', '')
    def server(value): return value.split('.')[0]
    if (not re.fullmatch(r':\d+(?:\.\d+)?', display) or not outer
            or server(display) in (':0', server(outer))):
        raise ValueError('Input translation requires the player’s nested X display')
    return display


class Recenter:
    """Pointer recentring for one player's display (see the module docstring). ``pointer()`` and ``size()`` give the
    pointer position and the display size (None when unknown), ``warp(x, y)`` moves the pointer without device motion,
    ``hidden()`` says whether the cursor is hidden (None: unknown; ``hidden`` itself None: no XFixes)."""
    MARGIN = 8          # pixels from the edge that count as pinned (the pointer was seen at x 1 and 1278 of 1280)
    HIDDEN_TTL = .25    # the cursor image is read at most this often
    PINNED = .3         # without XFixes: how long the stick must push into the edge before a warp
    SIZE_TTL = 2.0      # the display size is read again at most this often

    def __init__(self, pointer, size, warp, hidden=None, clock=time.monotonic):
        self.pointer, self.size, self.warp, self.hidden, self.clock = pointer, size, warp, hidden, clock
        self.pinned = None              # when the pointer was first seen pinned (fallback without XFixes)
        self.cursor = (None, -1e9)      # last hidden() answer and when it was read
        self.dims = (None, -1e9)

    def idle(self):
        self.pinned = None

    def _dims(self, now):
        if now - self.dims[1] >= self.SIZE_TTL: self.dims = (self.size(), now)
        return self.dims[0]

    def _hidden(self, now):
        if now - self.cursor[1] >= self.HIDDEN_TTL: self.cursor = (self.hidden(), now)
        return self.cursor[0]

    def step(self, dx, dy) -> bool:
        """Called before relative motion (dx, dy) is sent; True when the pointer was warped to the centre."""
        if not (dx or dy):
            self.pinned = None
            return False
        now = self.clock()
        dims, where = self._dims(now), self.pointer()
        if not dims or not where: return False
        (width, height), (x, y), margin = dims, where, self.MARGIN
        if width <= 2 * margin or height <= 2 * margin: return False
        pinned = ((dx < 0 and x <= margin) or (dx > 0 and x >= width - 1 - margin)
                  or (dy < 0 and y <= margin) or (dy > 0 and y >= height - 1 - margin))
        if not pinned:
            self.pinned = None
            return False
        hidden = self._hidden(now) if self.hidden else None
        if hidden is False:
            self.pinned = None
            return False
        if hidden is None:
            # No XFixes or no cursor image: only after the stick has kept pushing into the edge for a while.
            if self.pinned is None: self.pinned = now
            if now - self.pinned < self.PINNED: return False
        self.pinned = None
        self.warp(width // 2, height // 2)
        return True


class CursorImage(C.Structure):
    _fields_ = [('x', C.c_short), ('y', C.c_short), ('width', C.c_ushort), ('height', C.c_ushort),
                ('xhot', C.c_ushort), ('yhot', C.c_ushort), ('cursor_serial', C.c_ulong),
                ('pixels', C.POINTER(C.c_ulong)), ('atom', C.c_ulong), ('name', C.c_char_p)]


def cursor_hidden(image) -> bool:
    """An XFixes cursor image: hidden when it has no size or no pixel with any alpha (ARGB in each long)."""
    width, height = image.width, image.height
    if not width or not height: return True
    if not image.pixels: return False
    count = min(width * height, 256 * 256)
    return not any((image.pixels[index] >> 24) & 0xff for index in range(count))


class XTest:
    def __init__(self, display):
        xlib, xtst = C.util.find_library('X11'), C.util.find_library('Xtst')
        if not xlib or not xtst: raise RuntimeError('Input translation requires libX11 and libXtst')
        self.x, self.t = C.CDLL(xlib), C.CDLL(xtst)
        for name, args, restype in (
            ('XOpenDisplay', [C.c_char_p], C.c_void_p),
            ('XStringToKeysym', [C.c_char_p], C.c_ulong),
            ('XKeysymToKeycode', [C.c_void_p, C.c_ulong], C.c_uint),
            ('XFlush', [C.c_void_p], C.c_int),
            ('XCloseDisplay', [C.c_void_p], C.c_int)):
            fn = getattr(self.x, name); fn.argtypes = args; fn.restype = restype
        self.t.XTestFakeKeyEvent.argtypes = [C.c_void_p, C.c_uint, C.c_int, C.c_ulong]
        self.t.XTestFakeButtonEvent.argtypes = [C.c_void_p, C.c_uint, C.c_int, C.c_ulong]
        self.t.XTestFakeRelativeMotionEvent.argtypes = [C.c_void_p, C.c_int, C.c_int, C.c_ulong]
        self.display = self.x.XOpenDisplay(display.encode())
        if not self.display: raise RuntimeError('Player X display unavailable')
        self.keycodes = {}
        try: self.recenter = self._recenter()
        except (AttributeError, OSError): self.recenter = None

    def _recenter(self):
        x = self.x
        ulong_p, int_p, uint_p = C.POINTER(C.c_ulong), C.POINTER(C.c_int), C.POINTER(C.c_uint)
        for name, args, restype in (
            ('XDefaultRootWindow', [C.c_void_p], C.c_ulong),
            ('XQueryPointer', [C.c_void_p, C.c_ulong, ulong_p, ulong_p, int_p, int_p, int_p, int_p, uint_p], C.c_int),
            ('XGetGeometry', [C.c_void_p, C.c_ulong, ulong_p, int_p, int_p, uint_p, uint_p, uint_p, uint_p], C.c_int),
            ('XWarpPointer', [C.c_void_p, C.c_ulong, C.c_ulong, C.c_int, C.c_int, C.c_uint, C.c_uint, C.c_int, C.c_int],
             C.c_int),
            ('XFree', [C.c_void_p], C.c_int)):
            fn = getattr(x, name); fn.argtypes = args; fn.restype = restype
        root = x.XDefaultRootWindow(self.display)

        def pointer():
            r, c, mask = C.c_ulong(), C.c_ulong(), C.c_uint()
            rx, ry, wx, wy = C.c_int(), C.c_int(), C.c_int(), C.c_int()
            if not x.XQueryPointer(self.display, root, C.byref(r), C.byref(c), C.byref(rx), C.byref(ry),
                                   C.byref(wx), C.byref(wy), C.byref(mask)): return None
            return rx.value, ry.value

        def size():
            r, px, py = C.c_ulong(), C.c_int(), C.c_int()
            w, h, border, depth = C.c_uint(), C.c_uint(), C.c_uint(), C.c_uint()
            if not x.XGetGeometry(self.display, root, C.byref(r), C.byref(px), C.byref(py), C.byref(w), C.byref(h),
                                  C.byref(border), C.byref(depth)): return None
            return w.value, h.value

        def warp(px, py):
            x.XWarpPointer(self.display, 0, root, 0, 0, 0, 0, px, py)

        return Recenter(pointer, size, warp, self._xfixes())

    def _xfixes(self):
        """``hidden()`` through XFixesGetCursorImage, or None without libXfixes or the extension."""
        name = C.util.find_library('Xfixes')
        if not name: return None
        try:
            fixes = C.CDLL(name)
            fixes.XFixesQueryExtension.argtypes = [C.c_void_p, C.POINTER(C.c_int), C.POINTER(C.c_int)]
            fixes.XFixesQueryExtension.restype = C.c_int
            fixes.XFixesGetCursorImage.argtypes = [C.c_void_p]
            fixes.XFixesGetCursorImage.restype = C.POINTER(CursorImage)
        except (OSError, AttributeError): return None
        event, error = C.c_int(), C.c_int()
        if not fixes.XFixesQueryExtension(self.display, C.byref(event), C.byref(error)): return None

        def hidden():
            image = fixes.XFixesGetCursorImage(self.display)
            if not image: return None
            try: return cursor_hidden(image.contents)
            finally: self.x.XFree(image)
        return hidden

    def key(self, name, down):
        if name.startswith('mouse'):
            self.t.XTestFakeButtonEvent(self.display, int(name[-1]), int(down), 0)
        else:
            if name not in self.keycodes:
                self.keycodes[name] = self.x.XKeysymToKeycode(self.display, self.x.XStringToKeysym(name.encode()))
            code = self.keycodes[name]
            if not code: raise RuntimeError(f'Keyboard mapping unavailable: {name}')
            self.t.XTestFakeKeyEvent(self.display, code, int(down), 0)

    def motion(self, dx, dy):
        if self.recenter: self.recenter.step(dx, dy)
        if dx or dy: self.t.XTestFakeRelativeMotionEvent(self.display, dx, dy, 0)

    def flush(self): self.x.XFlush(self.display)
    def close(self): self.x.XCloseDisplay(self.display)


def resync(fd, mapping, ioctl=None):
    """The controller's buttons and axes read again from the kernel after events were dropped. Buttons that cannot be
    read are released: a key never stays down on its own."""
    ioctl = ioctl or fcntl.ioctl
    mapping.dropping = False
    try:
        bits = bytearray(KEY_BYTES)
        ioctl(fd, EVIOCGKEY, bits)
        mapping.buttons = {code for code in range(KEY_BYTES * 8) if bits[code // 8] >> (code % 8) & 1}
    except OSError:
        mapping.buttons = set()
    mapping.resynced()
    for code in list(mapping.limits):
        buf = bytearray(24)
        try: ioctl(fd, EVIOCGABS + code, buf)
        except OSError: continue
        mapping.axes[code] = struct.unpack('6i', buf)[0]


def read_mapping(fd):
    limits, values = {}, {}
    for code in (0, 1, 2, 3, 4, 5, 16, 17):
        buf = bytearray(24)
        try: fcntl.ioctl(fd, EVIOCGABS + code, buf)
        except OSError: continue
        value, low, high, *_ = struct.unpack('6i', buf)
        limits[code], values[code] = (low, high), value
    if not all(code in limits for code in (0, 1, 3, 4)):
        raise RuntimeError('This mapping requires left and right stick axes 0/1 and 3/4')
    return Mapping(limits, values)


SYS_INPUT = '/sys/class/input'
LOST = 'lost'


def identity(node, root=SYS_INPUT):
    """What names this controller across a reconnection: its event number may change, not these."""
    base = os.path.join(root, os.path.basename(node), 'device')
    values = []
    for name in ('name', 'phys', 'uniq', 'id/vendor', 'id/product'):
        try:
            with open(os.path.join(base, name), encoding='utf-8', errors='replace') as source: values.append(source.read().strip())
        except OSError: values.append('')
    return tuple(values) if values[0] else None


def event_nodes(root=SYS_INPUT) -> set:
    try: return {name for name in os.listdir(root) if re.fullmatch(r'event\d+', name)}
    except OSError: return set()


def same_controller(wanted, found, new: bool) -> bool:
    """24/12/2026: « phys » changes with the USB port, or from cable to Bluetooth. A controller with a serial
    (``uniq``) is known by it alone; one without is taken back only by its model, and only from a node that appeared
    since it was lost (``new``), so a pad still held by another player is never taken."""
    if not wanted or not found: return False
    if found == wanted: return True
    name, _, uniq, vendor, product = wanted
    if uniq: return found[2] == uniq
    return new and not found[2] and (found[0], found[3], found[4]) == (name, vendor, product)


def find_node(wanted, root=SYS_INPUT, known=None):
    """The node of the lost controller. ``known``: the nodes present when it was lost (None: exact identity only)."""
    if not wanted: return None
    names = sorted(event_nodes(root), key=lambda name: int(name[5:]))
    found = {name: identity(name, root) for name in names}
    for name in names:
        if found[name] == wanted: return f'/dev/input/{name}'
    if known is None: return None
    for name in names:
        if same_controller(wanted, found[name], name not in known): return f'/dev/input/{name}'
    return None


def pump(fd, mapping, output, game, stopped):
    """Translate until the game ends or the session stops; ``LOST`` when the controller went away."""
    last = time.monotonic()
    while not stopped() and game.poll() is None:
        wait = 1 / 60 if output.busy() or mapping.moving() else IDLE_WAIT
        ready, _, _ = select.select([fd], [], [], wait)
        if ready:
            try: data = os.read(fd, EVENT.size * 64)
            except OSError as error:
                if error.errno in (errno.ENODEV, errno.EIO): return LOST
                raise
            if not data: return LOST
            if len(data) % EVENT.size: raise RuntimeError('Incomplete controller event')
            for offset in range(0, len(data), EVENT.size):
                _, _, kind, code, value = EVENT.unpack_from(data, offset)
                if (kind, code) == (EV_SYN, SYN_REPORT):
                    if mapping.dropping: resync(fd, mapping)
                    # A queued press and release can arrive together in separate reports.
                    output.update(mapping.desired())
                else:
                    mapping.event(kind, code, value)
        now = time.monotonic()
        output.update(mapping.desired())
        output.sink.motion(*mapping.motion(now - last))
        output.sink.flush()
        last = now


def close_game(game):
    if game is None or game.poll() is not None: return
    try:
        game.terminate()
        try: game.wait(timeout=2)
        except subprocess.TimeoutExpired:
            game.kill()
            game.wait(timeout=2)
    except ProcessLookupError: pass


def run(node, profile, command):
    if not re.fullmatch(r'/dev/input/event\d+', node): raise ValueError('Invalid controller node')
    if profile not in PROFILES or not command: raise ValueError('Invalid input mapping or game command')
    display = checked_display(os.environ)
    # Read here and removed: the game started below must not inherit it.
    text_entry = os.environ.pop('SPLITDECK_TEXT_ENTRY', '') == '1'
    look_recenter = os.environ.pop('SPLITDECK_LOOK_RECENTER', '') != '0'
    fd, sink, output, game = None, None, None, None
    stopping = [False]
    def stop(*_): stopping[0] = True
    previous = {sig: signal.signal(sig, stop) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        fd = os.open(node, os.O_RDONLY | os.O_NONBLOCK)
        mapping = read_mapping(fd)
        mapping.profile, mapping.text_entry = profile, text_entry
        sink = XTest(display)
        if not look_recenter: sink.recenter = None
        output = Output(sink, MIN_HOLD)
        if stopping[0]: return 130
        wanted = identity(node)
        game = subprocess.Popen(command)
        print('SplitDeck: isolated controller mapping ready', flush=True)
        while pump(fd, mapping, output, game, lambda: stopping[0]) == LOST:
            # A controller that drops out no longer closes the game. Keys are released, and
            # the same controller (same name, path and serial) is picked up again when it comes back.
            output.release()
            os.close(fd); fd = None
            if not wanted: raise RuntimeError('Controller disconnected; restart the session')
            print('SplitDeck: controller lost, waiting for it', flush=True)
            known = event_nodes() - {os.path.basename(node)}
            while fd is None and not stopping[0] and game.poll() is None:
                time.sleep(1)
                found = find_node(wanted, known=known)
                if not found: continue
                try:
                    fd = os.open(found, os.O_RDONLY | os.O_NONBLOCK)
                    mapping = read_mapping(fd); mapping.profile, mapping.text_entry = profile, text_entry
                except (OSError, RuntimeError):
                    if fd is not None: os.close(fd)
                    fd = None
            if fd is None: break
            node = found
            print('SplitDeck: controller back', flush=True)
        code = game.poll()
        return 130 if code is None else 128 - code if code < 0 else code
    finally:
        try:
            if output: output.release()
        finally:
            try: close_game(game)
            finally:
                if sink: sink.close()
                if fd is not None: os.close(fd)
                for sig, handler in previous.items(): signal.signal(sig, handler)


if __name__ == '__main__':
    try:
        if len(sys.argv) < 5 or sys.argv[3] != '--': raise ValueError('Missing mapping arguments')
        sys.exit(run(sys.argv[1], sys.argv[2], sys.argv[4:]))
    except (OSError, ValueError, RuntimeError) as error:
        print(f'SplitDeck: {error}', file=sys.stderr)
        sys.exit(1)
