# Changelog

[Français](CHANGELOG.md) · **English**

Changes in each version, newest first.

## 0.3.328 — the free games list is back in the public repository (30 December 2026)

### Fixes

- The free network games list (`docs/sources/jeux-libres-reseau.json`), which GameDeck reads from the `main` branch, is back in the public repository: 0.3.327 had left it out and six games (Hypersomnia, Veloren, Warsow, World of Padman, IONFALL, Tinybox) no longer installed.


## 0.3.327 — fixes after the console test sessions, five more games (30 December 2026)

### Additions

- New game profiles: Pumping Simulator, A House of Thieves, First Class Escape: The Train of Thought, Fear Therapy, Hellcoming.

### Changed

- **slirp4netns 1.3.8**: the per-player network uses slirp4netns `v1.3.8` (instead of `v1.3.7`), built on libslirp 4.9.8; upstream announces no change in behaviour. It is downloaded again by the first session that needs it.
- **Layout with the larger picture**: for two players, the page preselects the layout where the game's picture covers the most of the screen, from its render size. Veloren (960×600) used 45 % of the width top/bottom on a 1920×1080 screen: it now opens side by side. A game rendered at its cell's size keeps top/bottom; a layout the players chose stays theirs.
- **DeckLink presence**: the announced name is the game's title alone ("Hypersomnia" instead of "Hypersomnia (network) (écran partagé · 2 joueur(s))"); "Écran partagé · 2 joueurs" moves to its own field (`activity.mode`) and to the start of `joinReason`, without "joueur(s)". `releaseInfo` carries the installed game's version (Steam build) and is no longer sent when it is unknown; SplitDeck's version stays `providerVersion`. `lanInfo.game` keeps the profile's name, which the join uses.
- **GE-Proton11-20 for Unreal intro videos**: the automatic setup runs an Unreal game with Media Foundation intro videos under GE-Proton11-20 when installed (upstream fixed videos that stuttered or stood still, and random freezes of programs with several X11 windows), otherwise under GE-Proton11-19 as before. The notice shown when neither is installed names both. The default Proton stays GE-Proton11-12.

### Fixes

