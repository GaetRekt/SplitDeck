# Choosing a game's installation

[Français](INSTALLATIONS.md) · **English**

A handler describes an executable that is already installed; it does not download the game. SplitDeck first uses the installation selected in its settings. Otherwise it detects the game in three ways:

1. the handler's `path_gameroot` folder, if it exists;
2. the Steam library holding its `steam_appid`;
3. a GameDeck installation whose Steam store App ID and exact relative executable path match a bundled profile.

When GameDeck lists a single matching location, SplitDeck shows the game directly. If several copies match, choose one in the installation picker. SplitDeck reads `GameDeck.get_library` again before launching a game detected this way and checks that the executable is still inside the declared installation folder.

The handler format is described in [HANDLERS.en.md](HANDLERS.en.md).

## Choosing in GameDeck (since 0.3.8)

In SplitDeck, open **Choose an installed game**. Games whose executable matches a handler are listed with their title and path. Choose the copy you want explicitly, then select the game in the SplitDeck catalogue. Duplicates of the same executable are grouped. The library is read once, on request, through `GameDeck.get_library` (contract observed in rc734); GameDeck's private database is never accessed. A title or a shortcut AppID is not enough to bind a game.

Since 0.3.9, installations in the YSI layout seen in GameDeck are also recognised when the library points to `<installation>/start`: SplitDeck checks the expected executable in `game/prefix/drive_c/game/`. It neither runs nor reads the script, and does not walk the disk recursively. The path must stay inside the installation. A recognised entry must still be chosen explicitly; this does not certify that the game works in co-op. Other launcher layouts are not recognised.

The choice is kept in SplitDeck's data folder (`installations.json`, schema 1), written atomically and backed up as `.json.bak` before any change. The **Automatic detection** button only removes this preference: handlers, games and saves stay intact. The choice survives a plugin reload. A chosen copy that has disappeared stays unavailable, with no silent switch to another one. Changing the copy during a game is refused. If the settings file becomes unreadable, restore its `.bak` backup after stopping the session.

If GameDeck is missing or provides no usable executable, Steam detection and personal handlers remain available. A matching handler is still required; this feature does not certify any additional game.

![Real choice of GameDeck installations in SplitDeck](screenshots/gamedeck-installations.png)

Local development paths and test reports are not GameDeck contracts: SplitDeck does not read its private database and does not invent vendor APIs.

![Selector with a GameDeck launcher installation](screenshots/gamedeck-wrapper.png)

## Choosing a personal installation with a file

1. Copy the bundled handler's folder from `py_modules/splitdeck/handlers/` to `~/.local/share/splitdeck/handlers/` on the console.
2. Keep the game's name and set `path_gameroot` to the real folder installed by GameDeck. `exec` stays relative to that folder.
3. Reopen SplitDeck. Since 0.3.4, the personal handler replaces the bundled one with the same name or ID. Bundled handlers come next, then PartyDeck's.
4. Check that one game starts, then two instances, the connection to the same server and independent controllers. A successful detection does not prove multiplayer compatibility.

A handler never includes a copy of the game, its saves or its credentials. Keep a backup of your handler before editing it. To go back to the bundled handler, move the personal folder out of `handlers/`.

> [!WARNING]
> A few bundled handlers start their server through a script inside the plugin, referenced as `$SPLITDECKDIR/<script>.py` in `splitdeck_server` (`broke-protocol-network`, `freeciv`, `openttd`, `tesseract`, `tinkertown-network`, `warfork`, `warsow-network`). That path still works once the folder is copied to `~/.local/share/splitdeck/handlers/`.

## Microsoft Store editions (GDK, UWP)

A GameDeck source can deliver a game's Microsoft Store edition, even when it is listed as an edition with a network fix: `MicrosoftGame.config` (GDK) or `AppxManifest.xml` (UWP) files, often `GDK_Helper.bat` or `UWP_Helper.bat`. Its online play goes through Xbox Live, with one real Microsoft account per player, which Proton does not provide.

- To play online for two, prefer the Steam edition of the same game when GameDeck offers one.
- The automatic setup no longer refuses these editions outright. It offers `store-lan` (the game's LAN or direct IP mode, each player in a network of their own), and `store-steam` when the network fix's `.ini` names Steam App IDs. A GDK edition that calls `xgameruntime.dll` is still refused: this Xbox runtime is missing under Proton, and the game does not start.
- GameDeck rc853 also gives the installed edition (`delivered_edition`). SplitDeck uses it as a hint, after the game's files.

Details in [HANDLERS.en.md](HANDLERS.en.md#automatic-setup).
