<p align="center">
  <a href="../README.md">Français</a> · <b>English</b>
</p>

<p align="center">
  <img src="../res/logo.svg" width="70%" alt="SplitDeck — one screen, your party">
</p>

<p align="center">
  <a href="https://github.com/GaetRekt/SplitDeck/releases"><img alt="Status: experimental" src="https://img.shields.io/badge/status-experimental-edb85b?style=for-the-badge&labelColor=101820"></a>
  <img alt="Decky Loader" src="https://img.shields.io/badge/Decky%20Loader-plugin-59b8e8?style=for-the-badge&labelColor=101820">
  <a href="../LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-8cda6a?style=for-the-badge&labelColor=101820"></a>
</p>

<p align="center"><b>Local split screen for games that lack it, from Steam's Game Mode.</b></p>

<!-- ai-notice -->
> [!IMPORTANT]
> **Made with AI, as a draft.** The code and documentation in this repository were written with the help of artificial intelligence. This is not a finished product: it is here to suggest ideas and to show what is possible. Try it, borrow from it, build on it; it comes with no warranty and no promise of support.

> [!WARNING]
> ⚠️ **Experimental project, not for production use.** Back up your data and saves before any update
> and expect bugs.
> No warranty is given.

## Contents

- [About](#about)
- [Features](#features)
- [Screenshots](#screenshots)
- [Installation](#installation)
- [Usage](#usage)
- [Settings](#settings)
- [Compatibility and limits](#compatibility-and-limits)
- [Privacy](#privacy)
- [Troubleshooting](#troubleshooting)
- [Related plugins](#related-plugins)
- [Building from source](#building-from-source)
- [License](#license)
- [Credits](#credits)

## About

**SplitDeck adds local split screen to games that only offer LAN or online multiplayer.** From Steam's Game Mode, choose an installed game, the players, their controllers and a layout: SplitDeck starts one instance of the game per player, each in its own window with its own controller and profile, then brings them into the same match. It is the idea behind PartyDeck or Nucleus Co-op, designed for the console and the controller.

**Who is it for?** Two to four people in front of the same screen (living-room PC, Linux console, Steam Deck on a TV) who want to play together a game made for several machines.

**What problem does it solve?** Many recent co-op games have no split screen: they would need one machine and one account per player. SplitDeck isolates each player (controller, home folder, Proton prefix, saves) and prepares the network join between instances, game by game, through *handlers*.

**Over 500 bundled handlers.** Each one describes a precise edition of a game and how to bring the players together. Most are made for two players, about a quarter for four. Its notes are under **Technical details**, below the chosen game: who hosts, who joins, what was not checked. A Windows game without a handler can be tried through the automatic setup.

## Features

**Split screen**

- Two players top/bottom or left/right, several three-player layouts, four players in quadrants, depending on the handler and available resources.
- One gamescope window per player inside a nested KWin, automatic placement, optional frame-rate limit per instance.
- **Picture of your choice**: game resolution (cell size, 540p, 720p, 900p or 1080p minimum) and display in the cell (proportions kept, stretched to fill without cutting anything, filled and cropped), for every game, game by game or window by window, depending on the available power. [Rendering and frame rate](../docs/HANDLERS.en.md#rendering-and-frame-rate).
- Clean exit: tracking of players still in game, bounded stop, cleanup of processes and server.

**Each player isolated**

- Controller reserved for its instance (bubblewrap sandbox filtering input devices), identification by pressing A.
- Home folder, Proton prefix and, when the game writes beside its executable, saves and game folder per profile, without touching the original.
- Some handlers translate the controller into keyboard/mouse inside that player's window only.

**Network and games**

- LAN server started with the session when the game allows it; join prepared between instances (address, code or invitation depending on the game).
- Shared or emulated Steam client for compatible handlers; the offline client is not bundled, its separate installation checks a pinned version and checksum.
- Windows games through Proton, native Linux games, Java launch (JAR, memory and home folder per player).
- **Play together with another game** (automatic setup): a GameDeck Windows game without a handler is analysed (Steam API, network fix, EOS, Photon, engine), then launched with the most likely variant. If it fails, the next variant is offered. When the players confirm they played together, the setting is kept as a handler. [Automatic setup](../docs/HANDLERS.en.md#automatic-setup).
- **Windows components per player**: Microsoft DirectPlay and D3DX9 (DirectX redistributable verified by fingerprint) and the installer's registry values, set in each player's prefix for older games that need them. [Handler reference](../docs/HANDLERS.en.md#splitdeck_prefix_components).
- **Console lines typed for each player**: for a game that only hosts, joins or picks its team from its console, SplitDeck types the host's commands, then the guests', in each player's window (xdotool). [Handler reference](../docs/HANDLERS.en.md#splitdeck_console).
- **Shared clipboard**: an invitation code copied in one player's game can be pasted (Ctrl+V) in the others' games; short text only, nothing typed into the windows (xclip). [Handler reference](../docs/HANDLERS.en.md#splitdeck_share_clipboard).
- **Text entry with the controller**: a room code, an address or a name can be typed in the game without a keyboard (hold Select and press Y, then the D-pad; Start confirms), in that player's window only. [Handler reference](../docs/HANDLERS.en.md#splitdeck_text_entry).
- **Online services replaced locally**: local Photon server, EOS Reimagined (SplitDeck build, fixed for lobby joins, which also joins guests to the host's lobby automatically: [EOS join](../docs/HANDLERS.en.md#splitdeck_eosr_auto_join)), a local PlayFab for the PlayFab sign-in and UniverseLAN for the GOG Galaxy multiplayer of GOG editions (no GOG account or Galaxy client), each inside the players' network; no publisher service is contacted. [Local PlayFab](../docs/HANDLERS.en.md#splitdeck_playfab), [GOG Galaxy](../docs/HANDLERS.en.md#splitdeck_galaxy_lan).
- Personal handlers in `~/.local/share/splitdeck/handlers/<game>/` and support for PartyDeck-format handlers. [Writing a handler](../docs/HANDLERS.en.md).

**Console integration**

- **Two-player game** Steam shortcut (“Jeu à deux” when Steam is in French) with locally generated cover, background and logo; **Play together** button on compatible Steam game pages.
- Automatic detection of Steam and GameDeck installations that match a bundled profile. You can also choose an installation manually. [Choosing the installation](../docs/INSTALLATIONS.en.md).
- Presence and joining with DeckLink: a remote friend can join the local players' match.
- Updates from a public GitHub or Gitea repository, archive checked by SHA-256; address can be typed on a phone through a QR code (see [Settings](#settings)).

## Screenshots

<p align="center"><img src="../docs/screenshots/en/a-deux.gif" width="80%" alt="Pick the players and controllers, then play together on the same screen"></p>

<table>
  <tr>
    <td width="50%"><img src="../docs/screenshots/en/preparer.jpg" alt="SplitDeck page: game, players, layout, controllers"><br><sub><b>Set up the match</b> — game, players, layout, controllers</sub></td>
    <td width="50%"><img src="../docs/screenshots/ddnet-two-players.jpg" alt="DDNet for two on one screen"><br><sub><b>DDNet</b> — two players, each with their own view and controller</sub></td>
  </tr>
  <tr>
    <td><img src="../docs/screenshots/valheim-public-network.jpg" alt="Valheim in split screen for two"><br><sub><b>Valheim</b> — two players in the same world</sub></td>
    <td><img src="../docs/screenshots/slay-the-spire-2-fight.png" alt="Slay the Spire 2 for two"><br><sub><b>Slay the Spire 2</b> — same fight, one hand each</sub></td>
  </tr>
  <tr>
    <td><img src="../docs/screenshots/openra-cnc-network.jpg" alt="OpenRA Tiberian Dawn, two bases"><br><sub><b>OpenRA</b> — two bases, independent orders</sub></td>
    <td><img src="../docs/screenshots/ddnet-three-players.jpg" alt="DDNet for three on one screen"><br><sub><b>DDNet</b> — three players on one screen</sub></td>
  </tr>
</table>

<p align="center"><sub>Screenshots taken in Gaming Mode, with made-up player profiles. Those of the interface are from December 2026.</sub></p>

## Installation

1. Install [Decky Loader](https://decky.xyz) (SteamOS or Linux in Game Mode).
2. Download `SplitDeck-vVERSION-decky.zip` from the [releases](https://github.com/GaetRekt/SplitDeck/releases).
3. In Decky: **Settings › Developer › Install plugin from ZIP**.
4. Open SplitDeck from the Quick Access panel. The page reports missing system tools.

Games and their dependencies are installed separately: no game is included in the plugin.

## Usage

1. Open SplitDeck from the Quick Access panel, then **Open Play together**. Choose a detected game, or **Choose an installed game** to pick a precise GameDeck copy.
2. Choose the number of players, the layout and, if needed, the picture.
3. Assign a controller to each player with the arrows or with **Identify: press A**; **Rumble** shows which one is which.
4. Read **Technical details**, then press **Start**. Come back to this page for every match, rather than using the Steam shortcut ([why](#compatibility-and-limits)).
5. Some games ask you to host or to enter an address in their own menus. To type a code or an address with the controller, hold Select and press Y (D-pad up/down for the character, A to keep it, B to erase, Start to confirm).
6. Quit each game normally to save. **Stop the session** closes the games and the server; this button does not replace a manual save required by the game.

## Settings

Everything is set with the controller, on the SplitDeck page:

- **Game and installation**: a game detected in Steam or GameDeck is chosen directly; **Choose an installed game** picks a precise copy when there are several. [Choosing the installation](../docs/INSTALLATIONS.en.md).
- **Players and layout**: two to four players depending on the handler; top/bottom, left/right or quadrants. Controllers are assigned with the arrows or with **Identify: press A**.
- **Picture**: a general setting, a per-game setting and, if needed, a per-window setting: game resolution (cell size, 540p, 720p, 900p or 1080p minimum) and fit in the cell (keep proportions, stretch, fill and crop). A lower resolution helps modest consoles.
- **Play together with another game**: for a GameDeck game without a handler, SplitDeck offers a launch variant, then asks after the match whether the players met; the variant that works is kept as a personal handler.
- **Updates**: installed version, check and install of a newer version. **Advanced** accepts the HTTPS address of another public GitHub or Gitea repository (`https://host/account/repository`); **Enter from phone · QR** opens a temporary page on the local network (single-use link, valid five minutes) to type that address on a phone.
- **Technical details**: the handler's notes (edition tested, who hosts, who joins, limits) and the Steam emulator version. To understand a failure, open **Session log** in the Quick Access panel.

Personal handlers (`~/.local/share/splitdeck/handlers/<game>/handler.json`) add or replace a game; their format is described in the [handler reference](../docs/HANDLERS.en.md).

## Compatibility and limits

- **Decky Loader** 3.x and 4.0; under Decky 4, the plugin stops in less than a second when Decky reloads or updates it, and a running match goes on.
- **Steam client**: interface built with `@decky/ui` 5, compatible with the December 2026 Steam client (new Game Mode); Steam's style classes are read with a fallback.
- **The "Two-player game" Steam shortcut replays the last preparation.** Before starting, it finds each controller again by its serial number, its port or its model, even when Linux numbered it differently after a restart or a re-plug. A missing controller stops the match before anything starts, with a message that says so. Two identical controllers without a serial number, plugged into other ports, are taken in the order Linux numbers them and may be swapped. For each match, preferably go through **Open Play together**, then **Start**.
- **Tools always required** (the page names the missing ones): gamescope, KWin/Plasma 6 (`kwin_wayland`), bubblewrap, `dbus-run-session`, `dbus-send` and Python 3.
- **Proton, for Windows games**: most handlers need one exact version, the one they were tested with: **GE-Proton11-12-x86_64** (381 handlers), UMU-Proton-10.0-4 (15) or GE-Proton11-19-x86_64 (9). Put it in `~/.local/share/Steam/compatibilitytools.d/`; without it, the game does not start. The other handlers accept GE-Proton, UMU-Proton or Proton Experimental.
- **Depending on the game** (the page does not always warn in advance): `7z` for the Steam emulator, which 385 handlers ask for, and for the DirectX components; `xdotool` for text typed with the controller and console lines; `xclip` or `xsel` for the shared clipboard; `fuse-overlayfs`, or a recent bubblewrap, for the per-player game copy; `xmessage` for some launchers; `openssl` for the local PlayFab; a compatible Java for JAR handlers.
- **Saves belong to the seat, not the person**: player 1 gets the "Player 1" profile. Keep the same seats from one match to the next. Changing Steam's language changes nothing: “Joueur 1” and “Player 1” are the same seat. If both folders (`Joueur_1` and `Player_1`, in `profiles/`) already exist, SplitDeck uses the current language's and leaves the other untouched; to always keep the same one, rename the one you do not want.
- **The sandbox separates controllers and profiles; it does not protect the console.** A handler can start programs: only add those whose author you know.
- Tested under Ubuntu and under CachyOS in Game Mode; other systems remain to be qualified.
- Each instance adds CPU, GPU and memory load; a Proton prefix takes about 350 MB per player. Heavy games for two need 16 GB of memory or more, sometimes temporary swap. Audio shares one output.
- Some menus and text fields still need a keyboard or pointer.
- Accounts, DRM and anti-cheat remain specific to each game; SplitDeck does not bypass them.
- Joining a friend across two separate Internet connections remains to be verified; the successful DeckLink joins (DDNet, Teeworlds) took place on one network.

## Privacy

SplitDeck has no account, no usage statistics and sends no logs.

**Stored on the console**, in the data folder Decky gives the plugin (`~/homebrew/data/SplitDeck/`, or `~/.local/share/splitdeck/` outside Decky):

- the players' profiles (`profiles/`): home folder, Proton prefix, saves and settings of each game;
- the last session and its logs (`session.json`, `session-plan.json`, `session.log`, per-player, server and network logs);
- the user's choices: picture settings (`image-settings.json`), chosen installations (`installations.json`), update repository address (`update-source.json`), the automatic setup attempt in progress;
- the Steam store categories already read by the automatic setup, with their date (`steam-categories.json`);
- in `~/.local/share/splitdeck/`: personal handlers, including those kept by the automatic setup (`handlers/auto-<game>/`), and components downloaded on demand (emulated Steam client, local Photon server, UniverseLAN, slirp4netns, DirectX components), each in its own folder, with its version;
- `eos-games.json` and `qualified.json`, in the same folder: the list of games playable by two, read by GameDeck;
- in Steam: the **Two-player game** shortcut and its artwork, generated locally.

**What goes out on the network**:

- the update check queries the public releases API of the chosen repository (Gitea or GitHub), then downloads the archive and its `.sha256` if you confirm the installation;
- a component is downloaded only when a chosen game needs it: emulated Steam client (gbe_fork, GitHub, on request), Luxon Server, UniverseLAN and slirp4netns (GitHub), Microsoft's DirectX redistributable (Microsoft's site, or its copy on web.archive.org); each file is checked against its SHA-256 fingerprint;
- the automatic setup asks the Steam store (`store.steampowered.com`, public API) once for the categories of a game whose App ID is known, to report a native split screen: only the App ID is sent, with a generic User-Agent; the answer is kept on the console and the question is not asked again. To never send it, put `{"enabled": false}` in `steam-categories.json` (the plugin's data folder) or `SPLITDECK_STEAM_CATEGORIES=0` in Decky's environment;
- phone entry opens a small HTTP server on the console's local address, for the life of the link (five minutes at most);
- during a match, SplitDeck announces the session to the DeckLink plugin if it is installed on the same console (game name, number of players, local address and port of the game server); DeckLink decides whether to share it with your friends;
- the games themselves communicate as usual. Services replaced locally (Photon, EOS, PlayFab, GOG Galaxy) do not contact the publisher; during the match, the Photon and GOG Galaxy servers may also listen on the console's local network.

## Troubleshooting

- **A tool is missing**: the SplitDeck page names it; install it with the system's package manager, then reopen the page.
- **A controller is not recognised**: choose **Identify: press A** and press A on the wanted controller; unplug unused controllers.
- **The game does not start, or only one window appears**: go back through **Open Play together** if you started from the Steam shortcut, read **Technical details** again, then `session.log` and the `player1…`, `player2…` logs in the data folder (`~/homebrew/data/SplitDeck/`). The first launch creates one Proton prefix per player and can take several minutes.
- **Out of memory** (an instance closes on its own): lower the resolution in the picture settings, choose the lowest graphics quality in each game, close other applications.
- **The players do not meet**: follow the handler notes (who hosts, who joins and through which menu). With the automatic setup, answer that the players were apart: the next variant is offered.
- **"A session is already running"**: stop the session from the SplitDeck page or quit the **Two-player game** shortcut.
- **A component is downloading** (DirectPlay, D3DX9): wait for the download to finish, then prepare the session again.
- To report a problem, include the SplitDeck version, the handler, the game edition and `session.log`.

## Related plugins

SplitDeck works alone with Steam games and your handlers.

| Plugin | What goes between them | When it is missing |
|---|---|---|
| [GameDeck](https://github.com/GaetRekt/GameDeck) | Installs PC games. SplitDeck reads its library to choose a copy, and refuses to start a match during an installation; GameDeck reads the list of games playable by two. | Only Steam games are detected; **Choose an installed game** and **Play together with another game** show an error. |
| [DeckLink](https://github.com/GaetRekt/DeckLink) | SplitDeck announces the session and its server to it: a remote friend sees the match and joins it. | No remote joining; playing together on the console does not change. |
| [ROMDeck](https://github.com/GaetRekt/ROMDeck) | Sister plugin for retro games; SplitDeck reuses its update system and phone text entry, but nothing goes between the two. | Nothing changes. |
| [ConsoleDeck](https://github.com/GaetRekt/ConsoleDeck) | Takes SplitDeck's notifications into its queue. | Ordinary Steam notifications. |
| [NovaHome](https://github.com/GaetRekt/NovaHome) | Warns that a match for two is running before resting or turning off. | Nothing changes in SplitDeck. |

The "Play together" page takes the colours of the console theme when it is installed, its own otherwise.

## Building from source

Requirements: Node.js 22 or newer and pnpm 9. The `check`, `check:contract` and `test:*` commands of `package.json` need files that are not published.

```bash
pnpm install --frozen-lockfile
pnpm build        # produces dist/index.js
```

The plugin is made of `plugin.json`, `package.json`, `main.py`, `py_modules/`, `dist/` and `res/`, placed in `~/homebrew/plugins/SplitDeck/`; Decky Loader loads it on restart. Bundled handlers live in `py_modules/splitdeck/handlers/`.

[Changelog](../CHANGELOG.en.md) · [Handler reference](../docs/HANDLERS.en.md) · [Choosing the installation](../docs/INSTALLATIONS.en.md)

## License

Code under the [MIT](../LICENSE) license, except two modified libraries shipped with their own license: EOS Reimagined (GPL-3.0) and vorbisfile (BSD-3-Clause). Games, their accounts and trademarks remain the property of their publishers.

## Credits

Details and license texts: [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

| Project | Used for | License |
|---|---|---|
| [PartyDeck](https://github.com/partydeck/partydeck) | `handler.json` format read to reuse its handlers (no code copied) | MIT |
| [gbe_fork](https://github.com/Detanup01/gbe_fork) | emulated Steam client, downloaded on the player's request (pinned version, SHA-256 checked), not bundled | LGPL-3.0 |
| [EOS Reimagined](https://github.com/anishgoyal1108/EOS-Reimagined) | Epic Online Services games for several players; SplitDeck build bundled (`py_modules/splitdeck/vendor/eos-reimagined/`: license, complete patch, build steps) | GPL-3.0 |
| [Luxon Server](https://github.com/niansa/LuxonServer) | local Photon server for Photon games (PUN 2, Realtime), downloaded on request, not bundled | BSD-3-Clause |
| [UniverseLAN](https://github.com/grasmanek94/UniverseLAN) | GOG Galaxy multiplayer without a GOG account for GOG editions (library and local server), downloaded on request, not bundled | MIT |
| [slirp4netns](https://github.com/rootless-containers/slirp4netns) | a network per player for games with a fixed port, downloaded on request, not bundled | GPL-2.0-or-later |
| [`@decky/api`, `@decky/ui`](https://github.com/SteamDeckHomebrew) | link with Decky Loader and interface | LGPL-2.1 |
| [react-icons](https://github.com/react-icons/react-icons), [qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator) | icons, QR for phone text entry | MIT |
| gamescope, KWin, bubblewrap, D-Bus, Proton | console programs used at run time, not shipped | their own licenses |