- **Renumbered controllers and the "Two-player game" shortcut**: the Steam shortcut, which replays the last preparation, finds each controller again before starting (same serial number, else same port and model, else same model in the original order for identical controllers) and rewrites its `eventN`, `jsN` and `hidrawN` nodes in the plan. After a restart or a re-plug, the match no longer stops at once nor gives a controller to the wrong player. A controller that cannot be found stops the session before anything starts, with a `session.log` line and an on-screen message: "Controller of player 2 not found: go through Play together › Start". Plans prepared before this version replay as before while their nodes exist.
- **Saves kept when Steam changes language**: profiles were named after the displayed name (“Joueur 1” or “Player 1”); after a language change, every game started from nothing. SplitDeck now picks up the existing saves, whatever the language. If both folders already exist, the current language’s is used, as before; nothing is moved or merged, and the session log says so.
- **No controller plugged in when the page opens**: section "3 · Controllers" stayed empty, without the "missing" line, and Start stayed enabled; the players and the number of missing controllers now show, and Start waits for one controller per player.
- **Flatpak apps that closed after a session (RetroArch)**: the nested KWin took the default display socket `wayland-0` and left it, with nothing behind it, when the session ended; a Flatpak app that accepts Wayland (RetroArch) connected to it and closed within two seconds. KWin now gets a session-specific socket name (`splitdeck-<number>`, when the installed version accepts it), and the sockets and locks the session left (KWin, the players' gamescopes, Xwayland) are removed when the session ends, at the next start and when the plugin loads, even after a forced stop; a socket still being served is never removed. At stop, the games are closed before their gamescope (up to 1.5 s), so that it ends by itself.
- **Steam's performance overlay lost after a session**: when a session ends and it is found stopped (`gamescope-mangoapp.service` failed), it is started again and the session log says so. The players' gamescopes start from a folder of their own, so they no longer write to the message queue read by the Game Mode one; its link with the crashes seen is still to be confirmed.
- **Linux edition started as the Windows one**: SpeedRunners installed by Steam as its Linux edition (`SpeedRunners.bin.x86_64`, `lib64/libsteam_api.so`) started under Proton with `SpeedRunners.exe`, showed "There was a problem initializing Steam" and the session stayed running. Before anything starts, SplitDeck now checks the installed edition: a missing executable, or a Linux edition (a native launcher of the same name with a .NET `.exe` or only Steam's Linux library), refuses the session with the reason, shown on the page before Start: "Linux edition installed (SpeedRunners.bin.x86_64): this game profile starts the Windows edition (SpeedRunners.exe) under Proton…". No other profile is taken in its place.
- **Mouse needed said before Start**: the game's card shows "mouse needed" or "with controllers" next to "Tried for two on this console". New profile key `splitdeck_needs_mouse`, set for Veloren (network), which is no longer marked "Ready for two".
- **Text entry help**: the Select + Y explanation only shows when the console can type (xdotool present); otherwise the page says "Controller text entry unavailable: xdotool is missing on the console".


## 0.3.326 — sixteen more games, automatic EOS join (29 December 2026)

### Additions

- New game profiles: Dollhouse, Mad Experiments 2: Escape Room, Entropy Survivors, Parkour Tag, Survival Vacancy, Constructor Plus, Dungeon of the Endless, Escape from Kyoto House, Your Only Move is Hustle, Bombernauts, DeadPoly, Deducto 2, Zombie Builder Defense 2, Everwind, Good Company, Bladenet.
- **EOS emulator updated**: SplitDeck ships EOS Reimagined `v0.1.0-alpha.2-splitdeck.8`, built on the latest upstream release (`v0.1.0-alpha.2`) instead of `v0.1.0-alpha.1`. What upstream brings to Epic games: reworked lobbies (the host confirms each join and it is sent again if lost, the game only enters with the lobby's full state, host migration), fuller lobby and session searches (lists, parts of text, regular expressions, sorting by distance), P2P connections that survive a short network drop and tell the game (`ConnectionInterrupted`), players who find each other faster at launch, Connect device-id calls (`CreateDeviceId`, `CreateUser`) and signed, verifiable ID tokens, a friend who leaves stays on the list (an Unreal game crashed when the same player left twice), and no library crash when the game quits. Seven of SplitDeck's thirteen fixes are still needed and carried over; upstream now does the other six. A silent player stays on the network for 60 s, long enough for an Unreal game to load a level (per game with `EOSR_PEER_TIMEOUT_SECONDS`). All consoles in one game need this version. First verified gain: Entropy Survivors, whose guest stayed on « Connecting to », now joins the host's game.
- **Archive kept by the installer**: a large archive beside the game no longer blocks the launch when the installer’s uninstaller (`unins000`) is present; the game reads its data from the archive (Block Fortress 2, `assets/main.zip`). A warning is still shown.
- **Automatic EOS join**: new `splitdeck_eosr_auto_join` key, for Epic games whose guest only joins by an invite code typed by hand or through the Epic overlay. Once the games run, SplitDeck talks to each guest's local EOS Reimagined control service, waits until player 1's lobby shows up there, then joins it, as an accepted invite. One `session.log` line gives the result for each guest; up to four players. Checked by hand with Everwind.

### Fixes

- **Read-only settings from an earlier session**: a setting SplitDeck locks in a player's prefix is removed by the next session that no longer declares it, when unchanged since (otherwise it is only made writable again). The generic players keep their prefix from one variant to the next: the `@ipnet` variant's `Engine.ini` (P2P sockets off) stayed for Everwind later run as `api+eosr`, and every join failed ("AddressResolutionFailed").


## 0.3.325 — sixteen more games, GOG Galaxy multiplayer (28 December 2026)

### Additions

- New game profiles: Krampus is Home, The Experiment: Escape Room, Fireworks Mania, Powerlust, Volcanoids, Escape First 2, Forsaken Frontiers, Everdream Valley, iDigging, Monster Care Simulator, Dagger Directive, Rival Stars Horse Racing: Desktop Edition, REKKR: Sunken Land, Praetorians HD Remaster, No Fair Play.
- **GOG editions with Galaxy multiplayer**: new `splitdeck_galaxy_lan` key. SplitDeck reads the game's GOG Galaxy SDK version, downloads UniverseLAN (MIT) built for that version, mounts its library over the game's for the session, gives each player their own name and Galaxy ID, and starts its server on the console, without a window. No GOG account or Galaxy client. Automatic setup offers it first for a GOG edition whose SDK version is supported, and after a Galaxy connection refusal. The session announces its server to DeckLink (UDP 19486); a join from another console has not been tested yet.
- New profiles: Core Keeper (GOG edition, Galaxy multiplayer), joined with the host's Game ID; Aragami (GOG edition), host's public room.
- **Photon without Steam**: for a game with no Steam library whose rooms go through Photon (Powerlust), the automatic setup first offers the local Photon server, then the publisher's Photon cloud, before the LAN recipe with a network per player; it only offered the latter.
- **GZDoom games**: the automatic setup recognises a game shipped on GZDoom (`gzdoom.pk3` beside the executable); player 1 hosts with `-host`, the others join with `-join`, and the co-op game starts by itself (REKKR: Sunken Land).
- **Epic edition in the catalogue**: when the game waits for the Epic launcher's arguments (« No argument named -epicusername », Verdun with a network fix), the automatic setup stops with the known reason instead of going through the Steam recipes.
- With UniverseLAN, the session no longer shows the Photon cloud Steam ticket warning, nor automatic setup the one saying Galaxy cannot be replaced.

## 0.3.324 — sixteen more games, text entry with the controller (28 December 2026)

### Additions

- New game profiles: Stuffed, School Labyrinth, Observe and Report, Hospital 666, Backrooms Rec., The Anomaly Project, Remnant Records, TerraTech Worlds, Rogue Shift, RWBY: Grimm Eclipse, Collapsed, BBQ Simulator: The Squad, Niffelheim, Jianghu Survivor, Welcome to Princeland, Yu-Gi-Oh! Legacy of the Duelist.
- **Text entry with the controller**: in every session, a player types a room code, an address or a name with their own controller only, into their own window only (hold Select and press Y; D-pad up/down for the character, LB/RB for digits, letters and symbols, A or right to keep it, B or left to erase, X/Y to change field, Start to confirm). The game does not see the controller while typing. New `splitdeck_text_entry` key to turn it off for a game.

### Fixes

- **Mouse look**: in some games (The Anomaly Project, Hospital 666), the view no longer stops turning when the pointer reaches the window edge; it is brought back to the centre without a camera jump. New `splitdeck_look_recenter` key to turn it off for a game.
- **Joining by IP address (Unreal)**: the `@ipnet` variant writes its setting into the project folder (the one holding `Binaries/Win64`), not one named after the executable; TerraTech Worlds (`TT2EOS-Win64-Shipping.exe`, settings in `TT2`) otherwise stayed on EOS P2P. For an Unreal 4 game it writes into `Saved/Config/WindowsNoEditor`, the folder that engine reads (both folders when the version is not recognised).
- **Local PlayFab**: the Steam activation status sent at login uses PlayFab's own name (`ActivatedSteam`); Stuffed's PlayFab kit refused the old name and the game stayed offline.
- **Shared clipboard**: no longer on by default. It runs only for the profiles whose guest pastes a code the host copied (Pizza House Simulator, Dawson Oaks Trailer Park, Dub Together, Escape Simulator, Fast Food Simulator, Frog Jump, How to Fish, Len's Island, Globulation2, Machine Party, Roboquest, Dice Kingdoms, Salt 2, Sledding Game, MIMESIS, The Planet Crafter, Supermarket Simulator), through `"splitdeck_share_clipboard": true`. The automatic setup turns it on from the first attempt for a Unity Mono game whose own code both copies and pastes text (Remnant Records: « Copy room code », then a paste button for the guest); otherwise with the `@clip` variant, the last join step offered when the players did not meet.
- **Steam ticket refused by the publisher**: « Could not validate ticket with steam » stops automatic setup for that edition (Demeo), like the other web API tickets the emulator does not give.
- **Wine crash**: when an instance crashes with « GetThreadContext failed », automatic setup retries the same attempt under UMU-Proton 10. Under GE-Proton 11, Collapsed's second player froze or crashed on reaching the base.
- **Photon timeout**: when the game writes `ClientTimeout` while connecting to Photon, automatic setup switches to the other Photon network (local server or the publisher's cloud). Rogue Shift timed out on the local server and plays through the cloud.
- **Plugin stop**: when Decky stops or reloads the plugin, it now stops on its own instead of being killed after 5 s.

## 0.3.323 — sixteen more games, automatic setup sized to the machine (27 December 2026)

### Additions

- New game profiles: Pic-Me!, Odd Remedy, Survivor World, Pathless Woods, Subterror, Arcane Blast, Underward, Eggstraction, Multiplayer Platform Golf, Spanky!, Dice Kingdoms, Bunker Invaders, Panic in the Woods, Spectral Scream, Dungeon Done, BROKE PROTOCOL (local dedicated server started with the session; each player can reach the other with Teleport or Summon, without administrator rights).
- New `splitdeck_steam_owned_items` key: each player owns one copy of every game item (Dice Kingdoms unlocks its civilizations through owned items); set by the automatic setup when the edition serves its own inventory.
- New `splitdeck_steam_unknown_stats` key: each player's emulator accepts Steam stats without a definition (Dungeon Done keeps the player's registration and appearance there); set by the automatic setup when the edition serves stats (`UserStats=true`).
- New `splitdeck_steam_items` key: the Steam emulator receives the game's item definitions (inventory), read from the edition when it ships them.

### Fixes

- **Controllers**: the BROKE PROTOCOL, Survivor World, Pic-Me! and Odd Remedy profiles translate the controller into a pointer and keys (these games read no controller); the other profiles of this release were checked with each player's controller.
- **GameDeck library**: a bundled Unreal profile recognises an installation for which GameDeck kept the game's root launcher (Spanky!, Eggstraction, Underward).
- **Handlers**: new `$SPLITDECKDIR` variable (the plugin's scripts); bundled handlers that start a local server use it, so a copy in `~/.local/share/splitdeck/handlers/` still starts its server.
- **Automatic setup**: the render size is computed on the machine that runs the session (screen, player count, video memory) from a minimum height per engine (720 px for Unreal, 540 for Unity, Godot, Source…), instead of a fixed size.
- **Automatic setup**: a game whose Steam page names no controller support gets the controller translation (pointer and keys) from the first try; « the controller does not respond » goes back to the game's own controller support.
- **Automatic setup**: an Unreal game with intro videos (Media Foundation) starts under GE-Proton11-19 when installed; an Unreal game that signs in to PlayFab starts with the local PlayFab; after a black picture and the graphics variants, the other Proton is tried.
- **Automatic setup**: an edition whose network fix serves the Steam inventory itself (`Inventory=true` and `inventory.json`) tries its own loader first; with the emulator alone, some games waited forever for their items.
- **Automatic setup**: a Unity, Unreal or Godot game is no longer given DirectPlay by mistake (the class ids a Godot executable carries looked like DirectPlay).

## 0.3.322 — sixteen more games and sturdier sessions (25 December 2026)

### Additions

- New game profiles: Planet Centauri, Girls vs Zombies, Farm Manager World, Subterranauts, Werewolf Party, Paranormal Cleanup, Terrorbytes, Knockout Party, Rogue Masters, Aground, Just Die Already, Unpossess: Exorcism Simulator, Hover, Dungeon Defenders: Going Rogue, Force of Nature, Folklore Hunter.
- **Pinned byte changes** (`splitdeck_byte_patches`): a few bytes of a game file changed for the session only, on an edition recognised by its SHA-256; the game's file is never written. Knockout Party uses it to go through the Photon relay (its network engine's STUN servers no longer answer).
- **Local PlayFab**: CloudScript answers given by the profile (`cloudscript`), and full account information; Dungeon Defenders: Going Rogue signs in online with it.
- **Microsoft June 2010 libraries**: `d3dx9_43` and `d3dcompiler_43` from the DirectX redistributable, checked by fingerprint, placed in each player's prefix; automatic setup offers them when Wine's compiler stops (« E5017 »).
- **EOS Reimagined splitdeck.7**: EOS games find each player's Epic account again, and the direct connection survives the pause of a level load.
- **Automatic setup**: Unity games that play online through Netcode and Steam try the host's lobby invitation first; the local PlayFab log names the CloudScript functions asked for.

### Fixes

- Starting, stopping or joining a session no longer freezes Decky's other plugins while an interrupted session is cleaned up; the local PlayFab answers every player even if one connection stays silent, and its log no longer grows without end; failed installs (Steam emulator, DirectPlay, D3DX9) show the extraction tool's own message; an internal error while preparing a session is written to the log.
- Page: chosen installations folded, technical details under the game, B cancels controller identification, session log scrollable with the controller, picture summary without repetition, game list as a grid.
- **Controllers translated to keyboard and mouse**: the d-pad pointer (Murky Divers, Dale & Dawson Stationery Supplies, LOCKDOWN Protocol, Fast Food Simulator, Goblin Company, Scam Line) keeps a steady speed; two quick presses (a double click, for instance) are two presses; a controller lying still no longer wakes the translation 60 times a second.
- **Kept automatic setup**: two games whose titles have no Latin letter (Japanese, Cyrillic…), or share their first 48 characters, no longer overwrite each other; folders already kept stay in place.
- The bundled game profiles are no longer read again each time a page opens: the « Play together » block on Steam pages shows up sooner.
- **Controllers translated to keyboard and mouse**: events lost during a heavy load no longer close the game, the controller's state is read again; a controller plugged into another port, or moved from cable to Bluetooth, is taken back by its serial number, or, without one, by its model when it shows up again.
- **Identify**: with Steam open, the real controller is chosen over its virtual copy; a controller unplugged during the wait no longer keeps a whole processor core busy.
- After a session cut short, the players' isolated network and the game copies no longer stay behind.
- **Microsoft DirectPlay and D3DX9**: a failed download (offline, archive unavailable, 7z or cabextract missing) is reported instead of saying « downloading » forever; while it downloads, the amount received is shown.
- **Server stopped during the game**: DeckLink no longer offers a game nobody can join; the log and the page report it, as they do when the players' isolated network stops.
- **Play another game together**: reading a large game no longer takes 7 to 23 s with nothing on screen; it is much faster, the page shows « Reading the game… », and the answer given after a session no longer reads the whole game again.
- A save carried into a new Proton prefix is no longer kept half-copied after a cut, a full disk or a stop: the copy goes on at the next session. An older copy that may be cut is reported in the log, without replacing anything.
- A game whose per-player copy stayed mounted after an abrupt stop starts again, without restarting the console.

## 0.3.321 — more failures recognised on their own (24 December 2026)

### Added

- New game profiles: Backrooms: Escape Together, Don't Scream Together, Heist Kitty, Store Wars: Multiplayer Shop Simulator, Horror Squad, Midnight Heist, Idle King: Loot Together, Hand Simulator: Horror, Hand Simulator: Survival, Pirates Journey, We Are So Dead, S.O.N.A.R., Tower Networking Inc., Driving Rogue, Deep Dish Dungeon, CASE 2: Animatronics Survival.
- **Automatic setup**: more errors read in the games' logs lead straight to the right fix:
  - the display stopping during a Unity game's start-up window;
  - an edition's loader that wants the real Steam client;
  - video memory running out;
  - PlayFab refusing the Steam ticket;
  - an EOS lobby refusing the guest;
  - a game that checks its own Steam library (« steamlib tampered »).
- **Players apart**: when both players start but never meet, automatic setup first tries a variant suited to the game's network (a network per player for Photon Bolt, for instance).
- **One instance quitting alone** is recorded and treated as a likely shortage of video memory.
- **VR-only games**: games listed as « VR Only » on Steam are flagged by automatic setup instead of being tried.

### Fixes

- A game's line on the Steam page says « Playable for two once installed » instead of « not found ».
- During a trial flagged by the console, SplitDeck sends no notification; a trial mark left behind is cleared at load. With the « wake » mark, the notification only goes through the console's queue.
- The local PlayFab records the name of the function the game calls (never its arguments), which helps understand a stall.

## 0.3.320 — shared clipboard, native split screen flagged (23 December 2026)

### Added

- New game profiles: Crazy Hotel Together, Moo Who?, Dig, Dig, Die, Mazebound, Backrooms Lost Runners, Pizza House Simulator, Funnel Runners, Dawson Oaks Trailer Park, Dub Together, Aquapark Tycoon, Airport Security Sucks!, Lucid Cats, Water You Doing?, Football Pitch Simulator, Endless Alice, Teamfight Manager 2.
- **Shared clipboard**: a short text copied in one player's game (an invitation code, for instance) can be pasted with Ctrl+V by the other players. On by default, turned off with `splitdeck_share_clipboard`.
- **Native split screen reported**: the automatic setup reads the Steam store categories and the game's own texts, and tells you when the game already has its own split screen.

### Fixed

- Unreal Engine 5 games are better recognised; on low quality, their shadows are no longer turned off.
- A game shipped with a single `.bat` launcher starts the way that launcher does (folder and arguments), which fixes Aquapark Tycoon's start.
- A game that shows its own Proton warning window now skips it at start.

### Changed

- Video memory is watched during a game: a full card makes the setup try lighter settings, like running out of memory.

## 0.3.319 — Pioneers of Pagonia, Gladius, Godot games on Vulkan, stop under Decky 4 (22 December 2026)

### Added

- New game profiles: Quake III Arena (Linux, ioquake3), Scam Line, Machine Party, Nine-Ball Roulette, Old Market Simulator, Voodoo Fishin', Backrooms Cleanup Crew, Bookshop Simulator, Omega Crafter, Goblin Company, Phantom Squad, Serpent's Gaze, Stolen Realm, Shoulders of Giants, Pioneers of Pagonia, Warhammer 40,000: Gladius.

### Fixed

- **Godot games with a black picture**: the automatic setup tries Vulkan rendering first.
- **Plugin stop**: SplitDeck stops in under a second under Decky Loader 4.0 and no longer keeps running after Decky restarts; a game in progress goes on.
- A refused sleep lock is no longer reported again at every session.

### Changed

- **“Two-player game” Steam shortcut**: the shortcut that starts sessions is renamed (« Jeu à deux » in French), keeping its App ID, artwork and launch options.
- Screens, notifications and messages name the place or the action instead of the plugin's name.

## 0.3.318 — Console lines typed in the game, native Linux GoldSrc and Quake games

### Added

- New game profiles: Over the Hill, Sanctum 2, Mad Experiments: Escape Room, Knights Within, Warden's Will, Species: Unknown, Ground Branch, Star Wars Jedi Knight: Jedi Academy, Half-Life, Counter-Strike 1.6 (Xash3D, Linux), Day of Defeat, Team Fortress Classic, Counter-Strike: Condition Zero, Ricochet (Linux), Heretic II (Linux), Medal of Honor: Allied Assault (Linux).
- **Console lines typed in the game** (`splitdeck_console`): for games that only host or join from their console, SplitDeck types the commands into each player's window (needs xdotool).
- **Automatic setup**: many new rules drawn from past failures (memory, missing Windows libraries, too small a resolution, anti-cheat, GOG, Epic or Microsoft Store editions, controllers in Unity and Unreal games, Unreal Engine 3 maps), with a clear reason when no other variant is left.

### Fixed

- In a game whose Steam settings ship with the edition, each player keeps their own name.
- The “Fix Repair” warning no longer shows when the fix is already applied.
- EOS Reimagined: Warden's Will and Species: Unknown now bring both players into the same game.
- Two players no longer generate the same world in a shared folder (Rising World).

### Changed

- No session starts while a GameDeck installation is running, so memory is not exhausted.
- The sleep lock works without administrator rights; the interface works with the December 2026 Steam client.
- No more check marks in texts: the current choice is marked by an accent bar, distinct from the focus.

## 0.3.317 — Picture per window, new automatic retries

### Added

- New game profiles: Skater XL, Storm Chasers, Carmageddon Max Pack, Nienix (Linux), Into the Flames, Oddsparks, Outpath, Perfect Heist 2, Alchemist: Journey of the Soul, Shop Simulator: Supermarket, Driftwood, Backseat Drivers, Zeno Clash II, Sugar Shack, Alchemist's Awakening, Astro Colony.
- **Picture settings**: game resolution (game default, cell size, 540p, 720p, 900p, 1080p) and display in the cell (keep proportions, stretch, fill and crop), as a general setting, per game and per player window.

### Changed

- The automatic setup retries at 1280 × 720 when the game refuses the resolution, and warns before launch about a GOG edition whose multiplayer needs GOG Galaxy.

## 0.3.316 — “Two-player game”: one controller screen, reworked presentation

### Added

- “Vibrate” button to identify a controller, and one colour per player shown in the layout diagram.
- “Tried for two on this console” mark for confirmed profiles.
- During a game, sleep is blocked and each player has their own named audio stream.

### Changed

- **A single setup screen**: game, players and layout, controllers, then “Launch”, visible without scrolling; the other options move below.
- Readable on a TV: larger texts, the console's focus ring, technical details and updates folded into “Settings”.
- Notifications go through the console's queue; automatic setups render at their cell's size.

## 0.3.315 — D3DX9 component, fuller local PlayFab, registry key

### Added

- New game profiles: Topple Tactics, Software Inc., Smack Talk, Slackers – Carts of Glory, Bad Guys at School, Strike Force Heroes, Gone Fishing, Scam Line, Unreal Gold 227 (Linux), Original War, Ultimate Zombie Defense, Age of Empires III Complete, Rune Gold (Linux), Peekaboo, Total Annihilation: Commander Pack, Hand Simulator.
- **Microsoft D3DX9 per game**: installed in each player's prefix when the game needs it, which fixes black 3D worlds (Age of Empires III).
- **Registry values** (`splitdeck_registry`) written for each player, for games installed without their installer.
- The automatic setup handles up to four players, for games that require three.

### Changed

- Fuller local PlayFab (cloud scripts, title data).
- The automatic setup finds the real executable behind a `.bat` launcher and recognises new refusals (GOG Galaxy required, Steam authentication, game not properly installed).

## 0.3.314 — EOS Reimagined fixed, local PlayFab

### Added

- New game profiles: Blazing Sails, Eden Crafters, Parkitect, Age of Mythology: Extended Edition, Independence War 2, Witch It, Abiotic Factor, Garden Paws, A Game About Chopping Trees, Fortified, Plains of Pain, PowerWash Simulator, Nomad Drive, Raft, Shotgun Farmers, Fireworks Mania.
- **Local PlayFab** (`splitdeck_playfab`): SplitDeck answers the PlayFab sign-in itself, for games it blocks with the Steam emulator (Shotgun Farmers, Raft).
- **EOS Reimagined shipped with SplitDeck**, with joining fixes (Nomad Drive is played for two by lobby code).
- **Anti-cheat supported by Proton**: when the game allows it, Proton's EasyAntiCheat or BattlEye runtime is used for each player; the session names the Steam tool to install if it is missing.
- **Older games**: DirectPlay installed for each player when the game uses it; Independence War 2 is played for two over the local network.
- Delayed Steam invitation for games with a long intro (`splitdeck_steam_lobby_invite_after`).

### Changed

- **Automatic setup**: reads the game's logs during the session to pick the next variant, handles Unreal games over direct IP, Photon, network fixes and the choice of Proton, and checks the installation (demo, unextracted archive, unfinished install) before any session.
- Controller interface reworked for the TV; “Session stopped” is only announced once the stop is confirmed.
- Lighter package, and session preparation no longer blocks the plugin.

## 0.3.313 — Trail & Error for two

### Added

- New game profile: Trail & Error (joining from the game list, controllers translated to keyboard and mouse).

## 0.3.312 — Joining from the Steam friend list: Burglin’ Gnomes

### Added

- **Joining from the Steam friend list** (`splitdeck_steam_lobby_invite`): for games that only join a friend through « Join », the guest receives the host’s invitation. Also offered by the automatic setup (`@friend`).
- New game profile: Burglin’ Gnomes (the guest joins the host’s private game on its own).

## 0.3.311 — Automatic setup: Unreal executable, Steam build and low quality

### Fixed

- **Unreal executable**: the automatic setup picks the Shipping executable rather than a development build shipped beside it (Trail & Error).
- A game that depends on `dxva2.dll` is retried under UMU-Proton 10 after a first failure (Blazing Sails).

### Changed

- The edition’s Steam build number is passed to each player’s Steam emulator.
- `@low` on Unity picks the lowest quality level the game actually declares.

## 0.3.310 — New network games

### Added

- New game profiles: Chasm: The Rift, SiN Gold, MycoRelic, Pushing It! Together, Kingdom Gun, Bloons TD 5, Golfie, Mama’s Sleeping Angels, The Horde Wants You Dead, Star Wars: Episode I Racer.
- New game profiles: Stronghold Crusader HD, DethKarz, Grand Theft Auto 2 (DirectPlay), Mysteries of the Sith and Jedi Knight: Dark Forces II (OpenJKDF2), Hexen II (Linux engine).

### Changed

- Chasm: The Rift and SiN Gold host and join automatically, with no port to enter.
- DirectPlay games close both players cleanly at the end of the match.

## 0.3.309 — New network games

### Added

- New game profiles: Unreal Tournament GOTY, Heretic, Hexen (Chocolate engines), BOMBANANA!, Frog Jump, Storage Hunter Simulator, Inkwellers.
- New game profiles: Rolling Line, Romestead, DUSKWorld, Descent, Eradicator (DOSBox and IPX), Flock, Data Center, Placid Plastic Duck Simulator, Survivalist: Invisible Strain, Knightfall: A Daring Journey.
- A profile can require a minimum number of players (BOMBANANA! starts with three).

## 0.3.308 — New network games

### Added

- New game profiles: Megastore: Tidy Up Together, Mall: Tidy Up Together, What the Fog, Wild Indigo Ranch, LORT, From Space, Octagon.
- New game profiles: Din’s Legacy, Unepic, POSTAL Redux and Drox Operative (native Linux), Rising Lords, Sledders, Puzzle Compound, Half Dead 2, Among Us (up to four controllers).
- New game profile: Bulletstorm: Full Clip Edition, with a picture stretched by gamescope so the HUD shows in the horizontal layout (`splitdeck_gamescope_stretch`).

## 0.3.307 — New games for two

### Added

- New game profiles: Grain Rot, Desecrators, Cozy Island, Goofy Gorillas, ZED ZONE, Trackline Express, Dimraeth, Cluckmech Oasis, Finals Week.
- New game profiles: Feel the Snow, Allumeria, Friendly Steps, Arctico, TerraScape, Rise of the Triad: Ludicrous Edition, Spirit of the Island.
- The OpenAL redistributable shipped with some games is detected.
- Profiles can prepare Steam Input controls and the Steam API in each player’s copy.

## 0.3.306 — Scrapnaut

### Added

- New game profile: Scrapnaut (local Photon server, both players on the same ship).

## 0.3.305 — Portal Dungeon and A World of Keflings

### Added

- New game profiles: Portal Dungeon, A World of Keflings (the guest joins automatically).

## 0.3.304 — Rail Route and Mining Merchant

### Added

- New game profiles: Rail Route, Mining Merchant (the guest joins automatically).

### Changed

- Automatic joining is also offered for Unity games that handle it in the assembly named after the executable.

## 0.3.303 — Galaxy Burger

### Added

- New game profile: Galaxy Burger (the guest lands directly in the host’s lobby).

## 0.3.302 — Hammerwatch II

### Added

- New game profile: Hammerwatch II (invitation from the host’s overlay).

## 0.3.301 — Automatic invitations in No Alibi

### Changed

- No Alibi: the guest joins automatically when the host uses the hideout phone.

## 0.3.300 — No Alibi

### Added

- New game profile: No Alibi (friends-only lobby).

## 0.3.299 — YOKAI EVICTION, Tinybox and profile discovery

### Added

- New game profiles: YOKAI EVICTION (Linux demo, LAN discovery), Tinybox (Linux).

### Fixed

- User profiles stay reachable beyond the 500th folder.

## 0.3.298 — BITROT and IONFALL

### Added

- New game profiles: BITROT, IONFALL (Linux, automatic joining).
- Profiles can give the host and the guests different arguments for a local join to a fixed address.

## 0.3.297 — Castle Story

### Added

- New game profile: Castle Story (WineD3D and controller mapping).

## 0.3.296 — Boba Cafe Simulator and Carry On Together

### Added

- New game profiles: Boba Cafe Simulator, Carry On Together (the guest joins automatically).

## 0.3.295 — Secrets of Grindea and Airships

### Added

- New game profiles: Secrets of Grindea (joining by IP), Airships: Conquer the Skies (LAN, controller pointers).

## 0.3.294 — Starground and Motor Town

### Added

- New game profiles: Starground (LAN), Motor Town: Behind the Wheel (automatic joining).

## 0.3.293 — Circle Empires Rivals

### Added

- New game profile: Circle Empires Rivals (LAN, 1280 × 800 display).

## 0.3.292 — Wayward

### Added

- New game profile: Wayward (per-player saves and network, direct join).

## 0.3.291 — Exit Together GameDeck detection

### Fixed

- Exit Together is detected from the GameDeck launcher.

## 0.3.290 — Exit Together

### Added

- New game profile: Exit Together (the guest lands directly in the private lobby).

## 0.3.289 — KallaX and Drox Operative 2

### Added

- New game profiles: KallaX, Drox Operative 2 (LAN browser).

## 0.3.288 — Junk Jack and Brazilian Drug Dealer 3

### Added

- New game profiles: Junk Jack (joining by IP), Brazilian Drug Dealer 3 (the guest connects automatically).

## 0.3.287 — Brazilian Drug Dealer Before 4

### Added

- New game profile: Brazilian Drug Dealer Before 4 (co-op, the guest connects automatically).

## 0.3.286 — Far Far West, Echo Point Nova and Stonewards

### Added

- New game profiles: Far Far West, Echo Point Nova, Stonewards.

## 0.3.285 — Unicycle Together

### Added

- New game profile: Unicycle Together (automatic joining after an invitation).

## 0.3.284 — Vulkan driver diagnostics

### Added

- When gamescope finds no compatible Vulkan driver, SplitDeck says so and does not try other variants.

### Changed

- Paver: Tidy Up Together: the invitation starts loading for the second player.

## 0.3.283 — Dark Deception: Monsters & Mortals

### Added

- New game profile: Dark Deception: Monsters & Mortals (lobby code).

## 0.3.282 — Paver and GameDeck launcher detection

### Added

- New game profile: Paver: Tidy Up Together.

### Changed

- Paver and Crime Simulator are recognised from the GameDeck launcher.

## 0.3.281 — Crime Simulator and Steam invitation retry

### Added

- New game profile: Crime Simulator.

### Changed

- When the players stay apart, the automatic setup tries the invitation, then the direct Steam lobby join, before the network variants.

## 0.3.280 — Automatic joining for Dungeonbound

### Added

- New game profile: Dungeonbound (automatic joining after an invitation).

## 0.3.279 — Homeworld: Deserts of Kharak

### Added

- New game profile: Homeworld: Deserts of Kharak (controller pointer, LAN browser).

## 0.3.278 — Lower-resolution retry after a video memory failure

### Changed

- After running out of video memory, the automatic setup offers a smaller picture while keeping the network mode and controls.

## 0.3.277 — Wand & Order and controller mapping

### Added

- « The controller does not respond » answer after an automatic launch: a new try with keyboard/mouse mapping.
- New game profile: Wand & Order: Tidy Up the Magic Shop!.

## 0.3.276 — HOOD and Anime Shop Simulator with two controllers

### Added

- New game profiles: HOOD (LAN address), Anime Shop Simulator (keyboard/mouse mapping).

### Fixed

- Controller mapping catches very short presses.

## 0.3.275 — Zombies Aren’t Real with two controllers

### Added

- New game profile: Zombies Aren’t Real (controller mapping).

## 0.3.274 — Detect installed GameDeck games

### Added

- Installed GameDeck games that match a bundled profile are found automatically.
- New game profile: We Gotta Go.

## 0.3.273 — Brick by Brick for two players

### Added

- New game profile: Brick by Brick: Tidy Up the Small Town!.

## 0.3.272 — Automatic joining in three games

### Added

- New game profiles: How They Built the Pyramids, SHRED A BILLION, Trash Day (the guest joins automatically).

## 0.3.271 — Three profiles for two players (10 December 2026)

### Added

- New game profiles: Paint the Town Red, Drive Together, Supermarket Chaos.

## 0.3.270 — Two players aboard the same ship in No Asteroids (10 December 2026)

### Added

- New game profile: No Asteroids.

## 0.3.269 — Automatic joining in Crashout Crew and Pyramidion (10 December 2026)

### Added

- New game profiles: Crashout Crew, Pyramidion (the guest joins automatically).

## 0.3.268 — Automatic launch in one selection and Split Brain for two (10 December 2026)

### Added

- With two controllers and the components ready, picking a GameDeck game in the automatic setup starts both players directly.
- New game profile: Split Brain.

### Fixed

- The game’s Steam ID and GameDeck’s DLL settings are kept until the profile is saved.
- The layout applies without waiting when the guest waits for the host’s Steam lobby.

## 0.3.267 — Shift at Midnight for two (10 December 2026)

### Added

- New game profile: Shift at Midnight.

### Fixed

- A Steam edition that also ships optional Xbox libraries is no longer taken for a Microsoft Store edition.

## 0.3.266 — Moon Sweepers for two (10 December 2026)

### Added

- New game profile: Moon Sweepers.

## 0.3.265 — Big Walk for two (10 December 2026)

### Added

- New game profile: Big Walk (one Epic identity per player; the host must set a password to host).

## 0.3.264 — Mall Rivals for two, Photon Fusion found deeper (10 December 2026)

### Added

- New game profile: Mall Rivals.

### Changed

- The automatic setup finds Photon Fusion and PlayFab in more Unity IL2CPP games, and warns that their Steam authentication may be refused.

## 0.3.263 — Scam With Your Friends for two (10 December 2026)

### Added

- New game profile: Scam With Your Friends.

## 0.3.262 — The House Always Wins for two, lobby join for Unreal games (10 December 2026)

### Added

- New game profile: The House Always Wins (the guest joins with no action).

### Changed

- Unreal games: the automatic setup offers joining the host’s lobby (`api+lobby`) when the game supports it.
- Unreal games: saves stored beside the executable are found, and each player gets their own copy of the game.

## 0.3.261 — Mall Together and Tobacco Shop Simulator for two (10 December 2026)

### Added

- New game profiles: Mall Together, Tobacco Shop Simulator.

## 0.3.260 — Unreal saves in the game folder (10 December 2026)

### Fixed

- The automatic setup finds saves written in the game folder (Unreal): each player gets their own copy instead of sharing one save.

## 0.3.259 — Gamble With Your Friends and Salt 2 for two (10 December 2026)

### Added

- New game profiles: Gamble With Your Friends, Salt 2: Shores of Gold.
- **Gamble With Your Friends**: one click of the host on “+” is enough, the guest joins alone. At startup, answer NO to “Are you feeling lucky?”.

### Fixed

- **Automatic setup**: a launcher sitting beside a Unity game gives way to the game itself (Crime Simulator).

## 0.3.258 — CRACK for two, lobby join offered first (10 December 2026)

### Added

- New game profile: CRACK (the menu buttons are eggs to hit several times).

### Changed

- **Automatic setup**: a Unity game that reads `+connect_lobby` is first offered joining the host's Steam lobby (CRACK, Schedule I, Invokyr).
- **Automatic setup**: a skipped word found in the chosen executable's path no longer rules the game out.

## 0.3.257 — CRACK recognised by the automatic setup (10 December 2026)

### Fixed

- **Automatic setup**: a game whose folder carries a skipped word (CRACK) is no longer treated as a suspicious copy; all variants are offered again.

## 0.3.256 — Schedule I for two, joining the host’s Steam lobby (10 December 2026)

### Added

- New game profile: Schedule I (one click of the host is enough).
- **Joining the host’s Steam lobby without the overlay** (`splitdeck_steam_join_lobby`, `@lobby` variant): the guest's game waits for the host's lobby, then starts with `+connect_lobby`, like Steam's “Join game”.

### Changed

- **Automatic setup**: players still apart after `@invite` trigger a new try with `@lobby`.

## 0.3.255 — Tick Tock for two (10 December 2026)

### Added

- New game profile: Tick Tock: A Tale for Two (two copies side by side, no network).

## 0.3.254 — How to Fish for two, games protected by SteamStub (9 December 2026)

### Added

- New game profile: How to Fish (join by the lobby ID).

### Fixed

- **Original Steam client not found** (“Failed to load original steamclient”, error 126): each player's Steam registry keys are set back to the emulated Steam before the session.
- **Game quitting on “The reported AppId is not as expected”**: each player gets a copy of the fix's settings with the real App ID; the game's file is not changed.
- **Windows message boxes**: their text is written to the player's log, and the automatic setup moves to the next variant instead of taking the game as started.

## 0.3.253 — Invokyr for two (9 December 2026)

### Added

- New game profile: Invokyr, found by the automatic setup on the first try.

## 0.3.252 — Automatic setup: launching, two copies, controllers, meeting (9 December 2026)

### Added

- **Host names for the session** (`splitdeck_hosts`): a server name the game looks for (closed GameSpy server, lobby service) can point to the console, player 1 or an address.
- **Per-player game copy without fuse-overlayfs**: `splitdeck_game_overlay` accepts the kernel overlayfs; 1 GiB free is required before the session.
- **`generic` controller conversion**: the controller drives a pointer and the keyboard in the player's cell, for games that read no controller; `@kbm` and `@pad` variants.
- **Black, white or frozen picture**: new answer after a try, which retries with graphics variants (`@60`, `@d3dx`, `@defer`, `@wined3d`).
- **Window arguments for older engines**: Source, id Tech 3 and 4, Call of Duty 2 to World at War, Unreal 1 to 3, CryEngine.
- **Engines that host from the command line** (S.T.A.L.K.E.R., SWAT 4, Source games): player 1 hosts and the others join alone.
- **Before the session**: Photon Chat, Unity Relay/Lobby, Mirror, FishNet, Netcode for GameObjects without a Steam transport, and GameSpy are reported.

### Fixed

- **Local Photon server**: a configuration of its own per session; large rooms are no longer closed under the players.
- **Photon with a network per player**: the two settings now combine.
- **Unity single instance**: the second player no longer quits on “Player is already running” (Across the Obelisk).
- **Steam interfaces**: a list left by a previous game is no longer reused (The Darkness II).
- **Game folder with a comma**: the per-player copy works (Dawn of War - Soulstorm).
- **Controller conversion**: each press lasts at least 0.1 s, for games that missed short presses.

### Changed

- **Automatic setup**: Steam interfaces read from the emulator shipped with the game, X-Ray engine (S.T.A.L.K.E.R.), the game's Visual C++/MSXML redistributables after a quick exit, saves kept in the game folder copied per player.
- **Automatic setup**: players apart → automatic Steam invitations (`@invite`); out of memory → lower quality (`@low`).
- **Anti-cheat**: an EasyAntiCheat or BattlEye launcher is refused with the game executable to pick instead, and reported before the session.

## 0.3.251 — PEAK for two (9 December 2026)

### Added

- New game profile: PEAK, with the local Photon server and automatic invitation.
- **INI values for the session** (`splitdeck_ini_values`): each player gets a copy of a game INI where only the listed keys change; the game's file is never written.

### Changed

- **Before the session**: an INI forcing Photon's offline mode is reported; the automatic setup fixes the key itself.

## 0.3.250 — Changelog fixed (9 December 2026)

### Fixed

- Title of version 0.3.249 fixed in this changelog.

## 0.3.249 — Games' launch dialogs, finer detection (9 December 2026)

### Added

- **Launch dialogs** (`splitdeck_launch_dialog`): choice windows waiting for “OK” before the game are confirmed automatically (Total War: SHOGUN 2); never an error box.

### Changed

- **Automatic setup**: detects these windows in the executable; new `@dialog` variant.
- **Automatic setup**: Unreal games kept in a wrapper folder start from the right executable (Bus Simulator 18); spare emulators in a `NoDVD` folder are ignored.

## 0.3.248 — Civilization: Beyond Earth for two (9 December 2026)

### Added

- New game profile: Civilization: Beyond Earth.

## 0.3.247 — Battle Realms for two (9 December 2026)

### Added

- New game profile: Battle Realms: Zen Edition.

## 0.3.246 — Supreme Commander 2 for two (9 December 2026)

### Added

- New game profile: Supreme Commander 2.

## 0.3.245 — Epic editions with a network-fix launcher recognised (9 December 2026)

### Changed

- **Automatic setup**: an Epic Games Store edition that requires an Epic account is refused with that reason, instead of a variant that could not start it.

## 0.3.244 — Serious Sam II co-op for two (9 December 2026)

### Added

- New game profile: Serious Sam II (co-op).

## 0.3.243 — Network fixes loaded by their API (9 December 2026)

### Fixed

- **Automatic setup**: a network fix loaded by the game's Steam API is kept (`of-steamclient` variant first); the game no longer quits at launch (Farming Simulator 19).

## 0.3.242 — Launch windows, TerraTech for two (9 December 2026)

### Added

- New game profile: TerraTech.
- **Unity games' configuration window** (`splitdeck_unity_dialog`): “Windowed” ticked and “Play!” confirmed automatically for each player; set by the automatic setup.

### Fixed

- **gamescope stopping** when a game went from one window to another: a transition window is added, and the same variant is retried with `@keep` when the stop is recognised.

## 0.3.241 — Automatic setup: a LAN variant for games without Steam (9 December 2026)

### Changed

- **Automatic setup**: a game without a Steam API (GOG package, older LAN game) is no longer refused; new `lan` variant with a network per player.

## 0.3.240 — Wider automatic setup, Sniper Elite 3 for two (9 December 2026)

### Added

- New game profile: Sniper Elite 3.

### Changed

- **Automatic setup**: SteamStub-protected games started through emulated Steam instead of being refused; a new network-fix format recognised; start in the Steam library's folder when it sits above the executable.

## 0.3.239 — Rainbow Six Vegas 2 co-op for two (9 December 2026)

### Added

- New game profile: Rainbow Six Vegas 2 (LAN co-op).

## 0.3.238 — Older 32-bit network fixes and Return to Castle Wolfenstein (9 December 2026)

### Added

- New game profiles: Return to Castle Wolfenstein, Men of War: Assault Squad 2.
- **Steam window for older fixes** (`splitdeck_steam_window`): the game starts through Proton's `steam.exe`, with one emulated Steam per player.

### Fixed

- Older 32-bit network fixes no longer stop on “Steam is not launched.”; the automatic setup sets the key itself.

## 0.3.237 — Jedi Outcast for two (9 December 2026)

### Added

- New game profile: Star Wars Jedi Knight II: Jedi Outcast (the host starts a match, the guest connects on its own).

## 0.3.236 — Splinter Cell: Chaos Theory co-op for two (9 December 2026)

### Added

- New game profile: Splinter Cell: Chaos Theory, co-op over the game's LAN, without Steam.

## 0.3.235 — Far Cry 2 over LAN for two (9 December 2026)

### Added

- New game profile: Far Cry 2, over LAN.

## 0.3.234 — Microsoft Store editions and the two-player index by base game (9 December 2026)

### Changed

- **Automatic setup**: Microsoft Store editions are no longer refused outright; new variants `store-lan` (LAN or direct IP, a network per player) and `store-steam` (Steam emulated per player).
- An edition that needs the Xbox runtime (missing under Proton) is still refused, with the reason shown.
- The index of games playable for two lists a game under its base game's App ID rather than a generic App ID.

## 0.3.233 — Railroader for two (9 December 2026)

### Added

- New game profile: Railroader.

## 0.3.232 — FlatOut 2 over LAN for two (9 December 2026)

### Added

- New game profile: FlatOut 2, over LAN, with saves of its own for each player.

## 0.3.231 — Saints Row IV for two (9 December 2026)

### Added

- New game profile: Saints Row IV: Re-Elected.

## 0.3.230 — Rooftops & Alleys over LAN thanks to the network per player (9 December 2026)

### Added

- Rooftops & Alleys: the LAN mode works too, thanks to the network per player.

## 0.3.229 — Index of games playable for two, for GameDeck (9 December 2026)

### Added

- SplitDeck keeps an index of the games it can start for two on the console, so GameDeck can show “Can be played by two”.

### Changed

- Automatic setup: the App ID provided by GameDeck is taken first.

## 0.3.228 — A network per player, Saints Row: The Third for two (9 December 2026)

### Added

- **A network per player** (`splitdeck_isolated_network`): each player gets an address of their own, for games that listen on a fixed port. No administrator rights needed, nothing left installed after the session.
- New game profile: Saints Row: The Third.

### Changed

- Automatic setup: when the players answer “separate”, the same variant is retried with a network per player.

## 0.3.227 — Fairer automatic setup conclusion (9 December 2026)

### Fixed

- Automatic setup: a SplitDeck warning is no longer taken for a game error.

### Changed

- Automatic setup: a stop caused by lack of memory is recognised, and the next variant runs at 960×600.

## 0.3.226 — MudRunner for two, more reliable automatic setup (9 December 2026)

### Added

- New game profile: MudRunner.

### Fixed

- Automatic setup: the game starts in its executable's folder, as on Windows, and the Steam App ID is found more reliably.

## 0.3.225 — Left 4 Dead for two, broader automatic setup (9 December 2026)

### Added

- New game profile: Left 4 Dead (the host starts a campaign, the guest connects on its own).

### Changed

- Automatic setup: the App ID is looked for in all the game's emulator files.

## 0.3.224 — Civilization V for two, through the automatic setup (9 December 2026)

### Added

- New game profile: Sid Meier's Civilization V, with a screen per player and simultaneous turns.

## 0.3.223 — Counter-Strike: Source for two (9 December 2026)

### Added

- New game profile: Counter-Strike: Source (the host starts a server, the guest connects on its own).

## 0.3.222 — Launch for two without a handler (9 December 2026)

### Added

- **Automatic setup “Launch for two (auto)”**: a Windows game installed by GameDeck without a profile can be started for two; SplitDeck analyses the game, tries the most likely variant then the next ones, and keeps the one that worked.
- Editions that cannot work (Microsoft Store, Epic only, SteamStub protection without a loader) are reported before any attempt.
- New game profile: Shieldwall.

## 0.3.221 — Garry's Mod for two, without the menu (9 December 2026)

### Added

- New game profile: Garry's Mod (the host starts a server, the guest connects on its own, without going through the menu), with its controller conversion.

## 0.3.220 — Handler documentation rewritten, notes shown in full (9 December 2026)

### Changed

- Handler guide rewritten and translated into English, with examples and troubleshooting.
- A handler's notes are shown up to 1,600 characters instead of 600.

## 0.3.219 — ASKA for two, invitations sent automatically (9 December 2026)

### Added

- **Invitations sent automatically** (`splitdeck_steam_auto_send_invite`): for games that can only be joined through a Steam invitation.
- New game profile: ASKA.

## 0.3.218 — Deadly Quiet thanks to the local Photon server (9 December 2026)

### Added

- New game profile: Deadly Quiet, with the local Photon server.

### Changed

- Photon Quantum better recognised in the game's files.

## 0.3.217 — Photon Quantum flagged (8 December 2026)

### Changed

- Games that use Photon Quantum are flagged: the local Photon server does not support it.

## 0.3.216 — The Last Plague: Blight for two (8 December 2026)

### Added

- New game profile: The Last Plague: Blight.

## 0.3.215 — House Flipper 2, Roots of Pacha and Out of Ore for two (8 December 2026)

### Added

- New game profiles: House Flipper 2 and Roots of Pacha (with the local Photon server), Out of Ore.

## 0.3.214 — Network layers detected, Godsworn for two (8 December 2026)

### Added

- Before each session, SplitDeck reports network layers other than Steam (Photon, PlayFab, Unity Gaming Services, Microsoft Store editions) and what they imply.
- New game profile: Godsworn.

## 0.3.213 — Squirreled Away for two (8 December 2026)

### Added

- New game profile: Squirreled Away.

## 0.3.212 — Frozenheim for two (8 December 2026)

### Added

- New game profile: Frozenheim.

## 0.3.211 — From the Depths for two (8 December 2026)

### Added

- New game profile: From the Depths.

## 0.3.210 — Hammerting for two (8 December 2026)

### Added

- New game profile: Hammerting, with EOS Reimagined and a controller conversion.

## 0.3.209 — R.E.P.O. for two with the local Photon server (8 December 2026)

### Added

- New game profile: R.E.P.O., with the local Photon server.

## 0.3.208 — Local Photon server: Easy Red 2 for two (8 December 2026)

### Added

- **Local Photon server** (`splitdeck_photon_server`): for games whose multiplayer goes through the Photon cloud, SplitDeck starts a Photon server on the console during the session, without touching the game or the system.
- New game profile: Easy Red 2.

## 0.3.207 — SimplePlanes 2 for two (8 December 2026)

### Added

- New game profile: SimplePlanes 2.

## 0.3.206 — Door Kickers 2 for two (8 December 2026)

### Added

- New game profile: Door Kickers 2, with a controller conversion for this mouse-driven game.

## 0.3.205 — Choosing a GameDeck installation selects the game, session end always logged (8 December 2026)

### Fixed

- “Choose a GameDeck installation” and “Automatic detection” now select the chosen game, instead of starting the previous one again.
- A session stopped from the page is no longer reported afterwards as “interrupted without a result”.

## 0.3.204 — Stronghold: Crusader DE for two (8 December 2026)

### Added

- New game profile: Stronghold: Crusader DE.

## 0.3.203 — NEBULOUS: Fleet Command for two (8 December 2026)

### Added

- New game profile: NEBULOUS: Fleet Command.

## 0.3.202 — Railroads Online for two (8 December 2026)

### Added

- New game profile: Railroads Online.

## 0.3.201 — No terminal or browser during a session (8 December 2026)

### Fixed

- A game that opens a web page no longer shows a terminal in the players' screens.

## 0.3.200 — Desynced for two (8 December 2026)

### Added

- New game profile: Desynced.

## 0.3.199 — Cosmoteer for two (8 December 2026)

### Added

- New game profile: Cosmoteer, with a controller conversion (pointer, clicks, zoom).

## 0.3.198 — Avorion for two (8 December 2026)

### Added

- New game profile: Avorion, with a controller conversion.

## 0.3.197 — Accurate Epic warning (8 December 2026)

### Fixed

- The “edition tied to an Epic account” warning is no longer shown for a game that uses EOS Reimagined.

## 0.3.196 — Escape the Backrooms for two (8 December 2026)

### Added

- New game profile: Escape the Backrooms.

## 0.3.195 — Carrier Command 2 for two (8 December 2026)

### Added

- New game profile: Carrier Command 2, with a controller conversion.

## 0.3.194 — Public repository cleaned up (8 December 2026)

### Changed

- French and English README rewritten; EOS Reimagined added to the third-party notices.

## 0.3.193 — One prefix per Proton version when needed (7 December 2026)

### Fixed

- A game that needs an older Proton than the one of the player's prefix gets a prefix of its own, with the player's saves and settings.

## 0.3.192 — Messages in English (7 December 2026)

### Added

- Messages a player may meet are shown in English when Steam is in English.

## 0.3.191 — Server really waited for, host offered to DeckLink (7 December 2026)

### Fixed

- A session where player 1 hosts the game is now offered to DeckLink friends.

### Changed

- Players start as soon as the server listens, instead of after a fixed pause.

## 0.3.190 — Players placed as soon as they start (7 December 2026)

### Changed

- Each player is placed in their slot as soon as they start, without waiting for the last one.

## 0.3.189 — Controller reconnected, cleaner stop (7 December 2026)

### Fixed

- A controller that disconnects no longer closes the game; it is picked up again when it comes back.
- No more “Game already running” in Steam after the session stops abruptly.
- The Steam emulator gets the language chosen in Steam.

### Changed

- Shader cache shared by all players: the second one reuses what the first compiled.
- New shortcut tile, easier to read on a TV; the selection follows the console's accent colour.

## 0.3.188 — Techtonica for two (7 December 2026)

### Added

- New game profile: Techtonica (the guest joins the host from the title screen's friend list).

## 0.3.187 — List of EOS Reimagined games for GameDeck (7 December 2026)

### Added

- SplitDeck publishes the list of games playable for two with EOS Reimagined, so GameDeck can show it on those games.

## 0.3.186 — Jump Space for two with EOS Reimagined (7 December 2026)

### Added

- New game profile: Jump Space, with EOS Reimagined (the guest finds the host's hangar in the Lobby Browser).

## 0.3.185 — Temtem: Swarm for two with EOS Reimagined (7 December 2026)

### Added

- New game profile: Temtem: Swarm, with EOS Reimagined.

## 0.3.184 — No more « Game already running » after a session (7 December 2026)

### Fixed

- Half-closed Wine game processes are stopped at the end of a session: Steam no longer refuses to start a session again with “Game already running”.

## 0.3.183 — Epic games for two with EOS Reimagined, Shape of Dreams (7 December 2026)

### Added

- **EOS Reimagined** (`splitdeck_eos_paths`): replaces the game's Epic Online Services libraries for the session, one Epic identity per player on the local network, no Epic account. Downloaded and verified when first needed.
- New game profile: Shape of Dreams.

## 0.3.182 — Len's Island for two, folders prepared in the Windows profile (7 December 2026)

### Added

- New game profile: Len's Island (the guest pastes the host's invitation code).
- Handler key `splitdeck_windata_dirs`: folders created in each player's Windows profile before launch.

### Changed

- A new player profile gets an emulated Steam id at creation, stable from one session to the next.

## 0.3.181 — Mars First Logistics for two (7 December 2026)

### Added

- New game profile: Mars First Logistics (invitation from the pause menu's Friends panel).

## 0.3.180 — Nuclear Option for two (7 December 2026)

### Added

- New game profile: Nuclear Option.

## 0.3.179 — Escape Simulator 2 for two (7 December 2026)

### Added

- New game profile: Escape Simulator 2 (the guest enters the host's server code).

## 0.3.178 — Slay the Spire 2 for two (7 December 2026)

### Added

- New game profile: Slay the Spire 2 (Linux version, joined through “Choose Friend to Join”).

## 0.3.177 — Session stopped for lack of memory: the cause is shown (7 December 2026)

### Changed

- When the system stops a session for lack of memory, SplitDeck shows it (“stopped by the system for lack of memory”) and writes it to the log.

## 0.3.176 — 100% Orange Juice for two (7 December 2026)

### Added

- New game profile: 100% Orange Juice; each controller drives its own mouse pointer (left stick, A and B to click).

## 0.3.175 — Editions tied to an Epic account flagged before launch (7 December 2026)

### Added

- Warning before launch when the game's edition requires signing in to an Epic account, which usually blocks two-player games.

## 0.3.174 — 9-Bit Armies for two, logs of the last three sessions (7 December 2026)

### Added

- New game profile: 9-Bit Armies (LAN game).

### Changed

- The logs of the last three sessions are kept.

## 0.3.173 — 10 Miles to Safety for two (6 December 2026)

### Added

- New game profile: 10 Miles to Safety.

### Fixed

- The shortcut's wide artwork is re-centred and shows all four quarters in the home screen tile.

## 0.3.172 — A page made for the controller (6 December 2026)

### Changed

- **Focus on opening** goes to the game requested from its Steam page, else the last chosen, else the first ready one.
- **Installed games only**, sorted by name; the others behind “Show the N games not installed”.
- The game's variant is shown under its name, in Steam's language.
- A session stopped on an error shows its date and time; the quick access menu no longer shows an end older than 6 hours.
- New wide shortcut artwork, a screen split in four, applied automatically.

## 0.3.171 — Gloomhaven for two (6 December 2026)

### Added

- New game profile: Gloomhaven (guild session by invitation code; stop the session from SplitDeck if quitting the game hangs, the save is kept).

## 0.3.170 — Package launch arguments reported (6 December 2026)

### Added

- Warning before launch when the profile starts another executable or misses arguments expected by the game's network fix.

## 0.3.169 — A copy of the game folder per player (6 December 2026)

### Added

- Handler key `splitdeck_game_overlay`: each player gets their own copy of the game folder; the original folder is never modified and only changes take space.

## 0.3.168 — Tricks taken from PartyDeck (6 December 2026)

### Added

- PartyDeck-compatible options: PlayStation controllers seen as XInput (`ps_xinput`, on by default), system SDL2 (`sdl2_override`), a `/tmp` per player, replaced files and initial profile files supplied by a handler. PartyDeck handlers that use them work in SplitDeck.

## 0.3.167 — 7 Days to Die for two (6 December 2026)

### Added

- New game profile: 7 Days to Die (joined through “Connect to IP”).

## 0.3.166 — Invitations accepted on their own by the second player (6 December 2026)

### Added

- Handler key `splitdeck_steam_auto_accept_invite`: with the Steam emulator, the guest accepts the host's invitations on their own. Off by default.

## 0.3.165 — SteamStub warning (6 December 2026)

### Added

- Warning before launch when the executable is protected by SteamStub while the profile isolates the Steam API (expect “Application load error 3:0000065432”).

## 0.3.164 — Orcs Must Die! 3 for two (6 December 2026)

### Added

- New game profile: Orcs Must Die! 3 (game found through Find Game).

## 0.3.163 — Last Train Outta' Wormtown for two (6 December 2026)

### Added

- New game profile: Last Train Outta' Wormtown (private lobby by code).

## 0.3.162 — Maintenance (6 December 2026)

### Changed

- No change visible to players.

## 0.3.161 — Drive Beyond Horizons (5 December 2026)

### Added

- New game profile: Drive Beyond Horizons (in-game invitation, shared garage).

## 0.3.160 — Cooking Simulator for two (5 December 2026)

### Added

- New game profile: Cooking Simulator (Poltergeist multiplayer mode).

## 0.3.159 — Remote friends: what each game allows (5 December 2026)

### Changed

- The notes for Escape First Alchemist, Granny: Escape Together, Lost Skies and Sledding Game say whether a friend can join from home.

## 0.3.158 — Lost Skies for two (5 December 2026)

### Added

- New game profile: Lost Skies (very memory-hungry).

## 0.3.157 — Granny: Escape Together for two (5 December 2026)

### Added

- New game profile: Granny: Escape Together.

## 0.3.156 — Sledding Game for two (5 December 2026)

### Added

- New game profile: Sledding Game (lobby by code and password, shared Steam client).

## 0.3.155 — Escape First Alchemist for two, session stability (5 December 2026)

### Added

- New game profile: Escape First Alchemist (Low quality recommended in each instance).

### Fixed

- Two players whose names would give the same profile folder are refused.
- The phone input page closes a silent connection after 10 s.

### Changed

- Player and server logs are capped: beyond 8 MiB, only the last MiB is kept.

## 0.3.154 — Ghost Exile: controls (4 December 2026)

### Added

- Controller profile for Ghost Exile.

## 0.3.153 — Saleblazers for two (4 December 2026)

### Added

- New game profile: Saleblazers.
- Controller profiles for Saleblazers and Demonologist.

### Changed

- French and English READMEs reorganised: table of contents first, history and gallery collapsible.

## 0.3.152 — Safe House, shared lock and controllers (4 December 2026)

### Added

- New game profile: Escape Memoirs: Safe House (joined by invitation).
- Controller profiles for Escape Memoirs and The Long Drive.

## 0.3.151 — Longvinter, local server and two explorers (4 December 2026)

### Added

- New game profile: Longvinter (server started by the host, direct connection for the guest, server saves per profile, reduced initial graphics settings).

## 0.3.150 — Supermarket Simulator, shared shelving (4 December 2026)

### Added

- New game profile: Supermarket Simulator.

## 0.3.149 — The Escape: Together, two players in Browns House (4 December 2026)

### Added

- New game profile: The Escape: Together (invitation through the overlay).

## 0.3.148 — PILGRIM, two players and their lanterns (3 December 2026)

### Added

- New game profile: PILGRIM, with controller bindings (X lantern, RT to light it, Start settings).

## 0.3.147 — Rooftops & Alleys, parkour for two (3 December 2026)

### Added

- New game profile: Rooftops & Alleys (Online browser, controller menus).

## 0.3.146 — My Supermarket, shared store (3 December 2026)

### Added

- New game profile: My Supermarket, with controller bindings (Y tablet, RT place, Start pause).

## 0.3.145 — Scrap Mechanic shared building (3 December 2026)

### Added

- New game profile: Scrap Mechanic (Creative mode, invitation through the context menu).

## 0.3.144 — Kingdoms Reborn cooperative city (3 December 2026)

### Added

- New game profile: Kingdoms Reborn (menus and building with the pointer).

## 0.3.143 — Grocery Store Simulator (3 December 2026)

### Added

- New game profile: Grocery Store Simulator (joined by invitation).

## 0.3.142 — Blood and Bacon co-op (3 December 2026)

### Added

- New game profile: Blood and Bacon.

## 0.3.141 — Golf Gang for two (3 December 2026)

### Added

- New game profile: Golf Gang.

## 0.3.140 — Mechanica cooperative world (3 December 2026)

### Added

- New game profile: Mechanica (shared world, independent movement and inventories, host save kept).
- LB+Y opens and closes the invitation overlay in Mechanica.

## 0.3.139 — File substitutions with an isolated API (3 December 2026)

### Changed

- The game's original libraries can stay in place, read-only, beside an isolated Steam API.

## 0.3.138 — Besiege: shared construction (3 December 2026)

### Added

- New game profile: Besiege (shared LAN world, separate cameras, building and simulation).

## 0.3.137 — Brick Rigs: shared sandbox (3 December 2026)

### Added

- New game profile: Brick Rigs (Bricksville and Grid Map for two, separate controls).

## 0.3.136 — Stormworks: shared world (3 December 2026)

### Added

- New game profile: Stormworks (shared save, controller turned into keyboard and mouse per player).

## 0.3.135 — CUFFBUST shared prison (3 December 2026)

### Added

- New game profile: CUFFBUST (controller turned into keyboard and mouse per player).

## 0.3.134 — Murky Divers: piloting and repair (3 December 2026)

### Added

- New game profile: Murky Divers (shared submarine, piloting and repairs with the controller).

## 0.3.133 — BOKURA: planet co-op (3 December 2026)

### Added

- New game profile: BOKURA: planet (lobby joined by code, the game can be resumed; the game's online service is required).

### Changed

- Plutonium support extended to Black Ops prerequisites; World at War keeps its recipe.

## 0.3.132 — The Break-In nonVR co-op (3 December 2026)

### Added

- New game profile: The Break-In (non-VR), public or private lobby, controller translated per player.

## 0.3.131 — Journey to the Savage Planet co-op (3 December 2026)

### Added

- New game profile: Journey to the Savage Planet (in-game invitation, separate Steam identities, independent pause).

## 0.3.130 — World at War Zombies with controllers (3 December 2026)

### Added

- New game profile: Call of Duty: World at War Zombies with Plutonium (Back starts Nacht for the host, the guest joins once the host is ready).

### Changed

- No more wait after the last player starts: layout and "running" status are available at once.

## 0.3.129 — World at War Zombies and BO2 diagnostics (3 December 2026)

### Changed

- Compatibility notes on World at War Zombies (Plutonium) and Black Ops II updated.

## 0.3.128 — Labyrinthine (3 December 2026)

### Added

- New game profile: Labyrinthine (dedicated controller profile, spaced starts and low graphics to save memory).

## 0.3.127 — DirectX 11 comparison (3 December 2026)

### Changed

- Compatibility notes updated (Smalland on DirectX 11).

## 0.3.126 — Translated controls without duplicate input (3 December 2026)

### Added

- `splitdeck_input_map_only` option: the game sees only its player's translated controller, with no duplicate input.
- `murky` controller profile for Murky Divers.

## 0.3.125 — R.E.P.O. 0.5.1 (3 December 2026)

### Changed

- Compatibility notes on R.E.P.O. 0.5.1 updated.

## 0.3.124 — Invitations and launch diagnostics (3 December 2026)

### Changed

- Compatibility notes on The FriendShip, PILGRIM and My SuperMarket updated.

## 0.3.123 — Smalland and PILGRIM comparisons (3 December 2026)

### Changed

- Compatibility notes on Smalland and PILGRIM updated.

## 0.3.122 — Oh Deer for two players (December 3, 2026)

### Added

- New game profile: Oh Deer (local servers, two identities, keyboard and mouse controls mapped to the controllers).

## 0.3.121 — The Spell Brigade for two (December 3, 2026)

### Added

- New game profile: The Spell Brigade (join by code, independent characters).
- `$HOSTHOME` handler variable: the console user's home folder.

## 0.3.120 — Network-fix and Plutonium diagnostics (3 December 2026)

### Changed

- Compatibility notes on World at War (Plutonium) and Witch It updated.

## 0.3.119 — Choosing the correct join handler (3 December2026)

### Fixed

- A DeckLink join picks the compatible, installed profile (port, protocol, mode) instead of the first one in the catalogue.
- An explicit Steam ID no longer leads to another game with the same name; when in doubt, the join is refused with a clear message.

## 0.3.118 — Dig or Die and session build metadata (3 December2026)

### Added

- New game profile: Dig or Die (same world, independent controls and inventories).
- `splitdeck_steam_build_id` option: Steam build number reported to the game, for editions that quit before the menu.

## 0.3.117 — Super Battle Golf (3 December 2026)

### Added

- New game profile: Super Battle Golf (local lobby, shared course).

## 0.3.116 — Pratfall and local invitations (3 December 2026)

### Added

- New game profile: Pratfall.
- A profile can ask for the emulator's experimental Steam API; the interface offers to install it before launch.

## 0.3.115 — Wildmender (3 December 2026)

### Added

- New game profile: Wildmender (direct connection; the host finishes the introduction before inviting).

## 0.3.114 — Tinkertown (2 December 2026)

### Added

- New game profile: Tinkertown (dedicated server in the background, join by IP; GE-Proton required).
- `$PROTON` server variable: the Proton chosen for the session.

## 0.3.113 — interrupted session reporting (2 December 2026)

### Fixed

- A session whose launcher vanished is now marked ended, with no active player, and a message says no exit result is known.

## 0.3.112 — ATLYSS (December 2, 2026)

### Added

- New game profile: ATLYSS (`atlyss` controller profile, per-player saves).

## 0.3.111 — shared Steam client and Proton 11 (December 2, 2026)

### Fixed

- With GE-Proton 11, a shared Steam client stays active even when an older profile sets `UMU_ID=0`.

## 0.3.110 — In Silence (2 December 2026)

### Added

- New game profile: In Silence (`insilence` controller profile, translated to keyboard and mouse per player).

## 0.3.109 — Sons Of The Forest (2 December 2026)

### Added

- New game profile: Sons Of The Forest (very memory-hungry: 16 GB of RAM and a swap file recommended).

## 0.3.108 — Dinkum LAN (2 December 2026)

### Added

- New game profile: Dinkum (LAN; a first saved day is required).

## 0.3.107 — The Headliners and Nuclear Nightmare (2 December 2026)

### Added

- New game profiles: The Headliners, Nuclear Nightmare (low quality and a swap file recommended).

## 0.3.106 — V Rising LAN (2 December 2026)

### Added

- New game profile: V Rising (LAN server; low quality and a swap file recommended).

## 0.3.105 — Satisfactory IP (2 December 2026)

### Added

- New game profile: Satisfactory (join by IP, separate inventories, save).

## 0.3.104 — Green Hell and Risk of Rain 2 (2 December 2026)

### Added

- New game profiles: Green Hell, Risk of Rain 2.

## 0.3.103 — The Forest: Steam interfaces and a shared world (2 December 2026)

### Added

- New game profile: The Forest.
- `splitdeck_steam_interfaces_source` option: Steam interface versions read from one of the game's original libraries.

## 0.3.102 — Veloren: shared world and saved characters (2 December 2026)

### Added

- New game profile: Veloren (official Linux client and server, world and characters kept).

## 0.3.101 — World of Padman confirmed (1 December 2026)

### Changed

- World of Padman compatibility notes updated; no change to the plugin.

## 0.3.100 — Hypersomnia and Warsow confirmed (1 December 2026)

### Changed

- Hypersomnia and Warsow compatibility notes updated; no change to the plugin.

## 0.3.99 — Insurgency; one player hosts the game (30 November 2026)

### Added

- New game profile: Insurgency (Checkpoint co-op against bots, hosted by player 1).
- **Player host**: `splitdeck_host_args` has player 1's game host the match, the others join it (games without a separate server).
- **LAN join**: `splitdeck_join_lan` joins through the console's local network address (Source engine).

### Changed

- The pause between player starts can go up to 120 seconds, giving a host time to load its map.

## 0.3.98 — No more Steam client installed by a game's protection (30 November 2026)

### Fixed

- A game protected by SteamStub no longer makes a full Steam client install into a player's profile.

## 0.3.97 — Killing Floor; servers with the Steam emulator (30 November 2026)

### Added

- New game profile: Killing Floor (Linux edition, local dedicated server), with its controller translation.
- Dedicated servers can load the Steam emulator.

### Fixed

- The Steam emulator gets the original game's interface versions: Killing Floor no longer crashes in its statistics.

## 0.3.96 — Steam games: redistributables, Linux Steam API, certificates (30 November 2026)

### Added

- **Redistributables**: those Steam installs with the game (Visual C++) are installed once in each player's Proton prefix (`splitdeck_prefix_setup`).
- The Steam emulator also supports the Steam API of Linux games (32 and 64 bits).

### Fixed

- Emulator and update downloads use the system certificates (CERTIFICATE_VERIFY_FAILED error on CachyOS).

## 0.3.95 — World of Padman; no more Steam client installed in profiles (30 November 2026)

### Added

- New game profile: World of Padman (local dedicated server).

### Fixed

- Text input in a game no longer makes a full Steam client install into the player's profile (Steam's on-screen keyboard turned off per instance).

## 0.3.94 — World of Padman in the free games source (30 November 2026)

### Added

- “Free network games” source: World of Padman 1.7.0.

## 0.3.93 — Warsow (30 November 2026)

### Added

- New game profile: Warsow (private server, both players connected automatically, native controller).

## 0.3.92 — Warsow in the free games source (30 November 2026)

### Added

- “Free network games” source: Warsow 2.1.2.

## 0.3.91 — Hypersomnia (30 November 2026)

### Added

- New game profile: Hypersomnia (local server with bots, opposing teams), with its controller translation.

## 0.3.90 — Free network games source (30 November 2026)

### Added

- New GameDeck source “Free network games”: official files of free or open games, with size and SHA-256 checksum.

## 0.3.89 — Controllers managed by Steam Input (30 November 2026)

### Fixed

- Each game sees its player's controller again when Steam Input manages the controllers (DDNet stood still).

### Changed

- DDNet: on a 16:9 screen, prefer the top/bottom layout.

## 0.3.88 — Heroes of Hammerwatch (30 November 2026)

### Added

- New game profile: Heroes of Hammerwatch. If the server list is empty, refresh it once the host has loaded.

## 0.3.87 — Heroes of Hammerwatch II (30 November 2026)

### Added

- New game profile: Heroes of Hammerwatch II. Wait for the host to load before opening the guest's online list.

## 0.3.86 — Keplerth (30 November 2026)

### Added

- New game profile: Keplerth (co-op by local IP), with a per-player controller translation. Join after the host's world has loaded.

## 0.3.85 — We Were Here Together (30 November 2026)

### Added

- New game profile: We Were Here Together.

## 0.3.84 — We Were Here Too (November 30, 2026)

### Added

- New game profile: We Were Here Too.

## 0.3.83 — UpGun (November 30, 2026)

### Added

- New game profile: UpGun (lobby by invitation).

## 0.3.82 — Operation: Tango (November 30, 2026)

### Added

- New game profile: Operation: Tango (both roles in the same mission). The intro video shows as colour bars: A skips it.

## 0.3.81 — In Sink (November 30, 2026)

### Added

- New game profile: In Sink.

## 0.3.80 — Wizard with a Gun (November 30, 2026)

### Added

- New game profile: Wizard with a Gun.

## 0.3.79 — Ale & Tale Tavern (30 November 2026)

### Added

- New game profile: Ale & Tale Tavern.

### Changed

- Per-player saves can coexist with the game's original Steam API.

## 0.3.78 — FOREWARNED (30 November 2026)

### Added

- New game profile: FOREWARNED.

## 0.3.77 — Lunch Lady and Tinkerlands (30 November 2026)

### Added

- New game profiles: Lunch Lady, Tinkerlands.

### Fixed

- Windblown's install path is found again.

## 0.3.76 — Gatekeeper (30 November 2026)

### Added

- New game profile: Gatekeeper.

## 0.3.75 — Luma Island and artwork for existing shortcuts (30 November 2026)

### Added

- New game profile: Luma Island.

### Changed

- The existing Steam shortcut gets its artwork as soon as the plugin loads.
- When a game needs the original Steam API, it is downloaded from a verified official archive and mounted read-only.

## 0.3.74 — Steam shortcut artwork (30 November 2026)

### Added

- Cover, background, logo and thumbnail generated locally for the sessions' Steam shortcut, with no download.

## 0.3.73 — Dark Hours (30 November 2026)

### Added

- New game profile: Dark Hours.

## 0.3.72 — We Need To Go Deeper (30 November 2026)

### Added

- New game profile: We Need To Go Deeper (native LAN).

## 0.3.71 — HELLCARD (30 November 2026)

### Added

- New game profile: HELLCARD. Known limit: returning to the lobby after a disconnect crashes; quit through the pause menu on both instances.

## 0.3.70 — APICO (29 November 2026)

### Added

- New game profile: APICO (Linux edition), with its controller translation.

## 0.3.69 — Zort (29 November 2026)

### Added

- New game profile: Zort (native LAN).

## 0.3.68 — PULSAR (29 November 2026)

### Added

- New game profile: PULSAR, with its controller translation and per-player settings and saves.

## 0.3.67 — Sun Haven (29 November 2026)

### Added

- New game profile: Sun Haven (join by invitation).

## 0.3.66 — KLETKA (29 November 2026)

### Added

- New game profile: KLETKA (join through the game's friends list).

## 0.3.65 — Deep Rock Galactic (29 November 2026)

### Added

- New game profile: Deep Rock Galactic (invitation through the overlay; setup with keyboard and pointer).

## 0.3.64 — Escape Simulator (29 November 2026)

### Added

- New game profile: Escape Simulator (private invitation), with its controller translation.

## 0.3.63 — Fast Food Simulator (29 November 2026)

### Added

- New game profile: Fast Food Simulator (RT interacts, RB + D-pad moves the pointer, Start opens the menu).

## 0.3.62 — LOCKDOWN Protocol (29 November2026)

### Added

- New game profile: LOCKDOWN Protocol, with lighter graphics settings at launch.

## 0.3.61 — The Planet Crafter (29 November 2026)

### Added

- New game profile: The Planet Crafter (join by code).

## 0.3.60 — Dale & Dawson (29 November 2026)

### Added

- New game profile: Dale & Dawson (LAN). Hold X for options, A confirms, X or RB with the D-pad moves the pointer.

## 0.3.59 — MIMESIS (29 November2026)

### Added

- New game profile: MIMESIS (private code). Hold LT to interact; all players on board before departure.

## 0.3.58 — Liar’s Bar (29 November2026)

### Added

- New game profile: Liar's Bar, with its controller translation.

## 0.3.57 — Buckshot Roulette (29 November 2026)

### Added

- New game profile: Buckshot Roulette, with a dedicated pointer. RT presses menu buttons.

## 0.3.56 — Gunfire Reborn (29 November2026)

### Added

- New game profile: Gunfire Reborn. Open the guest's overlay before inviting.
- Steam overlay can be turned on per profile for Windows games, leaving the original settings untouched.

## 0.3.55 — Content Warning (29 November2026)

### Added

- New game profile: Content Warning.
- External network option per Windows game using the Steam emulator, mounted read-only.

## 0.3.54 — Crab Champions and Factorio (29 November 2026)

### Added

- New game profiles: Crab Champions (invitation), Factorio (LAN, setup with keyboard and pointer).

## 0.3.53 — WEBFISHING and Pacify (29 November 2026)

### Added

- New game profiles: WEBFISHING, Pacify.
- A game file can be replaced for the length of a session, read-only, without being changed on disk.

## 0.3.52 — BOKURA co-op and checkpoint restart (29 November 2026)

### Added

- New game profile: BOKURA (join by code, resume from checkpoint).

### Fixed

- The session's preparation state is written in one piece, so it is never read empty.

## 0.3.51 — Barotrauma and shutdown cleanup (29 November 2026)

### Added

- New game profile: Barotrauma.

### Fixed

- A session's detached Wine processes are stopped reliably, without touching other processes.

## 0.3.50 — Core Keeper at30 FPS (29 November 2026)

### Changed

- Core Keeper: profile capped at 30 fps; the remaining player keeps playing when the other leaves.

## 0.3.49 — Wildermyth LAN (29 November 2026)

### Added

- New game profile: Wildermyth (LAN, save kept by the host).

## 0.3.48 — Frame-rate setting and modern co-op focus (29 November 2026)

### Added

- **Per-game frame limit** (`splitdeck_fps_limit`): applied to each instance separately, nothing changes by default.

## 0.3.47 — XPilot NG (29 November 2026)

### Added

- New game profile: XPilot NG (private server, automatic join).

## 0.3.46 — Tiberian Dawn, Dune 2000 and three-player Teeworlds (29 November 2026)

### Added

- New game profiles: OpenRA Tiberian Dawn, OpenRA Dune 2000.

### Changed

- OpenRA Red Alert: initial settings fixed, public advertising and telemetry off by default.
- Teeworlds: a friend can join the game with DeckLink.

## 0.3.45 — Bos Wars and Freeciv (29 November 2026)

### Added

- New game profiles: Bos Wars, Freeciv (each new world gets its own save folder).

## 0.3.44 — Tremulous, Urban Terror, Warfork (29 November 2026)

### Added

- New game profiles: Tremulous, Tesseract, Urban Terror, Warfork.
- `splitdeck_local_hosts` setting for games that need a local address per player.

## 0.3.43 — Three network games and SDL3 keyboard (29 November 2026)

### Added

- New game profiles: Smokin' Guns, OpenDungeons, Quetoo.

### Fixed

- The Steam keyboard no longer opens by itself in Globulation 2 and Quetoo.

## 0.3.42 — Five more network games (29 November 2026)

### Added

- New game profiles: Marathon 2, Marathon Infinity, OpenSoldat, EmptyEpsilon, Globulation 2.

## 0.3.41 — Lix and Marathon (29 November 2026)

### Added

- New game profiles: Lix (playable with a controller), Marathon (Aleph One).
- `splitdeck_proton_defaults` setting: initial configuration files in each player's Windows profile, never overwriting existing ones.

## 0.3.40 — Seven Kingdoms, OpenSpades and netPanzer (29 November 2026)

### Added

- New game profiles: Seven Kingdoms: Ancient Adversaries, OpenSpades, netPanzer.

## 0.3.39 — FreeOrion, OpenHV, FreeDM and Unvanquished (29 November 2026)

### Added

- New game profiles: FreeOrion, OpenHV, FreeDM, Unvanquished.
- OpenHV and OpenRA: L3 selects units, R3 centres on the base.

## 0.3.38 — Java games and first DeckLink guest (29 November 2026)

### Added

- New game profiles: Nexuiz Classic, Mindustry, Necesse, OpenRA Red Alert.
- **Java games**: `.jar` files start directly with the system Java and a folder per player; a missing Java is reported.
- DDNet: a friend can join the game with DeckLink.

## 0.3.37 — Alien Arena and three strategy games (29 November 2026)

### Added

- New game profiles: Alien Arena, MegaGlest, 0 A.D., Widelands.

## 0.3.36 — BZFlag, OpenTTD and Warzone2100 (29 November2026)

### Added

- New game profiles: BZFlag, OpenTTD (automatic save and resume), Warzone 2100.
- Initial settings per player (each with their own name), never overwriting an existing configuration.

## 0.3.35 — Five more network games (29 November 2026)

### Added

- New game profiles: Valheim, AssaultCube, Sauerbraten, Red Eclipse, Minetest/Luanti.
- `$SERVER_HOST` and `$SERVER_PORT` variables for games that ask for address and port separately.

## 0.3.34 — OpenArena over local networking (29 November 2026)

### Added

- New game profile: OpenArena (local server, automatic join, dedicated controller layout).

## 0.3.33 — Two-player Roboquest (29 November 2026)

### Added

- New game profile: Roboquest (join by code).

## 0.3.32 — Persistent profile identities (29 November 2026)

### Fixed

- Each player's identity and settings for the offline client are kept from one launch to the next.

### Changed

- Necesse: controller layout adapted to the game.

## 0.3.31 — Torchlight II and Starbound (29 November 2026)

### Added

- New game profiles: Torchlight II, Starbound (controller layout per player).
- Core Keeper: experimental profile.

## 0.3.30 — Duck Game (29 November 2026)

### Added

- New game profile: Duck Game.

### Fixed

- Portal 2: controller instructions fixed (X from Co-op Mode).

## 0.3.29 — Two-player progression and recovery (29 November 2026)

### Changed

- Borderlands 2: 1280×800 rendering so the character confirmation stays visible.
- Richer game notes: Cuphead, Spelunky 2, SpeedRunners, Castle Crashers, RV There Yet?, Terraria, Broforce, Stardew Valley, Left 4 Dead 2, Human: Fall Flat, Don't Starve Together.

## 0.3.28 — Isolated Muck controllers (November 28, 2026)

### Added

- **Controller to keyboard and mouse conversion per instance**, with no global virtual keyboard; unplugging a controller closes only its instance.
- New game profile: Muck.

## 0.3.27 — Controls (28 November 2026)

### Fixed

- Xonotic: aiming axes fixed, jump, crouch and scores on the controller.

### Changed

- Clearer game notes: SuperTuxKart, Muck, Lethal Company, ROUNDS, Overcooked 2.

## 0.3.26 — Lighter catalog and Steam pages (28 November 2026)

### Changed

- Faster, lighter catalogue and Steam pages; no request for unsupported games.
- Teeworlds: default controller layout for new profiles.

## 0.3.25 — Reliable cancellation and live controller status (28 November 2026)

### Fixed

- Stopping during start-up closes everything already launched and starts no further player.
- Window placement: a clear error instead of an endless wait.
- Only one emulator installation at a time.

### Changed

- Session state and controllers refreshed every two seconds; names and assignments kept when a controller is plugged in.
- Log size limited.
- DDNet: default controller layout for new profiles.

## 0.3.24 — Five more local games and isolated working directories (28 November 2026)

### Added

- New game profiles: Left 4 Dead 2, Heave Ho, Spelunky 2, Cuphead, SpeedRunners.
- `splitdeck_profile_workdir` setting: a working folder per player, for games that write into their own folder.

### Fixed

- An invalid game profile no longer stops the catalogue from showing.
- Paths with spaces, apostrophes or backslashes are kept intact in arguments.
- Left 4 Dead 2: the Back shortcut is no longer overwritten by the controller layout.

## 0.3.23 — Seven local games (28 November 2026)

### Added

- New game profiles: Ultimate Chicken Horse, Enter the Gungeon, PlateUp!, Lovers in a Dangerous Spacetime, Ember Knights, Moving Out, Portal 2.

## 0.3.22 — Castle Crashers, Trine 2 and Proton selection (28 November 2026)

### Added

- New game profiles: Castle Crashers, Trine 2, Overcooked 2.
- `splitdeck_proton` setting: Proton version required by a game; if it is missing, preparation stops with a message.

### Changed

- Shared-camera games are told apart from multi-view modes.

## 0.3.21 — Call of Duty 2 (28 November 2026)

### Fixed

- The player count no longer reports an active player after a session has ended.

### Changed

- Call of Duty 2: two instances start, but the game refuses the join (“Key Code is not valid”); no profile for now.

## 0.3.20 — Broforce and per-profile saves (28 November 2026)

### Added

- New game profiles: Broforce (Linux), Barony.
- **`splitdeck_profile_dirs`**: saves written beside the executable are kept per player, leaving the original files untouched.

## 0.3.19 — Terraria in split screen (28 November 2026)

### Added

- New game profile: Terraria (Windows edition 1.4.5), characters and world saved separately.

## 0.3.18 — RV There Yet? over LAN (28 November 2026)

### Added

- New game profile: RV There Yet? (host, LAN discovery, two players at the campsite).

## 0.3.17 — Project Zomboid and internal resolution (28 November 2026)

### Added

- New game profile: Project Zomboid (Linux), per-player saves.
- **`splitdeck_render_size`**: fixed internal resolution, whatever the tile's shape.

## 0.3.16 — SDL driver for Windows games (28 November 2026)

### Fixed

- Windows games no longer inherit the system's x11 SDL driver (Terraria did not reach its menu under Proton); profile choices still take priority.

## 0.3.15 — ROUNDS, Lethal Company, Stardew Valley (28 November 2026)

### Added

- New game profiles: ROUNDS, Lethal Company, Stardew Valley (native split screen).

### Changed

- DeckLink says when remote joining is not set up for a session, without presenting the game as unable to play multiplayer.

## 0.3.14 — Launchers and the Steam client (28 November 2026)

### Added

- **`splitdeck_keep_window`**: keeps a window open while a launcher hands over to the game.
- **`splitdeck_share_steam_client`**: the signed-in Steam client is visible to the player read-only, with no token copied (not compatible with the Steam emulator).

## 0.3.13 — Instances followed during play (28 November 2026)

### Added

- A stopped instance shows at once with its exit code; the other players carry on and “Stop” stays available.
- The number of players still in the game is sent to DeckLink.

## 0.3.12 — Game working directory (28 November 2026)

### Added

- New game profile: Don't Starve Together (offline LAN).
- **`splitdeck_workdir`**: start a game from one of its subfolders.

## 0.3.11 — Sessions after a reboot (28 November 2026)

### Fixed

- A process number reused after a reboot no longer blocks launching or gets mistaken for the session to stop.

## 0.3.10 — Game exit and stopping from Steam (28 November 2026)

### Fixed

- Each instance's exit code is kept: a gamescope crash is no longer hidden, and a requested stop stays distinct from a failure.
- “Stop” stays reachable during start-up and when the game has ended but Steam keeps the shortcut running; an error message gives the code.

## 0.3.9 — GameDeck installations with a launcher (28 November 2026)

### Added

- GameDeck installations shipped with a `start` launcher and a built-in Wine prefix are recognised.

## 0.3.8 — Choose the GameDeck installation (28 November 2026)

### Added

- Pick a specific installation from the GameDeck library without editing a profile; going back to automatic detection is possible.

### Changed

- The choice survives restarts and is refused during a session; a missing copy never silently switches to another game.

## 0.3.7 — Native split screen and Human Fall Flat (28 November 2026)

### Added

- **`splitdeck_native_split`**: one instance gets every controller and the game handles its own split screen.
- New game profile: Human Fall Flat (native split screen).

### Changed

- A game limited to two players reduces a three- or four-player selection.

## 0.3.6 — Updates and phone entry (28 November 2026)

### Added

- Updates from a GitHub or Gitea repository: preview, confirmation, SHA-256 check and install through Decky Loader, refused during a session.
- Temporary QR code (five minutes, single use) to type the repository address on a phone.
- French and English interface.

## 0.3.5 — Borderlands 2 and session protection (28 November 2026)

### Added

- New game profile: Borderlands 2 (top/bottom layout recommended).

### Fixed

- A new session can no longer be prepared while another one is starting or running.

## 0.3.4 — Personal profiles (28 November 2026)

### Added

- New game profile: Muck.
- README with logo, screenshots, profile guide and compatibility table.

### Changed

- A personal profile replaces the bundled profile of the same name; an invalid personal profile no longer hides the bundled one.

## 0.3.3 — Xonotic with several players, DDNet with 4 (28 November 2026)

### Fixed

- Xonotic: the second player can now connect to the local server, and the statistics question on first launch no longer shows.

### Changed

- DDNet works with four players in quarters. The Xonotic server welcome screen still needs the mouse.

## 0.3.2 — SuperTuxKart, Teeworlds, Xonotic (28 November 2026)

### Added

- New game profiles: SuperTuxKart, Teeworlds, Xonotic (Teeworlds and Xonotic can be joined remotely through DeckLink).
- **`splitdeck_min_height`** (minimum render height) and **`splitdeck_first_run_args`** (first launch per player).

### Changed

- One cache folder per player; the game server has its own folder and no longer writes into a player's settings.
- Before each player starts, SplitDeck waits until free memory is back above 3 GiB (one minute at most).

## 0.3.1 — Steam games in a subfolder, libraries on another drive (27 November 2026)

### Fixed

- A Steam game kept in a subfolder (DDNet) is found.
- Steam libraries on a card or a second drive are read.

## 0.3.0 — « Split screen » button on Steam pages, Steam emulator per player (27 November 2026)

### Added

- “Split screen” block under “Play” on the Steam page of compatible games, reachable with the controller; it says what is missing.
- Steam emulator per player (gbe_fork), installed on demand and verified: each player has an emulated Steam under their own name, and instances find each other as on one network; the real Steam installation is not modified.
- New game profiles: Borderlands 2, Borderlands: The Pre-Sequel, Borderlands 2 Game of the Year Enhanced (Steam emulator).

### Changed

- Players' Proton prefixes are created one after another, waiting for free memory, so the console does not freeze.

## 0.2.0 — A remote friend joins the game with DeckLink (27 November 2026)

### Added

- The session is announced to DeckLink (game, player count, server); a friend joins from their console, on the local network or over the Internet.
- **`splitdeck_join`** and the `$SERVER` variable for profiles; the page shows which games can be joined remotely.

## 0.1.0 — First release (27 November 2026)

### Added

- Local split screen for 2 to 4 players from Game Mode, fully with a controller: game, player count, layout with preview, one controller per player (press A).
- One gamescope window per player, each game isolated with only its own controller, one profile and one Proton prefix per player.
- Profiles in the PartyDeck format (spec 3) with an optional LAN server; bundled profile: DDNet.
