# Writing a SplitDeck handler

[Français](HANDLERS.md) · **English**

A *handler* tells SplitDeck how to run one game several times side by side: which executable, with which arguments, which Steam identity per player, which server, which controller translation. It does not download the game and holds no game file.

This guide describes the format, every key SplitDeck really reads, a method for writing a working handler, and the most common failures. Each behaviour described points to the code that produces it.

> [!NOTE]
> A handler that loads does not prove the game can be played by two. Only a short real game for two shows it.

## Contents

- [Principles](#principles)
- [Skeletons](#skeletons)
- [Variables](#variables)
- [Key reference](#key-reference)
  - [Identity and display](#identity-and-display)
  - [Location and launch](#location-and-launch)
  - [Rendering and frame rate](#rendering-and-frame-rate)
  - [Controllers](#controllers)
  - [Steam](#steam)
  - [Other network layers: EOS and Photon](#other-network-layers-eos-and-photon)
  - [Server and joining](#server-and-joining)
  - [Files, saves and profiles](#files-saves-and-profiles)
  - [Handler folders](#handler-folders)
  - [Refused combinations](#refused-combinations)
- [Creating a handler step by step](#creating-a-handler-step-by-step)
- [Annotated examples](#annotated-examples)
- [Automatic setup](#automatic-setup)
- [Troubleshooting](#troubleshooting)

## Principles

**Format.** A handler is a `handler.json` file in PartyDeck's format (`spec_ver` 3), extended with `splitdeck_*` keys that PartyDeck ignores. The format is read by `parse` in [`handlers.py`](../py_modules/splitdeck/handlers.py).

**Location.** One folder per game, holding `handler.json`. SplitDeck reads three folders, in this order (`handler_dirs`, `load_all`):

| Order | Folder | Origin |
|---|---|---|
| 1 | `~/.local/share/splitdeck/handlers/<folder>/` | personal handlers |
| 2 | `py_modules/splitdeck/handlers/<folder>/` in the plugin | bundled handlers |
| 3 | `~/.local/share/partydeck/handlers/<folder>/` | PartyDeck handlers |

**Duplicates.** The first handler with a given name (case-insensitive) or ID wins. A personal handler therefore replaces the bundled handler with the same folder or name. How to do it, and how to pick a GameDeck installation, is in [INSTALLATIONS.en.md](INSTALLATIONS.en.md).

**ID.** The ID comes from the folder name: any character outside `A-Z a-z 0-9 . _ -` becomes `_`, 64 characters at most.

**Reading limits** (`load_all`):

- a `handler.json` larger than 256 KiB is skipped without a message;
- the file must be UTF-8 JSON.

**Errors.** An invalid handler shows in the list with the reason it was refused (200 characters). It does not hide the other handlers.

**Unknown keys.** They are ignored without a message. A typo (`splitdeck_fps_limt`) therefore goes unnoticed: proofread key names.

**Two checks.** `parse` validates the file when it is loaded. `plan.build` ([`plan.py`](../py_modules/splitdeck/plan.py)) checks, when the session is prepared, what depends on the console: files present, Proton, installed emulators.

## Skeletons

Windows game, the most common recipe (isolated Steam API per player):

```json
{
  "spec_ver": 3,
  "name": "My Game (Windows, network)",
  "author": "SplitDeck",
  "version": "1",
  "info": "Two players in the same game.",
  "path_gameroot": "",
  "steam_appid": 1234560,
  "exec": "MyGame.exe",
  "args": "-screen-fullscreen 0 -screen-width $WIDTH -screen-height $HEIGHT",
  "env": "PROTON_USE_XALIA=0 UMU_ID=0 UMU_USE_STEAM=0 WINEDLLOVERRIDES=steam_api64=n;winmm=b;onlinefix64=d",
  "use_goldberg": true,
  "max_players": 2,
  "pause_between_starts": 12,
  "splitdeck_proton": "GE-Proton11-12-x86_64",
  "splitdeck_render_size": [1280, 800],
  "splitdeck_fps_limit": 30,
  "splitdeck_steam_api_paths": ["MyGame_Data/Plugins/x86_64/steam_api64.dll"],
  "splitdeck_steam_allow_internet": true,
  "splitdeck_steam_overlay": true,
  "splitdeck_notes": "Host: ... Guest: ..."
}
```

Native Linux game with a local server:

```json
{
  "spec_ver": 3,
  "name": "My Free Game",
  "exec": "mygame",
  "path_gameroot": "~/Games/MyGame",
  "args": "+name $PROFILE +connect $SERVER",
  "max_players": 4,
  "splitdeck_server": "$GAMEDIR/mygame-server --port 27960",
  "splitdeck_join": {"protocol": "udp", "port": 27960}
}
```

Only `name` and `exec` are required.

## Variables

Arguments are split as a shell would (quotes respected), **then** variables are replaced inside each argument (`plan.arguments`). No shell is started: a path with spaces stays a single argument. Replacement is textual, longest names first (`handlers.substitute`): `$WIDTHx$HEIGHT` gives `1280x800`. An unknown variable is left as is.

| Variable | Value | `args`, `env`, `splitdeck_host_args`, `splitdeck_first_run_args` | `splitdeck_server` | `splitdeck_profile_defaults` | `splitdeck_proton_defaults` |
|---|---|---|---|---|---|
| `$PROFILE` | profile name: characters other than letters, digits, `_`, `-` replaced by `_`, 32 characters | yes | no | yes | yes |
| `$PROFILEDIR` | full path of the player's profile | yes | no | no | no |
| `$WIDTH`, `$HEIGHT` | the player's render size | yes | no | yes | yes |
| `$RESOLUTION` | `<width>x<height>` | yes | no | no | no |
| `$INSTANCECOUNT` | number of players in the session | yes | yes | no | no |
| `$INSTANCENUM` | the player's rank, 1 to 4 | yes | no | no | yes |
| `$GAMEDIR` | game folder | yes | yes | no | no |
| `$HOSTHOME` | the console's real home folder | yes | no | no | no |
| `$HANDLERDIR` | handler folder | yes | yes | no | no |
| `$SPLITDECKDIR` | the plugin's scripts folder (`py_modules/splitdeck`) | yes | yes | no | no |
| `$SERVER` | `host:port` to join (host only without `splitdeck_join`); IPv6 in brackets | yes | no | no | no |
| `$SERVER_HOST`, `$SERVER_PORT` | host and port, separately | yes | no | no | yes |
| `$HOST_STEAMID` | player 1's emulated Steam64 ID (with the Steam emulator or a lobby), to join `steam.<id>` | yes | no | no | no |
| `$STEAM_EMULATOR` | folder of the installed Steam emulator (empty otherwise) | no | yes | no | no |
| `$SERVERHOME` | the server's own folder in SplitDeck's data | no | yes | no | no |
| `$PROTON` | folder of the Proton chosen for the clients (empty for a native game) | no | yes | no | no |

`$STEAMID`, the player's emulated Steam ID, only exists in `splitdeck_windata_dirs` (`runner.prepare_windata_dirs`).

The lines of [`splitdeck_console`](#splitdeck_console) get the same variables as `args`.

Sources: `plan.build` (the `values` dictionary, the server command, `profile_defaults`, `proton_defaults`).

## Key reference

Each entry gives:

- **Type** and **default**: the value used when the key is absent.
- **Effect**: what SplitDeck really does, with file and function.
- **Refused**: the error message, quoted in French as the code writes it. The plugin translates only some of them on screen (`src/i18n.ts`).
- **Example**: taken from a bundled handler, folder in brackets.

The text fields `name`, `author`, `version`, `info`, `path_gameroot`, `runtime`, `exec`, `args` and `env` are converted to text, stripped of null characters and **cut at 400 characters without warning** (`handlers._clean`). So are `splitdeck_server`, `splitdeck_host_args` and `splitdeck_first_run_args`. `splitdeck_notes` is cut at 1,600 characters (`handlers.NOTES_MAX`, since 0.3.220; 600 before).

### Identity and display

#### `spec_ver`

- **Type**: integer · **Default**: `0`
- **Effect**: format version. Only the upper bound is checked (`parse`, `SPEC_MAX = 3`).
- **Refused**: « Spec N non prise en charge » above 3; « spec_ver : nombre attendu » or « nombre invalide » for a boolean, an object or a non-integer number.
- **Example** (every bundled handler): `"spec_ver": 3`

#### `name`

- **Type**: text, required
- **Effect**: name shown in the game list. Also used to recognise a DeckLink friend's game when it has no Steam ID (`decklink.match_handler`). Two handlers with the same name: the first one read wins.
- **Refused**: « Nom manquant ».
- **Example** (`hammerting-network`): `"name": "Hammerting (Windows, network)"`. Bundled handlers follow `<Game> (Windows, network)` or `<Game> (Linux, network)`.

#### `author`, `version`

- **Type**: text · **Default**: empty
- **Effect**: none. Read and kept, never used by SplitDeck.
- **Example** (every bundled handler): `"author": "SplitDeck"`, `"version": "1"` (values seen: `"1"`, `"2"`, `"3"`).

#### `info`

- **Type**: text · **Default**: empty
- **Effect**: sent to the interface (`main.get_state`), which does not show it today (`src/index.tsx`). One descriptive sentence is enough.
- **Example** (`repo-network`): `"info": "Two players in the same lobby, through a Photon server started on this console."`

#### `splitdeck_notes`

- **Type**: text · **Default**: empty · **Limit**: 1,600 characters (600 before 0.3.220)
- **Effect**: instructions shown, once the game is chosen, in the « Technical details » fold, below the chosen game (`src/index.tsx`, `TechDetails`). Text past 1,600 characters is cut without warning (`parse`); a test checks that no bundled note is cut.
- **Example** (`house-flipper-2-network`): « Each player creates a profile. Host: Co-op > Create lobby (six-letter code), Continue, then Sandbox > New property > name > Create. Guest: Co-op, type the host's code in Lobby code, Join. … »
- **Tip**: start with the host/guest steps, end with the limits. Bundled handlers write their notes in English.

#### `max_players`

- **Type**: integer · **Default**: `4` · **Bounds**: brought between 2 and 4 without error
- **Effect**: highest number of players offered. `plan.build` refuses a larger session; `splitdeck_local_hosts` must have exactly as many entries.
- **Refused**: « max_players : nombre attendu » or « nombre invalide »; « Trop de joueurs pour ce jeu » at preparation.
- **Example** (`openarena`): `"max_players": 4`. The vast majority of bundled handlers declare 2.

#### `splitdeck_min_players`

- **Type**: integer from 1 to `max_players`. The backend defaults to `1`. The SplitDeck panel offers two or more players.
- **Effect**: number of local players required to start a game. The panel selects this minimum automatically when the current player count is lower. A single guest can still join an existing DeckLink session.
- **Example** (`bombanana-network`): `"splitdeck_min_players": 3` and `"max_players": 3` require exactly three players.

### Location and launch

#### `path_gameroot`

- **Type**: text (`~` accepted) · **Default**: empty
- **Effect**: game folder. Used if it exists. Otherwise SplitDeck looks for `appmanifest_<steam_appid>.acf` in the Steam libraries and takes its `installdir` (`handlers.game_root`). If `exec` is not directly in that folder but in **exactly one** of its subfolders, that subfolder becomes the game folder (`handlers.exec_folder`). Choosing a GameDeck installation on the page replaces this folder (`installations.apply`).
- **Example** (`supertuxkart`): `"path_gameroot": "~/Games/SuperTuxKart-1.5-linux-x86_64"`; (`openarena`): `"/usr/games"`. Empty for a Steam or GameDeck game.

#### `steam_appid`

- **Type**: positive integer or `null` · **Default**: `null`
- **Effect**:
  - finds the game in the Steam libraries (`handlers.game_root`);
  - the game's identity for the Steam emulator: `steam_appid.txt`, `SteamAppId`, `SteamGameId` (`steamemu.player_setup`);
  - **Split screen** button on this game's Steam page (`main.steam_page_info`);
  - recognises a DeckLink friend's game (`decklink.match_handler`).
- **Trap**: a string (`"760650"`), zero or a negative number become `null` **without error** (`parse`). With `use_goldberg`, preparation then fails.
- **Refused** (preparation): « Émulateur Steam demandé sans identifiant Steam du jeu (steam_appid) ».
- **Example** (`hammerting-network`): `"steam_appid": 760650`

#### `exec`

- **Type**: text, required, relative to the game folder
- **Effect**: executable started for each player. Its extension sets the mode (`parse`):
  - `.exe`, `.bat`, `.cmd`: Windows game, started with `proton run`;
  - `.jar` with `splitdeck_java_heap_mb`: started with `java -jar`;
  - anything else: native Linux executable.
- **Refused**: « Exécutable manquant »; « Chemin d'exécutable invalide » for an absolute path or one containing `..`. At preparation: « Jeu non installé à l'emplacement du handler » if the file is missing.
- **Example** (`out-of-ore-network`): `"exec": "OutOfOre/Binaries/Win64/OutOfOre-Win64-Shipping.exe"`

#### `args`

- **Type**: text · **Default**: empty
- **Effect**: game arguments, split then completed with the [variables](#variables) (`plan.arguments`). An unclosed quote makes preparation fail: `parse` does not split `args` in advance.
- **Example** (`repo-network`): `"args": "-screen-fullscreen 0 -screen-width $WIDTH -screen-height $HEIGHT"` (Unity); (`out-of-ore-network`): `"-windowed -ResX=$WIDTH -ResY=$HEIGHT"` (Unreal).

#### `env`

- **Type**: text, a list of `NAME=value` · **Default**: empty
- **Effect**: each player's environment variables. Values receive the [variables](#variables). Order of application in `plan.build`:
  1. SplitDeck's base settings (the profile's `HOME`, `SDL_JOYSTICK_HIDAPI=0`, `BROWSER=true`…);
  2. the handler's `env`, which can therefore replace them;
  3. Proton settings (`STEAM_COMPAT_DATA_PATH`…);
  4. Steam emulator settings, which **replace** `SteamAppId` and `SteamGameId` with `steam_appid`.
- **Refused**: « Variable d'environnement invalide » if an item is not `NAME=value`.
- **Example** (`repo-network`): `"env": "PROTON_USE_XALIA=0 SteamAppId=3241660 SteamGameId=3241660 UMU_ID=0 UMU_USE_STEAM=0 WINEDLLOVERRIDES=steam_api64=n;winmm=b;onlinefix64=d"`.
- **Good to know**: in `WINEDLLOVERRIDES`, `n` loads the game's library, `b` Wine's own, `d` disables it. `onlinefix64=d` turns the network-fix loader off; `onlinefix64=n` keeps it (SteamStub recipe).

#### `runtime`

- **Type**: `""`, `"scout"`, `"soldier"`, `"sniper"` or `"steamrt4"` · **Default**: `""`
- **Effect**: none on the launch. The value is only validated; a non-empty value forbids `splitdeck_java_heap_mb` (`parse`).
- **Refused**: « Runtime inconnu ».
- **Example** (`killingfloor-network`): `"runtime": ""`

#### `splitdeck_native_engine`

The `chocolate-heretic` and `chocolate-hexen` values start the corresponding system engine from `/usr/games` or `/usr/bin`. `exec` is still the executable supplied with the game and identifies its GameDeck installation. Arguments refer to game data through `$GAMEDIR`, for example `game/heretic.wad`. Preparation reports the engine name if its binary is missing. This option applies to Linux games that use the system runtime.

#### `splitdeck_gamedeck_executable`

Optional relative path reported by GameDeck when the SplitDeck handler launches a different executable from the same installation. Both files must be inside the same game root and the Steam AppID must match. SplitDeck launches the file declared in `exec`.

#### `splitdeck_workdir`

- **Type**: relative path · **Default**: `"."`
- **Effect**: working folder of the game, of its first run and of the prefix setup. `exec`, `$GAMEDIR` and `game_null_paths` stay relative to the game folder. The server keeps the game folder.
- **Refused**: « Dossier de travail relatif invalide » (absolute, `..`, `\`, over 400 characters). At preparation: « Dossier de travail absent ou hors du jeu » (`plan.build`, links resolved).
- **Example** (`killingfloor-network`): `"splitdeck_workdir": "System"`; (`deep-rock-galactic-network`): `"FSD/Binaries/Win64"`.

#### `splitdeck_proton`

- **Type**: folder name (letters, digits, space, `. _ + -`, 128 characters) · **Default**: empty
- **Effect**: exact Proton version for a Windows game (`main.find_proton`). Looked up in Steam's `compatibilitytools.d`, then in `steamapps/common/<name>`. If missing, preparation is refused, with no fallback to another version. Without this key: the first `GE-Proton*` folder in alphabetical order, then `UMU*`, then the others, then *Proton - Experimental*.
- **Refused**: « Nom de version Proton invalide »; « Proton introuvable : <name> ».
- **Example**: `"splitdeck_proton": "GE-Proton11-12-x86_64"` (most bundled Windows handlers); (`forewarned-network`): `"UMU-Proton-10.0-4"`.
- **Good to know**: a prefix upgraded by a newer Proton is never downgraded. SplitDeck then creates a `pfx-<Proton>` prefix next to it for this game, filled once with the player's Windows data (`plan.prefix_dir`, `runner.seed_prefix`).

#### `splitdeck_java_heap_mb`

- **Type**: integer from 256 to 8192 · **Default**: absent
- **Effect**: runs `java -Xmx<N>m -Duser.home=<profile>/home -jar <exec>` (`plan.build`). `java` must be in `PATH`.
- **Refused**: « Mémoire Java invalide : entier entre 256 et 8192 Mo attendu »; « Lancement Java réservé à un fichier JAR natif » (exec not `.jar`, or `runtime` not empty); « Java introuvable : installer le runtime requis par ce jeu ».
- **Example** (`necesse-java`): `"splitdeck_java_heap_mb": 3072`

#### `splitdeck_community_launcher`

- **Type**: `""`, `"plutonium-t4sp"` or `"plutonium-t5sp"` · **Default**: `""`
- **Effect**: starts the Plutonium client already prepared by GameDeck instead of the game, with one `storage` folder per profile (`community.resolve`, `community.arguments`). Nothing is downloaded.
- **Refused**: « Lanceur communautaire inconnu »; « Configuration incompatible avec ce lanceur Plutonium » (see [refused combinations](#refused-combinations)); « Client Plutonium absent ou invalide : le préparer dans GameDeck, puis réessayer »; « Base incomplète : zone/… manque ».
- **Example** (`cod-waw-plutonium`): `"splitdeck_community_launcher": "plutonium-t4sp"` with `"exec": "CoDWaW.exe"`.

#### `splitdeck_keep_window`

- **Type**: boolean · **Default**: `false`
- **Effect**: keeps a small `xmessage` window in the player's sandbox while a launcher hands over to the game (`keep_window.py`). Prevents some gamescope versions from stopping when the last window closes.
- **Refused**: « splitdeck_keep_window doit être un booléen »; « Ce handler nécessite xmessage pour la transition du lanceur ».
- **Example** (`the-forest-network`, `left4dead2`, `trine2-linux`): `"splitdeck_keep_window": true`

#### `splitdeck_unity_dialog`

- **Type**: boolean · **Default**: `false`
- **Effect**: for Unity games (4.x to 2019.2) that open their configuration dialog before the game, « <Game> Configuration » (resolution, a « Windowed » box, « Play! » and « Quit » buttons), and wait for a click. Instead of the game, Proton starts a small Windows program that SplitDeck writes in its data folder (`unity-dialog.exe`, `unity_dialog.py`). This program starts the game with the same arguments, in the same folder. In the player's prefix, it ticks « Windowed » if needed, then sends « Play! » to the dialog in Win32 messages, as a click would. It looks for the dialog for at most 300 s and sends « Play! » at most four times. It then waits for the game and returns its exit code. Without the dialog, it only waits for the game. No key goes through X11. The swap from this dialog to the game's window stopped gamescope 3.16.20 (code −6, « IWaitable hung up »): the automatic setup therefore also sets `splitdeck_keep_window`.
- **Clue**: `<Game>_Data/ScreenSelector.bmp` (Unity 4) or `<Game>_Data/ScreenSelector.png` (Unity 5 and later), the dialog's banner. No Unity argument skips it: `-show-screen-selector` only forces it, and `-screen-fullscreen 0 -screen-width … -screen-height …` did not prevent it (TerraTech, Unity 2018.4). What the dialog saves in the registry (`HKCU\Software\<Company>\<Product>`, `Screenmanager …`) only fills it in.
- **Refused**: « splitdeck_unity_dialog doit être un booléen »; « Fenêtre de configuration Unity réservée aux jeux Windows ».
- **Example**: set by the automatic setup when the banner is there (TerraTech 1.5.1, edition with a network fix). `"splitdeck_unity_dialog": true`

#### `splitdeck_launch_dialog`

- **Type**: `true`, or an object `{"button": "…", "title": "…"}` (both fields optional) · **Default**: absent (`false`)
- **Effect**: for games that open, before the game, a Windows launch dialog waiting for « OK »: a renderer or resolution choice. Example: Total War: SHOGUN 2, « A DirectX 11 compatible graphics adapter has been detected. Select one of the following modes: », « DirectX 9 » and « DirectX11 » radio buttons, a single « OK » button. The same small program as for `splitdeck_unity_dialog` starts the game, then looks in the player's prefix for a visible `#32770` window and accepts it in Win32 messages (`launch-dialog.exe`, `unity_dialog.py`). Same bounds: 300 s of search, at most four commands, then it waits for the game and returns its exit code. Nothing is ticked: the choice the game offers is kept (DirectX11 for SHOGUN 2).
  - `true`: only a **choice dialog** is accepted. It has no input field (`Edit`). It has at least one radio button or drop-down list (`ComboBox`). It has at most two push buttons. The button sent is `IDOK`, else the default button, never `IDCANCEL`. A message box (a text and buttons) is never a choice dialog: error messages are not accepted.
  - `"button"`: the exact text of the button to send, with its `&` if it has one (Wine compares without case). The choice rule is then lifted; only the absence of an input field is still required. Keep it for a known dialog: an error box carrying that button would be accepted too.
  - `"title"`: part of the dialog's title, without case; other windows are ignored.
- **Clue**: the dialog is often among the executable's resources: the automatic setup reads them (see [Automatic setup](#automatic-setup)). Otherwise, both instances stay on the same small window at start.
- **Refused**: « splitdeck_launch_dialog : true ou objet {"button", "title"} attendu »; « splitdeck_launch_dialog : texte de bouton invalide (1 à 64 caractères) »; « splitdeck_launch_dialog : titre invalide (1 à 120 caractères) »; « Fenêtre de lancement réservée aux jeux Windows »; « splitdeck_launch_dialog et splitdeck_unity_dialog : une seule fenêtre de lancement par handler ».
- **Example**: set by the automatic setup for Total War: SHOGUN 2, with `splitdeck_keep_window`: `"splitdeck_launch_dialog": true`. Named button: `"splitdeck_launch_dialog": {"button": "Launch", "title": "Settings"}`.

#### `splitdeck_prefix_setup`

- **Type**: list of at most 4 objects `{"exe": path, "args": text}` · **Default**: `[]`
- **Effect**: the game's Windows programs (Visual C++ redistributables…) run once in each player's prefix, before their first launch, through the same Proton and sandbox (`prefix_setup.commands`, `runner.setup_prefix`). 300 s per program. Accepted codes: 0, 1638, 3010 and their truncated values 102 and 194. A failure is logged, the game still starts, and a later launch tries again. Adding a program to the list makes it run in profiles already prepared (`prefix_setup.marker_name`).
- **Refused**: « splitdeck_prefix_setup : liste de 4 programmes au plus attendue »; « … {"exe": chemin, "args": texte} attendu »; « … programme Windows relatif au jeu attendu » (`.exe` or `.msi`, no `\`, `..` or absolute path); « … arguments invalides » (over 200 characters); « splitdeck_prefix_setup réservé aux jeux Windows ».
- **Example**: no bundled handler uses it. Syntax from the tests (F.E.A.R. 3): `"splitdeck_prefix_setup": [{"exe": "redist/VCRedist/vcredist_x86.exe", "args": "/q"}]`. Never put `DXSETUP` there: it installs libraries Proton already provides (Steam games).

#### `splitdeck_directplay_exit`

- **Type**: boolean · **Default**: `false`
- **Effect**: closes the DirectPlay broker `dplaysvr.exe` if it keeps Proton running after the game executable exits. SplitDeck must observe the game exit and identify exactly one broker with the seat’s tag in its private Wine prefix. Instance exit codes are preserved.
- **Requirements**: Linux with pidfd and a direct Windows launch per seat. Incompatible with a shared Steam client, native mode, community launchers, Steam windows and launch dialog assistance.

#### `splitdeck_prefix_components`

- **Type**: list among `"directplay"`, `"d3dx9_24"` to `"d3dx9_42"`, `"d3dx9_43"` and `"d3dcompiler_43"` (six at most) · **Default**: `[]`
- **Effect**: `directplay` installs Microsoft DirectPlay in each player's prefix, once per prefix, before the programs of `splitdeck_prefix_setup` and the game: Wine's DirectPlay can neither host nor join a game (`DPERR_UNSUPPORTED`). The DirectX redistributable of February 2010 (`directx_feb2010_redist.exe`, SHA-256 `f6d191e89a963d7cca34f169d30f49eab99c1ed3bb92da73ec43617caaa1e93f`) is downloaded once when the session is prepared (Microsoft's link, then its archived copy), its fingerprint checked, and the eight DirectPlay files of its `dxnt.cab` extracted with `7z` (or `cabextract`) into `~/.local/share/splitdeck/directplay/feb2010`; nothing ships with SplitDeck. For each player, like winetricks' `directplay` verb (`runner.install_components`): the prefix is created if needed, the eight files copied into `drive_c/windows/syswow64` (`system32` for a 32-bit prefix; a link to Proton is replaced, never written through), the DLLs set to native (`HKCU\Software\Wine\DllOverrides`, imported by `regedit`), then `regsvr32` on `dplayx.dll`, `dpnet.dll`, `dpnhpast.dll` and `dpnhupnp.dll`. A failure is logged, the game still starts and the next session tries again; the prefix is marked only on success (`prefix_components.marker_name`), and the install is done again if the files are no longer in place. The automatic setup adds the key when the executable or a library next to it imports `dplayx.dll` or holds a DirectPlay 4 or 8 class id (`services.directplay`), with `PROTON_USE_XALIA=0`, `splitdeck_directplay_exit` and 8 s between launches.
- **D3DX9** (13/12/2026): `d3dx9_NN` installs Microsoft's D3DX9 library of that version, extracted from the same redistributable (cabinets `Apr2005_d3dx9_25_x86.cab`, `…_x64.cab`, etc.; `d3dx9_43` is not in it) into `~/.local/share/splitdeck/directplay/feb2010-d3dx9/{x86,x64}`, the first time each version is needed. For each player, the 32-bit library is copied into `syswow64` (`system32` for a 32-bit prefix) and the 64-bit one into `system32` of a 64-bit prefix, with no registry entry: a player's prefix serves all their games, so this game's session adds `d3dx9_NN=n,b` to its `WINEDLLOVERRIDES` (a handler's own value for that library wins). Wine's D3DX9 cannot compile HLSL text shaders (Age of Empires III: black 3D scenes with DXVK and with WineD3D). The automatic setup adds the key when the executable names `d3dx9_NN.dll` or a library next to it imports it, and the game ships it neither next to the executable nor at its root. Unlike the `@d3dx` variant, which runs the DXSETUP.exe shipped with the game, nothing is needed from the game.
- **June 2010** (24/12/2026): `d3dx9_43` and `d3dcompiler_43` come from the June 2010 DirectX redistributable (`directx_Jun2010_redist.exe`, 100 MB, Microsoft's link then its archived copy), downloaded only when a game asks for them. Microsoft re-signed that file: both known copies are accepted, and the fingerprints of their cabinets (`Jun2010_d3dx9_43_x86.cab`, `Jun2010_D3DCompiler_43_x86.cab` and their x64 versions) are what is checked. Same handling as D3DX9: copied into each player's prefix, `NAME=n,b` in that game's own `WINEDLLOVERRIDES`. Wine's `d3dcompiler_43` cannot compile SlimDX's effects (Force of Nature: « E5017 … Unsupported assignment type for state VertexShader », then `E_NOTIMPL`).
- **Refused**: « splitdeck_prefix_components : liste parmi directplay, d3dx9_24 à d3dx9_42, d3dx9_43, d3dcompiler_43 attendue »; « splitdeck_prefix_components réservé aux jeux Windows avec des préfixes privés » (Linux game, shared Steam client or native mode). When preparing: « Composants Microsoft (DirectPlay, D3DX9) : 7z ou cabextract est nécessaire pour extraire le redistribuable DirectX (paquet p7zip ou cabextract) »; « Installation de DirectPlay impossible : … » or « Installation de D3DX9 impossible : … » (download, fingerprint, extraction).
- **Example**: no bundled handler uses it yet. Stronghold Crusader HD, GTA 2 or System Shock 2: `"splitdeck_prefix_components": ["directplay"]`, with `"splitdeck_directplay_exit": true`. Age of Empires III: `"splitdeck_prefix_components": ["d3dx9_25"]`.

#### `splitdeck_registry`

- **Type**: list (32 at most) of `{"key": key, "name": name, "value": text or integer}` objects · **Default**: `[]`
- **Effect**: registry values the game's installer would have written, put once in each player's prefix before the game (`registry.reg_text`, `runner.write_registry`): a `.reg` file (UTF-16) written into `drive_c/windows/temp`, imported by `regedit /S` through the same Proton and sandbox, after creating the prefix if needed. `key` starts with `HKEY_LOCAL_MACHINE\Software\` or `HKEY_CURRENT_USER\Software\` (`HKLM`, `HKCU` accepted); an empty `name` is the default value; text is `REG_SZ`, an integer `REG_DWORD`. `$GAMEDIR` in a text becomes the game folder's Windows path (`Z:\…`). In a 64-bit prefix, a value under `HKLM\Software\X` is also written under `HKLM\Software\Wow6432Node\X`: a 32-bit game reads that view (`HKCU\Software` is shared by both views). The prefix is marked with the file's fingerprint (`registry.marker_name`, in `pfx`): a changed list, another game folder or a recreated prefix writes the values again. A failure is logged and the game still starts. Automatic setup does not add it; it recognises « Game isn't properly installed » (signature `registry`).
- **Refused**: « splitdeck_registry : liste de 32 valeurs au plus attendue »; « … seules les racines HKEY_LOCAL_MACHINE et HKEY_CURRENT_USER sont acceptées »; « … clé sous Software\ attendue »; « … clé réservée à Wine ou à Windows » (`Software\Wine`, `Microsoft`, `Classes`, `Policies`, `Valve`, `Clients`, `RegisteredApplications`); « … valeur en double »; « splitdeck_registry réservé aux jeux Windows avec des préfixes privés ».
- **Example**: `earth-2160-lan` (Earth 2160 GOG): `"splitdeck_registry": [{"key": "HKEY_LOCAL_MACHINE\\Software\\Reality Pump\\Earth2160\\FileSystem", "name": "DataPath", "value": "$GAMEDIR"}]`.

#### `splitdeck_first_run_args`

- **Type**: text · **Default**: empty
- **Effect**: one first run of the game per profile, with these arguments instead of `args`, before the real launch (`plan.build`, `runner.first_run`). 90 s limit. Only exit code 0 marks the profile as ready. **A failure stops the session**: « Initialisation du joueur N échouée ».
- **Example** (`supertuxkart`): `"splitdeck_first_run_args": "--init-user --windowed --screensize=$RESOLUTION"`

#### `pause_between_starts`

- **Type**: number (decimals accepted) · **Default**: `0.5` · **Bounds**: brought between 0 and 120 s
- **Effect**: wait between one player's start and the next, never after the last one (`runner.inner`). A value of 0 behaves like 0.5 (`float(plan.get('pause') or 0.5)`). Other waits add to it, without any setting:
  - before each player, up to 60 s for 3 GiB of memory to be free (`runner.wait_for_memory`);
  - after a new Proton prefix, up to 180 s for `system.reg` to appear (`runner.inner`).
- **Refused**: « pause_between_starts : nombre attendu » or « nombre invalide ».
- **Example** (`repo-network`): `"pause_between_starts": 12`; (`insurgency-coop`): `60`, time for the host to load its map.

### Rendering and frame rate

#### Players' choice: « Image »

Under step « 2 · Joueurs et disposition », the **Image** fold shows the current choice on one line and lets the players change it, for every game (general setting) or for the chosen game (« Comme le réglage général » by default). The choice is kept in `image-settings.json`, in SplitDeck's data folder (`py_modules/splitdeck/image.py`).

- **Game resolution**: game's own (default: `splitdeck_render_size` when present, else the cell under `splitdeck_render_max`), cell size (lightest), 720p minimum, 1080p minimum (heaviest). At 720 or 1080, the height is at least that value and the width follows the cell's shape, held between 4:3 and 16:9: a 1280×400 cell renders at 1280×720 at 720p, a 1920×540 cell at 1920×1080 at 1080p. 720p never exceeds the screen's size; 1080p may. `splitdeck_min_height` stays a minimum in every case; `splitdeck_render_size` and `splitdeck_render_max` only apply with the game's own choice.
- **Display in the cell**: game's own (default: the handler's `splitdeck_gamescope_stretch`), keep proportions (`-S fit`, black bars), stretch to fill (`--force-composition -S stretch`), fill and crop (`--force-composition -S fill`, offered only when gamescope's help lists it; proportions are kept otherwise).
- The session log states, for each player, the rendered resolution, the cell and the applied choice. The higher the resolution, the more power the game needs; two games at once double the load.

#### `splitdeck_render_size`

- **Type**: `[width, height]`, integers, width 320–3840, height 200–2160 · **Default**: absent
- **Effect**: fixed render resolution; gamescope scales it into the player's cell (`gamescope -w/-h`). `$WIDTH`, `$HEIGHT` and `$RESOLUTION` take this size. Wins over `splitdeck_min_height` (`plan.build`).
- **Refused**: « Résolution de rendu invalide : [largeur, hauteur] attendue ».
- **Example** (`hammerting-network`): `"splitdeck_render_size": [1280, 800]` (the most common value); `[960, 600]` for heavy games (`lens-island-network`).

#### `splitdeck_render_max`

- **Type**: `[width, height]`, integers, width 320–7680, height 200–4320 · **Default**: absent
- **Effect**: render ceiling. The game renders at its cell's size (`layouts.render_size`), scaled down keeping its proportions when it exceeds this ceiling (`layouts.fit_within`). No effect with `splitdeck_render_size`, which still wins.
- **Refused**: « Résolution de rendu maximale invalide : [largeur, hauteur] attendue ».
- **Example** (automatic setup, since 0.3.316): `"splitdeck_render_max": [1920, 1080]`. In « Haut / bas » on a 1920×1080 screen, each player renders at 1920×540. An automatic setup saved before 0.3.316 with a fixed `[1280, 800]` is read the same way; its `[960, 600]` (memory) stays fixed.

#### `splitdeck_gamescope_stretch`

Boolean, `false` by default. Enabling this option adds `--force-composition -S stretch` to each player's Gamescope command. The image fills its cell on both axes. If the aspect ratios differ, the image changes proportions. The Bulletstorm handler uses this option to keep the full HUD visible in both horizontal cells.

#### `splitdeck_min_height`

- **Type**: integer · **Default**: `0` · **Bounds**: brought between 0 and 2160
- **Effect**: minimum render height. If the cell is lower, rendering is enlarged keeping its proportions, then scaled down by gamescope (`layouts.render_size`). The actual minimum is always 360 (`layouts.MIN_HEIGHT`): a smaller value changes nothing. Ignored with `splitdeck_render_size`.
- **Example** (`supertuxkart`): `"splitdeck_min_height": 480`; `720` in several bundled handlers.

#### `splitdeck_fps_limit`

- **Type**: integer from 15 to 240 · **Default**: absent
- **Effect**: `-r N --framerate-limit N` in the player's gamescope command (`plan.build`). For a Windows game, `fps_limit.py` also adds `dxvk.maxFrameRate`, `dxgi.maxFrameRate` and `d3d9.maxFrameRate` to `DXVK_CONFIG`; no effect outside DXVK. Applies to the first run, not to the server.
- **Refused**: « Limite FPS invalide : entier entre 15 et 240 attendu ».
- **Example** (`repo-network`): `"splitdeck_fps_limit": 30` (the most common value).

### Controllers

Each player only sees their own controller: `/dev/input` is emptied in their sandbox, then only their `event` and `js` nodes are put back; the other players' `hidraw` nodes point to `/dev/null` (`plan._bwrap`).

**Games that only read the first controller.** In each instance, the player's controller is the only one visible: it is therefore the first one, for XInput (slot 0 under Proton), SDL (index 0), DirectInput and `/dev/input/js0`. Such a game needs no setting. The keyboard and mouse do not come from `/dev/input` but from the instance's own X server (its gamescope's Xwayland). Exception: with the shared Steam client (`splitdeck_share_steam_client`), Steam Input may present its own virtual controllers (see `SDL_GAMECONTROLLER_ALLOW_STEAM_VIRTUAL_GAMEPAD` in `plan.build`).

**Focus.** The nested KWin gives keyboard focus to the window under the real pointer (`FocusFollowsMouse`). The controller and its translation do not go through that focus: each game reads its controller even when another cell has the focus, and the translation writes into its own player's X server only. Some games (Unity, DirectInput in foreground mode) still ignore their input when their Windows window loses activation; a click in the cell (A or RT with a translation) gives it back. Seen during the campaign, exact cause not isolated.

#### `splitdeck_input_map`

- **Type**: name of a translation profile · **Default**: empty
- **Effect**: `input_mapper.py` reads the player's controller and sends keys and clicks to their instance's X server only, through XTest. No global virtual keyboard. Needs libX11 and libXtst. A lost controller does not close the game: its keys are released, and the same controller is taken back when it returns (same identity; else the same serial number, or, without one, the same model appearing since the loss). Events dropped by the kernel (`SYN_DROPPED`) make the controller's whole state be read again. The pointer only moves by relative motion (`XTestFakeRelativeMotionEvent`), which DirectInput games follow (Far Cry 2's cursor). During a session, every key and button stays down at least 0.1 s (`input_mapper.MIN_HOLD`): a game that reads the keyboard and mouse state once per frame does not miss a short press. No uinput virtual mouse is used: the session's compositor would see it, and it would move every player's pointer. Common behaviour (`input_mapper.Mapping`):
  - left stick: WASD (coarse pointer for the pointing profiles: `torchlight2`, `buckshot`, `liarsbar`, `openra`, `lix`, `opendungeons`, `boswars`, `freeciv`);
  - right stick: pointer;
  - RT: left click; LT: right click;
  - D-pad: slots 1 to 4 (with variants);
  - buttons: the profile's table. Codes: 304 A, 305 B, 307 X, 308 Y, 310 LB, 311 RB, 314 Back, 315 Start, 317 L3, 318 R3.

  A few profiles differ (`waw`, `murky`, `daledawson`, `lockdown`, `fastfood`, `buckshot`, `liarsbar`): read `Mapping.desired` and `Mapping.motion`.
- **Available profiles** (49, `input_mapper.PROFILES`): `apico`, `atlyss`, `avorion`, `besiege`, `boswars`, `buckshot`, `carriercommand`, `cosmoteer`, `cuffbust`, `daledawson`, `demonologist`, `digordie`, `doorkickers2`, `escapesim`, `fastfood`, `freeciv`, `freedm`, `fromthedepths`, `frozenheim`, `generic`, `ghostexile`, `godsworn`, `hammerting`, `hypersomnia`, `insilence`, `keplerth`, `killingfloor`, `labyrinthine`, `liarsbar`, `lix`, `lockdown`, `longdrive`, `memoirs`, `muck`, `murky`, `necesse`, `openarena`, `opendungeons`, `openra`, `opensoldat`, `openspades`, `outofore`, `pulsar`, `saleblazers`, `starbound`, `stormworks`, `torchlight2`, `unvanquished`, `waw`.
- **Refused**: « Conversion manette inconnue »; « Conversion manette incompatible avec le mode natif ».
- **Example** (`hammerting-network`): `"splitdeck_input_map": "hammerting"`. The `muck` profile (A Space, B Ctrl, X E, Y Tab, LB Shift, RB Q, Back Tab, Start Escape) is the generic base of about twenty handlers.
- **Adding a profile**: edit `PROFILES` in `input_mapper.py`. A personal handler cannot define one.
- **Profile details** and the handlers using them: `PROFILES` in `py_modules/splitdeck/input_mapper.py`.

#### `splitdeck_input_map_only`

- **Type**: boolean · **Default**: `false`
- **Effect**: the game sees no controller at all (empty `/dev/input`, `hidraw` hidden); only the translation reads the controller (`plan._bwrap`, `hide_controller`). Stops a game from receiving both the controller and its translation.
- **Refused**: « splitdeck_input_map_only nécessite une conversion manette et un booléen ».
- **Example** (`out-of-ore-network`): `"splitdeck_input_map_only": true`

#### `splitdeck_text_entry`

- **Type**: boolean · **Default**: `true`
- **Effect**: text entry with the controller (`pad_text_entry.py`), to type a room code, an address or a name without a keyboard: in a session, Steam's keyboard does not reach the nested displays. Available to every player, whether the game reads the controller itself or through a translation (`splitdeck_input_map`). Controls:
  - **hold Select (Back, View) and press Y**: enter the mode; the same combination leaves it without Enter;
  - D-pad up/down: the current character changes within its group, looping (digits, A–Z, a–z, then `. - _ : / @` and space); it shows in the game's own field (BackSpace, then the new character). A new position starts from the previous character; up and down stay in the group, so a numeric field never gets a letter;
  - LB/RB: previous/next group; D-pad right or A: keep the character and move to the next one; D-pad left or B: erase (the current character, otherwise the previous one);
  - X: Tab (next field), Y: Shift+Tab (previous field), to leave a field without a mouse;
  - Start: Enter, and the mode ends;
  - two minutes without a press close the mode.

  During the mode SplitDeck takes the player's controller exclusively (`EVIOCGRAB`): neither the game nor the translation sees the D-pad and buttons. The grab is only taken once the buttons are released and the D-pad and sticks at rest, and given back the same way: no button stays down in the game. With a controller translation (`splitdeck_input_map`) where Select has a key, that key is deferred while Select is held: sent when Select is released alone (held at least 0.1 s), or at once when another button is pressed with Select (Select as a modifier); Select + Y sends neither Select's key nor Y's, so nothing is typed in the field and the focus does not move. Without a translation (the game reads the controller itself), the first presses of the combination (Select, Y) still reach the game: nothing can hold an event already delivered; a game reading its controller through `hidraw` is not held by the grab (the log says when it could not be taken). Keys are typed with xdotool in that player's X display only (its gamescope's Xwayland). A lost controller closes the mode and is taken back when it returns; the end of the session or of the game gives the controller back. Session log: `saisie de texte du joueur N : activée (:display)`, `… : désactivée`, `… : validée (Entrée) et désactivée`, `… : désactivée après 2 min sans appui`, `… : manette perdue, mode fermé`; the typed text is never written there. Without xdotool: one line « saisie de texte à la manette indisponible (xdotool absent) ». Never active in native mode (`splitdeck_native_split`), nor with the `waw` translation, whose Back types a console line.
- **Refused**: « splitdeck_text_entry doit être un booléen ».
- **Example**: `"splitdeck_text_entry": false` for a game where Select + Y gets in the way.

#### `splitdeck_needs_mouse`

- **Type**: boolean · **Default**: `false`
- **Effect**: the game needs a real mouse (menus, character creation). The page says so on the game's card, before « Lancer »: « souris nécessaire » (mouse needed) instead of « à la manette » (with controllers). The game is then not « Prêt à deux » (`ready_for_two`), but stays « Essayé à deux sur cette console » (`tried_for_two`).
- **Refused**: « splitdeck_needs_mouse doit être un booléen ».
- **Example** (`veloren-network`): `"splitdeck_needs_mouse": true`

#### `splitdeck_look_recenter`

- **Type**: boolean · **Default**: `true`
- **Effect**: with a controller translation (`splitdeck_input_map`), the pointer pushed by the stick is brought back to the centre of the player's display when it hits an edge in mouse look (`input_mapper.Recenter`). Some Wine/Proton games do not recentre the pointer in the nested display: it stays stuck at the edge, where relative motion is blocked, and the view stops turning (The Anomaly Project, Hospital 666). The pointer is moved back with `XWarpPointer`, without device motion: the camera does not jump.
  - only while the stick pushes towards the edge reached (8 pixel margin), and in that player's X display only;
  - only while the cursor is hidden (XFixes cursor image empty or transparent, read at most every 0.25 s): a visible menu cursor is never moved;
  - without XFixes, only after the pointer has stayed at the edge for 0.3 s with the stick still pushing: a menu cursor held against an edge that long then goes back to the centre.
- **Refused**: « splitdeck_look_recenter doit être un booléen ».
- **Example**: `"splitdeck_look_recenter": false` for a game whose mouse look copes badly with a moved pointer.

#### `ps_xinput`

- **Type**: boolean · **Default**: `true`
- **Effect**: Windows games only: `PROTON_SONY_HIDRAW_XINPUT=1`, a PlayStation controller read through hidraw is seen as an XInput controller (`plan.build`). No effect on a native game.
- **Refused**: « ps_xinput doit être un booléen ».
- **Example**: no bundled handler changes it. `"ps_xinput": false` restores the older behaviour.

#### `sdl2_override`

- **Type**: `"No"`, `"Sys"` or `"Srt"` · **Default**: `"No"`
- **Effect**: native games only: `SDL_DYNAMIC_API` replaces the game's SDL2 with the system's (`Sys`) or the Steam runtime's (`Srt`), for an old game that ignores controller isolation (`plan.sdl_library`).
- **Refused**: « sdl2_override : No, Srt ou Sys attendu »; « SDL2 de remplacement introuvable (système) » or « (runtime Steam) ».
- **Example**: no bundled handler uses it. `"sdl2_override": "Sys"`.

#### `splitdeck_native_split`

- **Type**: boolean (only `true` enables it) · **Default**: `false`
- **Effect**: a single full-screen instance that receives every chosen controller, for a game that already has its own split screen (`plan.build`). Uses the first player's profile.
- **Refused**: « Conversion manette incompatible avec le mode natif »; « Jonction distante non qualifiée pour le mode natif » (with `splitdeck_join`).
- **Example** (`broforce-linux`): `"splitdeck_native_split": true`. New handlers target games **without** split screen.

### Steam

Several Steam recipes exist; the step-by-step guide helps you [choose](#5-choose-the-recipe).

#### `use_goldberg`

- **Type**: boolean (any true value enables it) · **Default**: `false`
- **Effect**: one Steam emulator (gbe_fork, pinned release) per player, each with its own account (`steamemu.player_setup`):
  - variables `GseSavePath`, `GseAppPath`, `SteamAppUser`, `SteamAppId`, `SteamGameId`…;
  - `steam-app/steam_appid.txt` in the profile;
  - `settings/configs.user.ini` for a new profile: player name, Steam language, stable Steam ID;
  - `.steam/sdk64` and `.steam/sdk32` in the player's `HOME` point to the emulator (native games);
  - Windows games: the emulator's `steamclient*.dll` mounted on the prefix's `Program Files (x86)/Steam`.

  The instances find each other on the local network as if each player had their own Steam. `LD_PRELOAD` is removed.
- **Refused** (preparation): « Émulateur Steam demandé sans identifiant Steam du jeu (steam_appid) »; « Émulateur Steam non installé : « Installer l'émulateur Steam » dans SplitDeck ».
- **Example** (`repo-network`): `"use_goldberg": true` (more than half of the bundled handlers).

#### `splitdeck_steam_api_paths`

- **Type**: list of at most 8 distinct paths · **Default**: `[]`
- **Effect**: mounts the emulator's Steam API read-only over each listed file, for the session (`steam_api.mounts`):
  - `steam_api64.dll` ← `api64/steam_api64.dll`;
  - `steam_api.dll` ← `api32/steam_api.dll`;
  - `libsteam_api.so` ← 32- or 64-bit build according to the ELF header of the game's file.

  The game's file is never modified. This is the "isolated API" recipe.
- **Refused**:
  - « API Steam : liste de huit chemins maximum attendue »; « … chemins distincts attendus »;
  - « Chemin de substitution de fichier invalide » (absolute, `..`, `\`, `:`);
  - « API Steam : steam_api.dll, steam_api64.dll ou libsteam_api.so attendu »;
  - « API Steam Linux réservée aux jeux natifs »; « API Steam Windows réservée aux jeux Windows »;
  - « API Steam : nécessite des instances Windows isolées, sans substitutions concurrentes » (without `use_goldberg`, or with `splitdeck_share_steam_client`, `splitdeck_native_split`, `splitdeck_profile_workdir` or a non-empty `game_null_paths`);
  - « API Steam : conflit avec une substitution de fichier »; « … conflit avec un dossier de sauvegarde isolé »;
  - at preparation: « API Steam absente du jeu : <path> »; « API Steam absente : compléter l'installation de l'émulateur dans SplitDeck »; « API Steam : lien symbolique interdit ».
- **Example** (`out-of-ore-network`): `["Engine/Binaries/ThirdParty/Steamworks/Steamv151/Win64/steam_api64.dll"]`; (`slay-the-spire-2-network`): `["data_sts2_linuxbsd_x86_64/libsteam_api.so"]`; (`the-forest-network`): two paths.

#### `splitdeck_steam_interfaces_source`

- **Type**: relative path · **Default**: empty
- **Effect**: the game's **original** library, read to extract its Steam interface versions (`steamemu.interfaces`). They are written to `steam-app/steam_settings/steam_interfaces.txt` in every profile, and in the server's if it uses `$STEAM_EMULATOR` (`plan.build`). Without this key, the source is the first path of `splitdeck_steam_api_paths`, read in the game folder, hence before mounting. Required when that file is a loader without metadata (that of a network fix). The source may also be a list of the edition's emulator or the game's executable: only interface names are read from it. The names `SteamNetworkingUtils`, `SteamNetworkingSockets` and `SteamNetworkingMessages` are not written: gbe_fork reads the list by substring and would have made one of them the version of the legacy `SteamNetworking()` accessor (« INTERFACE=SteamNetworkingUtils003 CALLER FN=Steam_Client::GetISteamNetworking() »). A session without a list removes the one another game left in the profile.
- **Refused**: « Source des interfaces Steam : chemin relatif attendu »; « Source des interfaces Steam : API explicite requise »; at preparation: « Source des interfaces Steam absente ou supérieure à 32 Mio »; « … lien symbolique interdit »; « La source choisie ne contient aucune interface Steam reconnue ».
- **Examples**:
  - (`hammerting-network`) `"steam_api64.cdx"`;
  - (`out-of-ore-network`) `"…/Steamv151/Win64/steam_api64_o.dll"`;
  - (`techtonica-network`) `"…/steam_api64.rne"`;
  - (`from-the-depths-network`) `"…/steam_api64.org"`;
  - (`carrier-command-2-network`) `"steam_api.of"`;
  - (`the-forest-network`) `"steam_api64_of.dll"`;
  - (`repo-network`) the API file itself, when it is the original.

#### `splitdeck_steam_api_variant`

- **Type**: `"regular"` or `"experimental"` · **Default**: `"regular"`
- **Effect**: `experimental` mounts the emulator's experimental API (`experimental/api64`, `experimental/api32`), which carries the invitation interface (`steam_api._source`).
- **Refused**: « API Steam : variante regular ou experimental attendue »; « API Steam expérimentale : chemins Windows explicites requis ».
- **Example** (`drive-beyond-horizons-network`): `"splitdeck_steam_api_variant": "experimental"`

#### `splitdeck_steam_api_allow_missing`

- **Type**: boolean · **Default**: `false`
- **Effect**: allows a DLL from the installed Steam emulator to be mounted when the Windows file explicitly named under `splitdeck_steam_api_paths` is missing. Its parent directory must exist. The read-only bind mount uses the player's private game view after it has been mounted. The game installation gets no new files.
- **Requires**: `splitdeck_game_overlay`, explicit Windows API paths, and the other conditions of `splitdeck_steam_api_paths`. Symlinks are refused.
- **Example**: `allumeria-network` mounts `Allumeria/steam_api64.dll` from the pinned experimental API.

#### `splitdeck_steam_input`

- **Type**: boolean · **Default**: `false`
- **Effect**: mounts the handler's `steam-input/` directory read-only on `steam-app/steam_settings/controller` in each player's sandbox. The emulator enables Steam Input when it loads the action sets. The profile keeps its existing files, and the mount is used only for games that enable this option.
- **Requires**: Windows, `use_goldberg`, isolated controllers, and a `steam-input/` directory with one to eight distinct `.txt` files (8 KiB per file, no symlinks). Name each file after an action set the game recognizes and use the emulator's action-set format.
- **Example**: `allumeria-network` provides `InGameControls.txt` and `MenuControls.txt`.

#### `splitdeck_steam_allow_internet`

- **Type**: boolean · **Default**: `false`
- **Effect**: copies the player's `configs.main.ini` with `[main::connectivity] disable_lan_only=1` into `steam-runtime/<appid>/`, and mounts the copy read-only in its place (`steamemu.prepare_connectivity`). The emulator stops filtering connections outside the local network: the game can reach its services (Photon, online settings). The original file is not modified.
- **Refused**: « splitdeck_steam_allow_internet doit être un booléen »; « Accès réseau étendu réservé à un jeu Windows avec émulateur Steam »; at preparation: « Configuration réseau INI invalide », « … illisible ou trop volumineuse » (64 KiB).
- **Example** (`content-warning-network`): `"splitdeck_steam_allow_internet": true`

#### `splitdeck_steam_overlay`

- **Type**: boolean · **Default**: `false`
- **Effect**: same mechanism with `configs.overlay.ini`, `[overlay::general] enable_experimental_overlay=1` (`steamemu.prepare_overlay`). Turns on the emulator's overlay, useful to invite a friend. According to the recorded tests, it only shows with the experimental API.
- **Refused**: « splitdeck_steam_overlay doit être un booléen »; « Overlay local réservé à un jeu Windows avec émulateur Steam ».
- **Example** (`repo-network`): `"splitdeck_steam_overlay": true`

#### `splitdeck_steam_auto_accept_invite`

- **Type**: boolean · **Default**: `false`
- **Effect**: writes an empty `steam-app/steam_settings/auto_accept_invite.txt` for each guest, never for the host; the guest's emulator then accepts invitations by itself. The file is removed when the key is absent (`plan.build`, `runner.prepare_files`). For games that can only be joined through a friend's invitation.
- **Refused**: « splitdeck_steam_auto_accept_invite doit être un booléen »; « Acceptation automatique des invitations réservée à un jeu avec émulateur Steam ».
- **Example**: no bundled handler uses it. `"splitdeck_steam_auto_accept_invite": true`.
- **Caution**: another device on the local network running the same emulator could invite the instances too.

#### `splitdeck_steam_auto_send_invite`

- **Type**: boolean · **Default**: `false`
- **Effect**: writes an empty `steam-app/steam_settings/auto_send_invite.txt` for the host (player 1) only, never for a guest; the file is removed when the key is absent (`plan.build`, `runner.prepare_files`). According to the code comment, the host's emulator then sends the lobby invitation to the other players by itself when the game opens Steam's invite dialog. For a game whose only way in is an overlay invitation. Pairs with `splitdeck_steam_auto_accept_invite` on the guest side.
- **Refused**: « splitdeck_steam_auto_send_invite doit être un booléen »; « Envoi automatique des invitations réservé à un jeu avec émulateur Steam ».
- **Example**: key added on 9 December 2026, no bundled handler uses it yet. `"splitdeck_steam_auto_send_invite": true`.
- **Caution**: the emulator only sends the invitation when the game hands it a lobby that already exists. A game that creates its lobby when « Invite » is clicked passes no valid lobby yet, and nothing is sent (the probable cause with Schedule I, 9 December 2026). Use `splitdeck_steam_join_lobby` then.

#### `splitdeck_steam_join_lobby`

- **Type**: boolean · **Default**: `false`
- **Effect**: each guest's game waits until the host's emulator announces a Steam lobby, then starts with `+connect_lobby <id>` added at the end of its command line (`lobby_join.py`, added by `plan.build`). This is the argument Steam passes to a game started by « Join game »; most Steam lobby games read it at startup. No overlay, no invitation. The host (player 1) starts as usual and creates its lobby (« Host », « Invite », « + »…); the guest then starts straight into that lobby.
- **How**: before the game, inside the guest's sandbox (its identity, settings and network), a short-lived emulated Steam client loads `api64/libsteam_api.so` from the same emulator release. Like gbe_fork's `lobby_connect` tool, it goes through the players discovered on the network and keeps the host's lobby (Steam id read from the host's `configs.user.ini`) or, failing that, the lobby of the first player of the same game who is in one. The search runs in a separate process that ends before the game starts. The id changes at every session: it is read at every launch, never stored.
- **Delay**: 900 s (`plan.LOBBY_WAIT`). Without an announced lobby by then, the guest's game starts without the argument. While it waits, the guest's cell stays black; its log says « attente du salon Steam de l’hôte », then the lobby id it picked.
- **Limits**: the game must read `+connect_lobby` from its command line; a game that only asks `GetLaunchCommandLine` does not get it, since the emulator answers that call with an empty string. The first run (`splitdeck_first_run_args`) and the prefix installers do not wait. Not for the guests of another console (DeckLink), nor in native mode.
- **Refused**: « splitdeck_steam_join_lobby doit être un booléen »; « Jonction au salon Steam de l’hôte réservée à un jeu avec émulateur Steam »; « Jonction au salon Steam de l’hôte incompatible avec le mode natif »; « Jonction au salon Steam de l’hôte : réinstaller l’émulateur Steam dans SplitDeck » (Linux library missing).
- **Example**: key added on 9 December 2026, no bundled handler uses it yet. Set by the automatic setup with the `@lobby` suffix. `"splitdeck_steam_join_lobby": true`.

#### `splitdeck_steam_lobby_invite`

- **Type**: boolean · **Default**: `false`
- **Effect**: for a game that joins a friend only from Steam's friend list (« Join » on a friend). Each guest's game waits for the host's Steam lobby, as with `splitdeck_steam_join_lobby`, then starts **without** `+connect_lobby`. Once that game runs, SplitDeck hands the guest's emulator the host's invitation to that lobby, the one the « Invite » button of gbe_fork's overlay sends. The guest's emulator then posts `GameLobbyJoinRequested_t`, the callback Steam posts when « Join » is clicked on a friend. `auto_accept_invite.txt` is also written for each guest: with gbe_fork's overlay on, the invitation would otherwise wait for a click on « Join ».
- **How**: a detached helper, started by `lobby_join.py` before the game, waits until the emulator of the guest's game opens its UDP socket. It only keeps ports 47584 to 48583 held by a process of that game, not another player's on the same network. It then sends there, from `127.0.0.1`, gbe_fork's network message `Common_Message { source_id: host, friend_messages: { LOBBY_INVITE, lobby_id } }`. According to gbe_fork's source (release-2026_09_27), `Networking::Run` passes any UDP datagram carrying a `source_id` to the callbacks, with no prior connection. `Steam_Friends::Callback` posts `GameLobbyJoinRequested_t` when the sender is a player already discovered and the overlay is off or the invitation is accepted by default. No emulated Steam client is started for this: no ghost player in the friend list, no ghost lobby member. The invitation comes from the player who owns the lobby, found by the search.
- **Send**: a single one, 15 s after the socket opens (`lobby_join.INVITE_AFTER`). gbe_fork ignores an invitation received before the guest discovered the host, and the game loses a callback it does not listen to yet. A game already in the lobby takes a second send as a new join request: Burglin' Gnomes, in after the first send, dropped its connection on each later one (« Error starting client »). The helper stops with the game, or after 600 s without an emulator. The guest's log shows each send (« invitation au salon Steam … remise à l'émulateur de l'invité »).
- **Limits**: a game that does not listen to the callback yet 15 s after its emulator starts misses the invitation. Only `GameLobbyJoinRequested_t` is posted: a game that joins only on `GameRichPresenceJoinRequested_t` (the `connect` string of the host's presence) is not covered. As with `splitdeck_steam_join_lobby`: not for the guests of another console (DeckLink), nor in native mode.
- **With `splitdeck_steam_join_lobby`**: both, `+connect_lobby` at startup, then the invitation.
- **Refused**: « splitdeck_steam_lobby_invite doit être un booléen »; « Invitation au salon Steam de l’hôte réservée à un jeu avec émulateur Steam »; « Invitation au salon Steam de l’hôte incompatible avec le mode natif »; « Jonction au salon Steam de l’hôte : réinstaller l’émulateur Steam dans SplitDeck » (Linux library missing).
- **Example**: key added on 12 December 2026 for Burglin' Gnomes, no bundled handler uses it yet. Set by the automatic setup with the `@friend` suffix. `"splitdeck_steam_lobby_invite": true`.

#### `splitdeck_proton_defaults_readonly`

- **Type**: list of `splitdeck_proton_defaults` names · **Default**: `[]`
- **Effect**: these files are rewritten each session, then left read-only. For a game that deletes at startup a setting it did not write itself: Abiotic Factor 1.5.0 (Unreal 5) erased the `Engine.ini` turning EOS's P2P off; read-only, the engine reads and keeps it.
- **Automatic setup**: set by the `@ipnet` variant.
- **Refused**: « splitdeck_proton_defaults_readonly : noms de splitdeck_proton_defaults attendus ».

#### `splitdeck_playfab`

- **Type**: `true` or `{"domains": ["…"], "title_data": {"Key": "value"}, "cloudscript": {"Function": {…}}}` · **Default**: absent · **Requires**: `splitdeck_isolated_network`
- **Effect**: a local PlayFab in the players' network. The session's router namespace takes the `x.x.x.4` address and serves a DNS there (port 53) that answers `*.playfabapi.com` and the listed domains and relays every other name, then HTTPS (port 443) with a certificate authority of this console's own, trusted only in the players' sandboxes (a bundle mounted read-only over the system's). Answers: a sign-in per player (stable id derived from their name), a Photon token, empty player data. `title_data` gives the title data returned by `GetTitleData` (filtered by the requested keys) and in `InfoResultPayload`: at most 64 keys of at most 100 characters, string values of at most 8 KiB (PlayFab stores strings, so JSON is written as a string); without it, title data stays empty. For games that read a title key without checking it exists (Storm Chasers 0.8.0: `GAME_VERSION`, `INITIAL_INFO`, `XP_MULTIPLIER`, `LEVEL_UNLOCK_AWARDS`). No publisher service is contacted; the routes asked for are written to `playfab.log` (path only). For games whose publisher PlayFab sign-in stops multiplayer under the Steam emulator: Shotgun Farmers (domain renamed `playfacapi.com` by its edition), Raft, Aragami 2. Pair it with the local Photon server when the game goes through Photon.
- **CloudScript results**: `cloudscript` gives, per function name, the object returned as `FunctionResult` to `ExecuteCloudScript` and `ExecuteFunction` (32 functions, 8 KiB each); without it, an empty object. Dungeon Defenders: Going Rogue only lets a player online with `CanUserLogIn` → `{"CanLogIn": true}` and `GenerateSaveTicket` → `{"Ticket": "…"}`.
- **Automatic setup**: `@playfab` suffix (with `splitdeck_photon_server` when the game has Photon); domains read from the game's code; offered after « playfacapi.com », « InvalidSteamTicket » or « [PlayFab] - Authentication Failure » in the game's log.
- **Limits**: neither PlayFab Multiplayer lobbies nor PlayFab Party (`PlayFabMultiplayerWin.dll`, `PartyWin.dll`). `openssl` is needed on the console.
- **Refused**: « splitdeck_playfab exige splitdeck_isolated_network (adresse et port 443 du réseau des joueurs) »; « splitdeck_playfab : true ou {"domains": [...], "title_data": {...}, "cloudscript": {...}} attendu »; « splitdeck_playfab : cloudscript attendu en objet de 32 fonctions au plus »; « … nom de fonction cloudscript invalide (…) »; « … résultat cloudscript attendu en objet de 8192 octets au plus (…) »; « splitdeck_playfab : title_data attendu en objet de 64 clés au plus »; « splitdeck_playfab : clé de title_data invalide (…) »; « splitdeck_playfab : valeur de title_data attendue en texte de 8192 octets au plus (…) ».
- **Example**: `"splitdeck_isolated_network": true, "splitdeck_photon_server": true, "splitdeck_playfab": {"domains": ["playfacapi.com"]}`; with title data: `"splitdeck_playfab": {"title_data": {"GAME_VERSION": "0.8.0", "XP_MULTIPLIER": "1"}}`.

#### `splitdeck_steam_lobby_invite_after`

- **Type**: integer, 5 to 300 seconds · **Default**: absent (15 s, `lobby_join.INVITE_AFTER`) · **Requires**: `splitdeck_steam_lobby_invite`
- **Effect**: when the single invitation goes out, after the guest's emulator opens its socket. For a game whose intro or first-run screens last longer: Happy's Humble Burger Cult threw away the 15 s invitation during its cutscene (« at LobbyHandler.OnLobbyEnterSuccess », NullReferenceException).
- **Automatic setup**: `@late` suffix (60 s); offered after that signature in the guest's Unity log.
- **Refused**: « splitdeck_steam_lobby_invite_after : de 5 à 300 secondes, avec splitdeck_steam_lobby_invite ».

#### `splitdeck_steam_window`

- **Type**: boolean · **Default**: `false`
- **Effect**: the game starts through Proton's `steam.exe` instead of `umu.exe` (`UMU_USE_STEAM=1`), with `lsteamclient=d` added to `WINEDLLOVERRIDES` when it is not there yet (`plan.build`). `steam.exe` keeps, in the player's prefix, the hidden « Steam » window (class `vguiPopupWindow`) the real client has, and writes its own process id under `ActiveProcess`. `lsteamclient` stays off as with `umu.exe`: each player's emulator remains their only Steam, no real account is used.
- **Why**: older 32-bit network fixes (their own DLL, `winmm.dll`, `StubDRM32.dll`, `dlllist.txt`, 2019-2021 editions) call `FindWindowA(NULL, "Steam")` when loaded and quit on « Steam is not launched. » when no window has that title (Men of War: Assault Squad 2, 9 December 2026).
- **Refused**: « splitdeck_steam_window doit être un booléen »; « Fenêtre Steam réservée à un jeu Windows avec émulateur Steam ».
- **Example**: set by the automatic setup on the variants that keep the loader (`api-loader`, `of-steamclient`). `"splitdeck_steam_window": true`.
- **Prefix registry**: since `lsteamclient` stays off, nothing writes `HKCU\Software\Valve\Steam\ActiveProcess` again. Before each session with the Steam emulator (`use_goldberg`, Windows game), `SteamClientDll`, `SteamClientDll64` and both `SteamPath` values of the player's `user.reg` are pointed back at `C:\Program Files (x86)\Steam`, where the emulator's libraries are mounted (`steamemu.repair_registry`). The network-fix loader loads the original client named there; a value left by another edition gave « Failed to load original steamclient. Error code: 126 » (How to Fish, 9 December 2026).

#### `splitdeck_steam_build_id`

- **Type**: integer from 1 to 2147483647 · **Default**: absent
- **Effect**: writes a `branches.json` (branch `public`, this build) into `steam-runtime/<appid>/` and mounts it read-only on `steam-app/steam_settings/branches.json` (`steamemu.prepare_build`). For a game that checks its Steam build number.
- **Refused**: « Build Steam invalide : entier positif 32 bits attendu »; « Build Steam réservé à un jeu avec émulateur Steam ».
- **Example** (`dig-or-die-network`): `"splitdeck_steam_build_id": 2933409`

#### `splitdeck_share_steam_client`

- **Type**: boolean · **Default**: `false`
- **Effect**: mounts the console's real `~/.steam` read-only into every player's profile (`plan.build`). The game finds the signed-in Steam client. **Every player then has the same Steam account.** With GE-Proton11, `UMU_USE_STEAM=1` is forced. Without this key, the Steam launchers (`/usr/bin/steam`…) are replaced by `/dev/null` in the sandbox (`plan.steam_launcher_blocks`).
- **Refused**: « splitdeck_share_steam_client doit être un booléen »; « Client Steam partagé incompatible avec use_goldberg »; « Dossier du client Steam introuvable ».
- **Example** (`sledding-game-network`): `"splitdeck_share_steam_client": true`

### Other network layers: EOS and Photon

#### `splitdeck_eos_paths`

- **Type**: list of at most 4 distinct paths, each named `EOSSDK-Win64-Shipping.dll` · **Default**: `[]`
- **Effect**: mounts [EOS Reimagined](https://github.com/anishgoyal1108/EOS-Reimagined) (GPL-3.0) read-only over these Epic libraries of the game (`eosr.mounts`). Puts `EOSSDK-Win64-Shipping=n` first in `WINEDLLOVERRIDES` and sets `EOSR_DISPLAY_NAME` to the profile name (`eosr.environment`). Each player has their own Epic identity, kept in their prefix; the copies find each other on the local network, without Epic accounts or servers. The pinned release is downloaded when first needed and checked by fingerprint (`eosr.install`).
- **Refused**: « Émulateur EOS : liste de quatre chemins distincts maximum attendue »; « Émulateur EOS : EOSSDK-Win64-Shipping.dll attendu »; at preparation: « Émulateur EOS réservé aux jeux Windows »; « Émulateur EOS non installé »; « Bibliothèque EOS absente du jeu : <path> ».
- **Example** (`hammerting-network`): `["EOSSDK-Win64-Shipping.dll"]`; (`shape-of-dreams-network`): `["Shape of Dreams_Data/Plugins/x86_64/EOSSDK-Win64-Shipping.dll"]`.

#### `splitdeck_eosr_auto_join`

- **Type**: boolean or object `{log, host_log_pattern, guest_ready_pattern, timeout}`, every key optional · **Default**: absent
- **Effect**: makes each guest join player 1's EOS lobby automatically (`eosr_control.py`), for a game whose guest only joins by an invite code typed by hand or through the Epic overlay (Everwind). EOS Reimagined opens a local control service in each game, on 127.0.0.1 only, at the first free TCP port from 55830 to 55839 (the game log's `control_broker: listening on 127.0.0.1:NNNNN` line). Once every game has started, one background thread per guest:
  - finds each player's port: the TCP port its game listens on, else the last `control_broker` line of its log (`log`), else the name answered by `hello` (`EOSR_DISPLAY_NAME`);
  - waits, when given, for the `host_log_pattern` expression in player 1's log and `guest_ready_pattern` in the guest's;
  - asks the guest (`hello`, `list`, `rooms`) until a lobby (route 1) of player 1 shows up: the one whose candidate has player 1's ID (PUID), else the one whose owner has their name;
  - sends `join` with that lobby; the guest's game gets `JoinLobbyAccepted` as for an accepted invite. An answer « the game does not listen for joins », « the peer did not answer » or « no room open to you at that peer » is tried again, up to four times.

  One `session.log` line gives the result: « jonction EOS automatique du joueur 2 : salon du joueur 1 rejoint (accepted, port 55831) », or « … : échec (<reason>) », « … : salon du joueur 1 introuvable, rien envoyé », « … : port de contrôle EOS introuvable, rien envoyé ». Every wait stops with the session and after `timeout` seconds (600 by default, 30 to 1800). Up to four players: each guest joins player 1's lobby. Nothing is sent for a join from another console.
- **`log`**: the game log, relative to the player's Wine user folder (`pfx/drive_c/users/steamuser` in their prefix); required by `host_log_pattern` and `guest_ready_pattern`.
- **Refused**: « splitdeck_eosr_auto_join : booléen ou objet attendu »; « splitdeck_eosr_auto_join : clé inconnue … »; « splitdeck_eosr_auto_join : log, chemin relatif au dossier de l’utilisateur Wine attendu »; « splitdeck_eosr_auto_join : … n’est pas une expression valide »; « splitdeck_eosr_auto_join : host_log_pattern et guest_ready_pattern exigent log »; « splitdeck_eosr_auto_join : timeout entre 30 et 1800 s »; « splitdeck_eosr_auto_join exige splitdeck_eos_paths, sans réseau isolé ni mode natif ».
- **Example** (Everwind, `api+eosr` variant): `"splitdeck_eosr_auto_join": {"log": "AppData/Local/Everwind/Saved/Logs/Skyverse.log", "guest_ready_pattern": "Login callback completed"}`

#### `splitdeck_photon_server`

- **Type**: boolean · **Default**: `false`
- **Effect**: starts a local Photon server, [Luxon Server](https://github.com/niansa/LuxonServer) (BSD-3-Clause), with the session (`photon.py`):
  - downloaded when first needed, fingerprint checked;
  - started instead of `splitdeck_server`, in the session's `photon-server/` folder, with a configuration written for it (`photon.write_session_config`): the address advertised to the players, no room footprint limit (`MaxRoomFootprintBytes: 0`, `MaxRoomFootprintComplexity: 0`; by default Luxon closes a room whose cached events and properties pass 750 kB), no licence banner in `server.log`;
  - each sandbox gets an `/etc/hosts` that sends `ns.photonengine.io` and `ns.exitgames.com` to 127.0.0.1, or to the gateway `10.77.0.2` with `splitdeck_isolated_network` (the same file as `splitdeck_hosts`);
  - UDP ports 5055, 5056, 5058 and 27000 to 27002 (`photon.PORTS`).

  The console's own `/etc/hosts` is not touched.
- **Forced offline mode**: when the edition keeps Photon offline through its own INI (one edition of PEAK: `PEAK.ini`, `[Photon] OfflineMode`), the server only gets a connection without any operation; see `splitdeck_ini_values`.
- **Covers**: Photon Realtime and PUN. **Does not cover**: Photon Fusion, Bolt and Quantum, nor Photon Chat (Sker Ritual's groups, codes and matchmaking). All are flagged before the session (`services.notices`); Photon Chat as a possibility, since PUN 2 ships it even when the game does not use it.
- **Refused**: « splitdeck_photon_server doit être un booléen »; « splitdeck_photon_server remplace le serveur de session : sans splitdeck_server ni splitdeck_host_args »; « splitdeck_hosts : les noms de Photon reviennent au serveur Photon local »; at preparation: « Serveur Photon local non installé »; « Serveur Photon local : jonction depuis une autre console pas encore prise en charge ».
- **Example** (`repo-network`, `house-flipper-2-network`, `roots-of-pacha-network`): `"splitdeck_photon_server": true`

#### `splitdeck_isolated_network`

- **Type**: boolean · **Default**: `false`
- **Effect**: each player gets a network of their own (`netiso.py`), for games that listen on a fixed port:
  - one network namespace per player, with its own address on a private subnet of the session (`10.77.0.11`, `.12`…);
  - the players reach each other directly and receive each other's broadcasts (LAN game lists, the Steam emulator's discovery, which also gets the other players' addresses in `custom_broadcasts.txt`);
  - the Internet, the console and its loopback go through [slirp4netns](https://github.com/rootless-containers/slirp4netns) (GPL-2.0-or-later), downloaded when first needed, fingerprint checked; the console's loopback is the gateway `10.77.0.2`, DNS is `10.77.0.3`;
  - with `splitdeck_host_args`, `$SERVER` is player 1's address, and the `splitdeck_join` port is also open on the console's addresses (DeckLink, local network); a `splitdeck_server` on 127.0.0.1 is reached through the gateway;
  - with `splitdeck_photon_server` (accepted since 9 December 2026), the local Photon server is reached on, and advertises, the gateway.

  No root: no interface and no firewall rule on the console; everything goes away with the session.
- **Refused**: « splitdeck_isolated_network doit être un booléen »; « splitdeck_isolated_network : sans mode natif ni splitdeck_local_hosts »; at preparation: « Réseau isolé par joueur : composant slirp4netns non installé »; « Réseau isolé : aucun sous-réseau privé libre sur cette console »; at launch: « Réseau isolé par joueur indisponible : … ».
- **Example**: `"splitdeck_isolated_network": true`

#### `splitdeck_hosts`

- **Type**: object `{host name: target}`, 32 names at most · **Default**: `{}`
- **Effect**: answers these names in each player's sandbox only, through a read-only `/etc/hosts` (`hosts.py`); neither the game nor the console's `/etc/hosts` is changed. For a closed master server (GameSpy, closed in 2014: SWAT 4, S.T.A.L.K.E.R., Empire Earth) or a lobby service to replace. Targets:
  - `"console"`: this console, where `splitdeck_server` runs (a replacement master server, for instance): 127.0.0.1, or the gateway `10.77.0.2` with `splitdeck_isolated_network`;
  - `"host"`: player 1's game, the one that hosts: 127.0.0.1, or player 1's address with `splitdeck_isolated_network`;
  - an IPv4 or IPv6 address: a service elsewhere (a community master server, for instance; their addresses change, check before writing the handler).

  A DeckLink guest sends `console` and `host` to the host's console. The console's lines naming one of these names are dropped, the others kept. Photon's names (`ns.photonengine.io`, `ns.exitgames.com`) are written in the same file by `splitdeck_photon_server`.
- **Refused**: « splitdeck_hosts : objet de 32 noms au plus attendu »; « splitdeck_hosts : nom d'hôte invalide (…) » (at least two labels, no wildcard, no `localhost`); « splitdeck_hosts : « console », « host » ou une adresse IP attendus (…) »; « splitdeck_hosts : nom en double (…) »; « splitdeck_hosts : les noms de Photon reviennent au serveur Photon local ».
- **Example**: `{"swat4.master.gamespy.com": "console", "swat4.available.gamespy.com": "console"}` with a `splitdeck_server` that starts a replacement master server.

### Server and joining

#### `splitdeck_server`

- **Type**: text (command) · **Default**: empty
- **Effect**: command started once, before the players (`runner.inner`):
  - working folder: the game folder;
  - `HOME` and `XDG_*` in `server-home` within SplitDeck's data (`runner.server_env`);
  - output in `server.log`;
  - variables: `$GAMEDIR`, `$HANDLERDIR`, `$SPLITDECKDIR`, `$INSTANCECOUNT`, `$STEAM_EMULATOR`, `$SERVERHOME`, `$PROTON`.

  With `splitdeck_join`, the players start once the port listens (20 s at most); otherwise after 1.5 s (`runner.wait_for_server`). It is not started when the players join a DeckLink friend. If it mentions `$STEAM_EMULATOR` and the handler has `use_goldberg`, SplitDeck writes `$SERVERHOME/steam-app/steam_appid.txt` and `steam_interfaces.txt`.
- **Example** (`killingfloor-network`): `"/usr/bin/env -C $GAMEDIR/System LD_LIBRARY_PATH=$STEAM_EMULATOR/api32:. GseAppPath=$SERVERHOME/steam-app GseSavePath=$SERVERHOME/steam SteamAppId=1250 ./ucc-bin-real server KF-BioticsLab.rom?game=KFmod.KFGameType?VACSecured=false?MaxPlayers=6"`; (`tinkertown-network`): a Windows server started through `$PROTON`.
- **Plugin scripts**: `$SPLITDECKDIR/warsow_server.py` points to a script inside the plugin, whether the handler is bundled or copied to `~/.local/share/splitdeck/handlers/`. The older `$HANDLERDIR/../../` form only works from a bundled handler's folder.

#### `splitdeck_join`

- **Type**: `{"protocol": "udp" | "tcp", "port": 1–65535}` · **Default**: absent
- **Effect**: the game's port (`handlers._join`, `plan.build`):
  - `$SERVER` is `127.0.0.1:<port>`, or a DeckLink friend's address;
  - the session is announced to DeckLink as joinable (`lan`);
  - a friend's console finds the handler by `steam_appid` (or `name`) and this port (`decklink.match_handler`).
- **Refused**: « splitdeck_join invalide »; « splitdeck_join exige $SERVER ou $SERVER_HOST et $SERVER_PORT dans les arguments ou les lignes de console de l’invité » (checked in `args` and in the `guest` lines of `splitdeck_console`); « Jonction distante non qualifiée pour le mode natif ».
- **Example** (`openarena`): `"splitdeck_join": {"protocol": "udp", "port": 27961}` with `+connect $SERVER` in `args`.

#### `splitdeck_host_args`

- **Type**: text · **Default**: empty
- **Effect**: player 1 hosts the match with these arguments. The other local players join with `args`. With `splitdeck_join`, every player joining from a friend's console also uses `args`.
- With `splitdeck_isolated_network`, `$SERVER_HOST` resolves to player 1's private address even without `splitdeck_join`. For example, Chasm uses `--exec "connect $SERVER_HOST:6666"`. The match stays local to SplitDeck.
- **Refused**: empty `args`, `$SERVER` or `$SERVER_PORT` without `splitdeck_join`, and `$SERVER_HOST` without `splitdeck_join` or an isolated network. Incompatible with `splitdeck_server`, `splitdeck_native_split`, `splitdeck_local_hosts` and `splitdeck_photon_server`.
- **Example** (`insurgency-coop`): `"-game insurgency … +sv_lan 1 +maxplayers 8 +map embassy_coop checkpoint"`.

#### `splitdeck_console`

- **Type**: `{"key": …, "window": …, "close": boolean, "click": [x, y], "host": {…}, "guest": {…}}` · **Default**: absent
- **Effect**: lines typed into each player's game console, for a game that only hosts, joins or sets something (team, name) from its console (`console_typer.py`). Player 1's lines come from `host`, the others' from `guest`. SplitDeck waits for a visible window whose name contains `window` (case-insensitive; empty: any) in that player's display, waits `delay` seconds, opens the console with `key`, then types each line and Enter, with xdotool, in that display only:
  - `key`: `grave`, `asciitilde`, `F1`, `F2`, `Insert`, `Home` or `twosuperior`;
  - `commands`: one to four printable lines of at most 200 characters, with the handler's variables (`$PROFILE`, `$SERVER`, `$HOST_STEAMID`…);
  - `delay`: 0 to 600 s (default 60);
  - `host.udp_port`, `host.retry` (5–300 s), `host.tries` (1–10): the host types its lines again until its game opens that UDP port; the guests only start after that;
  - `close`: a console that stays open after Enter (Quake engines) is opened once for all the lines and closed after them; without `close`, it is opened again for each line (Unreal console);
  - `click`: a point of the game window clicked before each line, for a console drawn as a window whose input field needs focus.

  Without xdotool nothing is typed and the log says so; the handler's notes keep the lines to type by hand. Each typed line is written to the session log.
- **Refused**: « splitdeck_console : … » (unknown key, empty or non-printable lines, delay, port, invalid `click`, neither `host` nor `guest`).
- **Examples**: (`ground-branch-network`) the host types `open Arena?listen` until UDP 27015 is open, the guest `open steam.$HOST_STEAMID`; (`half-life-network`) `name $PROFILE` with `close`; (`medal-of-honor-allied-assault-linux-network`) `join_team allies` and `primarydmweapon rifle` with `close` and `"click": [512, 377]`.

#### `splitdeck_share_clipboard`

- **Type**: boolean · **Default**: `false` (since 0.3.324; `true` from 0.3.320 to 0.3.323)
- **Effect**: during the session, the clipboard is shared by the players' displays (`clipboard_relay.py`). Each game runs in its own X display, with its own clipboard: an invitation code copied by the host could not be pasted by the guest. Once a second, SplitDeck reads each player's CLIPBOARD selection; when it changes, the new text is offered in the other players' displays, where Ctrl+V pastes it. Nothing is typed into the windows.
  - only short text is relayed: valid UTF-8, 256 bytes at most, no control character (a final line break is dropped);
  - a relayed text is never sent back to the player who copied it;
  - tool: xclip, or xsel when only that one is installed. Without either, one line « presse-papiers partagé indisponible » in the log, and the session goes on;
  - the session log names the source player and the text's length, never its content;
  - the relay stops with the session, and the selections it held are released;
  - the relay runs only for the profiles that ask for it: those whose guest pastes a code or link the host copied (Pizza House Simulator, Dawson Oaks Trailer Park, Dub Together, Escape Simulator, Fast Food Simulator, Frog Jump, How to Fish, Len's Island, Globulation2, Machine Party, Roboquest, Dice Kingdoms, Salt 2, Sledding Game, MIMESIS, The Planet Crafter, Supermarket Simulator);
  - automatic setup: it turns the relay on from the first attempt for a Unity Mono game whose own code (Assembly-CSharp, or the library named after the executable) both reads and writes the clipboard (`GUIUtility.systemCopyBuffer`), like Remnant Records (« Copy room code » for the host, a paste button for the guest). For other games no file tells it reliably: the `@clip` variant does, and after a « séparés » answer the join ladder of a recipe with a Steam emulator per player ends with it (join through the game's menu, clipboard shared).
- **Refused**: « splitdeck_share_clipboard doit être un booléen ».
- **Example**: `"splitdeck_share_clipboard": true` for a game whose host copies an invitation code the guest pastes (`pizza-house-network`).

#### `splitdeck_join_lan`

- **Type**: boolean · **Default**: `false`
- **Effect**: the console's players join through the console's IPv4 address on its network, not 127.0.0.1 (`plan.lan_address`). For engines that keep 127.0.0.1 for themselves (Source).
- **Refused**: « splitdeck_join_lan : booléen, avec splitdeck_join »; at preparation: « Adresse réseau de la console introuvable : ce jeu se rejoint par le réseau local ».
- **Example** (`insurgency-coop`): `"splitdeck_join_lan": true`

#### `splitdeck_local_hosts`

- **Type**: list of exactly `max_players` addresses, each `127.0.0.1` or `::1` · **Default**: absent
- **Effect**: a loopback address per local player, for an engine that confuses two clients coming from the same address (`plan.build`). A DeckLink invitation keeps the peer's address.
- **Refused**: « splitdeck_local_hosts exige une boucle locale par joueur et un serveur joignable » (`splitdeck_server` and `splitdeck_join` are also needed).
- **Example** (`warsow-network`): `"splitdeck_local_hosts": ["::1", "127.0.0.1"]`

### Files, saves and profiles

Each player has a profile: `profiles/<profile>/` in SplitDeck's data folder, with its own `home/`, Proton prefix `pfx/` and emulator settings. That folder is `~/homebrew/data/SplitDeck/` under Decky (variable `DECKY_PLUGIN_RUNTIME_DIR`), otherwise `~/.local/share/splitdeck/` (`main._data_dir`). The keys below isolate what the game writes elsewhere.

#### `splitdeck_profile_dirs`

- **Type**: list of at most 8 relative folders · **Default**: `[]`
- **Effect**: for each folder, copies the original once into `profiles/<profile>/game-saves/<installation fingerprint>/<folder>`, then mounts that copy over the game's folder during the session (`profile_saves.prepare`, `profile_saves.mounts`). The original stays intact; a returning profile keeps its progress.
- **Refused**: « Dossiers de sauvegarde : liste de huit chemins maximum attendue »; « Dossier de sauvegarde relatif invalide »; « Dossiers de sauvegarde imbriqués ou dupliqués »; at preparation: « Dossier de sauvegarde : lien ou fichier refusé »; « Espace insuffisant pour copier les sauvegardes du profil ».
- **Example** (`atlyss-network`): `["ATLYSS_Data/profileCollections"]`; (`besiege-network`): `["Besiege_Data/SavedMachines", "Besiege_Data/CustomLevels"]`.

#### `splitdeck_profile_config_append`

- **Type**: object of at most 8 files, `path: text` (8 KiB) · **Default**: `{}`
- **Effect**: appends the text to the end of the file's private copy, once, after an exact backup in `profiles/<profile>/config-backups/` (`profile_saves.append_configs`). The file must sit in a folder of `splitdeck_profile_dirs`.
- **Refused**: « Configurations du profil : objet de huit fichiers maximum attendu »; « Configuration hors des dossiers isolés du profil »; « Ajout de configuration invalide »; at preparation: « Configuration : fichier régulier de 1 Mio maximum attendu ».
- **Example** (`left4dead2`): `{"left4dead2/cfg/360controller.cfg": "bind \"BACK\" \"ss_enable 1; …\""}`.

#### `splitdeck_profile_workdir`

- **Type**: list of at most 8 relative files · **Default**: absent
- **Effect**: the game starts in a working folder of its own per profile, `profiles/<profile>/game-workdirs/<fingerprint>`. The listed files are copied there once if they exist (`profile_saves.prepare_workdir`). For a game that writes in its working folder. An empty list creates a new, empty folder.
- **Refused**: « Dossier de travail du profil incompatible avec splitdeck_workdir » (other than `.`); « Substitutions de fichiers incompatibles avec les copies de dossiers du profil ».
- **Example** (`spelunky2`): `["savegame.sav", "savegame.bak", "settings.cfg", "input.cfg", "local.cfg"]`.

#### `splitdeck_profile_defaults`

- **Type**: object of at most 8 files, path relative to the profile's `HOME`: text (8 KiB) · **Default**: `{}`
- **Effect**: creates these files in the player's `HOME` if they do not exist, never over an existing file (`profile_saves.seed_configs`). Variables: `$PROFILE`, `$WIDTH`, `$HEIGHT`.
- **Refused**: « Réglages initiaux : objet de huit fichiers maximum attendu »; « Réglage initial invalide »; « Dossier de sauvegarde relatif invalide » (path).
- **Example** (`warsow-network`): `{".local/share/warsow-2.1/basewsw/autoexec.cfg": "bind Y_BUTTON \"join; ready\"\n"}`.

#### `splitdeck_proton_defaults`

- **Type**: like `splitdeck_profile_defaults`, relative to the prefix's `drive_c/users/steamuser` · **Default**: `{}`
- **Effect**: same rules, in the player's prefix (`runner.prepare_files`). Variables: `$PROFILE`, `$INSTANCENUM`, `$WIDTH`, `$HEIGHT`, `$SERVER_HOST`, `$SERVER_PORT`; useful for different ports per player. A file that contains `$SERVER_HOST` or `$SERVER_PORT` depends on the session (another subnet, a DeckLink join): it is written again at each session (`proton_defaults_refresh`), the others are still created only once.
- **Refused**: « Réglages Proton réservés aux exécutables Windows », plus the refusals of `splitdeck_profile_defaults`.
- **Example** (`longvinter-network`): `{"AppData/Local/Longvinter/Saved/Config/Windows/Settings.ini": "[SectionsToSave]…"}`. The guest's DOSBox config (`descent-gog-ipx`): `"…IPXNET CONNECT $SERVER_HOST 33213…"`.

#### `splitdeck_profile_seed`

- **Type**: object of at most 8 entries, `{"<target relative to the player's HOME>": "<file or folder relative to the game>"}` · **Default**: `{}`
- **Effect**: copies, byte for byte, the files an edition ships for the `HOME` (CD key, settings) into each player's private `HOME`, before the launch (`profile_seed.seed`, `runner.prepare_files`). A folder is copied with its subfolders. Regular files only: at most 32 files per entry, 64 KiB each. Never over a file the player already has. The session log only gives the number of files copied, never their content; no key value appears in the handler. Unlike `splitdeck_profile_defaults`, the content comes from the game and may be binary.
- **Refused**: « splitdeck_profile_seed : objet de 8 entrées au plus attendu »; « … chemin du HOME relatif invalide » or « … chemin du jeu relatif invalide » (empty, absolute, `\`, `.` or `..`); « … cibles imbriquées »; « splitdeck_profile_seed : sans splitdeck_profile_defaults sur le même fichier ». At launch: « Graine du profil refusée : … » for a link in the source or in the `HOME`, a special file, a file over 64 KiB, more than 32 files or a source missing from the game.
- **Example**: no bundled handler uses it yet. Soldier of Fortune Gold (Linux Loki 1.06a), whose package ships `cd key/sof/` and asks to copy it to `~/.loki` (`cd key/ReadMe`): `"splitdeck_profile_seed": {".loki/sof": "cd key/sof"}`.

#### `splitdeck_windata_dirs`

- **Type**: list of at most 8 relative paths (200 characters, no `:`, `.` or `..`) · **Default**: `[]`
- **Effect**: folders created in the player's `drive_c/users/steamuser` before launch, for a game that expects them without creating them (`runner.prepare_windata_dirs`). `$STEAMID` is replaced with the emulated Steam ID; an entry that uses it is skipped while the ID is unknown (without `use_goldberg`). Ignored for a native game.
- **Refused**: « splitdeck_windata_dirs : huit chemins relatifs maximum attendus ».
- **Example** (`lens-island-network`): `["AppData/LocalLow/Flow Studio/Len's Island/Steam/$STEAMID"]`.

#### `splitdeck_file_overrides`

- **Type**: object of at most 16 entries, `target: source`, two files of the game · **Default**: `{}`
- **Effect**: the source is mounted read-only over the target, for the session and inside the sandbox only (`file_overrides.mounts`). Nothing is copied or downloaded.
- **Refused**: « Substitutions de fichiers : objet de 16 entrées maximum attendu »; « Chemin de substitution de fichier invalide »; « Substitution de fichier sur lui-même »; « Substitutions de fichiers chaînées interdites »; « Substitutions de fichiers incompatibles avec les copies de dossiers du profil » (with `splitdeck_profile_dirs` or `splitdeck_profile_workdir`); at preparation: « Fichier requis pour la substitution introuvable : <path> ».
- **Example** (`forewarned-network`): `{"FOREWARNED_Data/Plugins/x86_64/steam_api64.dll": "FOREWARNED_Data/Plugins/x86_64/steam_api64.org"}`: puts the original library back in place of the network-fix loader.

#### `splitdeck_galaxy_lan`

- **Type**: list of 1 to 4 relative paths, each to the game's `Galaxy.dll`, `Galaxy64.dll`, `REDGalaxy.dll` or `REDGalaxy64.dll` · **Default**: absent
- **Effect**: GOG Galaxy multiplayer through UniverseLAN (`galaxy_lan.py`). The SDK version is read in the game's library (SHA-1 fingerprint in UniverseLAN's table, otherwise the file's version); the UniverseLAN archive of build 813 made for that version is downloaded from GitHub on first use, its SHA-256 checked (`galaxy_lan_813.json`, 69 versions), then stored in `~/.local/share/splitdeck/universelan/813/<version>`. Its 32- or 64-bit library is mounted read-only over the game's own. Each player gets, in `drive_c/users/steamuser/AppData/Local/UniverseLAN/<rootGameId>/` of their prefix, `UniverseLAN.ini` and `UniverseLANData/Config.ini` (player name, Galaxy identifier specific to the console and the profile, server address), rewritten at each session and left read-only. The `UniverseLANServer64.exe` server runs on the console under the chosen Proton's `wine`, without a window, in its own prefix (`galaxy_lan_server.py`); the session announces it to DeckLink (UDP 19486). A guest on another console starts no server and targets the host's.
- **Refused**: « splitdeck_galaxy_lan : liste de un à quatre chemins distincts attendue »; « … Galaxy.dll, Galaxy64.dll, REDGalaxy.dll ou REDGalaxy64.dll attendu »; « splitdeck_galaxy_lan remplace le serveur de session : sans splitdeck_server, splitdeck_host_args, splitdeck_join, serveur Photon local ni mode natif »; « splitdeck_galaxy_lan réservé aux jeux Windows »; « … six splitdeck_proton_defaults au plus »; at preparation: « Version du SDK Galaxy non prise en charge par UniverseLAN : … », « Bibliothèque Galaxy absente du jeu : … », « UniverseLAN non installé ».
- **Example** (`core-keeper-gog-galaxy`): `["CoreKeeper_Data/Plugins/x86_64/Galaxy64.dll"]`. The automatic setup offers the `galaxy-lan` variant first for a GOG edition (`goggame-*.info`) whose Galaxy library has a supported version.

#### `splitdeck_ini_values`

- **Type**: object of at most 8 files, `{"file.ini": {"Section": {"Key": "value"}}}`, 16 keys per file · **Default**: `{}`
- **Effect**: each player gets, in their profile (`ini-values/`), a copy of the game's INI file where only the named keys change; it is mounted read-only over the original, inside that player's sandbox only (`ini_values.prepare`, `ini_values.mounts`). The rest of the file (banner before the first section, comments, line endings, key spelling) is kept as is; a missing key is added at the end of its section, a missing section at the end of the file. The game's file is never written.
- **Why**: one 1.61.b edition of PEAK ships a `PEAK.ini` whose `[Photon] OfflineMode=default` means true. The game then stays in Photon's offline mode (« PLAY OFFLINE ») and asks the local Photon server for nothing. Before the session, SplitDeck flags such a file when `splitdeck_photon_server` is on and the handler does not change the key (`services.offline_notices`); the automatic profile sets the key itself on its local Photon variants.
- **Refused**: « splitdeck_ini_values : objet {…} attendu (8 fichiers, 16 clés) » (absolute path or one with `..`, section or key name outside `A-Z a-z 0-9 _ . -` and space, value that is not text or spans several lines); « splitdeck_ini_values : sans substitution du même fichier ni copies de dossiers du profil »; at preparation: « splitdeck_ini_values : fichier du jeu introuvable ou supérieur à 1 Mio : <path> »; « … lien symbolique interdit ».
- **Repeated values**. A value such as `{"remove": ["MultiMesh", "De"]}` removes only the lines for that key whose values match. Other entries stay in place.
- **Example**. `"splitdeck_ini_values": {"PEAK.ini": {"Photon": {"OfflineMode": "false"}}}`.

#### `splitdeck_steam_items`

- **Type**: relative path of a game JSON file · **Default**: absent · **Requires**: `use_goldberg`
- **Effect**: the file, a JSON object of Steam item definitions keyed by id, is copied to `steam_settings/items.json` of each player's emulator; a file left by an earlier session is removed when the key is absent.
- **Why**: Dice Kingdoms (edition with a network fix) waits for `SteamInventory.GetAllItems` before writing its lobby data; without definitions the emulator never answered and « Create » froze the host's menu. The edition ships them as `inventory.json` beside the network fix's `.ini`: automatic setup sets the key when it finds it.
- **Refused**: « splitdeck_steam_items : chemin relatif d'un fichier JSON du jeu attendu »; at preparation: « … fichier introuvable ou trop grand », « … objet JSON attendu ».

#### `splitdeck_steam_owned_items`

- **Type**: boolean · **Default**: `false` · **Requires**: `splitdeck_steam_items`
- **Effect**: each player owns one copy of every definition of type `item` (no bundle or generator), written to `steam_settings/default_items.json` of their emulator; a file left by an earlier session is removed when the key is absent.
- **Why**: Dice Kingdoms (edition with a network fix) unlocks its civilizations through owned items and grants the first one through a promotion the emulator never grants. Without items, « Create » froze the host's menu, even with the edition's loader. The automatic setup sets the key when the network fix's `.ini` contains `Inventory=true`.
- **Refused**: « splitdeck_steam_owned_items doit être un booléen »; « splitdeck_steam_owned_items exige splitdeck_steam_items ».

#### `splitdeck_steam_unknown_stats`

- **Type**: boolean · **Default**: `false` · **Requires**: `use_goldberg`
- **Effect**: each player's emulator accepts Steam stats it has no definition for (`allow_unknown_stats=1` in `steam_settings/configs.main.ini`); a file left by an earlier session is removed when the key is off.
- **Why**: Dungeon Done (edition with a network fix) keeps the player's registration, appearance and gold in Steam stats whose definitions it does not publish. The emulator refused them: « Register » read zero back and returned to the face picker. Automatic setup sets the key when the network fix's `.ini` contains `UserStats=true`.
- **Refused**: « splitdeck_steam_unknown_stats doit être un booléen »; « Statistiques Steam libres réservées à un jeu avec émulateur Steam ».

#### `splitdeck_byte_patches`

- **Type**: object of at most 4 files, `{"file": {"sha256": "…", "patches": [{"offset": n, "from": "hex", "to": "hex"}]}}`, at most 16 changes of 64 bytes per file · **Default**: `{}`
- **Effect**: a copy of the game file where only the named bytes change is written once in SplitDeck's data (`byte-patches/`) and mounted read-only over the original, inside each player's sandbox (`byte_patches.prepare`). The original must have the expected SHA-256 and the `from` bytes at each offset: another edition is refused instead of being damaged. The game's file is never written; the copy is rebuilt when its size or date changes.
- **Why**: Knockout Party (edition with a network fix, Photon Bolt 1.2.10) keeps `photonUsePunch` on in `resources.assets`. The STUN servers written into Bolt no longer answer; the puncher then stops without reporting a failure, and the guest waits for the 20 s timeout without trying the Photon relay. At 0, the guest goes straight to the relay. Bolt reads this setting from that asset only.
- **Refused**: « splitdeck_byte_patches : {…} attendu (4 fichiers, 16 modifications de 64 octets au plus) »; « … modifications qui se chevauchent »; « … sans autre substitution du même fichier »; at preparation: « … fichier du jeu introuvable ou supérieur à 2 Gio », « … ne correspond pas à l’édition attendue (SHA-256 différent) », « … octets inattendus à <offset> ».
- **Example** (`knockout-party-network`): `{"Knockout Party/KnockOutParty_Data/resources.assets": {"sha256": "a16a6c2b…0917", "patches": [{"offset": 5347984, "from": "01", "to": "00"}]}}`.

#### `game_null_paths`

- **Type**: list of strings · **Default**: `[]` · **Limits**: 32 entries, 200 characters each (anything beyond is cut without error)
- **Effect**: inside the sandbox, a listed folder becomes an empty folder and a listed file becomes `/dev/null`; a missing path is ignored (`plan._bwrap`).
- **Refused**: « game_null_paths : liste de chemins attendue ». When not empty, it forbids `splitdeck_steam_api_paths`.
- **Example** (`borderlands2`): `"game_null_paths": []`; no bundled handler fills it.

#### `splitdeck_private_tmp`

- **Type**: boolean · **Default**: `false`
- **Effect**: each player gets their own empty `/tmp` (`plan._bwrap`). A game's lock files and sockets no longer collide.
- **Refused**: « splitdeck_private_tmp doit être un booléen ».
- **Example**: no bundled handler uses it. `"splitdeck_private_tmp": true`.

#### `splitdeck_game_overlay`

- **Type**: `true`, `false`, `"fuse"` or `"kernel"` · **Default**: `false`
- **Effect**: each player gets their own view of the game folder. Their writes (settings, saves, logs) go to their profile; the original is never modified and the copy only costs what changes (`game_overlay.py`, `plan.game_overlay_dirs`). The isolated API, file overrides and save folders apply on top. Two methods:
  - `"fuse"`: fuse-overlayfs, mounted by the runner before the players start and unmounted at the end. Changes in `profiles/<profile>/game-overlay/<fingerprint>/upper`.
  - `"kernel"`: the kernel's overlayfs, mounted by bubblewrap itself in the player's sandbox (`--overlay-src … --overlay`). Nothing is mounted outside the sandbox, nothing stays mounted after a crash. Needs bubblewrap 0.8 or later, not setuid, and Linux 5.11 or later. Changes in `…/<fingerprint>/kernel-upper`: the two methods do not mark deleted files the same way, each has its own copy.
  - `true`: fuse-overlayfs when installed (the method verified in a game since 0.3.169), otherwise the kernel's overlayfs.
  - Before each session, 1 GiB must stay free for the changes (a game that rewrites a large file copies all of it). At the end of the session, the log gives the size of each player's changes.
  - A symlink "farm" is not offered: a game that rewrites a file in place would follow the link and modify the shared original.
- **Refused**: « splitdeck_game_overlay : true, false, "fuse" ou "kernel" attendu »; at preparation: « fuse-overlayfs est introuvable : installez-le pour la copie du jeu par joueur » (`"fuse"`); « Copie du jeu par joueur : bubblewrap ne monte pas l’overlayfs du noyau ici (bubblewrap 0.8 et Linux 5.11 requis) » (`"kernel"`); « Copie du jeu par joueur : ni fuse-overlayfs ni bubblewrap avec overlayfs ; installer fuse-overlayfs » (`true`); « Copie du jeu par joueur : chemin non pris en charge (« : » ou « , ») »; at launch: « Copie du jeu par joueur impossible : … Gio libres, 1 Gio requis pour les modifications du joueur ».
- **Example**: several dozen bundled handlers use it (Allumeria, A World of Keflings…); the automatic setup sets it when the game keeps saves or settings in its folder. `"splitdeck_game_overlay": true`; `"splitdeck_game_overlay": "kernel"`.
- **Checked** (read-only): Ubuntu 26.04, Linux 7.0, bubblewrap 0.11.1 not setuid, AppArmor `bwrap` profile (`allow mount`); `bwrap --overlay-src … --tmp-overlay` mounts the overlayfs (`userxattr` option) and the last source goes on top.

### Handler folders

These folders sit next to `handler.json`. A symbolic link disables them (`parse`).

| Folder | Effect | Code |
|---|---|---|
| `overlay/` | Its files replace the game's, read-only, for the session. Without `splitdeck_game_overlay`, only files that already exist in the game can be replaced: « Dossier overlay du handler : <file> absent du jeu ». With it, `overlay/` becomes a layer of the game copy and can add files. 256 files at most. | `file_overrides.overlay_mounts`, `plan.game_overlay_dirs` |
| `profile_copy_home/` | Copied once into each player's `HOME`; a file already there is never replaced. 4096 files at most, links refused. | `profile_saves.copy_missing` |
| `profile_copy_windata/` | The same in the prefix's `drive_c/users/steamuser`. Ignored for a native game. | `profile_saves.copy_missing` |

No bundled handler uses these folders. A handler can also carry files of its own: `openspades/` holds `server.py` and `server.toml`, started by `"splitdeck_server": "python3 \"$HANDLERDIR/server.py\""`. That path follows the handler folder, just as `$SPLITDECKDIR` follows the plugin.

### Refused combinations

| Key | Not allowed with | Requires |
|---|---|---|
| `splitdeck_steam_api_paths` | `splitdeck_share_steam_client`, `splitdeck_native_split`, `splitdeck_profile_workdir`, non-empty `game_null_paths` | `use_goldberg` |
| `splitdeck_steam_api_variant: "experimental"` | — | Windows game, `splitdeck_steam_api_paths` |
| `splitdeck_steam_interfaces_source` | — | `splitdeck_steam_api_paths` |
| `splitdeck_share_steam_client` | `use_goldberg` | — |
| `splitdeck_steam_allow_internet`, `splitdeck_steam_overlay`, `splitdeck_steam_window` | — | Windows game, `use_goldberg` |
| `splitdeck_steam_build_id`, `splitdeck_steam_auto_accept_invite`, `splitdeck_steam_auto_send_invite` | — | `use_goldberg` |
| `splitdeck_steam_join_lobby` | `splitdeck_native_split` | `use_goldberg` |
| `splitdeck_steam_lobby_invite` | `splitdeck_native_split` | `use_goldberg` |
| `splitdeck_input_map` | `splitdeck_native_split` | — |
| `splitdeck_input_map_only` | — | `splitdeck_input_map` |
| `splitdeck_join` | `splitdeck_native_split` | `$SERVER`, or `$SERVER_HOST` + `$SERVER_PORT`, in `args` |
| `splitdeck_host_args` | `splitdeck_server`, `splitdeck_native_split`, `splitdeck_local_hosts`, `splitdeck_photon_server` | Guest arguments in `args`. See the address resolution rules above. |
| `splitdeck_join_lan` | — | `splitdeck_join` |
| `splitdeck_local_hosts` | `splitdeck_host_args` | `splitdeck_server`, `splitdeck_join`, one address per player |
| `splitdeck_photon_server` | `splitdeck_server`, `splitdeck_host_args` | — |
| `splitdeck_isolated_network` | `splitdeck_native_split`, `splitdeck_local_hosts` | — |
| `splitdeck_hosts` | Photon's names with `splitdeck_photon_server` | — |
| `splitdeck_eos_paths`, `splitdeck_prefix_setup`, `splitdeck_proton_defaults`, `splitdeck_unity_dialog` | — | Windows game |
| `splitdeck_launch_dialog` | `splitdeck_unity_dialog` | Windows game |
| `splitdeck_eosr_auto_join` | `splitdeck_isolated_network`, `splitdeck_native_split` | `splitdeck_eos_paths` |
| `splitdeck_file_overrides` | `splitdeck_profile_dirs`, `splitdeck_profile_workdir`; paths shared with the isolated API | — |
| `splitdeck_ini_values` | `splitdeck_profile_dirs`, `splitdeck_profile_workdir`, `splitdeck_file_overrides` on the same file | file present in the game |
| `splitdeck_byte_patches` | `splitdeck_file_overrides` or `splitdeck_ini_values` on the same file | file of the expected edition (SHA-256) |
| `splitdeck_profile_workdir` | `splitdeck_workdir` other than `.` | — |
| `splitdeck_profile_config_append` | — | file inside a folder of `splitdeck_profile_dirs` |
| `splitdeck_java_heap_mb` | non-empty `runtime` | `.jar` `exec` |
| `splitdeck_community_launcher` | `use_goldberg`, shared Steam, native mode, server, joining, `splitdeck_host_args`, `splitdeck_first_run_args`, `splitdeck_prefix_setup`, `splitdeck_profile_dirs`, `splitdeck_file_overrides`, isolated API, `splitdeck_profile_config_append`, `splitdeck_profile_workdir`, `splitdeck_workdir` | `exec` `CoDWaW.exe` or `BlackOps.exe`, Windows game |

## Creating a handler step by step

This path follows the one used for the bundled handlers, with a game installed through Steam or GameDeck.

### 1. Identify the engine and the executable

| Clue in the game folder | Engine | Executable to target | Window arguments |
|---|---|---|---|
| `<Game>_Data/Managed/Assembly-CSharp.dll` | Unity Mono | `<Game>.exe` | `-screen-fullscreen 0 -screen-width $WIDTH -screen-height $HEIGHT` |
| `GameAssembly.dll`, `<Game>_Data/il2cpp_data/Metadata/global-metadata.dat` | Unity IL2CPP | `<Game>.exe` | same |
| `<Project>/Binaries/Win64/<Project>-Win64-Shipping.exe`, `Engine/` | Unreal | preferably the `-Win64-Shipping.exe` | `-windowed -ResX=$WIDTH -ResY=$HEIGHT` |
| `data_<game>_linuxbsd_x86_64/` | Godot (Linux) | the native binary | depends on the game (`--resolution $WIDTHx$HEIGHT`) |
| `bin/engine.dll` and `<game>/gameinfo.txt` | Source | `hl2.exe` or the game's executable | `-windowed -noborder -w $WIDTH -h $HEIGHT -novid` |
| `*.pk3` in `baseq3/`, `base/`, `Main/` | id Tech 3 | the game's executable | `+set r_fullscreen 0 +set r_mode -1 +set r_customwidth $WIDTH +set r_customheight $HEIGHT` |
| `main/*.iwd` | Call of Duty 2 to World at War | the game's executable | `+set r_fullscreen 0 +set r_mode $RESOLUTION` |
| `*.pk4` in `base/` | id Tech 4 | the game's executable | `+set r_fullscreen 0 +set r_mode -1 +set r_customWidth $WIDTH +set r_customHeight $HEIGHT` |
| `Binaries/(Win32/)<Game>.exe`, `<Game>Game/CookedPC/` | Unreal 3 | the executable under `Binaries/` | `-windowed -ResX=$WIDTH -ResY=$HEIGHT` |
| `System/Core.u`, `System/Engine.u` | Unreal 1, 2, 2.5 | the executable in `System/` | `-windowed -ResX=$WIDTH -ResY=$HEIGHT` (not confirmed for every game) |
| `Bin32/` or `Bin64/CrySystem.dll` | CryEngine | the executable in that folder | `+r_Fullscreen 0 +r_Width $WIDTH +r_Height $HEIGHT` |
| `bin/xrCore.dll` | X-Ray (S.T.A.L.K.E.R.) | `bin/xrEngine.exe` | `-nointro`; window in `user.ltx` (`vid_mode`, `rs_fullscreen`) |

The Dunia (Far Cry 2), Asura, Warscape, Clausewitz, GIANTS, Serious Engine, Vision and Chrome engines have no documented window argument: their mode and size live in a game settings file (`GamerProfile.xml` for Far Cry 2, for example), to be set through `splitdeck_profile_defaults` or `splitdeck_ini_values`.

Check:

- **The edition's launcher.** A package with a network fix may contain `launch_data.of`: the executable and arguments it expects. SplitDeck compares them and warns before the session (`steam_api.launch_data_notice`).
- **The launch GameDeck prepares**: working folder, arguments, environment. Reproduce it before drawing conclusions (`splitdeck_workdir`, `args`, `env`).
- **An executable in a subfolder.** If `exec` is not at the root, the relative path is enough (`out-of-ore-network`).

### 2. Find the right Steam library

Look for `steam_api64.dll` (64-bit), `steam_api.dll` (32-bit) or `libsteam_api.so` (native):

| Engine | Usual location | Example |
|---|---|---|
| Unity | `<Game>_Data/Plugins/x86_64/steam_api64.dll` | `repo-network` |
| Unreal | `Engine/Binaries/ThirdParty/Steamworks/Steamv<NNN>/Win64/steam_api64.dll` | `out-of-ore-network` |
| Others | game root | `hammerting-network` |

List **every** copy: the game may load several (`the-forest-network` mounts two).

Then find the **original** library, the one that carries the interface versions. Modified editions rename it next to the API:

| Name next to the API | Handler using it |
|---|---|
| `steam_api64.of`, `steam_api.of` | `carrier-command-2-network` |
| `steam_api64_of.dll` | `the-forest-network` |
| `steam_api64.rne` | `techtonica-network` |
| `steam_api64.cdx` | `hammerting-network` |
| `steam_api64.org` | `from-the-depths-network`, `forewarned-network` |
| `steam_api64_o.dll` | `out-of-ore-network` |

Quick test: an original library contains names such as `SteamClient020` or `SteamUser023` (the same pattern as `steamemu.interfaces`):

```sh
strings -n 8 steam_api64.of | grep -E '^Steam[A-Za-z]+[0-9]{3}$' | head
```

A network-fix loader has none. Then put the original in `splitdeck_steam_interfaces_source`. If `steam_api64.dll` already is the original (`repo-network`), the key is optional.

### 3. Find the real Steam ID

The ID comes from the edition, not from its store name:

- the network fix's `.ini`, key `RealAppId` (Hammerting: in a subfolder of the edition);
- `steam_appid.txt` next to the executable;
- `steam_settings/steam_appid.txt` of an emulator shipped with the edition;
- the Steam store page, as a last resort.

Beware of `480` (Spacewar): it is Valve's test application, used by network-fix recipes; it is not the game's ID. With a wrong ID, some games restart through Steam then quit with code 0 (Kill It With Fire 2, network campaign).

Put it in `steam_appid`. Bundled handlers also copy it into `env` (`SteamAppId=… SteamGameId=…`); with `use_goldberg`, SplitDeck enforces `steam_appid` anyway (`steamemu.player_setup`).

### 4. Find the network layer

SplitDeck inspects Windows games before each session and writes what it finds to the log (`services.detect`). The same clues can be looked for by hand:

| Clue | Layer | SplitDeck answer | Odds |
|---|---|---|---|
| Only `steam_api*` | Steam lobbies, Steam P2P, Mirror/FizzySteamworks, Facepunch | `use_goldberg` + isolated API | good |
| `Photon3Unity3D.dll`, `PhotonRealtime.dll`, `PhotonUnityNetworking.dll`, `PhotonBridge.dll`, `PhotonIntegration=true` in the network fix's `.ini` | Photon Realtime / PUN | `splitdeck_photon_server` | good |
| `Fusion.Runtime.dll`, `bolt.dll`, `Photon.Bolt.dll`, `Quantum.*` | Photon Fusion, Bolt, Quantum | none | low |
| `EOSSDK-Win64-Shipping.dll`; `[EOSAuthWrapper]` in the network fix's `.ini` | Epic Online Services | `splitdeck_eos_paths` | medium |
| `PlayFab*.dll`, `PartyWin.dll` | PlayFab | none | low |
| `Unity.Services.Authentication.dll` | Unity Gaming Services | none | low |
| `PhotonChat.dll`, `Photon.Chat` (metadata), beside Photon | Photon Chat (groups, codes, invitations) | none; Photon rooms stay local | low if the game uses it |
| `Unity.Services.Relay.dll`, `Unity.Services.Lobbies.dll` | Unity Relay / Lobby (Unity's cloud) | none; Unity anonymous sign-in possible | low to medium |
| `Mirror.dll`, `FishNet.Runtime.dll`, `Unity.Netcode.Runtime.dll` without `FizzySteamworks`/`FishySteamworks`/a Facepunch transport | Direct connection (KCP, LiteNetLib, Unity Transport) | the game's IP or LAN play, `$SERVER`; `splitdeck_isolated_network` for a fixed port | good if the game offers IP |
| `gamespy.com` in the executable or a library next to it | GameSpy (master servers closed) | the game's LAN with `splitdeck_isolated_network`; `splitdeck_hosts` towards a replacement master server | LAN worth a try |
| `MicrosoftGame.config`, `appxmanifest.xml` | Microsoft Store (GDK, UWP): Xbox Live | the game's LAN or IP play only, `splitdeck_isolated_network` (`store-lan` variant); otherwise the Steam edition | none online, LAN worth a try |
| IP address or port in the menus | LAN / direct IP | `$SERVER`, `splitdeck_join` | good |

For IL2CPP games, `services.py` also looks for these names in `global-metadata.dat`. A publisher's own service (accounts, lobby codes, word lists) cannot be replaced: the game's log often shows it.

### 5. Choose the recipe

| Recipe | When | Keys | Examples |
|---|---|---|---|
| **Isolated API** | ordinary Steam game, the general case | `use_goldberg`, `steam_appid`, `splitdeck_steam_api_paths`, often `splitdeck_steam_interfaces_source`, `splitdeck_steam_allow_internet`, `splitdeck_steam_overlay`; `onlinefix64=d` in `WINEDLLOVERRIDES` | `out-of-ore-network`, `repo-network` (the most common recipe) |
| **SteamStub** | SplitDeck shows the SteamStub notice and the game stops on « Application load error 3:0000065432 » | isolated API **and** the network-fix loader kept: `WINEDLLOVERRIDES=steam_api64=n;winmm=n,b;onlinefix64=n` | `railroads-online-network`, `stronghold-crusader-de-network` |
| **Emulated client only** | the game must keep its own Steam API | `use_goldberg` without `splitdeck_steam_api_paths`; if needed `splitdeck_file_overrides` to put the original back | `forewarned-network`, `deep-rock-galactic-network` |
| **Shared Steam** | nothing else works, the game has its own network identity | `splitdeck_share_steam_client: true`, `use_goldberg: false`, the vendor's recipe in `env` | `sledding-game-network` (same Steam account for everyone) |
| **LAN / IP** | the game offers an address or port | isolated API or native; `+connect $SERVER` and `splitdeck_join` if the game accepts the address as an argument | `openarena`; typed by hand: `besiege-network`, `7-days-to-die-network` |
| **Dedicated server** | the game ships a server | `splitdeck_server`, `splitdeck_join`, `$SERVER` | `killingfloor-network`, `tinkertown-network` |
| **Built-in host** | player 1's game hosts | `splitdeck_host_args`, `splitdeck_join` | `insurgency-coop` |

Add, depending on the network layer: `splitdeck_photon_server` (Photon) or `splitdeck_eos_paths` (EOS).

For a game that can only be joined by invitation: `splitdeck_steam_api_variant: "experimental"`, `splitdeck_steam_overlay: true` and, if needed, `splitdeck_steam_auto_send_invite: true` (host) and `splitdeck_steam_auto_accept_invite: true` (guests). If the game reads `+connect_lobby` at startup, `splitdeck_steam_join_lobby: true` avoids the overlay: the guests start straight into the host's lobby.

### 6. Set rendering, frame rate and start delays

- **Rendering**: `splitdeck_render_size: [1280, 800]` by default; `[960, 600]` for a heavy game or a lobby screen too big for the cell.
- **Frame rate**: `splitdeck_fps_limit: 30`. Exception: some games refuse online play with a capped frame rate (Dark Souls III).
- **Start delays**: `pause_between_starts` of 8 to 12 s for a Windows game (prefixes, loading); 2 to 5 s for a light native game; up to 60 s if the host must load its map before the guest.
- **Proton**: pin `splitdeck_proton` to the version you tested. GE-Proton11-12 has no 64-bit `dxva2.dll`: a game that needs it moves to `UMU-Proton-10.0-4`.

### 7. Choose a controller translation

1. Try the game's own controller support first: many Unity and Unreal games handle it.
2. If the game is played with keyboard and mouse, pick a close existing profile (`muck` for WASD and mouse, `torchlight2` for a pointer game, `generic` for mouse-driven menus and a WASD game).
3. Add `splitdeck_input_map_only: true` if the game also reads the controller, to avoid double input.
4. A custom profile goes into `input_mapper.py` (the `PROFILES` table), with keys taken from the game's settings.

Menus and text input often need a pointer: say so in `splitdeck_notes`.

### 8. Handle saves and profiles

Each player already has their own `HOME` and prefix. Check where the game writes:

| The game writes… | Key |
|---|---|
| to `HOME` or `AppData` | nothing to do |
| to a folder of the game | `splitdeck_profile_dirs` |
| to its working folder | `splitdeck_profile_workdir` |
| anywhere in its folder | `splitdeck_game_overlay` |
| to a folder it does not create | `splitdeck_windata_dirs` |
| a useful initial setting (name, port) | `splitdeck_profile_defaults`, `splitdeck_proton_defaults` |
| elsewhere, set by an argument | `$PROFILEDIR` in `args` (`deep-rock-galactic-network`: `-UserDir=…`) |

Two players cannot have the same profile name: preparation refuses it.

### 9. Check the handler

**The handler.** A personal handler goes in `~/.local/share/splitdeck/handlers/<game>/handler.json`; a bundled one in `py_modules/splitdeck/handlers/<game>-network/handler.json`. Quick check from the source root:

```sh
PYTHONPATH=py_modules python3 -c "import json,sys; from pathlib import Path; from splitdeck import handlers; f=Path(sys.argv[1]); print(handlers.parse(json.loads(f.read_text()), f.parent))" py_modules/splitdeck/handlers/<game>-network/handler.json
```

The output of `parse` is what the session will use; its keys usually lose the `splitdeck_` prefix: `steam_api_paths`, `photon_server`, `eos_paths`, `input_map`, `server`, `join`; `splitdeck_proton` becomes `proton_tool`.

**The handler notes.** In English for bundled handlers, 1,600 characters at most: edition, recipe, host/guest steps, limits (what was not checked).

### 10. Validate in play

A handler is only qualified after a short real game for two:

- both players in the same game, each visible to the other;
- independent controls;
- a clean exit of both instances.

A menu alone is not enough. Write down what was not checked (long play, saving, remote friend).

## Automatic setup

Since 0.3.222, a Windows game installed by GameDeck can be launched for two **without a handler**. The SplitDeck page lists these games under "Play together with another game".

With two players, two assigned controllers and the required components ready, "Play [game] together" detects the settings and starts both instances. When setup is required, the page keeps the detected setting available. Complete setup and select "Start together" to start.

**What is detected** (`py_modules/splitdeck/autoprofile.py`), in the game folder and the GameDeck entry:
- the `steam_api` library to isolate, and its original library for the interfaces (`.of`, `.rne`, `.cdx`, `.org`, `_o.dll`);
- the real App ID: GameDeck entry, `RealAppId` in the network fix's `.ini`, `steam_appid.txt` and emulator settings, then last `RealAppId` in a `steamfix.ini` (22/12/2026, one edition of Backrooms Lost Runners: `steamfix64.dll` and a `winmm.dll` proxy, no `steam_appid.txt`). `FakeAppId` (480, Spacewar) is never taken; the `winmm.dll` proxy stays out through `winmm=b`, as for other editions;
- the edition's network fix, its loader and SteamStub protection;
- EOS (EOS Reimagined), Photon (local Photon server) and the engine: window arguments for Unity, Unreal (1 to 5), Godot, Source, id Tech 3 and 4, Call of Duty 2 to World at War, CryEngine; `-nointro` for X-Ray (table in [step 1](#1-identify-the-engine-and-the-executable));
- the controllers the game reads (`pad_api.py`): import tables (and delay-load tables) and strings of the executable and of the libraries in its folder and its `bin*` sub-folders, at most 32 files and 64 MB per file. Unity, Unreal and Godot are not read: their engine handles controllers.
  - XInput, Windows.Gaming.Input, GameInput or SDL: the game's controller is kept;
  - DirectInput or the WinMM joystick only: the game's controller is kept; the `@kbm` variant translates it if it does not answer;
  - none of these: every variant gets `splitdeck_input_map: "generic"` and `splitdeck_input_map_only: true`. Each player's controller drives a pointer and keys in their own cell (strategy games' mouse-driven menus, for example). The `@pad` variant removes this translation. Both variants are reached by their id (`<variant>@kbm`, `<variant>@pad`); the page does not offer them by itself yet, and a saved handler can also be fixed through `splitdeck_input_map`;
- Unity's configuration dialog (`<exe>_Data/ScreenSelector.bmp` or `.png`): every variant gets `splitdeck_unity_dialog`;
- a launch dialog among the executable's resources (non-Unity games): every variant gets `splitdeck_launch_dialog: true` and `splitdeck_keep_window`. The rule is stricter than at run time: only buttons, texts and drop-down lists, at least one radio button or list, `IDOK` present, at most `IDCANCEL` besides. Executables over 64 MB are not read. On the test machine, only `shogun2.exe` (« DirectX 9 / DirectX11 / DirectX10 · OK ») meets this rule among 1,675 game and Proton executables;
- Microsoft Store editions (GDK or UWP), see below;
- editions no variant can launch, flagged before any attempt: GDK calling `xgameruntime.dll`, Epic only, SteamStub without a loader or an original Steam library.
- a game with no Steam API and no network fix (GOG package, older LAN game) gets the `lan` variant: the game's own LAN or IP multiplayer, no emulator, a network per player.
- an engine that hosts and joins from its command line (`py_modules/splitdeck/meet.py`, since 10 December 2026): player 1 hosts through `splitdeck_host_args`, the others join through `$SERVER`, without the menus. This variant comes before the menu one, which stays the fallback:
  - **X-Ray** (S.T.A.L.K.E.R., `fsgame.ltx` and `bin/xrEngine.exe` or `bin/XR_3DA.exe`): the `lan-cli` variant. The engine is started directly, not the launcher, with `-nointro -r2`. Player 1 runs `-start server(mp_pool/dm/public=0/maxplayers=4/hname=SplitDeck/portsv=5445) client(localhost/name=$PROFILE)` (`testers_mp_factory/deathmatch` for Shadow of Chernobyl), the others `-start client($SERVER_HOST/port=5445/name=$PROFILE)`. The data folder `fsgame.ltx` names (`_appdata_` in GOG packages) is copied for each player when it exists;
  - **SWAT 4** (`Content/System/Swat4.exe` or `ContentExpansion/System/Swat4X.exe`, with their INI files): the `lan-cli` variant. Player 1 opens `SP-FairfaxResidence?listen`, the others the `$SERVER` address (UDP 10480). For the session, `SwatGUIState.ini` switches to LAN co-op (`GameType=MPM_COOP`, `bLAN=True`) and `Swat4.ini` to a 1280×800 window (`splitdeck_ini_values`);
  - **Source** (`<mod>/gameinfo.txt` and maps in `<mod>/maps`, with a Steam API): the `api+host` variant, right after the isolated API. Player 1 runs `+sv_lan 1 +maxplayers 4 +map <map>` (a known map, else the first one that is not a menu background), the others `+connect $SERVER` through the console's address (`splitdeck_join_lan`), as the Counter-Strike: Source and Insurgency handlers do.

  These recipes remain hypotheses until a session confirms them.
- without a Valve Steam library (only the emulator shipped with the edition, as in one edition of The Darkness II): the interface versions of the game's own era, read from a list of the edition's emulator (`steam_interfaces.txt`, `steam_api.ini`, `rld.ini`, `SmartSteamEmu.ini`…), otherwise from the executable itself (32 MiB at most), at least three names. Without them, the emulator answers with today's interfaces.
- the X-Ray engine (S.T.A.L.K.E.R.: `bin/xrEngine.exe` or `bin/XR_3DA.exe` under a folder holding `fsgame.ltx`): the game starts from the `fsgame.ltx` folder, with `-nointro -r2` (DirectX 9). A launcher beside it (`Stalker-COP.exe` of the GOG package, which returns at once) gives way to the engine. When `xrRender_R4.dll` is shipped, a second `lan+r4` variant tries `-r4` (DirectX 11).
- the game's Unity code reads `+connect_lobby` (`Assembly-CSharp.dll` or `global-metadata.dat`, 128 MiB read at most per file): the `api+lobby` variant (`splitdeck_steam_join_lobby`) is offered first; the host creates their game, the guest starts in their lobby (CRACK, Schedule I, Invokyr).
- saves or settings in the game folder: a `Save`, `Saves`, `Savegame(s)`, `SaveData`, `Saved`, `Profile(s)`, `UserData`… folder at the root, next to the executable or one level below the root (`<exe>_Data/SaveData`), or a `settings.json`, `options.ini`, `config.ini`, `*.sav`… file at the root or next to the executable. Every variant gets `splitdeck_game_overlay: true`. Logs alone do not count: sharing them is harmless;
- Unity's `single-instance=` line in `<exe>_Data/boot.config` (turned off for the session, see [Two copies of the same game](#two-copies-of-the-same-game));
- EasyAntiCheat or BattlEye: a chosen anti-cheat launcher (`start_protected_game.exe`, `<Game>_BE.exe`…) gives way to the game's executable, named by `EasyAntiCheat/Settings.json` or found next to it; lower confidence.
- up to four redistributables shipped with the edition (`_CommonRedist`, `_Redist`, `redist`…), including Visual C++ (`vcredist*`, `VC_redist*`, `/q`), MSXML 4 (`msxml4*.exe`, `/quiet`) and OpenAL (`oalinst.exe`, `/s`). The 64-bit redistributables are only used for 64-bit games. Proton provides DirectX.
- a game switch that skips the game's own Proton or Linux notice (since 22 December 2026): `-` followed by `No`, `Skip`, `Hide` or `Disable`, then `Proton`, `Linux` or `Wine`, then `Information`, `Info`, `Warning`, `Message`, `Dialog` or `Popup`, in ASCII or UTF-16, case-sensitive, in the executable started (512 MiB read at most). It is added once to the `args` of every variant. Pioneers of Pagonia (.NET NativeAOT) otherwise opens its own « The game is currently running on Proton. » window, which nobody can answer in the session; `-NoProtonInformation` skips it;
- a local split screen the edition already has (since 22 December 2026): « Split Screen », « Split-Screen », « Local Co-op », « Couch Co-op » (with or without the hyphen, any case, ASCII or UTF-16) and, outside Unreal, the word `Splitscreen`, in the game's files. Unity: `resources.assets`, `level*` and `sharedassets*.assets` in `<exe>_Data`; Unreal: the `.pak` files of `<Project>/Content/Paks`, never the executable nor `Engine/` (every Unreal build contains `SplitScreen` and `bDisableSplitScreen`); Godot: the `.pck` and the executable; other engines: the executable. 24 files, 16 MiB from the start of each file and 64 MiB in all at most. The `native_split_screen` fact and a reason at the top of the list report it (Mother Machine: « Play Split Screen » in the menu): no network profile when the edition already plays two on one screen. It is only a hint: no variant is removed.
- the Steam store categories (since 23 December 2026): when the App ID is known, the Steam store is asked once (`https://store.steampowered.com/api/appdetails?appids=<App ID>&filters=categories`, 5 s at most, only the App ID is sent, generic User-Agent). « Shared/Split Screen », « Shared/Split Screen Co-op » or « Shared/Split Screen PvP » (categories 24, 39, 37) come first: `native_split_screen` is then « catégorie Steam : … » and its reason precedes the files' one. Slip & Skid and WheelMates offer « Play Locally » / « Play Local » inside compressed IoStore packs that the file reading does not see. The answer is kept with its date in `steam-categories.json` (the plugin's data folder) and not asked again; a failure is silent (one log line), retried a day later at the earliest. Same rule as the files' hint: no variant removed, no pre-launch notice. Turned off by `"enabled": false` in `steam-categories.json` or `SPLITDECK_STEAM_CATEGORIES=0` in Decky's environment. App ID 480 (Spacewar) is never asked.
- the edition's batch launcher (since 23 December 2026): the `.bat` and `.cmd` files in the executable's folder and the two folders above it (never above the game folder; 8 files, 4 KB per file at most) are read, never run. Installer and redistributable ones (`setup`, `install`, `vc_redist`, `dxsetup`, `_CommonRedist`…) are ignored. When **exactly one** starts the chosen executable (path relative to the `.bat`, any case, `\` or `/`, `%~dp0`, `start "" …`, `start /d`, `cd /d` or `pushd` before it), the game starts the same way: in the `.bat`'s folder (or the last `cd`'s), with its fixed arguments placed before the window ones. `%*`, `%1`… and redirections (`> log.txt`, `2>&1`) are dropped. A `.bat` that does anything else (`set`, `call`, `if`, `&&`, another program, a variable in the arguments) is not used, nor are two candidate launchers. The `bat_start` fact and the reason « lancé comme START.bat : dossier « … », arguments « … » » report it. Aquapark Tycoon: `START.bat` runs `bin\TycoonGame.exe --watermark %*`; started from `bin`, the game stopped on « Could not load Aquapark Tycoon data files ». X-Ray's folder (`fsgame.ltx`) and Unreal's when the `Shipping` executable replaces the bootstrap stay the engine's; only the arguments are taken.

**The variants, tried in this order**:
1. isolated API;
2. isolated API without the local Photon server;
3. isolated API with EOS Reimagined;
4. isolated API with the network-fix loader;
5. emulated Steam with the game's original API;
6. network-fix loader with emulated Steam;
7. experimental API with invitations;
8. shared Steam client.

A SteamStub-protected edition jumps straight to the recipes that keep the loader. When the network fix's library carries the « Steam is not launched » message (older 32-bit fixes), those recipes get `splitdeck_steam_window`: the game starts through Proton's `steam.exe`, which provides the expected « Steam » window. Without a loader, when the game keeps its original Steam library, the `steamclient` variant is offered with `splitdeck_steam_window`: the emulated client, started through `steam.exe`, gets past SteamStub (Sniper Elite 3). A "wrapper" network fix (`ValveDll32` in its `.ini`, no `winmm`) gets the same variant before the shared Steam client; a `winmm.dll` next to that `.ini` is kept (`winmm=n,b`), as in GameDeck's recipe for Stronghold Crusader 2. The game starts in its executable's folder, unless its Steam library sits in a parent folder: it then starts there, as with Steam. An instance killed for lack of memory is relaunched at 960×600. If everything fails and UMU-Proton 10 is installed, the chain starts again with it. A game whose executable or `libcef.dll` imports `dxva2.dll`, missing from GE-Proton11-12 in 64 bits, retries the failed attempt under UMU-Proton 10 before any other variant (Blazing Sails). An Unreal development build (`<Project>.exe` in `Binaries/Win64`) left next to `<Project>-Win64-Shipping.exe` gives way to it, unless `Manifest_NonUFSFiles_Win64.txt` lists it (Trail & Error: « ObjectSerializationError … Bad export index »).

**Microsoft Store editions (GDK, UWP)**. An edition with a network fix is sometimes the Microsoft Store one instead of the Steam one (Mount & Blade: Warband 1.174, Rise of Nations: Extended Edition 1.0.16.2). Its online play goes through Xbox Live, with one real Microsoft account per player: the network fix's `.ini` in these packages only holds a `ProductId` (the Store licence), and `GDK_Helper.bat` or `UWP_Helper.bat` register the package on Windows in developer mode. Proton has neither Gaming Services nor Xbox sign-in, and no free emulator gives each instance an Xbox identity.

| Clue | Edition |
|---|---|
| `MicrosoftGame.config`, `XGameRuntime.Thunks.dll`, `XCurl.dll`, a `WinGDK` executable | GDK |
| `AppxManifest.xml`, `AppxBlockMap.xml`, `AppxSignature.p7x` without the above | UWP |
| `delivered_edition: "microsoft-store"` in the GameDeck entry (rc853), without these files | Microsoft Store |

What the automatic setup does:
- **GDK calling `xgameruntime.dll`** (an `XGameRuntime.Thunks.dll` file, a `WinGDK` executable, or the library's name inside the executable), with no `xgameruntime.dll` in the folder: refused. Windows provides this runtime through the Gaming Runtime package; it is missing under Proton and the game stops before its menu (PEAK GDK: "Failed to load xgameruntime.dll. Error code: 126").
- **Otherwise, without a Steam API**: the `store-lan` variant, low confidence. No Steam emulator, the network fix kept as the edition loads it (`onlinefix64=n`, `winmm=n,b` when its loader is there), and each player in a network of their own (`splitdeck_isolated_network`). It only helps games that have their own LAN or direct IP mode.
- **A network fix's `.ini` naming Steam App IDs** (`RealAppId`, `FakeAppId`) with the loader: the `store-steam` variant first, loader kept and emulated Steam per player, like `of-steamclient`.
- **A Steam API is present** (a stray Microsoft Store file in a Steam edition, like 7 Days to Die): the usual Steam recipes.

A "Failed to load xgameruntime.dll" failure is recognised in the log (`gdk-runtime`).

**After the session**, SplitDeck asks whether the players played together:
- "played": the setting is saved as a handler in `~/.local/share/splitdeck/handlers/auto-<game>/`. A hand-written handler is never replaced;
- "nothing" (the game did not start) or "apart" (each in their own game): the next variant is offered.
- "apart": the same variant runs again first with a network per player (`@net`), then, when it uses the Steam emulator, with automatic invitations (`@invite`: `splitdeck_steam_auto_send_invite` and `splitdeck_steam_auto_accept_invite`). The host's emulator invites the other players when the game opens Steam's invite dialog; the guests' emulators accept on their own. The "experimental API with invitations" variant now sends them too. Still apart: the same variant runs again with the join into the host's lobby (`@lobby`: `splitdeck_steam_join_lobby`). The guests wait for the host's lobby, then start with `+connect_lobby <id>`. Still apart: the invitation to the host's lobby (`@friend`: `splitdeck_steam_lobby_invite`), for games that join only from Steam's friend list; then the network per player and, last, `@net@friend`.
- an instance killed for lack of memory: the same variant at 960×600 (`@960`), then with reduced memory (`@low`): the engine's lowest quality on its command line (Unity: `-screen-quality "Very Low"`, the level's name as Unity matches it) and the video memory DXVK reports lowered to 1 GiB (`DXVK_CONFIG=dxgi.maxDeviceMemory=1024;dxgi.maxSharedMemory=1024`), so that the game picks smaller textures. Unreal: `sg.*` groups at 0 through `-ExecCmds`; `sg.ShadowQuality` goes to 0 only on a recognised Unreal Engine 4 (`++UE4+`, a `4.N.N-…+++` version in the executable, or `Engine/Build/Build.version` with major version 4) and stays at 1 otherwise: at 0, We Are So Dead (UE5) stopped within 15 s on a `ShadowRendering.cpp` assertion (22/12/2026). Unreal Engine 5 proofs (23/12/2026, WheelMates, an unrecognised Lyra project): branch name `++UE5+` or `+UE5-`, version string `5.N.N-<changelist>+++<branch>` whatever the branch name, console variables `r.Lumen.` / `r.Nanite.` (ANSI or UTF-16, at most 512 MB of the executable read), an IoStore `.utoc` table in `<Project>/Content/Paks` of version 4 or later (Unreal 4.26 and 4.27 write 2 and 3: a `.utoc` alone proves nothing), `Engine/Build/Build.version` with major version 5. Version not established: shadows at 1, the lowest level that is safe on both engines.
- an almost full graphics card (22/12/2026, `vram`): during the session, the runner reads the video memory in use every 5 s from amdgpu's sysfs (`/sys/class/drm/card*/device/mem_info_vram_used` and `mem_info_vram_total`), else every 10 s from `nvidia-smi` (started without waiting for it, stopped after 3 s; nothing is read when the tool is missing). The peak is kept in `session.json` (`vram_peak`: `used_mib`, `total_mib`) and the session log gets one single line from 94 % of the card (« mémoire vidéo presque pleine : 7 773 / 8 192 Mio »). A failed attempt (early exit, black picture, "nothing", error) with such a peak follows the same ladder as a killed instance: `@960`, then `@low`. A successful or undecided session is left alone, and a reason read in a log or a missing library comes first. Origin: two Pioneers of Pagonia (D3D12 through vkd3d) used 7.8 of the 8 GB of an NVIDIA card; Steam's interface (steamwebhelper) stopped in the NVIDIA driver and restarted while the games went on. That Steam crash is not detected.
- games that stopped by themselves within 120 s (`early-exit`): when the edition ships redistributables, the same variant is first run again once with the `@redist` suffix (`splitdeck_prefix_setup`). They stay installed in each player's prefix for the next variants.
- the emulator's « INTERFACE=… CALLER FN=… » box in the log (`steam-interface`): the same variant is run again once with the `@exe` suffix, interfaces read from the executable.
- "nothing" although the games ran (they did not stop by themselves before 120 s): a dialog may have been waiting for each player. The same variant is first run again with the `@dialog` suffix (`splitdeck_launch_dialog: true` and `splitdeck_keep_window`), once per series of attempts. It is not offered when the setting already answers a dialog (Unity or resources).
- "the picture stays black, white or frozen" although the games ran: the same variant is run again with one graphics variant at a time, then the chain goes on with the next variants. Order:
  1. `@60`: without the 30 frames per second limit. gamescope's virtual display goes from 29.83 Hz to 60 Hz; older games choose their display mode by its rate (Resident Evil 5: `RefreshRate=60Hz`). It is the only lead that holds for every renderer, hence its place;
  2. `@d3dx`: the game's own DirectX (`DXSETUP.exe /silent`, shipped in `_CommonRedist`, `Redist` or `DirectX` with its d3dx or d3dcompiler cabinets), installed once in each player's prefix by `splitdeck_prefix_setup`, with `d3dx9_NN` and `d3dcompiler_NN` native first (`n,b`). Offered only when the executable names those libraries. A known lead for effects compiled at start (Mount & Blade: Warband, "postFX.fx" window);
  3. `@defer`: DXVK creates its surfaces at the first present (`d3d9.deferSurfaceCreation`, `dxgi.deferSurfaceCreation` in `DXVK_CONFIG`), for games that create their renderer on a window not yet visible;
  4. `@wined3d`: WineD3D (OpenGL) rendering instead of DXVK (`PROTON_USE_WINED3D=1`).

  A Godot game tries `@vulkan` first: `--rendering-driver vulkan` in place of any other rendering driver. A Godot 4 build shipped with Direct3D 12 stays black under Proton (Slay the Spire 2, version 0.111: `swap_chain_resize … ERR_CANT_CREATE` in `godot.log`); with Vulkan both players reached the menu (22 December 2026). The variant is never applied by default.

  The libraries the executable names (`d3d9.dll`, `dxgi.dll`, `opengl32.dll`…) are read from the executable, without running anything: an OpenGL or Vulkan game only gets `@60`. The attempt's other suffixes (`@960`, `@net`, Proton) are kept.

**Limits**:
- The controller translation only targets games that read no controller at all: a custom profile (the game's own keys) stays more comfortable than `generic`.
- The in-game join steps (hosting, code, invitation) are left to the players.
- Publisher services (PlayFab, accounts) are only flagged.
- Saves kept elsewhere than in the folders and files above are not detected. Visual C++ prerequisites only are when the game folder ships them.

First game qualified this way: Shieldwall (9 December 2026), launched with the first variant.

**« Prêt à deux » marker** (0.3.316): each game in `get_state` carries a boolean `ready_for_two`, readable by another plugin through `get_state`. It is `true` for a game tried for two on the console and playable with a controller without a pointer: a handler bundled with SplitDeck that carries its qualification note (`splitdeck_notes`), or an automatic setup saved after the answer « Oui, on a joué ensemble » (source `auto`). It is `false` for a handler in error, a player's or PartyDeck handler, automatic profiles not saved, and games whose controller translation drives a pointer (A is the left click, like `generic`). Since 0.3.327, it is also `false` for a game whose profile declares `splitdeck_needs_mouse`; `tried_for_two` then only says the game was tried for two, and `needs_mouse` that a mouse is needed.

## Annotated examples

### R.E.P.O. — Unity Mono, Photon PUN (`repo-network`)

- Isolated API on `REPO_Data/Plugins/x86_64/steam_api64.dll`, which is the original: it is also the interface source.
- `onlinefix64=d` turns off the network-fix loader and its `PhotonIntegration`.
- `splitdeck_photon_server: true`: both players go through the console's Photon server.
- "JOIN FRIEND" opens the Steam overlay: the notes point to the public server list instead.

### House Flipper 2 — Unity IL2CPP, Photon Realtime (`house-flipper-2-network`)

- Same recipe as R.E.P.O.
- On Photon's cloud, the isolated API failed with « CustomAuthenticationFailed »; the local server removes that refusal.
- Joining by a six-letter lobby code.

### Hammerting — in-house engine, EOS (`hammerting-network`)

- Isolated API on `steam_api64.dll` at the root, interfaces read from `steam_api64.cdx`.
- `splitdeck_eos_paths: ["EOSSDK-Win64-Shipping.dll"]`: without EOS Reimagined, "Create Lobby" does nothing.
- Mouse game: `splitdeck_input_map: "hammerting"` and `splitdeck_input_map_only: true`.
- The guest joins the lobby **before** the host starts the game.

### Out of Ore — Unreal Engine 4, Steam sessions (`out-of-ore-network`)

- `exec` targets `OutOfOre/Binaries/Win64/OutOfOre-Win64-Shipping.exe` directly, with Unreal arguments.
- Isolated API on `Engine/Binaries/ThirdParty/Steamworks/Steamv151/Win64/steam_api64.dll`, interfaces in `steam_api64_o.dll`.
- Exclusive `outofore` translation.

### Roots of Pacha — Unity Mono, Photon PUN (`roots-of-pacha-network`)

- Same recipe as R.E.P.O., native controllers.
- With Photon's cloud, the guest loaded then fell back to the menu; the local server solved it.
- Joining by the six-letter "Cave ID".

### Slay the Spire 2 — native Linux, Godot (`slay-the-spire-2-network`)

- `exec: "SlayTheSpire2"`: native game, no Proton.
- `splitdeck_steam_api_paths: ["data_sts2_linuxbsd_x86_64/libsteam_api.so"]`: the emulator picks the 32- or 64-bit build from the game's file.
- `--resolution $WIDTHx$HEIGHT`: textual replacement of variables.
- Rendering `[960, 600]`, 30 frames/s, starts 8 s apart.

### Killing Floor — native Linux, dedicated server (`killingfloor-network`)

- `splitdeck_workdir: "System"`: the game starts from its `System` folder.
- `splitdeck_server` starts the game's server with the emulator's Steam library (`$STEAM_EMULATOR/api32`) and its own settings in `$SERVERHOME`.
- `splitdeck_join` UDP 7707 and `args: "$SERVER?Name=$PROFILE"`: automatic connection, and the game is announced to DeckLink.
- Isolated API on `System/libsteam_api.so`; `killingfloor` translation (the game reads no controller on Linux).

## Troubleshooting

The last session's log is `session.log`, in SplitDeck's data folder (`~/homebrew/data/SplitDeck/` under Decky); the three previous ones are kept as `.1` to `.3` (`runner.rotate_log`). Each player has a `player<N>.log`, the server a `server.log`.

### Notices shown before the session

| Notice | Cause | What to do |
|---|---|---|
| « Exécutable protégé par SteamStub … (« Application load error 3:0000065432 ») » (executable protected by SteamStub) | `.bind` section in the executable (`steam_api.steamstub`) | SteamStub recipe: keep the network-fix loader (`winmm=n,b;onlinefix64=n`) with the isolated API; otherwise shared Steam |
| « Édition … liée à un compte Epic (EOSAuthWrapper) … » (edition tied to an Epic account) | `[EOSAuthWrapper]` in the network fix's `.ini`, or `EOSAuthLauncher.exe` (`steam_api.eos_auth`) | `splitdeck_eos_paths`; the notice then disappears |
| « Le paquet indique un lancement par « … » (launch_data.of) » (the package names a launch) | executable or arguments differ from `launch_data.of` | use the executable and arguments it gives |
| « Le jeu passe par Photon (salons PUN/Realtime) … » (the game uses Photon) | Photon files or metadata (`services.detect`) | `splitdeck_photon_server` |
| « <fichier>.ini force le mode hors ligne de Photon ([Photon] OfflineMode) … » (the edition keeps Photon offline) | game INI with `[Photon] OfflineMode` other than `false`, local Photon server on (`services.offline_notices`) | `splitdeck_ini_values` with `OfflineMode` set to `false` |
| « Photon Fusion, Bolt ou Quantum … » | layer not covered | low odds |
| « Photon Chat présent … » (Photon Chat present) | Photon Chat shipped with PUN (`services.detect`) | if groups or codes fail: join the room by list or name, otherwise low odds |
| « Unity Relay ou Lobby … » | lobbies in Unity's cloud | try as is; no local answer |
| « Mirror, FishNet ou Netcode for GameObjects sans transport Steam reconnu … » (no Steam transport) | network framework without a Steam transport | the game's Host/Join by IP or LAN list; `splitdeck_isolated_network` for a fixed port |
| « GameSpy : ses serveurs maîtres sont fermés … » (GameSpy master servers closed) | GameSpy SDK in the executable or a library | the game's LAN with `splitdeck_isolated_network`; `splitdeck_hosts` |
| « PlayFab : … »; « Unity Gaming Services … » | service that needs a real Steam ticket | low odds |
| « Édition Microsoft Store (GDK ou UWP) … » | online play through Xbox Live | the game's LAN or IP mode with `splitdeck_isolated_network`; otherwise the Steam edition |
| « Anti-triche (EasyAntiCheat ou BattlEye) présent … » (anti-cheat present) | an `EasyAntiCheat`/`BattlEye` folder or their libraries in the game folder (`anticheat.detect`) | nothing: the game runs without it; its official servers refuse the players, its LAN or the edition's fix can bring them together |
| « Unity « instance unique » (boot.config) : désactivée pour la session … » (Unity single instance turned off) | `single-instance=` line in `<exe>_Data/boot.config` (`single_instance.prepare`) | nothing: a copy without that line is mounted read-only; a handler that substitutes `boot.config` itself keeps its own file |

### Common messages

| Message or symptom | Cause | What to do |
|---|---|---|
| « Application load error 3:0000065432 » | SteamStub protection without a real client | SteamStub recipe; otherwise `splitdeck_share_steam_client` |
| Each player stays on a « <Game> Configuration » dialog (« Play! », « Quit ») | configuration dialog of a Unity 4.x to 2019.2 game; no argument skips it | `splitdeck_unity_dialog: true` |
| Each player stays on a small choice window (renderer, resolution) with its « OK » button | the game's launch dialog (Total War: SHOGUN 2: « DirectX 9 » / « DirectX11 ») | `splitdeck_launch_dialog: true`; without radio button or list, `{"button": "…"}` |
| « Error: Steam is not launched. » box at start | older 32-bit network-fix loader: it looks for a « Steam » window `umu.exe` does not create | `splitdeck_steam_window: true` |
| « CustomAuthenticationFailed » (code 32755) | Photon's cloud checks a Steam ticket the emulator cannot produce | `splitdeck_photon_server`; keep `onlinefix64=d` |
| « MaxCcuReached » | the shared Photon account of the edition's network fix is full | same answer: local Photon server |
| « DnsExceptionOnConnect », regions replaced by IDs | seen with R.E.P.O.'s network-fix loader | turn the loader off (`onlinefix64=d`) and use the local server, as `repo-network` does |
| « Ticket for other app », « AuthenticateUserTicket error » | PlayFab | no replacement |
| The game restarts and quits with code 0 | wrong `steam_appid` | take `RealAppId` from the network fix's `.ini` |
| `GetSteamController` / interface error at start-up | interface versions missing | `splitdeck_steam_interfaces_source` pointing to the original library |
| « Library dxva2.dll … not found » | missing from GE-Proton11-12 | `splitdeck_proton: "UMU-Proton-10.0-4"` |
| « Émulateur Steam demandé sans identifiant Steam du jeu » (emulator without a Steam ID) | `steam_appid` missing or written in quotes | an integer without quotes |
| « API Steam absente du jeu : … » (Steam API missing from the game) | wrong path or different case | copy the exact path |
| « La source choisie ne contient aucune interface Steam reconnue » (no interface in the source) | the source is a loader | choose the `.of`, `.cdx`, `.org`, `_o.dll`… file |
| « Proton introuvable : … » (Proton not found) | version not on the console | install it, or change `splitdeck_proton` |
| « Deux joueurs auraient le même profil » (two players would share a profile) | player names identical once cleaned | distinct names |
| « Initialisation du joueur N échouée » (player N initialisation failed) | `splitdeck_first_run_args` did not return 0 within 90 s | read `player<N>-first-run.log` |
| « Lanceur anti-triche (EasyAntiCheat ou BattlEye) : … choisir l’exécutable du jeu : « … » » (anti-cheat launcher) | the handler's executable is the anti-cheat launcher, with no network fix next to it | put the named executable in `exec` |
| The second player quits at once (« already running », « SingleInstance ») | a native Linux game that wants to be alone; under Proton each player already has their own `wineserver` | see [Two copies of the same game](#two-copies-of-the-same-game) |
| The players share settings or saves; one overwrites the other | the game writes in its own folder | `splitdeck_game_overlay: true`, or `splitdeck_profile_dirs` for a few known folders |
| A terminal window in a player's screen | older version: `xdg-open` without a browser | fixed: `BROWSER=true` is forced |
| A full Steam client installs itself in a player's profile | older version: SDL3's Steam keyboard or a Steam launcher called from the sandbox | fixed: SplitDeck removes `SDL_ENABLE_STEAM_SCREEN_KEYBOARD` and replaces the Steam launchers with `/dev/null` (`plan.build`) |

### A guest does not see the host

Check in this order:

1. **Same identity.** With `splitdeck_share_steam_client`, both players have the same Steam account; many games then refuse the guest (« UserId … already joined »). Move to the isolated API.
2. **Local network filter.** The emulator filters connections outside the local network: an online service (Photon, settings) is not reached. Add `splitdeck_steam_allow_internet: true` (Content Warning).
3. **Publisher service.** Photon's cloud, PlayFab or an in-house server do not see emulated identities (Roots of Pacha before the local Photon server). The game's log names the service.
4. **Order of actions.** Some lobbies close when the host starts the game: the guest joins first (Hammerting).
5. **Invitation only.** Without a list or a code, the overlay is needed: `splitdeck_steam_api_variant: "experimental"`, `splitdeck_steam_overlay: true`, possibly `splitdeck_steam_auto_send_invite` and `splitdeck_steam_auto_accept_invite`. Without the overlay: `splitdeck_steam_join_lobby`, if the game reads `+connect_lobby` (look for that string in the executable or, for Unity IL2CPP, in `global-metadata.dat`). Otherwise, if the game joins only from the friend list (`OnGameLobbyJoinRequested`, `GameLobbyJoinRequested_t`): `splitdeck_steam_lobby_invite`.
6. **Local address.** A Source engine refuses 127.0.0.1: `splitdeck_join_lan`. An engine that confuses two clients from the same address: `splitdeck_local_hosts`.
7. **Port conflict.** Two Wine prefixes on the same client port: route one through another address (Tinkertown: loopback and network address,).
8. **Remote friend.** The emulator's lobbies are found by broadcast on the local network: a friend at home does not see them.

### Two copies of the same game

What already keeps two instances apart, and what is left to the handler. Wine starts one server per prefix, named after the prefix's device and inode (`/tmp/.wine-<uid>/server-<device>-<inode>`): in one trial, each of the 66 player prefixes had its own.

| Collision | In SplitDeck | If the game still trips |
|---|---|---|
| Named mutex (`CreateMutex`), window lookup by class or title (`FindWindow`), `Global\` objects | one Proton prefix per player, hence one `wineserver` per player: these objects only exist in that player's server. No setting needed | — |
| Registry (settings, Unity `PlayerPrefs` on Windows, product keys) | `user.reg` and `system.reg` in each player's prefix | nothing is copied from GameDeck's prefix: a key an installer wrote there is missing for the player; a program of the game run by `splitdeck_prefix_setup` can write it again, or `splitdeck_registry` write it directly |
| Files in `HOME`, `AppData`, `Documents`, Unity `PlayerPrefs` on Linux (`~/.config/unity3d`) | one `HOME` and one prefix per player | — |
| X11 windows of a native game (window lookup, selections) | one X server (gamescope) per player | — |
| Unity single instance (`single-instance=` in `boot.config`) | turned off for the session, by a copy mounted read-only (Across the Obelisk) | — |
| Lock files and sockets in `/tmp` | — | `splitdeck_private_tmp` |
| Files written in the game folder (settings, saves, locks) | the automatic setup sets `splitdeck_game_overlay` when it sees them | `splitdeck_game_overlay`, `splitdeck_profile_dirs`, `splitdeck_profile_workdir` |
| Fixed port, IP address, abstract sockets | — | `splitdeck_isolated_network` (a network per player), `splitdeck_local_hosts` |
| Steam identity | one Steam emulator per player (`use_goldberg`) | `splitdeck_share_steam_client` gives both the same account instead |
| Shader cache | Mesa: one shared cache, built for several processes (the second player benefits from the first). DXVK 3 (GE-Proton 11) has no state cache any more. vkd3d-proton (Direct3D 12) writes `vkd3d-proton.cache` in the working folder, shared by the players | `splitdeck_game_overlay`: one cache per player |
| Same product key, checked by the game's server (Call of Duty 2 and 4: « Key Code is not valid ») | — | no generic answer: two keys are needed |
| EasyAntiCheat or BattlEye anti-cheat | launcher refused, presence flagged | see the notice above |
| Machine name, session D-Bus service | shared by the players | no case observed; not handled |

### Out of memory (OOM)

Symptom: the session stops suddenly. SplitDeck records the kernel's `oom_kill` counter when the session starts; if it has grown when the runner disappears, it writes « session arrêtée par le système : mémoire insuffisante (OOM du noyau) » (`runner.oom_kills`, `runner.reconcile_status`).

What SplitDeck already does:

- waits up to 60 s for 3 GiB to be free before each player;
- creates Proton prefixes one after the other.

What the handler can do:

- lower `splitdeck_render_size` (`[960, 600]`) and keep `splitdeck_fps_limit: 30`;
- lengthen `pause_between_starts` so the first game finishes loading;
- say in `splitdeck_notes` which graphics quality (Low) to choose in each instance.

On the console: close other applications; temporary swap was needed for several heavy games. A handler never adds any.

### Further reading

- [Choosing a game's installation](INSTALLATIONS.en.md): GameDeck, personal handler.
- [README](../README.en.md): installation and usage.
