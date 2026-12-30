# Third-party notices

SplitDeck bundles the Decky frontend libraries resolved in `pnpm-lock.yaml` (`@decky/api`, `@decky/ui`, `react-icons`, `qrcode-generator` and their dependencies), each under its own license. `qrcode-generator` 1.4.4 (https://github.com/kazuhikoarase/qrcode-generator, MIT) draws the QR code of the phone text entry. The Font Awesome Free icons (Fonticons, Inc.), used through `react-icons/fa`, are under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).

SplitDeck reads game handlers in the `handler.json` format of PartyDeck (https://github.com/partydeck/partydeck, MIT) so that existing handlers can be reused. No PartyDeck code is included.

The Steam page block and its controller navigation are adapted from ROMDeck (MIT).

On the player's request, SplitDeck downloads gbe_fork (https://github.com/Detanup01/gbe_fork, LGPL-3.0), the maintained Goldberg Steam Emulator, from its official GitHub release (pinned version, SHA-256 checked) into the player's data folder. SplitDeck does not ship it or modify it; its source code is available from that repository.

For games whose handler asks for it, SplitDeck uses EOS Reimagined (https://github.com/anishgoyal1108/EOS-Reimagined, GPL-3.0), a free replacement of the Epic Online Services library. SplitDeck ships its own build in `py_modules/splitdeck/vendor/eos-reimagined/`: upstream tag `v0.1.0-alpha.2` plus seven fixes (lobby joins of players who joined the network before logging in, joins by lobby id, local player data storage, session invites, Epic account mappings, an option to keep players off the friends list, tracing), with the GPL-3.0 license, the complete patch (`splitdeck-fork.patch`) and the build steps (`SOURCE.md`) next to the library. It is copied once into the player's data folder after a SHA-256 check and loaded by the game in place of its own `EOSSDK-Win64-Shipping.dll` for one session. SplitDeck's own code stays under the MIT license; EOS Reimagined keeps its GPL-3.0 license.

For the game Force of Nature only, SplitDeck ships a `vorbisfile.dll` (32-bit) rebuilt from libvorbis 1.3.7 (https://xiph.org/vorbis/, BSD-3-Clause, Copyright (c) 2002-2020 Xiph.org Foundation) with one fix, in `py_modules/splitdeck/handlers/force-of-nature-network/`. The license (`vorbisfile-COPYING.txt`) and the complete patch (`vorbisfile-reanchor.diff`) are next to it. It takes the place of the game's own library for one session, read-only; the game's files are not modified.

For games whose handler gives each player a network of their own, SplitDeck downloads slirp4netns (https://github.com/rootless-containers/slirp4netns, GPL-2.0-or-later), the static build of its official GitHub release (pinned version, SHA-256 checked), into the player's data folder, with a SOURCE.txt pointing to its source code. SplitDeck does not ship it or modify it; it runs as a separate program for the session.

For games whose multiplayer goes through Photon and whose handler asks for it, SplitDeck downloads Luxon Server (https://github.com/niansa/LuxonServer, BSD-3-Clause) from its official GitHub release (pinned version, SHA-256 checked). It is not bundled.

For GOG editions whose multiplayer goes through GOG Galaxy and whose handler asks for it, SplitDeck downloads UniverseLAN (https://github.com/grasmanek94/UniverseLAN, MIT License, Copyright (c) 2022 Gamer_Z) from its official GitHub release, build 813, in the archive built for the game's own Galaxy SDK version (each archive's SHA-256 pinned). Its Galaxy library is mounted over the game's for the session and its server runs on the console under Proton's Wine. It is not bundled.

At runtime SplitDeck uses programs of the console, not shipped with it: gamescope, KWin (kwin_wayland), bubblewrap, D-Bus, Python and, for Windows games, a Proton build already installed on the console.

The plugin updater and temporary phone text-entry server are adapted from ROMDeck, MIT License, Copyright (c) 2026 ROMDeck Contributors. See LICENSE for the MIT permission and warranty terms.
