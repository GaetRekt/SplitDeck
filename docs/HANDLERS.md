# Écrire un handler SplitDeck

**Français** · [English](HANDLERS.en.md)

Un *handler* dit à SplitDeck comment lancer un jeu plusieurs fois côte à côte : quel exécutable, avec quels arguments, quelle identité Steam par joueur, quel serveur, quelle conversion manette. Il ne télécharge pas le jeu et ne contient aucun fichier du jeu.

Ce guide décrit le format, toutes les clés réellement lues par SplitDeck, la méthode pour écrire un handler qui fonctionne et les pannes les plus fréquentes. Chaque comportement décrit renvoie au code qui le produit.

> [!NOTE]
> Un handler qui se charge ne prouve pas que le jeu se joue à deux. Seule une courte partie réelle à deux le montre.

## Sommaire

- [Principe](#principe)
- [Squelettes](#squelettes)
- [Variables](#variables)
- [Référence des clés](#référence-des-clés)
  - [Identité et affichage](#identité-et-affichage)
  - [Emplacement et lancement](#emplacement-et-lancement)
  - [Rendu et cadence](#rendu-et-cadence)
  - [Manettes](#manettes)
  - [Steam](#steam)
  - [Autres couches réseau : EOS et Photon](#autres-couches-réseau--eos-et-photon)
  - [Serveur et jonction](#serveur-et-jonction)
  - [Fichiers, sauvegardes et profils](#fichiers-sauvegardes-et-profils)
  - [Dossiers du handler](#dossiers-du-handler)
  - [Combinaisons refusées](#combinaisons-refusées)
- [Créer un handler pas à pas](#créer-un-handler-pas-à-pas)
- [Exemples commentés](#exemples-commentés)
- [Réglage automatique](#réglage-automatique)
- [Dépannage](#dépannage)

## Principe

**Format.** Un handler est un fichier `handler.json` au format PartyDeck (`spec_ver` 3), étendu par des clés `splitdeck_*` que PartyDeck ignore. Le format est lu par `parse` dans [`handlers.py`](../py_modules/splitdeck/handlers.py).

**Emplacement.** Un dossier par jeu, qui contient `handler.json`. SplitDeck lit trois dossiers, dans cet ordre (`handler_dirs`, `load_all`) :

| Ordre | Dossier | Origine |
|---|---|---|
| 1 | `~/.local/share/splitdeck/handlers/<dossier>/` | handlers personnels |
| 2 | `py_modules/splitdeck/handlers/<dossier>/` du plugin | handlers fournis |
| 3 | `~/.local/share/partydeck/handlers/<dossier>/` | handlers PartyDeck |

**Doublons.** Le premier handler d'un nom (sans tenir compte de la casse) ou d'un identifiant gagne. Un handler personnel remplace donc le handler fourni du même dossier ou du même nom. La marche à suivre et le choix d'une installation GameDeck sont dans [INSTALLATIONS.md](INSTALLATIONS.md).

**Identifiant.** L'identifiant vient du nom du dossier : tout caractère hors `A-Z a-z 0-9 . _ -` devient `_`, 64 caractères au plus.

**Limites de lecture** (`load_all`) :

- un `handler.json` de plus de 256 Kio est ignoré sans message ;
- le fichier doit être du JSON UTF-8.

**Erreurs.** Un handler invalide apparaît dans la liste avec la raison du refus (200 caractères). Il ne cache pas les autres handlers.

**Clés inconnues.** Elles sont ignorées sans message. Une faute de frappe (`splitdeck_fps_limt`) passe donc inaperçue : relire les noms de clés.

**Deux contrôles.** `parse` valide le fichier au chargement. `plan.build` ([`plan.py`](../py_modules/splitdeck/plan.py)) vérifie au moment de préparer la session ce qui dépend de la console : fichiers présents, Proton, émulateurs installés.

## Squelettes

Jeu Windows, recette la plus courante (API Steam isolée par joueur) :

```json
{
  "spec_ver": 3,
  "name": "Mon Jeu (Windows, network)",
  "author": "SplitDeck",
  "version": "1",
  "info": "Deux joueurs dans la même partie.",
  "path_gameroot": "",
  "steam_appid": 1234560,
  "exec": "MonJeu.exe",
  "args": "-screen-fullscreen 0 -screen-width $WIDTH -screen-height $HEIGHT",
  "env": "PROTON_USE_XALIA=0 UMU_ID=0 UMU_USE_STEAM=0 WINEDLLOVERRIDES=steam_api64=n;winmm=b;onlinefix64=d",
  "use_goldberg": true,
  "max_players": 2,
  "pause_between_starts": 12,
  "splitdeck_proton": "GE-Proton11-12-x86_64",
  "splitdeck_render_size": [1280, 800],
  "splitdeck_fps_limit": 30,
  "splitdeck_steam_api_paths": ["MonJeu_Data/Plugins/x86_64/steam_api64.dll"],
  "splitdeck_steam_allow_internet": true,
  "splitdeck_steam_overlay": true,
  "splitdeck_notes": "Host: ... Guest: ..."
}
```

Jeu Linux natif avec serveur local :

```json
{
  "spec_ver": 3,
  "name": "Mon Jeu Libre",
  "exec": "monjeu",
  "path_gameroot": "~/Games/MonJeu",
  "args": "+name $PROFILE +connect $SERVER",
  "max_players": 4,
  "splitdeck_server": "$GAMEDIR/monjeu-server --port 27960",
  "splitdeck_join": {"protocol": "udp", "port": 27960}
}
```

Seuls `name` et `exec` sont obligatoires.

## Variables

Les arguments sont découpés comme dans un shell (guillemets respectés), **puis** les variables sont remplacées dans chaque argument (`plan.arguments`). Aucun shell n'est lancé : un chemin avec des espaces reste un seul argument. Le remplacement est textuel, les noms les plus longs d'abord (`handlers.substitute`) : `$WIDTHx$HEIGHT` donne `1280x800`. Une variable inconnue reste telle quelle.

| Variable | Valeur | `args`, `env`, `splitdeck_host_args`, `splitdeck_first_run_args` | `splitdeck_server` | `splitdeck_profile_defaults` | `splitdeck_proton_defaults` |
|---|---|---|---|---|---|
| `$PROFILE` | nom du profil : caractères hors lettres, chiffres, `_`, `-` remplacés par `_`, 32 caractères | oui | non | oui | oui |
| `$PROFILEDIR` | dossier complet du profil du joueur | oui | non | non | non |
| `$WIDTH`, `$HEIGHT` | taille de rendu du joueur | oui | non | oui | oui |
| `$RESOLUTION` | `<largeur>x<hauteur>` | oui | non | non | non |
| `$INSTANCECOUNT` | nombre de joueurs de la session | oui | oui | non | non |
| `$INSTANCENUM` | rang du joueur, de 1 à 4 | oui | non | non | oui |
| `$GAMEDIR` | dossier du jeu | oui | oui | non | non |
| `$HOSTHOME` | dossier utilisateur réel de la console | oui | non | non | non |
| `$HANDLERDIR` | dossier du handler | oui | oui | non | non |
| `$SPLITDECKDIR` | dossier des scripts du plugin (`py_modules/splitdeck`) | oui | oui | non | non |
| `$SERVER` | `hôte:port` à joindre (hôte seul sans `splitdeck_join`) ; IPv6 entre crochets | oui | non | non | non |
| `$SERVER_HOST`, `$SERVER_PORT` | hôte et port séparés | oui | non | non | oui |
| `$HOST_STEAMID` | identifiant Steam64 émulé du joueur 1 (avec l'émulateur Steam ou un salon), pour rejoindre `steam.<id>` | oui | non | non | non |
| `$STEAM_EMULATOR` | dossier de l'émulateur Steam installé (vide sinon) | non | oui | non | non |
| `$SERVERHOME` | dossier propre au serveur dans les données de SplitDeck | non | oui | non | non |
| `$PROTON` | dossier du Proton choisi pour les clients (vide pour un jeu natif) | non | oui | non | non |

`$STEAMID`, l'identifiant Steam émulé du joueur, n'existe que dans `splitdeck_windata_dirs` (`runner.prepare_windata_dirs`).

Les lignes de [`splitdeck_console`](#splitdeck_console) reçoivent les mêmes variables que `args`.

Sources : `plan.build` (dictionnaire `values`, commande du serveur, `profile_defaults`, `proton_defaults`).

## Référence des clés

Format de chaque fiche :

- **Type** et **défaut** : valeur prise quand la clé est absente.
- **Effet** : ce que fait réellement SplitDeck, avec le fichier et la fonction.
- **Refus** : message d'erreur affiché (en français, tel que le code l'écrit).
- **Exemple** : extrait d'un handler fourni, dossier entre parenthèses.

Les champs texte `name`, `author`, `version`, `info`, `path_gameroot`, `runtime`, `exec`, `args` et `env` sont convertis en texte, purgés des caractères nuls et **coupés à 400 caractères sans avertissement** (`handlers._clean`). Il en va de même pour `splitdeck_server`, `splitdeck_host_args` et `splitdeck_first_run_args`. `splitdeck_notes` est coupé à 1 600 caractères (`handlers.NOTES_MAX`, depuis 0.3.220 ; 600 avant).

### Identité et affichage

#### `spec_ver`

- **Type** : nombre entier · **Défaut** : `0`
- **Effet** : version du format. Seule la borne supérieure est contrôlée (`parse`, `SPEC_MAX = 3`).
- **Refus** : « Spec N non prise en charge » au-delà de 3 ; « spec_ver : nombre attendu » ou « nombre invalide » pour un booléen, un objet ou un nombre non entier.
- **Exemple** (tous les handlers fournis) : `"spec_ver": 3`

#### `name`

- **Type** : texte, obligatoire
- **Effet** : nom affiché dans la liste des jeux. Sert aussi à reconnaître la partie d'un ami DeckLink quand elle n'a pas d'identifiant Steam (`decklink.match_handler`). Deux handlers de même nom : le premier lu gagne.
- **Refus** : « Nom manquant ».
- **Exemple** (`hammerting-network`) : `"name": "Hammerting (Windows, network)"`. Convention des handlers fournis : `<Jeu> (Windows, network)` ou `<Jeu> (Linux, network)`.

#### `author`, `version`

- **Type** : texte · **Défaut** : vide
- **Effet** : aucun. Lus et conservés, jamais utilisés par SplitDeck.
- **Exemple** (tous les handlers fournis) : `"author": "SplitDeck"`, `"version": "1"` (valeurs observées : `"1"`, `"2"`, `"3"`).

#### `info`

- **Type** : texte · **Défaut** : vide
- **Effet** : transmis à l'interface (`main.get_state`), qui ne l'affiche pas aujourd'hui (`src/index.tsx`). Une phrase de description suffit.
- **Exemple** (`repo-network`) : `"info": "Two players in the same lobby, through a Photon server started on this console."`

#### `splitdeck_notes`

- **Type** : texte · **Défaut** : vide · **Limite** : 1 600 caractères (600 avant 0.3.220)
- **Effet** : consignes affichées, une fois le jeu choisi, dans le pli « Détails techniques », sous le jeu choisi (`src/index.tsx`, `TechDetails`). Le texte au-delà de 1 600 caractères est coupé sans avertissement (`parse`) ; un test vérifie qu'aucune note fournie n'est coupée.
- **Exemple** (`house-flipper-2-network`) : « Each player creates a profile. Host: Co-op > Create lobby (six-letter code), Continue, then Sandbox > New property > name > Create. Guest: Co-op, type the host's code in Lobby code, Join. … »
- **Conseil** : commencer par le parcours hôte/invité, finir par les limites. Les handlers fournis écrivent leurs notes en anglais.

#### `max_players`

- **Type** : nombre entier · **Défaut** : `4` · **Bornes** : ramené entre 2 et 4 sans erreur
- **Effet** : nombre maximal de joueurs proposé. `plan.build` refuse une session plus nombreuse ; `splitdeck_local_hosts` doit en avoir exactement autant.
- **Refus** : « max_players : nombre attendu » ou « nombre invalide » ; « Trop de joueurs pour ce jeu » à la préparation.
- **Exemple** (`openarena`) : `"max_players": 4`. La grande majorité des handlers fournis déclare 2.

#### `splitdeck_min_players`

- **Type** : entier compris entre 1 et `max_players`. La valeur par défaut est `1` côté backend. Le panneau SplitDeck propose à partir de deux joueurs.
- **Effet** : seuil requis pour démarrer une partie sur la console. Le panneau sélectionne automatiquement le seuil si le nombre de joueurs courant est inférieur. Une jonction à une partie DeckLink existante accepte toujours un invité seul.
- **Exemple** (`bombanana-network`) : `"splitdeck_min_players": 3` et `"max_players": 3` pour une partie à exactement trois.

### Emplacement et lancement

#### `path_gameroot`

- **Type** : texte (`~` accepté) · **Défaut** : vide
- **Effet** : dossier du jeu. S'il existe, il est utilisé. Sinon SplitDeck cherche `appmanifest_<steam_appid>.acf` dans les bibliothèques Steam et prend son `installdir` (`handlers.game_root`). Si `exec` n'est pas directement dans ce dossier mais dans **un seul** de ses sous-dossiers, ce sous-dossier devient le dossier du jeu (`handlers.exec_folder`). Le choix d'une installation GameDeck dans la page remplace ce dossier (`installations.apply`).
- **Exemple** (`supertuxkart`) : `"path_gameroot": "~/Games/SuperTuxKart-1.5-linux-x86_64"` ; (`openarena`) : `"/usr/games"`. Vide pour un jeu Steam ou GameDeck.

#### `steam_appid`

- **Type** : entier positif ou `null` · **Défaut** : `null`
- **Effet** :
  - retrouve le jeu dans les bibliothèques Steam (`handlers.game_root`) ;
  - identité du jeu pour l'émulateur Steam : `steam_appid.txt`, `SteamAppId`, `SteamGameId` (`steamemu.player_setup`) ;
  - bouton **Écran partagé** sur la fiche Steam de ce jeu (`main.steam_page_info`) ;
  - reconnaissance de la partie d'un ami DeckLink (`decklink.match_handler`).
- **Piège** : un texte (`"760650"`), zéro ou un nombre négatif donnent `null` **sans erreur** (`parse`). Avec `use_goldberg`, la préparation échoue ensuite.
- **Refus** (préparation) : « Émulateur Steam demandé sans identifiant Steam du jeu (steam_appid) ».
- **Exemple** (`hammerting-network`) : `"steam_appid": 760650`

#### `exec`

- **Type** : texte, obligatoire, relatif au dossier du jeu
- **Effet** : exécutable lancé pour chaque joueur. Son extension décide du mode (`parse`) :
  - `.exe`, `.bat`, `.cmd` : jeu Windows, lancé par `proton run` ;
  - `.jar` avec `splitdeck_java_heap_mb` : lancé par `java -jar` ;
  - autre : exécutable Linux natif.
- **Refus** : « Exécutable manquant » ; « Chemin d'exécutable invalide » pour un chemin absolu ou contenant `..`. À la préparation : « Jeu non installé à l'emplacement du handler » si le fichier manque.
- **Exemple** (`out-of-ore-network`) : `"exec": "OutOfOre/Binaries/Win64/OutOfOre-Win64-Shipping.exe"`

#### `args`

- **Type** : texte · **Défaut** : vide
- **Effet** : arguments du jeu, découpés puis complétés par les [variables](#variables) (`plan.arguments`). Un guillemet non fermé fait échouer la préparation : `parse` ne découpe pas `args` à l'avance.
- **Exemple** (`repo-network`) : `"args": "-screen-fullscreen 0 -screen-width $WIDTH -screen-height $HEIGHT"` (Unity) ; (`out-of-ore-network`) : `"-windowed -ResX=$WIDTH -ResY=$HEIGHT"` (Unreal).

#### `env`

- **Type** : texte, suite de `NOM=valeur` · **Défaut** : vide
- **Effet** : variables d'environnement de chaque joueur. Les valeurs reçoivent les [variables](#variables). Ordre d'application dans `plan.build` :
  1. réglages de base de SplitDeck (`HOME` du profil, `SDL_JOYSTICK_HIDAPI=0`, `BROWSER=true`…) ;
  2. `env` du handler, qui peut donc les remplacer ;
  3. réglages Proton (`STEAM_COMPAT_DATA_PATH`…) ;
  4. réglages de l'émulateur Steam, qui **remplacent** `SteamAppId` et `SteamGameId` par `steam_appid`.
- **Refus** : « Variable d'environnement invalide » si un élément n'a pas la forme `NOM=valeur`.
- **Exemple** (`repo-network`) : `"env": "PROTON_USE_XALIA=0 SteamAppId=3241660 SteamGameId=3241660 UMU_ID=0 UMU_USE_STEAM=0 WINEDLLOVERRIDES=steam_api64=n;winmm=b;onlinefix64=d"`.
- **À savoir** : dans `WINEDLLOVERRIDES`, `n` charge la bibliothèque du jeu, `b` celle de Wine, `d` la désactive. `onlinefix64=d` coupe le chargeur du correctif réseau ; `onlinefix64=n` le garde (recette SteamStub).

#### `runtime`

- **Type** : `""`, `"scout"`, `"soldier"`, `"sniper"` ou `"steamrt4"` · **Défaut** : `""`
- **Effet** : aucun sur le lancement. La valeur est seulement validée ; une valeur non vide interdit `splitdeck_java_heap_mb` (`parse`).
- **Refus** : « Runtime inconnu ».
- **Exemple** (`killingfloor-network`) : `"runtime": ""`

#### `splitdeck_native_engine`

Les valeurs `chocolate-heretic` et `chocolate-hexen` lancent le moteur système correspondant, en `/usr/games` ou `/usr/bin`. `exec` reste le chemin du binaire fourni par le jeu, utilisé pour reconnaître l’installation GameDeck. Les arguments désignent les données du jeu avec `$GAMEDIR`, comme `game/heretic.wad`. La préparation indique le nom du moteur si son binaire est absent. Le moteur s’applique aux jeux Linux sans runtime externe.

#### `splitdeck_gamedeck_executable`

Chemin relatif facultatif affiché par GameDeck quand le profil SplitDeck lance un autre exécutable de la même installation. Les deux fichiers doivent se trouver dans le même dossier de jeu au sens du chemin racine, et l’AppID Steam doit correspondre. SplitDeck lance le fichier déclaré par `exec`.

#### `splitdeck_workdir`

- **Type** : chemin relatif · **Défaut** : `"."`
- **Effet** : dossier courant du jeu, de sa première exécution et de la préparation du préfixe. `exec`, `$GAMEDIR` et `game_null_paths` restent relatifs au dossier du jeu. Le serveur garde le dossier du jeu.
- **Refus** : « Dossier de travail relatif invalide » (absolu, `..`, `\`, plus de 400 caractères). À la préparation : « Dossier de travail absent ou hors du jeu » (`plan.build`, liens résolus).
- **Exemple** (`killingfloor-network`) : `"splitdeck_workdir": "System"` ; (`deep-rock-galactic-network`) : `"FSD/Binaries/Win64"`.

#### `splitdeck_proton`

- **Type** : nom de dossier (lettres, chiffres, espace, `. _ + -`, 128 caractères) · **Défaut** : vide
- **Effet** : version de Proton exacte pour un jeu Windows (`main.find_proton`). Cherchée dans `compatibilitytools.d` de Steam, puis dans `steamapps/common/<nom>`. Absente : la préparation est refusée, sans repli sur une autre version. Sans cette clé : premier dossier `GE-Proton*` par ordre alphabétique, puis `UMU*`, puis les autres, puis *Proton - Experimental*.
- **Refus** : « Nom de version Proton invalide » ; « Proton introuvable : <nom> ».
- **Exemple** : `"splitdeck_proton": "GE-Proton11-12-x86_64"` (la plupart des handlers Windows fournis) ; (`forewarned-network`) : `"UMU-Proton-10.0-4"`.
- **À savoir** : un préfixe mis à niveau par un Proton plus récent n'est pas rétrogradé. SplitDeck crée alors pour ce jeu un préfixe `pfx-<Proton>` à côté, garni une fois des données Windows du joueur (`plan.prefix_dir`, `runner.seed_prefix`).

#### `splitdeck_java_heap_mb`

- **Type** : entier de 256 à 8192 · **Défaut** : absent
- **Effet** : lance `java -Xmx<N>m -Duser.home=<profil>/home -jar <exec>` (`plan.build`). `java` doit être dans le `PATH`.
- **Refus** : « Mémoire Java invalide : entier entre 256 et 8192 Mo attendu » ; « Lancement Java réservé à un fichier JAR natif » (exec non `.jar` ou `runtime` non vide) ; « Java introuvable : installer le runtime requis par ce jeu ».
- **Exemple** (`necesse-java`) : `"splitdeck_java_heap_mb": 3072`

#### `splitdeck_community_launcher`

- **Type** : `""`, `"plutonium-t4sp"` ou `"plutonium-t5sp"` · **Défaut** : `""`
- **Effet** : lance le client Plutonium déjà préparé par GameDeck à la place du jeu, avec un dossier `storage` par profil (`community.resolve`, `community.arguments`). Rien n'est téléchargé.
- **Refus** : « Lanceur communautaire inconnu » ; « Configuration incompatible avec ce lanceur Plutonium » (voir [combinaisons refusées](#combinaisons-refusées)) ; « Client Plutonium absent ou invalide : le préparer dans GameDeck, puis réessayer » ; « Base incomplète : zone/… manque ».
- **Exemple** (`cod-waw-plutonium`) : `"splitdeck_community_launcher": "plutonium-t4sp"` avec `"exec": "CoDWaW.exe"`.

#### `splitdeck_keep_window`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : garde une petite fenêtre `xmessage` dans le bac à sable du joueur pendant qu'un lanceur passe la main au jeu (`keep_window.py`). Évite l'arrêt de certaines versions de gamescope quand la dernière fenêtre se ferme.
- **Refus** : « splitdeck_keep_window doit être un booléen » ; « Ce handler nécessite xmessage pour la transition du lanceur ».
- **Exemple** (`the-forest-network`, `left4dead2`, `trine2-linux`) : `"splitdeck_keep_window": true`

#### `splitdeck_unity_dialog`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : pour les jeux Unity (4.x à 2019.2) qui ouvrent leur fenêtre de configuration avant le jeu, « <Jeu> Configuration » (résolution, case « Windowed », boutons « Play! » et « Quit »), et attendent un clic. Proton lance à la place du jeu un petit programme Windows que SplitDeck écrit dans son dossier de données (`unity-dialog.exe`, `unity_dialog.py`). Ce programme démarre le jeu avec les mêmes arguments, dans le même dossier. Dans le préfixe du joueur, il coche « Windowed » si besoin, puis envoie « Play! » à la fenêtre par des messages Win32, comme le ferait un clic. Il la cherche 300 s au plus et envoie « Play! » quatre fois au plus. Il attend ensuite la fin du jeu et rend son code de sortie. Sans cette fenêtre, il ne fait rien d'autre qu'attendre le jeu. Aucune touche n'est envoyée par X11. Le passage de cette fenêtre à celle du jeu arrêtait gamescope 3.16.20 (code −6, « IWaitable hung up ») : le réglage automatique pose donc aussi `splitdeck_keep_window`.
- **Indice** : `<Jeu>_Data/ScreenSelector.bmp` (Unity 4) ou `<Jeu>_Data/ScreenSelector.png` (Unity 5 et plus), la bannière de cette fenêtre. Aucun argument Unity ne la saute : `-show-screen-selector` la force seulement, et `-screen-fullscreen 0 -screen-width … -screen-height …` ne l'ont pas empêchée (TerraTech, Unity 2018.4). Les valeurs que la fenêtre enregistre dans le registre (`HKCU\Software\<Éditeur>\<Jeu>`, `Screenmanager …`) ne font que la préremplir.
- **Refus** : « splitdeck_unity_dialog doit être un booléen » ; « Fenêtre de configuration Unity réservée aux jeux Windows ».
- **Exemple** : posée par le réglage automatique quand la bannière est là (TerraTech 1.5.1, édition avec correctif réseau). `"splitdeck_unity_dialog": true`

#### `splitdeck_launch_dialog`

- **Type** : `true`, ou objet `{"button": "…", "title": "…"}` (les deux champs facultatifs) · **Défaut** : absent (`false`)
- **Effet** : pour les jeux qui ouvrent, avant le jeu, une fenêtre de lancement Windows qui attend « OK » : choix du moteur de rendu ou de la résolution. Exemple : Total War: SHOGUN 2, « A DirectX 11 compatible graphics adapter has been detected. Select one of the following modes: », boutons radio « DirectX 9 » et « DirectX11 », un seul bouton « OK ». Le même petit programme que pour `splitdeck_unity_dialog` démarre le jeu, puis cherche dans le préfixe du joueur une fenêtre `#32770` visible et l'accepte par des messages Win32 (`launch-dialog.exe`, `unity_dialog.py`). Mêmes bornes : 300 s de recherche, quatre envois au plus, puis il attend le jeu et rend son code de sortie. Rien n'est coché : le choix proposé par le jeu est gardé (DirectX11 pour SHOGUN 2).
  - `true` : seule une **fenêtre de choix** est acceptée. Elle n'a aucun champ de saisie (`Edit`). Elle a au moins un bouton radio ou une liste déroulante (`ComboBox`). Elle a au plus deux boutons poussoirs. Le bouton envoyé est `IDOK`, sinon le bouton par défaut, jamais `IDCANCEL`. Une boîte de message (un texte et des boutons) n'est jamais une fenêtre de choix : les messages d'erreur ne sont pas acceptés.
  - `"button"` : le texte exact du bouton à envoyer, avec son `&` s'il en a un (Wine compare sans tenir compte de la casse). La règle de choix est alors levée ; seule l'absence de champ de saisie reste exigée. À réserver à une fenêtre connue : une boîte d'erreur qui porte ce bouton serait acceptée aussi.
  - `"title"` : une partie du titre de la fenêtre, sans tenir compte de la casse ; les autres fenêtres sont ignorées.
- **Indice** : la fenêtre figure souvent dans les ressources de l'exécutable : le réglage automatique les lit (voir [Réglage automatique](#réglage-automatique)). Sinon, les deux instances restent sur la même petite fenêtre au démarrage.
- **Refus** : « splitdeck_launch_dialog : true ou objet {"button", "title"} attendu » ; « splitdeck_launch_dialog : texte de bouton invalide (1 à 64 caractères) » ; « splitdeck_launch_dialog : titre invalide (1 à 120 caractères) » ; « Fenêtre de lancement réservée aux jeux Windows » ; « splitdeck_launch_dialog et splitdeck_unity_dialog : une seule fenêtre de lancement par handler ».
- **Exemple** : posée par le réglage automatique pour Total War: SHOGUN 2, avec `splitdeck_keep_window` : `"splitdeck_launch_dialog": true`. Bouton nommé : `"splitdeck_launch_dialog": {"button": "Launch", "title": "Settings"}`.

#### `splitdeck_prefix_setup`

- **Type** : liste de 4 objets `{"exe": chemin, "args": texte}` au plus · **Défaut** : `[]`
- **Effet** : programmes Windows du jeu (redistribuables Visual C++…) lancés une fois dans le préfixe de chaque joueur, avant son premier lancement, par le même Proton et le même bac à sable (`prefix_setup.commands`, `runner.setup_prefix`). Délai 300 s par programme. Codes acceptés : 0, 1638, 3010 et leurs valeurs tronquées 102 et 194. Un échec est journalisé, le jeu démarre quand même, et un prochain lancement réessaie. Ajouter un programme à la liste le fait relancer dans les profils déjà préparés (`prefix_setup.marker_name`).
- **Refus** : « splitdeck_prefix_setup : liste de 4 programmes au plus attendue » ; « … {"exe": chemin, "args": texte} attendu » ; « … programme Windows relatif au jeu attendu » (`.exe` ou `.msi`, sans `\`, `..` ni chemin absolu) ; « … arguments invalides » (plus de 200 caractères) ; « splitdeck_prefix_setup réservé aux jeux Windows ».
- **Exemple** : aucun handler fourni ne l'utilise. Syntaxe des tests (F.E.A.R. 3) : `"splitdeck_prefix_setup": [{"exe": "redist/VCRedist/vcredist_x86.exe", "args": "/q"}]`. Ne jamais y mettre `DXSETUP` : il installe des bibliothèques que Proton fournit déjà (jeux Steam).

#### `splitdeck_directplay_exit`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : ferme le courtier DirectPlay `dplaysvr.exe` si celui-ci retient Proton après la fin de l’exécutable du jeu. SplitDeck doit avoir observé la fin du jeu et pouvoir identifier un seul courtier portant le tag du siège dans son préfixe Wine privé. Les codes de sortie des instances sont conservés.
- **Prérequis** : Linux avec pidfd et lancement Windows direct par siège. Incompatible avec le client Steam partagé, le mode natif, les lanceurs communautaires, les fenêtres Steam et l’aide aux dialogues de lancement.

#### `splitdeck_prefix_components`

- **Type** : liste parmi `"directplay"`, `"d3dx9_24"` à `"d3dx9_42"`, `"d3dx9_43"` et `"d3dcompiler_43"` (six au plus) · **Défaut** : `[]`
- **Effet** : `directplay` installe DirectPlay Microsoft dans le préfixe de chaque joueur, une fois par préfixe, avant les programmes de `splitdeck_prefix_setup` et le jeu : le DirectPlay de Wine ne sait ni héberger ni rejoindre une partie (`DPERR_UNSUPPORTED`). Le redistribuable DirectX de février 2010 (`directx_feb2010_redist.exe`, SHA-256 `f6d191e89a963d7cca34f169d30f49eab99c1ed3bb92da73ec43617caaa1e93f`) est téléchargé une seule fois à la préparation de la session (lien Microsoft, puis sa copie archivée), son empreinte vérifiée, et les huit fichiers DirectPlay de son `dxnt.cab` extraits par `7z` (ou `cabextract`) dans `~/.local/share/splitdeck/directplay/feb2010` ; rien n'est livré avec SplitDeck. Pour chaque joueur, comme le verbe `directplay` de winetricks (`runner.install_components`) : création du préfixe si besoin, copie des huit fichiers dans `drive_c/windows/syswow64` (`system32` pour un préfixe 32 bits ; un lien vers Proton est remplacé, jamais écrit), DLL en natif (`HKCU\Software\Wine\DllOverrides`, importé par `regedit`), puis `regsvr32` sur `dplayx.dll`, `dpnet.dll`, `dpnhpast.dll` et `dpnhupnp.dll`. Un échec est journalisé, le jeu démarre quand même et la session suivante réessaie ; le préfixe est marqué seulement en cas de réussite (`prefix_components.marker_name`), et l'installation est refaite si les fichiers ne sont plus en place. Le réglage automatique ajoute la clé quand l'exécutable ou une bibliothèque voisine importe `dplayx.dll` ou contient un identifiant de classe DirectPlay 4 ou 8 (`services.directplay`), avec `PROTON_USE_XALIA=0`, `splitdeck_directplay_exit` et 8 s entre les lancements.
- **D3DX9** (13/12/2026) : `d3dx9_NN` installe la bibliothèque D3DX9 Microsoft de cette version, extraite du même redistribuable (cabinets `Apr2005_d3dx9_25_x86.cab`, `…_x64.cab`, etc. ; `d3dx9_43` n'y est pas) dans `~/.local/share/splitdeck/directplay/feb2010-d3dx9/{x86,x64}`, au premier besoin de chaque version. Pour chaque joueur, la version 32 bits est copiée dans `syswow64` (`system32` pour un préfixe 32 bits) et la version 64 bits dans `system32` d'un préfixe 64 bits, sans entrée de registre : le préfixe d'un joueur sert à tous ses jeux, c'est la session de ce jeu qui ajoute `d3dx9_NN=n,b` à son `WINEDLLOVERRIDES` (une valeur du handler pour cette bibliothèque reste prioritaire). La D3DX9 de Wine ne compile pas les shaders HLSL texte (Age of Empires III : scènes 3D noires avec DXVK comme avec WineD3D). Le réglage automatique ajoute la clé quand l'exécutable nomme `d3dx9_NN.dll` ou qu'une bibliothèque voisine l'importe, et que le jeu ne la livre ni à côté de l'exécutable ni à sa racine. À la différence de la variante `@d3dx`, qui lance le DXSETUP.exe livré avec le jeu, rien n'est demandé au jeu.
- **Juin 2010** (24/12/2026) : `d3dx9_43` et `d3dcompiler_43` viennent du redistribuable DirectX de juin 2010 (`directx_Jun2010_redist.exe`, 100 Mo, lien Microsoft puis sa copie archivée), téléchargé seulement quand un jeu les demande. Microsoft a resigné ce fichier : les deux copies connues sont acceptées, et ce sont les empreintes de leurs cabinets (`Jun2010_d3dx9_43_x86.cab`, `Jun2010_D3DCompiler_43_x86.cab` et leurs versions x64) qui sont vérifiées. Même traitement que D3DX9 : copie dans le préfixe de chaque joueur, `NOM=n,b` dans le `WINEDLLOVERRIDES` du seul jeu concerné. Le `d3dcompiler_43` de Wine ne compile pas les effets de SlimDX (Force of Nature : « E5017 … Unsupported assignment type for state VertexShader », puis `E_NOTIMPL`).
- **Refus** : « splitdeck_prefix_components : liste parmi directplay, d3dx9_24 à d3dx9_42, d3dx9_43, d3dcompiler_43 attendue » ; « splitdeck_prefix_components réservé aux jeux Windows avec des préfixes privés » (jeu Linux, client Steam partagé ou mode natif). À la préparation : « Composants Microsoft (DirectPlay, D3DX9) : 7z ou cabextract est nécessaire pour extraire le redistribuable DirectX (paquet p7zip ou cabextract) » ; « Installation de DirectPlay impossible : … » ou « Installation de D3DX9 impossible : … » (téléchargement, empreinte, extraction).
- **Exemple** : aucun handler fourni ne l'utilise encore. Stronghold Crusader HD, GTA 2 ou System Shock 2 : `"splitdeck_prefix_components": ["directplay"]`, avec `"splitdeck_directplay_exit": true`. Age of Empires III : `"splitdeck_prefix_components": ["d3dx9_25"]`.

#### `splitdeck_registry`

- **Type** : liste (32 au plus) d'objets `{"key": clé, "name": nom, "value": texte ou entier}` · **Défaut** : `[]`
- **Effet** : valeurs de registre que l'installateur du jeu aurait écrites, posées une fois dans le préfixe de chaque joueur avant le jeu (`registry.reg_text`, `runner.write_registry`) : fichier `.reg` (UTF-16) écrit dans `drive_c/windows/temp`, importé par `regedit /S` du même Proton et du même bac à sable, après création du préfixe si besoin. `key` commence par `HKEY_LOCAL_MACHINE\Software\` ou `HKEY_CURRENT_USER\Software\` (`HKLM`, `HKCU` acceptés) ; `name` vide = valeur par défaut ; texte = `REG_SZ`, entier = `REG_DWORD`. `$GAMEDIR` dans un texte devient le chemin Windows du dossier du jeu (`Z:\…`). Dans un préfixe 64 bits, une valeur sous `HKLM\Software\X` est écrite aussi sous `HKLM\Software\Wow6432Node\X` : un jeu 32 bits lit cette vue-là (`HKCU\Software` est commun aux deux vues). Le préfixe est marqué par l'empreinte du fichier (`registry.marker_name`, dans `pfx`) : liste modifiée, autre dossier du jeu ou préfixe recréé, les valeurs sont réécrites. Un échec est journalisé et le jeu démarre quand même. Le réglage automatique ne l'ajoute pas ; il reconnaît « Game isn't properly installed » (signature `registry`).
- **Refus** : « splitdeck_registry : liste de 32 valeurs au plus attendue » ; « … seules les racines HKEY_LOCAL_MACHINE et HKEY_CURRENT_USER sont acceptées » ; « … clé sous Software\ attendue » ; « … clé réservée à Wine ou à Windows » (`Software\Wine`, `Microsoft`, `Classes`, `Policies`, `Valve`, `Clients`, `RegisteredApplications`) ; « … valeur en double » ; « splitdeck_registry réservé aux jeux Windows avec des préfixes privés ».
- **Exemple** : `earth-2160-lan` (Earth 2160 GOG) : `"splitdeck_registry": [{"key": "HKEY_LOCAL_MACHINE\\Software\\Reality Pump\\Earth2160\\FileSystem", "name": "DataPath", "value": "$GAMEDIR"}]`.

#### `splitdeck_first_run_args`

- **Type** : texte · **Défaut** : vide
- **Effet** : une première exécution du jeu par profil, avec ces arguments à la place de `args`, avant le vrai lancement (`plan.build`, `runner.first_run`). Délai 90 s. Seul un code 0 marque le profil comme prêt. **Un échec arrête la session** : « Initialisation du joueur N échouée ».
- **Exemple** (`supertuxkart`) : `"splitdeck_first_run_args": "--init-user --windowed --screensize=$RESOLUTION"`

#### `pause_between_starts`

- **Type** : nombre (décimales acceptées) · **Défaut** : `0.5` · **Bornes** : ramené entre 0 et 120 s
- **Effet** : attente entre le départ d'un joueur et celui du suivant, jamais après le dernier (`runner.inner`). La valeur 0 se comporte comme 0,5 (`float(plan.get('pause') or 0.5)`). D'autres attentes s'y ajoutent sans réglage :
  - avant chaque joueur, jusqu'à 60 s que 3 Gio de mémoire soient libres (`runner.wait_for_memory`) ;
  - après un préfixe Proton neuf, jusqu'à 180 s que `system.reg` apparaisse (`runner.inner`).
- **Refus** : « pause_between_starts : nombre attendu » ou « nombre invalide ».
- **Exemple** (`repo-network`) : `"pause_between_starts": 12` ; (`insurgency-coop`) : `60`, le temps que l'hôte charge sa carte.

### Rendu et cadence

#### Choix des joueurs : « Image »

Sous l'étape « 2 · Joueurs et disposition », le repli **Image** affiche sur une ligne le choix en cours et permet de le changer, pour tous les jeux (réglage général) ou pour le jeu choisi (« Comme le réglage général » par défaut). Le choix est gardé dans `image-settings.json`, dans le dossier de données de SplitDeck (`py_modules/splitdeck/image.py`).

- **Résolution du jeu** : « Selon le jeu » (défaut : `splitdeck_render_size` s'il existe, sinon la case sous `splitdeck_render_max`), « Taille de la case — le plus léger », « 720 p minimum », « 1080 p minimum — le plus lourd ». À 720 ou 1080, la hauteur vaut au moins cette valeur et la largeur suit la forme de la case, ramenée entre 4:3 et 16:9 : une case 1280×400 rend en 1280×720 à 720 p, une case 1920×540 en 1920×1080 à 1080 p. 720 p ne dépasse jamais la taille de l'écran ; 1080 p peut la dépasser. `splitdeck_min_height` reste un minimum dans tous les cas ; `splitdeck_render_size` et `splitdeck_render_max` ne s'appliquent qu'avec « Selon le jeu ».
- **Affichage dans la case** : « Selon le jeu » (défaut : `splitdeck_gamescope_stretch` du profil), « Garder les proportions » (`-S fit`, bandes noires), « Étirer pour remplir » (`--force-composition -S stretch`), « Remplir et rogner » (`--force-composition -S fill`, proposé seulement si l'aide de gamescope le liste ; sinon les proportions sont gardées).
- Le journal de session indique, pour chaque joueur, la résolution rendue, la case et le choix appliqué. Plus la résolution est haute, plus le jeu demande de puissance ; deux jeux à la fois doublent la charge.

#### `splitdeck_render_size`

- **Type** : `[largeur, hauteur]`, entiers, largeur 320–3840, hauteur 200–2160 · **Défaut** : absent
- **Effet** : résolution fixe de rendu du jeu ; gamescope la met à l'échelle dans la case du joueur (`gamescope -w/-h`). `$WIDTH`, `$HEIGHT` et `$RESOLUTION` valent cette taille. Prioritaire sur `splitdeck_min_height` (`plan.build`).
- **Refus** : « Résolution de rendu invalide : [largeur, hauteur] attendue ».
- **Exemple** (`hammerting-network`) : `"splitdeck_render_size": [1280, 800]` (valeur la plus courante) ; `[960, 600]` pour les jeux lourds (`lens-island-network`).

#### `splitdeck_render_max`

- **Type** : `[largeur, hauteur]`, entiers, largeur 320–7680, hauteur 200–4320 · **Défaut** : absent
- **Effet** : plafond de rendu. Le jeu rend à la taille de sa case (`layouts.render_size`), réduite en gardant ses proportions si elle dépasse ce plafond (`layouts.fit_within`). Sans effet avec `splitdeck_render_size`, qui reste prioritaire.
- **Refus** : « Résolution de rendu maximale invalide : [largeur, hauteur] attendue ».
- **Exemple** (réglage automatique, depuis 0.3.316) : `"splitdeck_render_max": [1920, 1080]`. En « Haut / bas » sur un écran 1920×1080, chaque joueur rend en 1920×540. Un réglage automatique enregistré avant 0.3.316 avec `[1280, 800]` fixe est lu de la même façon ; son `[960, 600]` (mémoire) reste fixe.

#### `splitdeck_gamescope_stretch`

Booléen, `false` par défaut. Activer cette option ajoute `--force-composition -S stretch` à la commande Gamescope de chaque joueur. Le rendu remplit sa case sur les deux axes. Quand les rapports largeur/hauteur diffèrent, l'image change de proportions. Le profil de Bulletstorm l'utilise pour garder le HUD entier dans les deux cases horizontales.

#### `splitdeck_min_height`

- **Type** : entier · **Défaut** : `0` · **Bornes** : ramené entre 0 et 2160
- **Effet** : hauteur de rendu minimale. Si la case est plus basse, le rendu est agrandi en gardant ses proportions puis réduit par gamescope (`layouts.render_size`). Le minimum réel est toujours 360 (`layouts.MIN_HEIGHT`) : une valeur plus petite ne change rien. Ignoré avec `splitdeck_render_size`.
- **Exemple** (`supertuxkart`) : `"splitdeck_min_height": 480` ; `720` dans plusieurs handlers fournis.

#### `splitdeck_fps_limit`

- **Type** : entier de 15 à 240 · **Défaut** : absent
- **Effet** : `-r N --framerate-limit N` dans la commande gamescope du joueur (`plan.build`). Pour un jeu Windows, `fps_limit.py` ajoute aussi `dxvk.maxFrameRate`, `dxgi.maxFrameRate` et `d3d9.maxFrameRate` à `DXVK_CONFIG` ; sans effet hors DXVK. S'applique à la première exécution, pas au serveur.
- **Refus** : « Limite FPS invalide : entier entre 15 et 240 attendu ».
- **Exemple** (`repo-network`) : `"splitdeck_fps_limit": 30` (valeur la plus courante).

### Manettes

Chaque joueur ne voit que sa manette : `/dev/input` est vidé dans son bac à sable, puis seuls ses nœuds `event` et `js` y sont remis ; les nœuds `hidraw` des autres pointent sur `/dev/null` (`plan._bwrap`).

**Jeux qui ne lisent que la première manette.** Dans chaque instance, la manette du joueur est la seule visible : c'est donc la première, pour XInput (emplacement 0 sous Proton), SDL (index 0), DirectInput et `/dev/input/js0`. Un tel jeu n'a besoin d'aucun réglage. Le clavier et la souris ne viennent pas de `/dev/input` mais du serveur X propre à l'instance (Xwayland de son gamescope). Exception : avec le client Steam partagé (`splitdeck_share_steam_client`), Steam Input peut présenter ses propres manettes virtuelles (voir `SDL_GAMECONTROLLER_ALLOW_STEAM_VIRTUAL_GAMEPAD` dans `plan.build`).

**Focus.** Le KWin imbriqué donne le focus clavier à la fenêtre sous le pointeur réel (`FocusFollowsMouse`). La manette et sa conversion ne passent pas par ce focus : chaque jeu lit sa manette même quand une autre case a le focus, et la conversion écrit dans le serveur X de son seul joueur. Certains jeux (Unity, DirectInput en mode premier plan) ignorent pourtant leurs entrées quand leur fenêtre Windows perd l'activation ; un clic dans la case (A ou RT avec une conversion) la leur rend. Constaté pendant la campagne, cause exacte non isolée.

#### `splitdeck_input_map`

- **Type** : nom d'un profil de conversion · **Défaut** : vide
- **Effet** : `input_mapper.py` lit la manette du joueur et envoie touches et clics au seul serveur X de son instance, par XTest. Aucun clavier virtuel global. Nécessite libX11 et libXtst. Une manette perdue ne ferme pas le jeu : ses touches sont relâchées, et la même manette est reprise à son retour (même identité ; sinon même numéro de série, ou, sans numéro, même modèle apparu depuis la coupure). Des événements perdus par le noyau (`SYN_DROPPED`) font relire l'état complet de la manette. Le pointeur se déplace uniquement par mouvements relatifs (`XTestFakeRelativeMotionEvent`), ceux que suivent les jeux DirectInput (curseur de Far Cry 2). Pendant une session, chaque touche et chaque bouton restent enfoncés au moins 0,1 s (`input_mapper.MIN_HOLD`) : un jeu qui lit l'état du clavier et de la souris une fois par image ne manque pas un appui bref. Une souris virtuelle uinput n'est pas utilisée : le compositeur de session la verrait, et elle déplacerait le pointeur de tous les joueurs. Comportement commun (`input_mapper.Mapping`) :
  - stick gauche : WASD (pointeur rapide pour les profils de pointage : `torchlight2`, `buckshot`, `liarsbar`, `openra`, `lix`, `opendungeons`, `boswars`, `freeciv`) ;
  - stick droit : pointeur ;
  - RT : clic gauche ; LT : clic droit ;
  - croix : emplacements 1 à 4 (sauf variantes) ;
  - boutons : table du profil. Codes : 304 A, 305 B, 307 X, 308 Y, 310 LB, 311 RB, 314 Back, 315 Start, 317 L3, 318 R3.

  Quelques profils s'en écartent (`waw`, `murky`, `daledawson`, `lockdown`, `fastfood`, `buckshot`, `liarsbar`) : lire `Mapping.desired` et `Mapping.motion`.
- **Profils disponibles** (49, `input_mapper.PROFILES`) : `apico`, `atlyss`, `avorion`, `besiege`, `boswars`, `buckshot`, `carriercommand`, `cosmoteer`, `cuffbust`, `daledawson`, `demonologist`, `digordie`, `doorkickers2`, `escapesim`, `fastfood`, `freeciv`, `freedm`, `fromthedepths`, `frozenheim`, `generic`, `ghostexile`, `godsworn`, `hammerting`, `hypersomnia`, `insilence`, `keplerth`, `killingfloor`, `labyrinthine`, `liarsbar`, `lix`, `lockdown`, `longdrive`, `memoirs`, `muck`, `murky`, `necesse`, `openarena`, `opendungeons`, `openra`, `opensoldat`, `openspades`, `outofore`, `pulsar`, `saleblazers`, `starbound`, `stormworks`, `torchlight2`, `unvanquished`, `waw`.
- **Refus** : « Conversion manette inconnue » ; « Conversion manette incompatible avec le mode natif ».
- **Exemple** (`hammerting-network`) : `"splitdeck_input_map": "hammerting"`. Le profil `muck` (A Espace, B Ctrl, X E, Y Tab, LB Maj, RB Q, Back Tab, Start Échap) sert de base générique à une vingtaine de handlers.
- **Ajouter un profil** : il faut modifier `PROFILES` dans `input_mapper.py`. Un handler personnel ne peut pas en définir un.
- **Détail des profils** et handlers qui les utilisent : `PROFILES` dans `py_modules/splitdeck/input_mapper.py`.

#### `splitdeck_input_map_only`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : le jeu ne voit plus aucune manette (`/dev/input` vide, `hidraw` masqués) ; seule la conversion lit la manette (`plan._bwrap`, `hide_controller`). Évite qu'un jeu reçoive à la fois la manette et sa traduction.
- **Refus** : « splitdeck_input_map_only nécessite une conversion manette et un booléen ».
- **Exemple** (`out-of-ore-network`) : `"splitdeck_input_map_only": true`

#### `splitdeck_text_entry`

- **Type** : booléen · **Défaut** : `true`
- **Effet** : mode de saisie de texte à la manette (`pad_text_entry.py`), pour taper un code de salon, une adresse ou un nom sans clavier : dans une session, le clavier de Steam n'atteint pas les écrans imbriqués. Disponible pour chaque joueur, que le jeu lise la manette lui-même ou par une conversion (`splitdeck_input_map`). Commandes :
  - **maintenir Select (Back, View) et appuyer sur Y** : entrer dans le mode ; la même combinaison en sort sans Entrée ;
  - croix haut/bas : le caractère en cours change dans son groupe, en boucle (chiffres, A–Z, a–z, puis `. - _ : / @` et espace) ; il s'affiche dans le champ du jeu (Retour arrière puis le nouveau caractère). Une nouvelle position repart du caractère précédent ; haut et bas restent dans le groupe, pour qu'un champ numérique ne reçoive jamais de lettre ;
  - LB/RB : groupe précédent/suivant ; croix droite ou A : garder le caractère et passer au suivant ; croix gauche ou B : effacer (le caractère en cours, sinon le précédent) ;
  - X : Tab (champ suivant), Y : Maj+Tab (champ précédent), pour quitter un champ sans souris ;
  - Start : Entrée, et le mode se termine ;
  - deux minutes sans appui ferment le mode.

  Pendant le mode, SplitDeck prend la manette du joueur en exclusivité (`EVIOCGRAB`) : ni le jeu ni la conversion ne voient la croix et les boutons. L'exclusivité n'est prise qu'une fois les boutons relâchés, croix et sticks au repos, et rendue de la même façon : aucun bouton ne reste enfoncé dans le jeu. Avec une conversion manette (`splitdeck_input_map`) dont Select a une touche, cette touche est différée tant que Select est tenu : envoyée au relâchement de Select seul (tenue au moins 0,1 s), ou aussitôt qu'un autre bouton est pressé avec Select (Select modificateur) ; Select + Y n'envoie ni la touche de Select ni celle de Y, donc rien n'est tapé dans le champ ni le focus déplacé. Sans conversion (manette lue par le jeu lui-même), les premiers appuis de la combinaison (Select, Y) atteignent encore le jeu : rien ne peut retenir un évènement déjà transmis ; un jeu qui lit sa manette par `hidraw` n'est pas retenu par l'exclusivité (le journal le dit quand elle n'a pas pu être prise). Les touches sont tapées par xdotool dans l'écran X du seul joueur (Xwayland de son gamescope). Une manette perdue ferme le mode et elle est reprise à son retour ; la fin de la session ou du jeu rend la manette. Journal de session : `saisie de texte du joueur N : activée (:écran)`, `… : désactivée`, `… : validée (Entrée) et désactivée`, `… : désactivée après 2 min sans appui`, `… : manette perdue, mode fermé` ; le texte tapé n'y figure jamais. Sans xdotool : une ligne « saisie de texte à la manette indisponible (xdotool absent) ». Jamais actif en mode natif (`splitdeck_native_split`), ni avec la conversion `waw`, dont Back tape une ligne de console.
- **Refus** : « splitdeck_text_entry doit être un booléen ».
- **Exemple** : `"splitdeck_text_entry": false` pour un jeu où Select + Y gêne.

#### `splitdeck_needs_mouse`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : le jeu demande une vraie souris (menus, création de personnage). La page l'écrit sur la fiche du jeu, avant « Lancer » : « souris nécessaire » au lieu de « à la manette ». Le jeu n'est alors pas « Prêt à deux » (`ready_for_two`), mais reste « Essayé à deux sur cette console » (`tried_for_two`).
- **Refus** : « splitdeck_needs_mouse doit être un booléen ».
- **Exemple** (`veloren-network`) : `"splitdeck_needs_mouse": true`

#### `splitdeck_look_recenter`

- **Type** : booléen · **Défaut** : `true`
- **Effet** : avec une conversion manette (`splitdeck_input_map`), le pointeur que pousse le stick est ramené au centre de l'écran du joueur quand il bute contre un bord en vue à la souris (`input_mapper.Recenter`). Certains jeux Wine/Proton ne recentrent pas le pointeur dans l'écran imbriqué : il reste collé au bord, où le mouvement relatif est bloqué, et la vue cesse de tourner (The Anomaly Project, Hospital 666). Le retour au centre se fait par `XWarpPointer`, sans mouvement de périphérique : la caméra ne saute pas.
  - seulement quand le stick pousse vers le bord touché (8 pixels de marge) et sur l'écran X du seul joueur ;
  - seulement quand le curseur est caché (image de curseur XFixes vide ou transparente, lue au plus toutes les 0,25 s) : un curseur de menu visible n'est jamais déplacé ;
  - sans XFixes, seulement après 0,3 s de pointeur collé au bord alors que le stick pousse encore : un curseur de menu tenu contre un bord aussi longtemps revient alors au centre.
- **Refus** : « splitdeck_look_recenter doit être un booléen ».
- **Exemple** : `"splitdeck_look_recenter": false` pour un jeu dont la vue à la souris supporte mal un pointeur déplacé.

#### `ps_xinput`

- **Type** : booléen · **Défaut** : `true`
- **Effet** : jeu Windows seulement : `PROTON_SONY_HIDRAW_XINPUT=1`, une manette PlayStation lue par hidraw est vue comme une manette XInput (`plan.build`). Sans effet pour un jeu natif.
- **Refus** : « ps_xinput doit être un booléen ».
- **Exemple** : aucun handler fourni ne le change. `"ps_xinput": false` rend l'ancien comportement.

#### `sdl2_override`

- **Type** : `"No"`, `"Sys"` ou `"Srt"` · **Défaut** : `"No"`
- **Effet** : jeu natif seulement : `SDL_DYNAMIC_API` remplace la SDL2 du jeu par celle du système (`Sys`) ou du runtime Steam (`Srt`), pour un vieux jeu qui ignore l'isolement des manettes (`plan.sdl_library`).
- **Refus** : « sdl2_override : No, Srt ou Sys attendu » ; « SDL2 de remplacement introuvable (système) » ou « (runtime Steam) ».
- **Exemple** : aucun handler fourni ne l'utilise. `"sdl2_override": "Sys"`.

#### `splitdeck_native_split`

- **Type** : booléen (seul `true` active) · **Défaut** : `false`
- **Effet** : une seule instance plein écran qui reçoit toutes les manettes choisies, pour un jeu qui a déjà son écran partagé (`plan.build`). Profil du premier joueur.
- **Refus** : « Conversion manette incompatible avec le mode natif » ; « Jonction distante non qualifiée pour le mode natif » (avec `splitdeck_join`).
- **Exemple** (`broforce-linux`) : `"splitdeck_native_split": true`. Les nouveaux handlers visent les jeux **sans** écran partagé.

### Steam

Plusieurs recettes Steam existent ; le guide pas à pas aide à [choisir](#5-choisir-la-recette).

#### `use_goldberg`

- **Type** : booléen (toute valeur vraie l'active) · **Défaut** : `false`
- **Effet** : un émulateur Steam (gbe_fork, version épinglée) par joueur, avec son propre compte (`steamemu.player_setup`) :
  - variables `GseSavePath`, `GseAppPath`, `SteamAppUser`, `SteamAppId`, `SteamGameId`… ;
  - `steam-app/steam_appid.txt` dans le profil ;
  - `settings/configs.user.ini` d'un nouveau profil : nom du joueur, langue de Steam, identifiant Steam stable ;
  - `.steam/sdk64` et `.steam/sdk32` du `HOME` du joueur pointent sur l'émulateur (jeux natifs) ;
  - jeu Windows : `steamclient*.dll` de l'émulateur montés sur `Program Files (x86)/Steam` du préfixe.

  Les instances se trouvent sur le réseau local comme si chaque joueur avait son Steam. `LD_PRELOAD` est retiré.
- **Refus** (préparation) : « Émulateur Steam demandé sans identifiant Steam du jeu (steam_appid) » ; « Émulateur Steam non installé : « Installer l'émulateur Steam » dans SplitDeck ».
- **Exemple** (`repo-network`) : `"use_goldberg": true` (plus de la moitié des handlers fournis).

#### `splitdeck_steam_api_paths`

- **Type** : liste de 8 chemins distincts au plus · **Défaut** : `[]`
- **Effet** : monte en lecture seule, pour la session, l'API Steam de l'émulateur sur chaque fichier cité (`steam_api.mounts`) :
  - `steam_api64.dll` ← `api64/steam_api64.dll` ;
  - `steam_api.dll` ← `api32/steam_api.dll` ;
  - `libsteam_api.so` ← version 32 ou 64 bits selon l'en-tête ELF du fichier du jeu.

  Le fichier du jeu n'est jamais modifié. C'est la recette « API isolée ».
- **Refus** :
  - « API Steam : liste de huit chemins maximum attendue » ; « … chemins distincts attendus » ;
  - « Chemin de substitution de fichier invalide » (absolu, `..`, `\`, `:`) ;
  - « API Steam : steam_api.dll, steam_api64.dll ou libsteam_api.so attendu » ;
  - « API Steam Linux réservée aux jeux natifs » ; « API Steam Windows réservée aux jeux Windows » ;
  - « API Steam : nécessite des instances Windows isolées, sans substitutions concurrentes » (sans `use_goldberg`, ou avec `splitdeck_share_steam_client`, `splitdeck_native_split`, `splitdeck_profile_workdir` ou un `game_null_paths` non vide) ;
  - « API Steam : conflit avec une substitution de fichier » ; « … conflit avec un dossier de sauvegarde isolé » ;
  - à la préparation : « API Steam absente du jeu : <chemin> » ; « API Steam absente : compléter l'installation de l'émulateur dans SplitDeck » ; « API Steam : lien symbolique interdit ».
- **Exemple** (`out-of-ore-network`) : `["Engine/Binaries/ThirdParty/Steamworks/Steamv151/Win64/steam_api64.dll"]` ; (`slay-the-spire-2-network`) : `["data_sts2_linuxbsd_x86_64/libsteam_api.so"]` ; (`the-forest-network`) : deux chemins.

#### `splitdeck_steam_interfaces_source`

- **Type** : chemin relatif · **Défaut** : vide
- **Effet** : bibliothèque **d'origine** du jeu, lue pour en extraire les versions d'interface Steam (`steamemu.interfaces`). Elles sont écrites dans `steam-app/steam_settings/steam_interfaces.txt` de chaque profil, et du serveur s'il utilise `$STEAM_EMULATOR` (`plan.build`). Sans cette clé, la source est le premier chemin de `splitdeck_steam_api_paths`, lu dans le dossier du jeu, donc avant montage. Indispensable quand ce fichier est un chargeur sans métadonnées (celui d'un correctif réseau). La source peut aussi être une liste de l'émulateur de l'édition ou l'exécutable du jeu : seuls les noms d'interface en sont lus. Les noms `SteamNetworkingUtils`, `SteamNetworkingSockets` et `SteamNetworkingMessages` ne sont pas écrits : gbe_fork lit la liste par sous-chaîne et en aurait fait la version de l'ancien accesseur `SteamNetworking()` (« INTERFACE=SteamNetworkingUtils003 CALLER FN=Steam_Client::GetISteamNetworking() »). Une session sans liste retire celle qu'un autre jeu avait laissée dans le profil.
- **Refus** : « Source des interfaces Steam : chemin relatif attendu » ; « Source des interfaces Steam : API explicite requise » ; à la préparation : « Source des interfaces Steam absente ou supérieure à 32 Mio » ; « … lien symbolique interdit » ; « La source choisie ne contient aucune interface Steam reconnue ».
- **Exemples** :
  - (`hammerting-network`) `"steam_api64.cdx"` ;
  - (`out-of-ore-network`) `"…/Steamv151/Win64/steam_api64_o.dll"` ;
  - (`techtonica-network`) `"…/steam_api64.rne"` ;
  - (`from-the-depths-network`) `"…/steam_api64.org"` ;
  - (`carrier-command-2-network`) `"steam_api.of"` ;
  - (`the-forest-network`) `"steam_api64_of.dll"` ;
  - (`repo-network`) le fichier même de l'API, quand c'est l'original.

#### `splitdeck_steam_api_variant`

- **Type** : `"regular"` ou `"experimental"` · **Défaut** : `"regular"`
- **Effet** : `experimental` monte l'API expérimentale de l'émulateur (`experimental/api64`, `experimental/api32`), qui porte l'interface d'invitation (`steam_api._source`).
- **Refus** : « API Steam : variante regular ou experimental attendue » ; « API Steam expérimentale : chemins Windows explicites requis ».
- **Exemple** (`drive-beyond-horizons-network`) : `"splitdeck_steam_api_variant": "experimental"`

#### `splitdeck_steam_api_allow_missing`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : permet de monter une DLL Steam de l'émulateur installé lorsque le fichier Windows explicitement déclaré dans `splitdeck_steam_api_paths` manque. Le dossier parent doit exister. Le montage en lecture seule intervient dans la copie privée déjà montée pour ce joueur. L'installation du jeu ne reçoit aucun fichier.
- **Exige** : `splitdeck_game_overlay`, des chemins d'API Windows explicites et les autres conditions de `splitdeck_steam_api_paths`. Les liens symboliques sont refusés.
- **Exemple** : `allumeria-network` monte `Allumeria/steam_api64.dll` depuis l'API expérimentale épinglée.

#### `splitdeck_steam_input`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : monte en lecture seule le dossier `steam-input/` du handler sur `steam-app/steam_settings/controller` dans le bac à sable de chaque joueur. L'émulateur active Steam Input lorsqu'il charge les jeux d'actions. Le profil garde ses fichiers d'origine et seuls les jeux qui activent l'option reçoivent ce montage.
- **Exige** : Windows, `use_goldberg`, manettes isolées et un dossier `steam-input/` contenant un à huit fichiers `.txt` distincts (8 Kio par fichier, aucun lien symbolique). Chaque fichier est nommé d'après un jeu d'actions reconnu par le jeu, selon le format de l'émulateur.
- **Exemple** : `allumeria-network` fournit `InGameControls.txt` et `MenuControls.txt`.

#### `splitdeck_steam_allow_internet`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : copie le `configs.main.ini` du joueur avec `[main::connectivity] disable_lan_only=1` dans `steam-runtime/<appid>/`, et la monte en lecture seule à sa place (`steamemu.prepare_connectivity`). L'émulateur cesse de filtrer les connexions hors réseau local : le jeu peut joindre ses services (Photon, réglages en ligne). Le fichier original n'est pas modifié.
- **Refus** : « splitdeck_steam_allow_internet doit être un booléen » ; « Accès réseau étendu réservé à un jeu Windows avec émulateur Steam » ; à la préparation : « Configuration réseau INI invalide », « … illisible ou trop volumineuse » (64 Kio).
- **Exemple** (`content-warning-network`) : `"splitdeck_steam_allow_internet": true`

#### `splitdeck_steam_overlay`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : même mécanisme avec `configs.overlay.ini`, `[overlay::general] enable_experimental_overlay=1` (`steamemu.prepare_overlay`). Active l'overlay de l'émulateur, utile pour inviter un ami. Il s'affiche avec l'API expérimentale et avec le client Steam émulé (variante qui garde le chargeur du correctif réseau, avec Steam émulé) ; Maj+Tab l'ouvre.
- **Refus** : « splitdeck_steam_overlay doit être un booléen » ; « Overlay local réservé à un jeu Windows avec émulateur Steam ».
- **Exemple** (`repo-network`) : `"splitdeck_steam_overlay": true`

#### `splitdeck_steam_auto_accept_invite`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : écrit un `steam-app/steam_settings/auto_accept_invite.txt` vide chez chaque invité, jamais chez l'hôte ; l'émulateur de l'invité accepte alors seul les invitations. Le fichier est retiré quand la clé est absente (`plan.build`, `runner.prepare_files`). Pour les jeux qui ne se rejoignent que par invitation d'un ami.
- **Refus** : « splitdeck_steam_auto_accept_invite doit être un booléen » ; « Acceptation automatique des invitations réservée à un jeu avec émulateur Steam ».
- **Exemple** : aucun handler fourni ne l'utilise. `"splitdeck_steam_auto_accept_invite": true`.
- **Attention** : un autre appareil du réseau local qui ferait tourner le même émulateur pourrait aussi inviter les instances.

#### `splitdeck_steam_auto_send_invite`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : écrit un `steam-app/steam_settings/auto_send_invite.txt` vide chez l'hôte (joueur 1) seulement, jamais chez un invité ; le fichier est retiré quand la clé est absente (`plan.build`, `runner.prepare_files`). D'après le commentaire du code, l'émulateur de l'hôte envoie alors lui-même l'invitation de salon aux autres joueurs quand le jeu ouvre le dialogue d'invitation de Steam. Pour un jeu dont la seule jonction est une invitation par l'overlay. Se combine avec `splitdeck_steam_auto_accept_invite` côté invité.
- **Refus** : « splitdeck_steam_auto_send_invite doit être un booléen » ; « Envoi automatique des invitations réservé à un jeu avec émulateur Steam ».
- **Exemple** : clé ajoutée le 9 décembre 2026, aucun handler fourni ne l'utilise encore. `"splitdeck_steam_auto_send_invite": true`.
- **Attention** : l'émulateur n'envoie l'invitation que si le jeu lui passe un salon déjà créé. Un jeu qui crée son salon au moment du clic sur « Inviter » ne transmet encore aucun salon valide : rien ne part (cause probable chez Schedule I, 9 décembre 2026). Dans ce cas, utiliser `splitdeck_steam_join_lobby`.

#### `splitdeck_steam_join_lobby`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : le jeu de chaque invité attend que l'émulateur de l'hôte annonce un salon Steam, puis démarre avec `+connect_lobby <identifiant>` ajouté à la fin de sa ligne de commande (`lobby_join.py`, ajouté par `plan.build`). C'est l'argument que Steam passe à un jeu lancé par « Rejoindre la partie » ; la plupart des jeux à salon Steam le lisent au démarrage. Aucun overlay, aucune invitation. L'hôte (joueur 1) démarre normalement et crée son salon (« Héberger », « Inviter », « + »…) ; l'invité démarre ensuite directement dans ce salon.
- **Comment** : avant le jeu, dans le bac à sable de l'invité (son identité, ses réglages, son réseau), un client Steam émulé de courte durée charge `api64/libsteam_api.so` de la même version de l'émulateur. Il parcourt les joueurs découverts sur le réseau, comme l'outil `lobby_connect` de gbe_fork, et retient le salon de l'hôte (identifiant Steam lu dans son `configs.user.ini`) ou, à défaut, du premier joueur du même jeu dans un salon. Cette recherche tourne dans un processus séparé qui se termine avant le jeu. L'identifiant change à chaque partie : il est lu à chaque lancement, jamais enregistré.
- **Délai** : 900 s (`plan.LOBBY_WAIT`). Sans salon annoncé dans ce délai, le jeu de l'invité démarre sans l'argument. Pendant l'attente, la case de l'invité reste noire ; son journal indique « attente du salon Steam de l'hôte », puis l'identifiant retenu.
- **Limites** : le jeu doit lire `+connect_lobby` sur sa ligne de commande ; un jeu qui ne le demande qu'à `GetLaunchCommandLine` ne le reçoit pas, car l'émulateur y répond vide. Le premier lancement (`splitdeck_first_run_args`) et les installations du préfixe n'attendent pas. Pas pour les invités d'une autre console (DeckLink), ni en mode natif.
- **Refus** : « splitdeck_steam_join_lobby doit être un booléen » ; « Jonction au salon Steam de l’hôte réservée à un jeu avec émulateur Steam » ; « Jonction au salon Steam de l’hôte incompatible avec le mode natif » ; « Jonction au salon Steam de l’hôte : réinstaller l’émulateur Steam dans SplitDeck » (bibliothèque Linux absente).
- **Exemple** : clé ajoutée le 9 décembre 2026, aucun handler fourni ne l'utilise encore. Posée par le réglage automatique avec le suffixe `@lobby`. `"splitdeck_steam_join_lobby": true`.

#### `splitdeck_steam_lobby_invite`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : pour un jeu qui ne rejoint un ami que par la liste d'amis Steam (« Rejoindre » sur un ami). Le jeu de chaque invité attend le salon Steam de l'hôte, comme avec `splitdeck_steam_join_lobby`, puis démarre **sans** `+connect_lobby`. Une fois ce jeu lancé, SplitDeck remet à l'émulateur de l'invité l'invitation de l'hôte à ce salon, celle qu'envoie le bouton « Invite » de l'overlay de gbe_fork. L'émulateur de l'invité produit alors `GameLobbyJoinRequested_t`, le rappel que Steam envoie quand on clique « Rejoindre » sur un ami. `auto_accept_invite.txt` est aussi écrit chez chaque invité : avec l'overlay de gbe_fork actif, l'invitation attendrait sinon un clic sur « Join ».
- **Comment** : une aide détachée, lancée par `lobby_join.py` avant le jeu, attend que l'émulateur du jeu de l'invité ouvre sa prise UDP. Elle ne retient que les ports 47584 à 48583 tenus par un processus de ce jeu, pas ceux d'un autre joueur sur le même réseau. Elle y envoie ensuite, depuis `127.0.0.1`, le message réseau de gbe_fork `Common_Message { source_id: hôte, friend_messages: { LOBBY_INVITE, lobby_id } }`. D'après la source de gbe_fork (release-2026_09_27), `Networking::Run` passe aux rappels tout datagramme UDP portant un `source_id`, sans connexion préalable. `Steam_Friends::Callback` produit `GameLobbyJoinRequested_t` si l'expéditeur est un joueur déjà découvert et si l'overlay est inactif ou que l'invitation est acceptée d'office. Aucun client Steam émulé n'est lancé pour cela : ni joueur fantôme dans la liste d'amis, ni membre fantôme dans le salon. L'invitation est signée du joueur qui possède le salon, trouvé par la recherche.
- **Envoi** : un seul, 15 s après l'ouverture de la prise (`lobby_join.INVITE_AFTER`). gbe_fork ignore une invitation reçue avant que l'invité ait découvert l'hôte, et le jeu perd un rappel qu'il n'écoute pas encore. Un jeu déjà entré dans le salon prend un second envoi pour une nouvelle demande de jonction : Burglin' Gnomes, entré au premier envoi, coupait alors sa connexion à chaque envoi suivant (« Error starting client »). L'aide s'arrête avec le jeu, ou après 600 s sans émulateur. Le journal de l'invité indique chaque envoi (« invitation au salon Steam … remise à l'émulateur de l'invité »).
- **Limites** : un jeu qui n'écoute pas encore le rappel 15 s après le démarrage de son émulateur ne reçoit pas l'invitation. Seul `GameLobbyJoinRequested_t` est produit : un jeu qui ne rejoint que par `GameRichPresenceJoinRequested_t` (chaîne `connect` de la présence de l'hôte) n'est pas couvert. Comme pour `splitdeck_steam_join_lobby` : pas pour les invités d'une autre console (DeckLink), ni en mode natif.
- **Avec `splitdeck_steam_join_lobby`** : les deux à la fois, `+connect_lobby` au démarrage puis l'invitation.
- **Refus** : « splitdeck_steam_lobby_invite doit être un booléen » ; « Invitation au salon Steam de l’hôte réservée à un jeu avec émulateur Steam » ; « Invitation au salon Steam de l’hôte incompatible avec le mode natif » ; « Jonction au salon Steam de l’hôte : réinstaller l’émulateur Steam dans SplitDeck » (bibliothèque Linux absente).
- **Exemple** : clé ajoutée le 12 décembre 2026 pour Burglin' Gnomes, aucun handler fourni ne l'utilise encore. Posée par le réglage automatique avec le suffixe `@friend`. `"splitdeck_steam_lobby_invite": true`.

#### `splitdeck_proton_defaults_readonly`

- **Type** : liste de noms de `splitdeck_proton_defaults` · **Défaut** : `[]`
- **Effet** : ces fichiers sont réécrits à chaque session puis laissés en lecture seule. Pour un jeu qui supprime au démarrage un réglage qu'il n'a pas écrit lui-même : Abiotic Factor 1.5.0 (Unreal 5) effaçait l'`Engine.ini` qui coupe le P2P d'EOS ; en lecture seule, le moteur le lit et le garde.
- **Réglage automatique** : posé par la variante `@ipnet`.
- **Refus** : « splitdeck_proton_defaults_readonly : noms de splitdeck_proton_defaults attendus ».

#### `splitdeck_playfab`

- **Type** : `true` ou `{"domains": ["…"], "title_data": {"Clé": "valeur"}, "cloudscript": {"Fonction": {…}}}` · **Défaut** : absent · **Requiert** : `splitdeck_isolated_network`
- **Effet** : un PlayFab local dans le réseau des joueurs. L'espace du routeur de la session prend l'adresse `x.x.x.4` et y sert un DNS (port 53) qui répond `*.playfabapi.com` et les domaines listés, et relaie tous les autres noms, puis HTTPS (port 443) avec une autorité de certification propre à la console. Cette autorité n'est approuvée que dans les bacs à sable des joueurs (bundle monté en lecture seule sur celui du système). Réponses : une connexion par joueur (identifiant stable dérivé de son nom), un jeton Photon, des données de joueur vides. `title_data` donne les données de titre renvoyées par `GetTitleData` (filtrées par les clés demandées) et dans `InfoResultPayload` : 64 clés au plus, de 100 caractères au plus, valeurs en texte de 8 Kio au plus (PlayFab les stocke en texte ; un JSON s’écrit donc en chaîne) ; absentes, les données de titre restent vides. Pour les jeux qui lisent une clé de titre sans vérifier sa présence (Storm Chasers 0.8.0 : `GAME_VERSION`, `INITIAL_INFO`, `XP_MULTIPLIER`, `LEVEL_UNLOCK_AWARDS`). Aucun service de l'éditeur n'est contacté ; les routes demandées sont notées dans `playfab.log` (chemin seulement). Pour les jeux dont la connexion PlayFab de l'éditeur bloque le multijoueur avec l'émulateur Steam : Shotgun Farmers (domaine renommé `playfacapi.com` par son édition), Raft, Aragami 2. À associer au serveur Photon local quand le jeu passe par Photon.
- **Scripts CloudScript** : `cloudscript` donne, par nom de fonction, l'objet rendu en `FunctionResult` à `ExecuteCloudScript` et `ExecuteFunction` (32 fonctions, 8 Kio chacune) ; sans lui, un objet vide. Dungeon Defenders: Going Rogue ne laisse un joueur en ligne qu'avec `CanUserLogIn` → `{"CanLogIn": true}` et `GenerateSaveTicket` → `{"Ticket": "…"}`.
- **Réglage automatique** : suffixe `@playfab` (avec `splitdeck_photon_server` si le jeu a Photon) ; domaines lus dans le code du jeu ; proposé après « playfacapi.com », « InvalidSteamTicket » ou « [PlayFab] - Authentication Failure » dans le journal du jeu.
- **Limites** : ni les salons PlayFab Multiplayer ni PlayFab Party (`PlayFabMultiplayerWin.dll`, `PartyWin.dll`). `openssl` est nécessaire sur la console.
- **Refus** : « splitdeck_playfab exige splitdeck_isolated_network (adresse et port 443 du réseau des joueurs) » ; « splitdeck_playfab : true ou {"domains": [...], "title_data": {...}, "cloudscript": {...}} attendu » ; « splitdeck_playfab : cloudscript attendu en objet de 32 fonctions au plus » ; « … nom de fonction cloudscript invalide (…) » ; « … résultat cloudscript attendu en objet de 8192 octets au plus (…) » ; « splitdeck_playfab : title_data attendu en objet de 64 clés au plus » ; « splitdeck_playfab : clé de title_data invalide (…) » ; « splitdeck_playfab : valeur de title_data attendue en texte de 8192 octets au plus (…) ».
- **Exemple** : `"splitdeck_isolated_network": true, "splitdeck_photon_server": true, "splitdeck_playfab": {"domains": ["playfacapi.com"]}` ; avec des données de titre : `"splitdeck_playfab": {"title_data": {"GAME_VERSION": "0.8.0", "XP_MULTIPLIER": "1"}}`.

#### `splitdeck_steam_lobby_invite_after`

- **Type** : entier, de 5 à 300 secondes · **Défaut** : absent (15 s, `lobby_join.INVITE_AFTER`) · **Requiert** : `splitdeck_steam_lobby_invite`
- **Effet** : moment de l'envoi unique de l'invitation, après l'ouverture de la prise de l'émulateur de l'invité. Pour un jeu dont l'introduction ou les écrans du premier lancement durent plus longtemps : Happy's Humble Burger Cult rejetait l'invitation de 15 s pendant sa cinématique (« at LobbyHandler.OnLobbyEnterSuccess », NullReferenceException).
- **Réglage automatique** : suffixe `@late` (60 s) ; proposé après cette signature dans le journal Unity de l'invité.
- **Refus** : « splitdeck_steam_lobby_invite_after : de 5 à 300 secondes, avec splitdeck_steam_lobby_invite ».

#### `splitdeck_steam_window`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : le jeu démarre par le `steam.exe` de Proton au lieu de `umu.exe` (`UMU_USE_STEAM=1`), avec `lsteamclient=d` ajouté à `WINEDLLOVERRIDES` s'il n'y est pas (`plan.build`). `steam.exe` garde dans le préfixe du joueur la fenêtre cachée « Steam » (classe `vguiPopupWindow`) que le vrai client possède, et écrit son propre numéro de processus dans `ActiveProcess`. `lsteamclient` reste coupé comme avec `umu.exe` : l'émulateur de chaque joueur reste son seul Steam, aucun compte réel n'est utilisé.
- **Pourquoi** : les anciens correctifs réseau 32 bits (leur propre DLL, `winmm.dll`, `StubDRM32.dll`, `dlllist.txt`, éditions 2019-2021) appellent `FindWindowA(NULL, "Steam")` au chargement et quittent sur « Steam is not launched. » si aucune fenêtre ne porte ce titre (Men of War: Assault Squad 2, 9 décembre 2026).
- **Refus** : « splitdeck_steam_window doit être un booléen » ; « Fenêtre Steam réservée à un jeu Windows avec émulateur Steam ».
- **Exemple** : posée par le réglage automatique sur les variantes qui gardent le chargeur (`api-loader`, `of-steamclient`). `"splitdeck_steam_window": true`.
- **Registre du préfixe** : comme `lsteamclient` reste coupé, rien ne réécrit `HKCU\Software\Valve\Steam\ActiveProcess`. Avant chaque session avec l'émulateur Steam (`use_goldberg`, jeu Windows), `SteamClientDll`, `SteamClientDll64` et les deux `SteamPath` du `user.reg` du joueur sont ramenés sur `C:\Program Files (x86)\Steam`, où sont montées les bibliothèques de l'émulateur (`steamemu.repair_registry`). Le chargeur du correctif réseau charge le client d'origine nommé là ; une valeur laissée par une autre édition donnait « Failed to load original steamclient. Error code: 126 » (How to Fish, 9 décembre 2026).

#### `splitdeck_steam_build_id`

- **Type** : entier de 1 à 2147483647 · **Défaut** : absent
- **Effet** : écrit un `branches.json` (branche `public`, ce build) dans `steam-runtime/<appid>/` et le monte en lecture seule sur `steam-app/steam_settings/branches.json` (`steamemu.prepare_build`). Pour un jeu qui vérifie son numéro de build Steam.
- **Refus** : « Build Steam invalide : entier positif 32 bits attendu » ; « Build Steam réservé à un jeu avec émulateur Steam ».
- **Exemple** (`dig-or-die-network`) : `"splitdeck_steam_build_id": 2933409`

#### `splitdeck_share_steam_client`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : monte en lecture seule le `~/.steam` réel de la console dans le profil de chaque joueur (`plan.build`). Le jeu retrouve le client Steam connecté. **Tous les joueurs ont alors le même compte Steam.** Avec GE-Proton11, `UMU_USE_STEAM=1` est imposé. Sans cette clé, les lanceurs Steam (`/usr/bin/steam`…) sont remplacés par `/dev/null` dans le bac à sable (`plan.steam_launcher_blocks`).
- **Refus** : « splitdeck_share_steam_client doit être un booléen » ; « Client Steam partagé incompatible avec use_goldberg » ; « Dossier du client Steam introuvable ».
- **Exemple** (`sledding-game-network`) : `"splitdeck_share_steam_client": true`

### Autres couches réseau : EOS et Photon

#### `splitdeck_eos_paths`

- **Type** : liste de 4 chemins distincts au plus, chacun nommé `EOSSDK-Win64-Shipping.dll` · **Défaut** : `[]`
- **Effet** : monte [EOS Reimagined](https://github.com/anishgoyal1108/EOS-Reimagined) (GPL-3.0) en lecture seule sur ces bibliothèques Epic du jeu (`eosr.mounts`). Ajoute `EOSSDK-Win64-Shipping=n` en tête de `WINEDLLOVERRIDES` et `EOSR_DISPLAY_NAME` = nom du profil (`eosr.environment`). Chaque joueur a son identité Epic, gardée dans son préfixe ; les copies se trouvent sur le réseau local, sans compte ni serveur Epic. La version épinglée est téléchargée au premier besoin et vérifiée par empreinte (`eosr.install`).
- **Refus** : « Émulateur EOS : liste de quatre chemins distincts maximum attendue » ; « Émulateur EOS : EOSSDK-Win64-Shipping.dll attendu » ; à la préparation : « Émulateur EOS réservé aux jeux Windows » ; « Émulateur EOS non installé » ; « Bibliothèque EOS absente du jeu : <chemin> ».
- **Exemple** (`hammerting-network`) : `["EOSSDK-Win64-Shipping.dll"]` ; (`shape-of-dreams-network`) : `["Shape of Dreams_Data/Plugins/x86_64/EOSSDK-Win64-Shipping.dll"]`.

#### `splitdeck_eosr_auto_join`

- **Type** : booléen ou objet `{log, host_log_pattern, guest_ready_pattern, timeout}`, toutes ses clés facultatives · **Défaut** : absent
- **Effet** : fait rejoindre automatiquement à chaque invité le salon EOS du joueur 1 (`eosr_control.py`), pour un jeu dont l’invité ne rejoint que par un code d’invitation tapé à la main ou par l’overlay Epic (Everwind). EOS Reimagined ouvre dans chaque jeu un service de contrôle local, sur 127.0.0.1 seulement, au premier port TCP libre de 55830 à 55839 (ligne `control_broker: listening on 127.0.0.1:NNNNN` du journal du jeu). Une fois tous les jeux lancés, un fil par invité, en arrière-plan :
  - trouve le port de chaque joueur : le port TCP où écoute son jeu, sinon la dernière ligne `control_broker` de son journal (`log`), sinon le nom renvoyé par `hello` (`EOSR_DISPLAY_NAME`) ;
  - attend, si elles sont données, les expressions `host_log_pattern` dans le journal du joueur 1 et `guest_ready_pattern` dans celui de l’invité ;
  - interroge l’invité (`hello`, `list`, `rooms`) jusqu’à ce qu’un salon (route 1) du joueur 1 apparaisse : celui dont le candidat a l’identifiant (PUID) du joueur 1, sinon celui qui porte son nom ;
  - envoie `join` avec ce salon ; le jeu de l’invité reçoit `JoinLobbyAccepted` comme pour une invitation acceptée. Une réponse « the game does not listen for joins », « the peer did not answer » ou « no room open to you at that peer » est retentée jusqu’à quatre fois.

  Une ligne de `session.log` donne le résultat : « jonction EOS automatique du joueur 2 : salon du joueur 1 rejoint (accepted, port 55831) », ou « … : échec (<raison>) », « … : salon du joueur 1 introuvable, rien envoyé », « … : port de contrôle EOS introuvable, rien envoyé ». Toutes les attentes s’arrêtent avec la session et après `timeout` secondes (600 par défaut, de 30 à 1800). Jusqu’à quatre joueurs : chaque invité rejoint le salon du joueur 1. Rien n’est envoyé pour une jonction depuis une autre console.
- **`log`** : journal du jeu, relatif au dossier de l’utilisateur Wine du joueur (`pfx/drive_c/users/steamuser` de son préfixe) ; exigé par `host_log_pattern` et `guest_ready_pattern`.
- **Refus** : « splitdeck_eosr_auto_join : booléen ou objet attendu » ; « splitdeck_eosr_auto_join : clé inconnue … » ; « splitdeck_eosr_auto_join : log, chemin relatif au dossier de l’utilisateur Wine attendu » ; « splitdeck_eosr_auto_join : … n’est pas une expression valide » ; « splitdeck_eosr_auto_join : host_log_pattern et guest_ready_pattern exigent log » ; « splitdeck_eosr_auto_join : timeout entre 30 et 1800 s » ; « splitdeck_eosr_auto_join exige splitdeck_eos_paths, sans réseau isolé ni mode natif ».
- **Exemple** (Everwind, variante `api+eosr`) : `"splitdeck_eosr_auto_join": {"log": "AppData/Local/Everwind/Saved/Logs/Skyverse.log", "guest_ready_pattern": "Login callback completed"}`

#### `splitdeck_photon_server`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : démarre un serveur Photon local, [Luxon Server](https://github.com/niansa/LuxonServer) (BSD-3-Clause), avec la session (`photon.py`) :
  - téléchargé au premier besoin, empreinte vérifiée ;
  - lancé à la place de `splitdeck_server`, dans le dossier `photon-server/` de la session, avec une configuration écrite pour elle (`photon.write_session_config`) : adresse annoncée aux joueurs, aucune limite d'empreinte des salles (`MaxRoomFootprintBytes: 0`, `MaxRoomFootprintComplexity: 0` ; par défaut, Luxon ferme une salle dont les évènements mis en cache et les propriétés dépassent 750 ko), bandeau de licence coupé dans `server.log` ;
  - chaque bac à sable reçoit un `/etc/hosts` qui envoie `ns.photonengine.io` et `ns.exitgames.com` vers 127.0.0.1, ou vers la passerelle `10.77.0.2` avec `splitdeck_isolated_network` (même fichier que `splitdeck_hosts`) ;
  - ports UDP 5055, 5056, 5058 et 27000 à 27002 (`photon.PORTS`).

  Le `/etc/hosts` de la console n'est pas touché.
- **Mode hors ligne forcé** : si l'édition garde Photon hors ligne par son propre INI (une édition de PEAK : `PEAK.ini`, `[Photon] OfflineMode`), le serveur ne reçoit qu'une connexion sans opération ; voir `splitdeck_ini_values`.
- **Couvre** : Photon Realtime et PUN. **Ne couvre pas** : Photon Fusion, Bolt et Quantum, ni Photon Chat (groupes, codes et jumelage de Sker Ritual). Tous sont signalés avant la session (`services.notices`) ; Photon Chat l'est comme une possibilité, car PUN 2 le livre même quand le jeu ne s'en sert pas.
- **Refus** : « splitdeck_photon_server doit être un booléen » ; « splitdeck_photon_server remplace le serveur de session : sans splitdeck_server ni splitdeck_host_args » ; « splitdeck_hosts : les noms de Photon reviennent au serveur Photon local » ; à la préparation : « Serveur Photon local non installé » ; « Serveur Photon local : jonction depuis une autre console pas encore prise en charge ».
- **Exemple** (`repo-network`, `house-flipper-2-network`, `roots-of-pacha-network`) : `"splitdeck_photon_server": true`

#### `splitdeck_isolated_network`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : chaque joueur a son propre réseau (`netiso.py`), pour les jeux qui écoutent sur un port fixe :
  - un espace de noms réseau par joueur, avec sa propre adresse sur un sous-réseau privé de la session (`10.77.0.11`, `.12`…) ;
  - les joueurs se joignent directement et reçoivent les diffusions des autres (listes de parties LAN, découverte de l'émulateur Steam, qui reçoit aussi les adresses des autres joueurs dans `custom_broadcasts.txt`) ;
  - Internet, la console et sa boucle locale passent par [slirp4netns](https://github.com/rootless-containers/slirp4netns) (GPL-2.0-or-later), téléchargé au premier besoin, empreinte vérifiée ; la boucle locale de la console est la passerelle `10.77.0.2`, le DNS `10.77.0.3` ;
  - avec `splitdeck_host_args` et `splitdeck_join`, `$SERVER` désigne l'adresse du joueur 1, et le port déclaré est aussi ouvert sur les adresses de la console (DeckLink, réseau local) ; un `splitdeck_server` sur 127.0.0.1 est joint par la passerelle ;
  - avec `splitdeck_photon_server` (accepté depuis le 9 décembre 2026), le serveur Photon local est joint et s'annonce sur la passerelle.

  Sans droits root : aucune interface ni règle de pare-feu sur la console ; tout disparaît avec la session.
- **Refus** : « splitdeck_isolated_network doit être un booléen » ; « splitdeck_isolated_network : sans mode natif ni splitdeck_local_hosts » ; à la préparation : « Réseau isolé par joueur : composant slirp4netns non installé » ; « Réseau isolé : aucun sous-réseau privé libre sur cette console » ; au lancement : « Réseau isolé par joueur indisponible : … ».
- **Exemple** : `"splitdeck_isolated_network": true`

#### `splitdeck_hosts`

- **Type** : objet `{nom d'hôte: cible}`, 32 noms au plus · **Défaut** : `{}`
- **Effet** : répond à ces noms dans le bac à sable de chaque joueur seulement, par un `/etc/hosts` en lecture seule (`hosts.py`) ; le jeu et le `/etc/hosts` de la console ne sont pas modifiés. Pour un serveur maître fermé (GameSpy, fermé en 2014 : SWAT 4, S.T.A.L.K.E.R., Empire Earth) ou un service de salons à remplacer. Cibles :
  - `"console"` : cette console, où tourne `splitdeck_server` (un serveur maître de remplacement, par exemple) : 127.0.0.1, ou la passerelle `10.77.0.2` avec `splitdeck_isolated_network` ;
  - `"host"` : le jeu du joueur 1, celui qui héberge : 127.0.0.1, ou l'adresse du joueur 1 avec `splitdeck_isolated_network` ;
  - une adresse IPv4 ou IPv6 : un service ailleurs (serveur maître communautaire, par exemple ; ses adresses changent, à vérifier avant d'écrire le handler).

  Un invité DeckLink envoie `console` et `host` vers la console de l'hôte. Les lignes de la console qui nomment l'un de ces noms sont retirées, les autres gardées. Les noms de Photon (`ns.photonengine.io`, `ns.exitgames.com`) sont écrits dans le même fichier par `splitdeck_photon_server`.
- **Refus** : « splitdeck_hosts : objet de 32 noms au plus attendu » ; « splitdeck_hosts : nom d'hôte invalide (…) » (au moins deux étiquettes, sans joker ni `localhost`) ; « splitdeck_hosts : « console », « host » ou une adresse IP attendus (…) » ; « splitdeck_hosts : nom en double (…) » ; « splitdeck_hosts : les noms de Photon reviennent au serveur Photon local ».
- **Exemple** : `{"swat4.master.gamespy.com": "console", "swat4.available.gamespy.com": "console"}` avec un `splitdeck_server` qui lance un serveur maître de remplacement.

### Serveur et jonction

#### `splitdeck_server`

- **Type** : texte (commande) · **Défaut** : vide
- **Effet** : commande lancée une fois avant les joueurs (`runner.inner`) :
  - dossier courant : le dossier du jeu ;
  - `HOME` et `XDG_*` dans `server-home` des données de SplitDeck (`runner.server_env`) ;
  - sortie dans `server.log` ;
  - variables : `$GAMEDIR`, `$HANDLERDIR`, `$SPLITDECKDIR`, `$INSTANCECOUNT`, `$STEAM_EMULATOR`, `$SERVERHOME`, `$PROTON`.

  Avec `splitdeck_join`, les joueurs partent quand le port écoute (20 s au plus) ; sinon après 1,5 s (`runner.wait_for_server`). Il n'est pas lancé quand les joueurs rejoignent un ami DeckLink. S'il cite `$STEAM_EMULATOR` et que le handler a `use_goldberg`, SplitDeck écrit `$SERVERHOME/steam-app/steam_appid.txt` et `steam_interfaces.txt`.
- **Exemple** (`killingfloor-network`) : `"/usr/bin/env -C $GAMEDIR/System LD_LIBRARY_PATH=$STEAM_EMULATOR/api32:. GseAppPath=$SERVERHOME/steam-app GseSavePath=$SERVERHOME/steam SteamAppId=1250 ./ucc-bin-real server KF-BioticsLab.rom?game=KFmod.KFGameType?VACSecured=false?MaxPlayers=6"` ; (`tinkertown-network`) : serveur Windows lancé par `$PROTON`.
- **Scripts du plugin** : `$SPLITDECKDIR/warsow_server.py` désigne un script du plugin, que le handler soit fourni ou copié dans `~/.local/share/splitdeck/handlers/`. L'ancienne forme `$HANDLERDIR/../../` ne fonctionne que depuis le dossier d'un handler fourni.

#### `splitdeck_join`

- **Type** : `{"protocol": "udp" | "tcp", "port": 1–65535}` · **Défaut** : absent
- **Effet** : port de la partie (`handlers._join`, `plan.build`) :
  - `$SERVER` vaut `127.0.0.1:<port>`, ou l'adresse d'un ami DeckLink ;
  - la session est annoncée à DeckLink comme rejoignable (`lan`) ;
  - une console amie retrouve le handler par `steam_appid` (ou `name`) et ce port (`decklink.match_handler`).
- **Refus** : « splitdeck_join invalide » ; « splitdeck_join exige $SERVER ou $SERVER_HOST et $SERVER_PORT dans les arguments ou les lignes de console de l’invité » (contrôlé dans `args` et dans les lignes `guest` de `splitdeck_console`) ; « Jonction distante non qualifiée pour le mode natif ».
- **Exemple** (`openarena`) : `"splitdeck_join": {"protocol": "udp", "port": 27961}` avec `+connect $SERVER` dans `args`.

#### `splitdeck_host_args`

- **Type** : texte · **Défaut** : vide
- **Effet** : le jeu du joueur 1 héberge avec ces arguments, et les autres joueurs rejoignent avec `args` (`plan.build`). Avec `splitdeck_join`, les variables de serveur indiquent où rejoindre et un invité DeckLink utilise `args` pour tous ses joueurs.
- Pour un jeu dont les arguments rejoignent une adresse locale fixe, renseigner `args` et omettre `splitdeck_join`. La session n'annonce pas de port rejoignable dans DeckLink.
- Avec `splitdeck_isolated_network`, `$SERVER_HOST` donne l'adresse privée du joueur 1 même sans `splitdeck_join`. Par exemple, Chasm utilise `--exec "connect $SERVER_HOST:6666"`. Cette partie reste locale à SplitDeck.
- **Refus** : `args` vide, `$SERVER` ou `$SERVER_PORT` sans `splitdeck_join`, `$SERVER_HOST` sans `splitdeck_join` ni réseau isolé. Incompatible avec `splitdeck_server`, `splitdeck_native_split`, `splitdeck_local_hosts` et `splitdeck_photon_server`.
- **Exemples** : `insurgency-coop` héberge avec `"-game insurgency … +sv_lan 1 +maxplayers 8 +map embassy_coop checkpoint"`. Pour Tinybox en local, `"splitdeck_host_args": "--debug_host"` et `"args": "--debug_join_local"` utilisent les réglages de nom propres à chaque profil.

#### `splitdeck_console`

- **Type** : `{"key": …, "window": …, "close": booléen, "click": [x, y], "host": {…}, "guest": {…}}` · **Défaut** : absent
- **Effet** : lignes tapées dans la console du jeu de chaque joueur, pour un jeu qui n’héberge, ne rejoint ou ne règle quelque chose (équipe, nom) que depuis sa console (`console_typer.py`). Les lignes du joueur 1 viennent de `host`, celles des autres de `guest`. SplitDeck attend qu’une fenêtre visible dont le nom contient `window` (insensible à la casse, vide : n’importe laquelle) existe dans l’affichage du joueur, attend `delay` secondes, ouvre la console avec `key`, tape chaque ligne puis Entrée, avec xdotool, dans cet affichage seulement :
  - `key` : `grave`, `asciitilde`, `F1`, `F2`, `Insert`, `Home` ou `twosuperior` ;
  - `commands` : une à quatre lignes imprimables de 200 caractères au plus, avec les variables du handler (`$PROFILE`, `$SERVER`, `$HOST_STEAMID`…) ;
  - `delay` : 0 à 600 s (60 par défaut) ;
  - `host.udp_port`, `host.retry` (5–300 s), `host.tries` (1–10) : l’hôte retape ses lignes jusqu’à ce que son jeu ouvre ce port UDP ; les invités ne commencent qu’ensuite ;
  - `close` : console qui reste ouverte après Entrée (moteurs Quake) : ouverte une fois pour toutes les lignes, refermée après ; sans `close`, elle est rouverte pour chaque ligne (console Unreal) ;
  - `click` : point de la fenêtre du jeu cliqué avant chaque ligne, pour une console dessinée comme une fenêtre dont le champ de saisie demande le focus.

  Sans xdotool, rien n’est tapé et le journal le dit ; les notes du handler gardent les lignes à taper à la main. Chaque ligne tapée est écrite dans le journal de session.
- **Refus** : « splitdeck_console : … » (touche inconnue, lignes vides ou non imprimables, délai, port, `click` invalide, ni `host` ni `guest`).
- **Exemples** : (`ground-branch-network`) l’hôte tape `open Arena?listen` jusqu’à ouvrir UDP 27015, l’invité `open steam.$HOST_STEAMID` ; (`half-life-network`) `name $PROFILE` avec `close` ; (`medal-of-honor-allied-assault-linux-network`) `join_team allies` et `primarydmweapon rifle` avec `close` et `"click": [512, 377]`.

#### `splitdeck_share_clipboard`

- **Type** : booléen · **Défaut** : `false` (depuis la 0.3.324 ; `true` de la 0.3.320 à la 0.3.323)
- **Effet** : pendant la session, le presse-papiers est partagé entre les affichages des joueurs (`clipboard_relay.py`). Chaque jeu tourne dans son propre affichage X, avec son propre presse-papiers : un code d’invitation copié par l’hôte ne pouvait pas être collé par l’invité. Une fois par seconde, SplitDeck lit la sélection CLIPBOARD de chaque joueur ; quand elle change, le nouveau texte est proposé dans les affichages des autres joueurs, où Ctrl+V le colle. Rien n’est tapé dans les fenêtres.
  - seul un texte court est relayé : UTF-8 valide, 256 octets au plus, sans caractère de contrôle (un saut de ligne final est retiré) ;
  - un texte relayé n’est jamais renvoyé vers le joueur qui l’a copié ;
  - outil : xclip, ou xsel quand seul celui-ci est installé. Sans l’un ou l’autre, une ligne « presse-papiers partagé indisponible » dans le journal, et la session continue ;
  - le journal de session indique le joueur source et la longueur du texte, jamais son contenu ;
  - le relais s’arrête avec la session, et les sélections qu’il tenait sont libérées ;
  - le relais ne tourne que pour les profils qui le demandent : ceux dont l’invité colle un code ou un lien copié par l’hôte (Pizza House Simulator, Dawson Oaks Trailer Park, Dub Together, Escape Simulator, Fast Food Simulator, Frog Jump, How to Fish, Len’s Island, Globulation2, Machine Party, Roboquest, Dice Kingdoms, Salt 2, Sledding Game, MIMESIS, The Planet Crafter, Supermarket Simulator) ;
  - réglage automatique : il l’active dès le premier essai pour un jeu Unity Mono dont le code propre (Assembly-CSharp, ou la bibliothèque nommée comme l’exécutable) lit et écrit lui-même le presse-papiers (`GUIUtility.systemCopyBuffer`), comme Remnant Records (« Copy room code » chez l’hôte, bouton coller chez l’invité). Pour les autres jeux, aucun fichier ne le dit de façon fiable : la variante `@clip` l’active, et après une réponse « séparés », l’échelle de jonction d’une recette avec émulateur Steam par joueur se termine par elle (jonction par le menu du jeu, presse-papiers partagé).
- **Refus** : « splitdeck_share_clipboard doit être un booléen ».
- **Exemple** : `"splitdeck_share_clipboard": true` pour un jeu dont l’hôte copie un code d’invitation que l’invité colle (`pizza-house-network`).

#### `splitdeck_join_lan`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : les joueurs de la console rejoignent par l'adresse IPv4 de la console sur son réseau, pas par 127.0.0.1 (`plan.lan_address`). Pour les moteurs qui réservent 127.0.0.1 (Source).
- **Refus** : « splitdeck_join_lan : booléen, avec splitdeck_join » ; à la préparation : « Adresse réseau de la console introuvable : ce jeu se rejoint par le réseau local ».
- **Exemple** (`insurgency-coop`) : `"splitdeck_join_lan": true`

#### `splitdeck_local_hosts`

- **Type** : liste d'exactement `max_players` adresses, chacune `127.0.0.1` ou `::1` · **Défaut** : absent
- **Effet** : adresse de boucle propre à chaque joueur local, pour un moteur qui confond deux clients venus de la même adresse (`plan.build`). Une invitation DeckLink garde l'adresse du pair.
- **Refus** : « splitdeck_local_hosts exige une boucle locale par joueur et un serveur joignable » (il faut aussi `splitdeck_server` et `splitdeck_join`).
- **Exemple** (`warsow-network`) : `"splitdeck_local_hosts": ["::1", "127.0.0.1"]`

### Fichiers, sauvegardes et profils

Chaque joueur a un profil : `profiles/<profil>/` dans le dossier de données de SplitDeck, avec son `home/`, son préfixe Proton `pfx/` et ses réglages d'émulateur. Ce dossier est `~/homebrew/data/SplitDeck/` sous Decky (variable `DECKY_PLUGIN_RUNTIME_DIR`), sinon `~/.local/share/splitdeck/` (`main._data_dir`). Les clés ci-dessous isolent ce que le jeu écrit ailleurs.

#### `splitdeck_profile_dirs`

- **Type** : liste de 8 dossiers relatifs au plus · **Défaut** : `[]`
- **Effet** : pour chaque dossier, copie une fois l'original dans `profiles/<profil>/game-saves/<empreinte de l'installation>/<dossier>`, puis monte cette copie sur le dossier du jeu pendant la session (`profile_saves.prepare`, `profile_saves.mounts`). L'original reste intact ; un profil qui revient garde sa progression.
- **Refus** : « Dossiers de sauvegarde : liste de huit chemins maximum attendue » ; « Dossier de sauvegarde relatif invalide » ; « Dossiers de sauvegarde imbriqués ou dupliqués » ; à la préparation : « Dossier de sauvegarde : lien ou fichier refusé » ; « Espace insuffisant pour copier les sauvegardes du profil ».
- **Exemple** (`atlyss-network`) : `["ATLYSS_Data/profileCollections"]` ; (`besiege-network`) : `["Besiege_Data/SavedMachines", "Besiege_Data/CustomLevels"]`.

#### `splitdeck_profile_config_append`

- **Type** : objet de 8 fichiers au plus, `chemin: texte` (8 Kio) · **Défaut** : `{}`
- **Effet** : ajoute le texte à la fin de la copie privée du fichier, une seule fois, après une sauvegarde exacte dans `profiles/<profil>/config-backups/` (`profile_saves.append_configs`). Le fichier doit être dans un dossier de `splitdeck_profile_dirs`.
- **Refus** : « Configurations du profil : objet de huit fichiers maximum attendu » ; « Configuration hors des dossiers isolés du profil » ; « Ajout de configuration invalide » ; à la préparation : « Configuration : fichier régulier de 1 Mio maximum attendu ».
- **Exemple** (`left4dead2`) : `{"left4dead2/cfg/360controller.cfg": "bind \"BACK\" \"ss_enable 1; …\""}`.

#### `splitdeck_profile_workdir`

- **Type** : liste de 8 fichiers relatifs au plus · **Défaut** : absent
- **Effet** : le jeu démarre dans un dossier courant propre au profil, `profiles/<profil>/game-workdirs/<empreinte>`. Les fichiers cités y sont copiés une fois s'ils existent (`profile_saves.prepare_workdir`). Pour un jeu qui écrit dans son dossier courant. Une liste vide crée un dossier neuf.
- **Refus** : « Dossier de travail du profil incompatible avec splitdeck_workdir » (autre que `.`) ; « Substitutions de fichiers incompatibles avec les copies de dossiers du profil ».
- **Exemple** (`spelunky2`) : `["savegame.sav", "savegame.bak", "settings.cfg", "input.cfg", "local.cfg"]`.

#### `splitdeck_profile_defaults`

- **Type** : objet de 8 fichiers au plus, chemin relatif au `HOME` du profil : texte (8 Kio) · **Défaut** : `{}`
- **Effet** : crée ces fichiers dans le `HOME` du joueur s'ils n'existent pas, jamais par-dessus un fichier existant (`profile_saves.seed_configs`). Variables : `$PROFILE`, `$WIDTH`, `$HEIGHT`.
- **Refus** : « Réglages initiaux : objet de huit fichiers maximum attendu » ; « Réglage initial invalide » ; « Dossier de sauvegarde relatif invalide » (chemin).
- **Exemple** (`warsow-network`) : `{".local/share/warsow-2.1/basewsw/autoexec.cfg": "bind Y_BUTTON \"join; ready\"\n"}`.

#### `splitdeck_proton_defaults`

- **Type** : comme `splitdeck_profile_defaults`, relatif à `drive_c/users/steamuser` du préfixe · **Défaut** : `{}`
- **Effet** : mêmes règles, dans le préfixe du joueur (`runner.prepare_files`). Variables : `$PROFILE`, `$INSTANCENUM`, `$WIDTH`, `$HEIGHT`, `$SERVER_HOST`, `$SERVER_PORT` ; utile pour des ports différents par joueur. Un fichier qui contient `$SERVER_HOST` ou `$SERVER_PORT` dépend de la session (autre sous-réseau, jonction DeckLink) : il est réécrit à chaque session (`proton_defaults_refresh`), les autres restent créés une seule fois.
- **Refus** : « Réglages Proton réservés aux exécutables Windows », plus les refus de `splitdeck_profile_defaults`.
- **Exemple** (`longvinter-network`) : `{"AppData/Local/Longvinter/Saved/Config/Windows/Settings.ini": "[SectionsToSave]…"}`. Config DOSBox de l'invité (`descent-gog-ipx`) : `"…IPXNET CONNECT $SERVER_HOST 33213…"`.

#### `splitdeck_profile_seed`

- **Type** : objet de 8 entrées au plus, `{"<cible relative au HOME du joueur>": "<fichier ou dossier relatif au jeu>"}` · **Défaut** : `{}`
- **Effet** : copie, octet pour octet, des fichiers que l'édition livre pour le `HOME` (clé de CD, réglages) dans le `HOME` privé de chaque joueur, avant le lancement (`profile_seed.seed`, `runner.prepare_files`). Un dossier est copié avec ses sous-dossiers. Seulement des fichiers réguliers : 32 fichiers au plus par entrée, 64 Kio au plus chacun. Jamais par-dessus un fichier que le joueur a déjà. Le journal de session indique seulement le nombre de fichiers copiés, jamais leur contenu ; aucune valeur de clé ne figure dans le handler. À la différence de `splitdeck_profile_defaults`, le contenu vient du jeu et peut être binaire.
- **Refus** : « splitdeck_profile_seed : objet de 8 entrées au plus attendu » ; « … chemin du HOME relatif invalide » ou « … chemin du jeu relatif invalide » (vide, absolu, `\`, `.` ou `..`) ; « … cibles imbriquées » ; « splitdeck_profile_seed : sans splitdeck_profile_defaults sur le même fichier ». Au lancement : « Graine du profil refusée : … » pour un lien dans la source ou dans le `HOME`, un fichier spécial, un fichier de plus de 64 Kio, plus de 32 fichiers ou une source absente du jeu.
- **Exemple** : aucun handler fourni ne l'utilise encore. Soldier of Fortune Gold (Linux Loki 1.06a), dont le paquet livre `cd key/sof/` et demande de le copier dans `~/.loki` (`cd key/ReadMe`) : `"splitdeck_profile_seed": {".loki/sof": "cd key/sof"}`.

#### `splitdeck_windata_dirs`

- **Type** : liste de 8 chemins relatifs au plus (200 caractères, sans `:`, `.` ni `..`) · **Défaut** : `[]`
- **Effet** : dossiers créés dans `drive_c/users/steamuser` du joueur avant le lancement, pour un jeu qui les attend sans les créer (`runner.prepare_windata_dirs`). `$STEAMID` est remplacé par l'identifiant Steam émulé ; une entrée qui le cite est sautée tant qu'il est inconnu (sans `use_goldberg`). Ignoré pour un jeu natif.
- **Refus** : « splitdeck_windata_dirs : huit chemins relatifs maximum attendus ».
- **Exemple** (`lens-island-network`) : `["AppData/LocalLow/Flow Studio/Len's Island/Steam/$STEAMID"]`.

#### `splitdeck_file_overrides`

- **Type** : objet de 16 entrées au plus, `cible: source`, deux fichiers du jeu · **Défaut** : `{}`
- **Effet** : la source est montée en lecture seule sur la cible, pour la session et dans le bac à sable seulement (`file_overrides.mounts`). Rien n'est copié ni téléchargé.
- **Refus** : « Substitutions de fichiers : objet de 16 entrées maximum attendu » ; « Chemin de substitution de fichier invalide » ; « Substitution de fichier sur lui-même » ; « Substitutions de fichiers chaînées interdites » ; « Substitutions de fichiers incompatibles avec les copies de dossiers du profil » (avec `splitdeck_profile_dirs` ou `splitdeck_profile_workdir`) ; à la préparation : « Fichier requis pour la substitution introuvable : <chemin> ».
- **Exemple** (`forewarned-network`) : `{"FOREWARNED_Data/Plugins/x86_64/steam_api64.dll": "FOREWARNED_Data/Plugins/x86_64/steam_api64.org"}` : remet la bibliothèque d'origine à la place du chargeur du correctif réseau.

#### `splitdeck_galaxy_lan`

- **Type** : liste de 1 à 4 chemins relatifs, chacun vers `Galaxy.dll`, `Galaxy64.dll`, `REDGalaxy.dll` ou `REDGalaxy64.dll` du jeu · **Défaut** : absent
- **Effet** : multijoueur GOG Galaxy par UniverseLAN (`galaxy_lan.py`). La version du SDK est lue dans la bibliothèque du jeu (empreinte SHA-1 de la table d'UniverseLAN, sinon version du fichier) ; l'archive UniverseLAN de la build 813 construite pour cette version est téléchargée depuis GitHub au premier usage, son SHA-256 vérifié (`galaxy_lan_813.json`, 69 versions), puis rangée dans `~/.local/share/splitdeck/universelan/813/<version>`. Sa bibliothèque 32 ou 64 bits est montée en lecture seule sur celle du jeu. Chaque joueur reçoit, dans `drive_c/users/steamuser/AppData/Local/UniverseLAN/<rootGameId>/` de son préfixe, `UniverseLAN.ini` et `UniverseLANData/Config.ini` (nom du joueur, identifiant Galaxy propre à la console et au profil, adresse du serveur), réécrits à chaque session et laissés en lecture seule. Le serveur `UniverseLANServer64.exe` tourne sur la console sous le `wine` du Proton choisi, sans fenêtre, dans son propre préfixe (`galaxy_lan_server.py`) ; la session l'annonce à DeckLink (UDP 19486). Un invité d'une autre console ne lance pas de serveur et vise celui de l'hôte.
- **Refus** : « splitdeck_galaxy_lan : liste de un à quatre chemins distincts attendue » ; « … Galaxy.dll, Galaxy64.dll, REDGalaxy.dll ou REDGalaxy64.dll attendu » ; « splitdeck_galaxy_lan remplace le serveur de session : sans splitdeck_server, splitdeck_host_args, splitdeck_join, serveur Photon local ni mode natif » ; « splitdeck_galaxy_lan réservé aux jeux Windows » ; « … six splitdeck_proton_defaults au plus » ; à la préparation : « Version du SDK Galaxy non prise en charge par UniverseLAN : … », « Bibliothèque Galaxy absente du jeu : … », « UniverseLAN non installé ».
- **Exemple** (`core-keeper-gog-galaxy`) : `["CoreKeeper_Data/Plugins/x86_64/Galaxy64.dll"]`. Le réglage automatique propose la variante `galaxy-lan` en premier pour une édition GOG (`goggame-*.info`) dont la bibliothèque Galaxy a une version prise en charge.

#### `splitdeck_ini_values`

- **Type** : objet de 8 fichiers au plus, `{"fichier.ini": {"Section": {"Clé": "valeur"}}}`, 16 clés par fichier · **Défaut** : `{}`
- **Effet** : chaque joueur reçoit dans son profil (`ini-values/`) une copie du fichier INI du jeu où seules les clés citées changent ; elle est montée en lecture seule sur l'original, dans son bac à sable seulement (`ini_values.prepare`, `ini_values.mounts`). Le reste du fichier (bandeau avant la première section, commentaires, fins de ligne, casse des clés) est gardé tel quel ; une clé absente est ajoutée à la fin de sa section, une section absente à la fin du fichier. Le fichier du jeu n'est jamais écrit.
- **Pourquoi** : une édition 1.61.b de PEAK livre un `PEAK.ini` dont `[Photon] OfflineMode=default` vaut vrai. Le jeu reste alors dans le mode hors ligne de Photon (« PLAY OFFLINE ») et ne demande rien au serveur Photon local. Avant la session, SplitDeck signale un tel fichier quand `splitdeck_photon_server` est actif et que le handler ne change pas la clé (`services.offline_notices`) ; le réglage automatique pose la clé de lui-même sur ses variantes Photon locales.
- **Refus** : « splitdeck_ini_values : objet {…} attendu (8 fichiers, 16 clés) » (chemin absolu ou avec `..`, nom de section ou de clé hors `A-Z a-z 0-9 _ . -` et espace, valeur non textuelle ou sur plusieurs lignes) ; « splitdeck_ini_values : sans substitution du même fichier ni copies de dossiers du profil » ; à la préparation : « splitdeck_ini_values : fichier du jeu introuvable ou supérieur à 1 Mio : <chemin> » ; « … lien symbolique interdit ».
- **Valeurs répétées**. Une valeur comme `{"remove": ["MultiMesh", "De"]}` retire uniquement les lignes de la clé dont le contenu correspond. Les autres entrées restent en place.
- **Exemple**. `"splitdeck_ini_values": {"PEAK.ini": {"Photon": {"OfflineMode": "false"}}}`.

#### `splitdeck_steam_items`

- **Type** : chemin relatif d'un fichier JSON du jeu · **Défaut** : absent · **Requiert** : `use_goldberg`
- **Effet** : le fichier, un objet JSON de définitions d'objets Steam par identifiant, est copié dans `steam_settings/items.json` de l'émulateur de chaque joueur ; un fichier laissé par une session précédente est retiré quand la clé est absente.
- **Pourquoi** : Dice Kingdoms (édition avec correctif réseau) attend le résultat de `SteamInventory.GetAllItems` avant d'écrire les données de son salon ; sans définitions, l'émulateur ne répondait pas et « Create » figeait le menu de l'hôte. L'édition les livre sous le nom `inventory.json`, à côté du `.ini` du correctif réseau : le réglage automatique pose la clé quand il le trouve.
- **Refus** : « splitdeck_steam_items : chemin relatif d'un fichier JSON du jeu attendu » ; à la préparation : « … fichier introuvable ou trop grand », « … objet JSON attendu ».

#### `splitdeck_steam_owned_items`

- **Type** : booléen · **Défaut** : `false` · **Requiert** : `splitdeck_steam_items`
- **Effet** : chaque joueur possède un exemplaire de chaque définition de type `item` (ni pack ni générateur), écrit dans `steam_settings/default_items.json` de son émulateur ; un fichier laissé par une session précédente est retiré quand la clé est absente.
- **Pourquoi** : Dice Kingdoms (édition avec correctif réseau) débloque ses civilisations par des objets possédés et donne la première par une promotion que l'émulateur n'accorde jamais. Sans objets, « Create » figeait le menu de l'hôte, même avec le chargeur de l'édition. Le réglage automatique pose la clé quand le `.ini` du correctif réseau contient `Inventory=true`.
- **Refus** : « splitdeck_steam_owned_items doit être un booléen » ; « splitdeck_steam_owned_items exige splitdeck_steam_items ».

#### `splitdeck_steam_unknown_stats`

- **Type** : booléen · **Défaut** : `false` · **Requiert** : `use_goldberg`
- **Effet** : l'émulateur de chaque joueur accepte les statistiques Steam qu'il ne connaît pas (`allow_unknown_stats=1` dans `steam_settings/configs.main.ini`) ; un fichier laissé par une session précédente est retiré quand la clé est absente.
- **Pourquoi** : Dungeon Done (édition avec correctif réseau) garde l'inscription du joueur, son apparence et son or dans des statistiques Steam dont il ne publie pas les définitions. L'émulateur les refusait : « S'inscrire » relisait zéro et revenait au choix du visage. Le réglage automatique pose la clé quand le `.ini` du correctif réseau contient `UserStats=true`.
- **Refus** : « splitdeck_steam_unknown_stats doit être un booléen » ; « Statistiques Steam libres réservées à un jeu avec émulateur Steam ».

#### `splitdeck_byte_patches`

- **Type** : objet de 4 fichiers au plus, `{"fichier": {"sha256": "…", "patches": [{"offset": n, "from": "hex", "to": "hex"}]}}`, 16 modifications de 64 octets au plus par fichier · **Défaut** : `{}`
- **Effet** : une copie du fichier du jeu où seuls les octets cités changent est écrite une fois dans les données de SplitDeck (`byte-patches/`) et montée en lecture seule sur l'original, dans le bac à sable de chaque joueur (`byte_patches.prepare`). L'original doit avoir l'empreinte SHA-256 attendue et les octets `from` à chaque position : une autre édition est refusée au lieu d'être abîmée. Le fichier du jeu n'est jamais écrit ; la copie est refaite si sa taille ou sa date change.
- **Pourquoi** : Knockout Party (édition avec correctif réseau, Photon Bolt 1.2.10) garde `photonUsePunch` actif dans `resources.assets`. Les serveurs STUN inscrits dans Bolt ne répondent plus ; le perçage s'arrête alors sans signaler d'échec et l'invité attend la fin du délai de 20 s sans essayer le relais Photon. À 0, l'invité passe directement par le relais. Bolt ne lit ce réglage que dans cet asset.
- **Refus** : « splitdeck_byte_patches : {…} attendu (4 fichiers, 16 modifications de 64 octets au plus) » ; « … modifications qui se chevauchent » ; « … sans autre substitution du même fichier » ; à la préparation : « … fichier du jeu introuvable ou supérieur à 2 Gio », « … ne correspond pas à l’édition attendue (SHA-256 différent) », « … octets inattendus à <position> ».
- **Exemple** (`knockout-party-network`) : `{"Knockout Party/KnockOutParty_Data/resources.assets": {"sha256": "a16a6c2b…0917", "patches": [{"offset": 5347984, "from": "01", "to": "00"}]}}`.

#### `game_null_paths`

- **Type** : liste de textes · **Défaut** : `[]` · **Limites** : 32 entrées, 200 caractères chacune (au-delà, coupé sans erreur)
- **Effet** : dans le bac à sable, un dossier cité devient un dossier vide, un fichier cité devient `/dev/null` ; un chemin absent est ignoré (`plan._bwrap`).
- **Refus** : « game_null_paths : liste de chemins attendue ». Non vide, il interdit `splitdeck_steam_api_paths`.
- **Exemple** (`borderlands2`) : `"game_null_paths": []` ; aucun handler fourni ne le remplit.

#### `splitdeck_private_tmp`

- **Type** : booléen · **Défaut** : `false`
- **Effet** : chaque joueur a son propre `/tmp`, vide (`plan._bwrap`). Les fichiers de verrou et les sockets d'un jeu n'entrent plus en collision.
- **Refus** : « splitdeck_private_tmp doit être un booléen ».
- **Exemple** : aucun handler fourni ne l'utilise. `"splitdeck_private_tmp": true`.

#### `splitdeck_game_overlay`

- **Type** : `true`, `false`, `"fuse"` ou `"kernel"` · **Défaut** : `false`
- **Effet** : chaque joueur a sa propre vue du dossier du jeu. Ses écritures (réglages, sauvegardes, journaux) vont dans son profil ; l'original n'est jamais modifié et la copie ne coûte que ce qui change (`game_overlay.py`, `plan.game_overlay_dirs`). L'API isolée, les substitutions et les dossiers de sauvegarde s'appliquent par-dessus. Deux méthodes :
  - `"fuse"` : fuse-overlayfs, monté par l'exécuteur avant les joueurs et démonté à la fin. Modifications dans `profiles/<profil>/game-overlay/<empreinte>/upper`.
  - `"kernel"` : l'overlayfs du noyau, monté par bubblewrap lui-même dans le bac à sable du joueur (`--overlay-src … --overlay`). Rien n'est monté hors du bac à sable, rien ne reste monté après un arrêt brutal. Demande bubblewrap 0.8 ou plus, non setuid, et Linux 5.11 ou plus. Modifications dans `…/<empreinte>/kernel-upper` : les deux méthodes ne marquent pas les fichiers supprimés de la même façon, chacune a sa copie.
  - `true` : fuse-overlayfs s'il est installé (méthode vérifiée en jeu depuis 0.3.169), sinon l'overlayfs du noyau.
  - Avant chaque session, 1 Gio doit rester libre pour les modifications (un jeu qui réécrit un gros fichier le copie entier). En fin de session, le journal donne la taille des modifications de chaque joueur.
  - Une « ferme » de liens symboliques n'est pas proposée : un jeu qui réécrit un fichier sur place suivrait le lien et modifierait l'original commun.
- **Refus** : « splitdeck_game_overlay : true, false, "fuse" ou "kernel" attendu » ; à la préparation : « fuse-overlayfs est introuvable : installez-le pour la copie du jeu par joueur » (`"fuse"`) ; « Copie du jeu par joueur : bubblewrap ne monte pas l’overlayfs du noyau ici (bubblewrap 0.8 et Linux 5.11 requis) » (`"kernel"`) ; « Copie du jeu par joueur : ni fuse-overlayfs ni bubblewrap avec overlayfs ; installer fuse-overlayfs » (`true`) ; « Copie du jeu par joueur : chemin non pris en charge (« : » ou « , ») » ; au lancement : « Copie du jeu par joueur impossible : … Gio libres, 1 Gio requis pour les modifications du joueur ».
- **Exemple** : plusieurs dizaines de handlers fournis l'utilisent (Allumeria, A World of Keflings…) ; le réglage automatique la pose quand le jeu garde sauvegardes ou réglages dans son dossier. `"splitdeck_game_overlay": true` ; `"splitdeck_game_overlay": "kernel"`.
- **Vérifié** (lecture seule) : Ubuntu 26.04, Linux 7.0, bubblewrap 0.11.1 non setuid, profil AppArmor `bwrap` (`allow mount`) ; `bwrap --overlay-src … --tmp-overlay` monte l'overlayfs (option `userxattr`) et la dernière source passe au-dessus.

### Dossiers du handler

Ces dossiers se placent à côté de `handler.json`. Un lien symbolique les désactive (`parse`).

| Dossier | Effet | Code |
|---|---|---|
| `overlay/` | Ses fichiers remplacent ceux du jeu, en lecture seule, pour la session. Sans `splitdeck_game_overlay`, seuls des fichiers qui existent déjà dans le jeu peuvent être remplacés : « Dossier overlay du handler : <fichier> absent du jeu ». Avec, `overlay/` devient une couche de la copie du jeu et peut ajouter des fichiers. 256 fichiers au plus. | `file_overrides.overlay_mounts`, `plan.game_overlay_dirs` |
| `profile_copy_home/` | Copié une fois dans le `HOME` de chaque joueur ; un fichier déjà présent n'est jamais remplacé. 4096 fichiers au plus, liens refusés. | `profile_saves.copy_missing` |
| `profile_copy_windata/` | Même chose dans `drive_c/users/steamuser` du préfixe. Ignoré pour un jeu natif. | `profile_saves.copy_missing` |

Aucun handler fourni n'utilise ces dossiers. Un handler peut aussi porter ses propres fichiers : `openspades/` contient `server.py` et `server.toml`, lancés par `"splitdeck_server": "python3 \"$HANDLERDIR/server.py\""`. Ce chemin suit le dossier du handler, comme `$SPLITDECKDIR` suit le plugin.

### Combinaisons refusées

| Clé | Interdite avec | Exige |
|---|---|---|
| `splitdeck_steam_api_paths` | `splitdeck_share_steam_client`, `splitdeck_native_split`, `splitdeck_profile_workdir`, `game_null_paths` non vide | `use_goldberg` |
| `splitdeck_steam_api_variant: "experimental"` | — | jeu Windows, `splitdeck_steam_api_paths` |
| `splitdeck_steam_interfaces_source` | — | `splitdeck_steam_api_paths` |
| `splitdeck_share_steam_client` | `use_goldberg` | — |
| `splitdeck_steam_allow_internet`, `splitdeck_steam_overlay`, `splitdeck_steam_window` | — | jeu Windows, `use_goldberg` |
| `splitdeck_steam_build_id`, `splitdeck_steam_auto_accept_invite`, `splitdeck_steam_auto_send_invite` | — | `use_goldberg` |
| `splitdeck_steam_join_lobby` | `splitdeck_native_split` | `use_goldberg` |
| `splitdeck_steam_lobby_invite` | `splitdeck_native_split` | `use_goldberg` |
| `splitdeck_input_map` | `splitdeck_native_split` | — |
| `splitdeck_input_map_only` | — | `splitdeck_input_map` |
| `splitdeck_join` | `splitdeck_native_split` | `$SERVER` ou `$SERVER_HOST` + `$SERVER_PORT` dans `args` |
| `splitdeck_host_args` | `splitdeck_server`, `splitdeck_native_split`, `splitdeck_local_hosts`, `splitdeck_photon_server` | Des arguments invités dans `args`. Voir les règles de résolution d'adresse ci-dessus. |
| `splitdeck_join_lan` | — | `splitdeck_join` |
| `splitdeck_local_hosts` | `splitdeck_host_args` | `splitdeck_server`, `splitdeck_join`, une adresse par joueur |
| `splitdeck_photon_server` | `splitdeck_server`, `splitdeck_host_args` | — |
| `splitdeck_isolated_network` | `splitdeck_native_split`, `splitdeck_local_hosts` | — |
| `splitdeck_hosts` | noms de Photon avec `splitdeck_photon_server` | — |
| `splitdeck_eos_paths`, `splitdeck_prefix_setup`, `splitdeck_proton_defaults`, `splitdeck_unity_dialog` | — | jeu Windows |
| `splitdeck_launch_dialog` | `splitdeck_unity_dialog` | jeu Windows |
| `splitdeck_eosr_auto_join` | `splitdeck_isolated_network`, `splitdeck_native_split` | `splitdeck_eos_paths` |
| `splitdeck_file_overrides` | `splitdeck_profile_dirs`, `splitdeck_profile_workdir` ; chemins communs avec l'API isolée | — |
| `splitdeck_ini_values` | `splitdeck_profile_dirs`, `splitdeck_profile_workdir`, `splitdeck_file_overrides` sur le même fichier | fichier présent dans le jeu |
| `splitdeck_byte_patches` | `splitdeck_file_overrides` ou `splitdeck_ini_values` sur le même fichier | fichier de l’édition attendue (SHA-256) |
| `splitdeck_profile_workdir` | `splitdeck_workdir` autre que `.` | — |
| `splitdeck_profile_config_append` | — | fichier dans un dossier de `splitdeck_profile_dirs` |
| `splitdeck_java_heap_mb` | `runtime` non vide | `exec` en `.jar` |
| `splitdeck_community_launcher` | `use_goldberg`, Steam partagé, mode natif, serveur, jonction, `splitdeck_host_args`, `splitdeck_first_run_args`, `splitdeck_prefix_setup`, `splitdeck_profile_dirs`, `splitdeck_file_overrides`, API isolée, `splitdeck_profile_config_append`, `splitdeck_profile_workdir`, `splitdeck_workdir` | `exec` `CoDWaW.exe` ou `BlackOps.exe`, jeu Windows |

## Créer un handler pas à pas

Le parcours suit celui des handlers fournis, avec un jeu installé par Steam ou par GameDeck.

### 1. Identifier le moteur et l'exécutable

| Indice dans le dossier du jeu | Moteur | Exécutable à viser | Arguments de fenêtre |
|---|---|---|---|
| `<Jeu>_Data/Managed/Assembly-CSharp.dll` | Unity Mono | `<Jeu>.exe` | `-screen-fullscreen 0 -screen-width $WIDTH -screen-height $HEIGHT` |
| `GameAssembly.dll`, `<Jeu>_Data/il2cpp_data/Metadata/global-metadata.dat` | Unity IL2CPP | `<Jeu>.exe` | idem |
| `<Projet>/Binaries/Win64/<Projet>-Win64-Shipping.exe`, `Engine/` | Unreal | de préférence le `-Win64-Shipping.exe` | `-windowed -ResX=$WIDTH -ResY=$HEIGHT` |
| `data_<jeu>_linuxbsd_x86_64/` | Godot (Linux) | le binaire natif | selon le jeu (`--resolution $WIDTHx$HEIGHT`) |
| `bin/engine.dll` et `<jeu>/gameinfo.txt` | Source | `hl2.exe` ou l'exécutable du jeu | `-windowed -noborder -w $WIDTH -h $HEIGHT -novid` |
| `*.pk3` dans `baseq3/`, `base/`, `Main/` | id Tech 3 | l'exécutable du jeu | `+set r_fullscreen 0 +set r_mode -1 +set r_customwidth $WIDTH +set r_customheight $HEIGHT` |
| `main/*.iwd` | Call of Duty 2 à World at War | l'exécutable du jeu | `+set r_fullscreen 0 +set r_mode $RESOLUTION` |
| `*.pk4` dans `base/` | id Tech 4 | l'exécutable du jeu | `+set r_fullscreen 0 +set r_mode -1 +set r_customWidth $WIDTH +set r_customHeight $HEIGHT` |
| `Binaries/(Win32/)<Jeu>.exe`, `<Jeu>Game/CookedPC/` | Unreal 3 | l'exécutable sous `Binaries/` | `-windowed -ResX=$WIDTH -ResY=$HEIGHT` |
| `System/Core.u`, `System/Engine.u` | Unreal 1, 2, 2.5 | l'exécutable de `System/` | `-windowed -ResX=$WIDTH -ResY=$HEIGHT` (non confirmé pour tous les jeux) |
| `Bin32/` ou `Bin64/CrySystem.dll` | CryEngine | l'exécutable de ce dossier | `+r_Fullscreen 0 +r_Width $WIDTH +r_Height $HEIGHT` |
| `bin/xrCore.dll` | X-Ray (S.T.A.L.K.E.R.) | `bin/xrEngine.exe` | `-nointro` ; fenêtre dans `user.ltx` (`vid_mode`, `rs_fullscreen`) |

Les moteurs Dunia (Far Cry 2), Asura, Warscape, Clausewitz, GIANTS, Serious Engine, Vision et Chrome n'ont pas d'argument de fenêtre documenté : leur mode et leur taille sont dans un fichier de réglages du jeu (`GamerProfile.xml` pour Far Cry 2, par exemple), à fixer par `splitdeck_profile_defaults` ou `splitdeck_ini_values`.

À vérifier :

- **Le lanceur de l'édition.** Un paquet avec correctif réseau peut contenir `launch_data.of` : l'exécutable et les arguments qu'il attend. SplitDeck compare et prévient avant la session (`steam_api.launch_data_notice`).
- **Le lancement préparé par GameDeck** : dossier courant, arguments, environnement. Le reproduire avant de conclure (`splitdeck_workdir`, `args`, `env`).
- **Un exécutable dans un sous-dossier.** Si `exec` n'est pas à la racine, le chemin relatif suffit (`out-of-ore-network`).

### 2. Trouver la bonne bibliothèque Steam

Chercher les `steam_api64.dll` (64 bits), `steam_api.dll` (32 bits) ou `libsteam_api.so` (natif) :

| Moteur | Emplacement habituel | Exemple |
|---|---|---|
| Unity | `<Jeu>_Data/Plugins/x86_64/steam_api64.dll` | `repo-network` |
| Unreal | `Engine/Binaries/ThirdParty/Steamworks/Steamv<NNN>/Win64/steam_api64.dll` | `out-of-ore-network` |
| Autres | racine du jeu | `hammerting-network` |

Lister **toutes** les copies : le jeu peut en charger plusieurs (`the-forest-network` en monte deux).

Puis repérer la bibliothèque **d'origine**, celle qui porte les versions d'interface. Les éditions modifiées la renomment à côté :

| Nom à côté de l'API | Handler qui l'utilise |
|---|---|
| `steam_api64.of`, `steam_api.of` | `carrier-command-2-network` |
| `steam_api64_of.dll` | `the-forest-network` |
| `steam_api64.rne` | `techtonica-network` |
| `steam_api64.cdx` | `hammerting-network` |
| `steam_api64.org` | `from-the-depths-network`, `forewarned-network` |
| `steam_api64_o.dll` | `out-of-ore-network` |

Test rapide : une bibliothèque d'origine contient des noms comme `SteamClient020` ou `SteamUser023` (même motif que `steamemu.interfaces`) :

```sh
strings -n 8 steam_api64.of | grep -E '^Steam[A-Za-z]+[0-9]{3}$' | head
```

Un chargeur de correctif réseau n'en contient pas. Mettre alors l'original dans `splitdeck_steam_interfaces_source`. Si `steam_api64.dll` est déjà l'original (`repo-network`), la clé est facultative.

### 3. Trouver le vrai identifiant Steam

L'identifiant vient de l'édition, pas de son nom de magasin :

- le `.ini` du correctif réseau, clé `RealAppId` (Hammerting : dans un sous-dossier de l'édition) ;
- `steam_appid.txt` à côté de l'exécutable ;
- `steam_settings/steam_appid.txt` d'un émulateur livré avec l'édition ;
- la page du magasin Steam, en dernier recours.

Méfiance envers `480` (Spacewar) : c'est l'application de test de Valve, que les recettes de correctif réseau utilisent ; ce n'est pas l'identifiant du jeu. Avec un mauvais identifiant, certains jeux se relancent par Steam puis quittent avec le code 0 (Kill It With Fire 2, campagne réseau).

Le reporter dans `steam_appid`. Les handlers fournis le recopient aussi dans `env` (`SteamAppId=… SteamGameId=…`) ; avec `use_goldberg`, SplitDeck impose de toute façon `steam_appid` (`steamemu.player_setup`).

### 4. Repérer la couche réseau

SplitDeck inspecte les jeux Windows avant chaque session et écrit ce qu'il trouve dans le journal (`services.detect`). Les mêmes indices se cherchent à la main :

| Indice | Couche | Réponse SplitDeck | Chances |
|---|---|---|---|
| Seulement `steam_api*` | Salons Steam, Steam P2P, Mirror/FizzySteamworks, Facepunch | `use_goldberg` + API isolée | bonnes |
| `Photon3Unity3D.dll`, `PhotonRealtime.dll`, `PhotonUnityNetworking.dll`, `PhotonBridge.dll`, `PhotonIntegration=true` dans le `.ini` du correctif réseau | Photon Realtime / PUN | `splitdeck_photon_server` | bonnes |
| `Fusion.Runtime.dll`, `bolt.dll`, `Photon.Bolt.dll`, `Quantum.*` | Photon Fusion, Bolt, Quantum | aucune | faibles |
| `EOSSDK-Win64-Shipping.dll` ; `[EOSAuthWrapper]` dans le `.ini` du correctif réseau | Epic Online Services | `splitdeck_eos_paths` | moyennes |
| `PlayFab*.dll`, `PartyWin.dll` | PlayFab | aucune | faibles |
| `Unity.Services.Authentication.dll` | Unity Gaming Services | aucune | faibles |
| `PhotonChat.dll`, `Photon.Chat` (métadonnées), à côté de Photon | Photon Chat (groupes, codes, invitations) | aucune ; les salles Photon restent locales | faibles si le jeu s'en sert |
| `Unity.Services.Relay.dll`, `Unity.Services.Lobbies.dll` | Unity Relay / Lobby (nuage Unity) | aucune ; connexion anonyme Unity possible | faibles à moyennes |
| `Mirror.dll`, `FishNet.Runtime.dll`, `Unity.Netcode.Runtime.dll` sans `FizzySteamworks`/`FishySteamworks`/transport Facepunch | Connexion directe (KCP, LiteNetLib, Unity Transport) | IP ou LAN du jeu, `$SERVER` ; `splitdeck_isolated_network` si port fixe | bonnes si le jeu propose l'IP |
| `gamespy.com` dans l'exécutable ou une DLL voisine | GameSpy (serveurs maîtres fermés) | LAN du jeu avec `splitdeck_isolated_network` ; `splitdeck_hosts` vers un serveur maître de remplacement | LAN à essayer |
| `MicrosoftGame.config`, `appxmanifest.xml` | Microsoft Store (GDK, UWP) : Xbox Live | LAN ou IP du jeu seulement, `splitdeck_isolated_network` (variante `store-lan`) ; sinon l'édition Steam | nulles en ligne, LAN à essayer |
| Adresse IP ou port dans les menus | LAN / IP directe | `$SERVER`, `splitdeck_join` | bonnes |

Pour les jeux IL2CPP, `services.py` cherche aussi ces noms dans `global-metadata.dat`. Un service propre à l'éditeur (comptes, codes de salon, liste de mots) ne se remplace pas : le journal du jeu le montre souvent.

### 5. Choisir la recette

| Recette | Quand | Clés | Exemples |
|---|---|---|---|
| **API isolée** | jeu Steam ordinaire, cas général | `use_goldberg`, `steam_appid`, `splitdeck_steam_api_paths`, souvent `splitdeck_steam_interfaces_source`, `splitdeck_steam_allow_internet`, `splitdeck_steam_overlay` ; `onlinefix64=d` dans `WINEDLLOVERRIDES` | `out-of-ore-network`, `repo-network` (recette la plus courante) |
| **SteamStub** | SplitDeck affiche l'avis SteamStub et le jeu s'arrête sur « Application load error 3:0000065432 » | API isolée **et** chargeur du correctif réseau gardé : `WINEDLLOVERRIDES=steam_api64=n;winmm=n,b;onlinefix64=n` | `railroads-online-network`, `stronghold-crusader-de-network` |
| **Client émulé seul** | le jeu doit garder sa propre API Steam | `use_goldberg` sans `splitdeck_steam_api_paths` ; au besoin `splitdeck_file_overrides` pour remettre l'original | `forewarned-network`, `deep-rock-galactic-network` |
| **Steam partagé** | rien d'autre ne marche, le jeu a sa propre identité réseau | `splitdeck_share_steam_client: true`, `use_goldberg: false`, recette du fournisseur dans `env` | `sledding-game-network` (même compte Steam pour tous) |
| **LAN / IP** | le jeu propose une adresse ou un port | API isolée ou natif ; `+connect $SERVER` et `splitdeck_join` si le jeu accepte l'adresse en argument | `openarena` ; saisie manuelle : `besiege-network`, `7-days-to-die-network` |
| **Serveur dédié** | le jeu fournit un serveur | `splitdeck_server`, `splitdeck_join`, `$SERVER` | `killingfloor-network`, `tinkertown-network` |
| **Hôte intégré** | le jeu du joueur 1 héberge | `splitdeck_host_args`, `args` et `splitdeck_join` si la jonction utilise une adresse variable | `insurgency-coop` |

Ajouter selon la couche réseau : `splitdeck_photon_server` (Photon) ou `splitdeck_eos_paths` (EOS).

Pour un jeu qui ne se rejoint que par invitation : `splitdeck_steam_api_variant: "experimental"`, `splitdeck_steam_overlay: true` et, au besoin, `splitdeck_steam_auto_send_invite: true` (hôte) et `splitdeck_steam_auto_accept_invite: true` (invités). Si le jeu lit `+connect_lobby` au démarrage, `splitdeck_steam_join_lobby: true` évite l'overlay : les invités démarrent directement dans le salon de l'hôte.

### 6. Régler le rendu, la cadence et les départs

- **Rendu** : `splitdeck_render_size: [1280, 800]` par défaut ; `[960, 600]` pour un jeu lourd ou un salon trop grand pour la case.
- **Cadence** : `splitdeck_fps_limit: 30`. Exception : certains jeux refusent le mode en ligne avec une cadence limitée (Dark Souls III).
- **Départs** : `pause_between_starts` de 8 à 12 s pour un jeu Windows (préfixes, chargements) ; 2 à 5 s pour un jeu natif léger ; jusqu'à 60 s si l'hôte doit charger sa carte avant l'invité.
- **Proton** : fixer `splitdeck_proton` sur la version essayée. GE-Proton11-12 n'a pas de `dxva2.dll` 64 bits : un jeu qui en a besoin passe à `UMU-Proton-10.0-4`.

### 7. Choisir la conversion manette

1. Essayer d'abord la manette native du jeu : beaucoup de jeux Unity et Unreal la gèrent.
2. Si le jeu se joue au clavier et à la souris, choisir un profil existant proche (`muck` pour WASD et souris, `torchlight2` pour un jeu au pointeur, `generic` pour des menus à la souris et un jeu WASD).
3. Ajouter `splitdeck_input_map_only: true` si le jeu lit aussi la manette, pour éviter les doubles commandes.
4. Un profil sur mesure s'ajoute dans `input_mapper.py` (table `PROFILES`), avec ses touches relevées dans les réglages du jeu.

Les menus et la saisie de texte demandent souvent un pointeur : le noter dans `splitdeck_notes`.

### 8. Gérer sauvegardes et profils

Chaque joueur a déjà son `HOME` et son préfixe. Vérifier où le jeu écrit :

| Le jeu écrit… | Clé |
|---|---|
| dans `HOME` ou `AppData` | rien à faire |
| dans un dossier du jeu | `splitdeck_profile_dirs` |
| dans son dossier courant | `splitdeck_profile_workdir` |
| n'importe où dans son dossier | `splitdeck_game_overlay` |
| dans un dossier qu'il ne crée pas | `splitdeck_windata_dirs` |
| un réglage initial utile (nom, port) | `splitdeck_profile_defaults`, `splitdeck_proton_defaults` |
| ailleurs, selon un argument | `$PROFILEDIR` dans `args` (`deep-rock-galactic-network` : `-UserDir=…`) |

Deux joueurs ne peuvent pas avoir le même nom de profil : la préparation le refuse.

### 9. Vérifier le handler

**Le handler.** Un handler personnel va dans `~/.local/share/splitdeck/handlers/<jeu>/handler.json` ; un handler fourni dans `py_modules/splitdeck/handlers/<jeu>-network/handler.json`. Contrôle rapide depuis la racine des sources :

```sh
PYTHONPATH=py_modules python3 -c "import json,sys; from pathlib import Path; from splitdeck import handlers; f=Path(sys.argv[1]); print(handlers.parse(json.loads(f.read_text()), f.parent))" py_modules/splitdeck/handlers/<jeu>-network/handler.json
```

La sortie de `parse` est ce que la session utilisera ; ses clés perdent en général le préfixe `splitdeck_` : `steam_api_paths`, `photon_server`, `eos_paths`, `input_map`, `server`, `join` ; `splitdeck_proton` y devient `proton_tool`.

**Les notes du handler.** En anglais pour les handlers fournis, 1 600 caractères au plus : édition, recette, parcours hôte/invité, limites (ce qui n'a pas été vérifié).

### 10. Valider en jeu

Un handler n'est qualifié qu'après une courte partie réelle à deux :

- les deux joueurs dans la même partie, chacun visible chez l'autre ;
- commandes indépendantes ;
- sortie propre des deux instances.

Un menu seul ne suffit pas. Noter ce qui n'a pas été vérifié (longue partie, sauvegarde, ami à distance).

## Réglage automatique

Depuis 0.3.222, un jeu Windows installé par GameDeck peut se lancer à deux **sans handler**. La page SplitDeck liste ces jeux sous « Jouer à deux avec un autre jeu ».

Avec deux joueurs, deux manettes affectées et les composants prêts, « Lancer [jeu] à deux » détecte le réglage puis lance les deux instances. Si une préparation est nécessaire, la page garde le réglage détecté à disposition. Après avoir corrigé le blocage, sélectionner « Lancer à deux » pour partir.

**Ce qui est détecté** (`py_modules/splitdeck/autoprofile.py`), dans le dossier du jeu et dans la fiche GameDeck :
- la bibliothèque `steam_api` à isoler et sa bibliothèque d'origine pour les interfaces (`.of`, `.rne`, `.cdx`, `.org`, `_o.dll`) ;
- le vrai App ID : fiche GameDeck, `RealAppId` du `.ini` du correctif réseau, `steam_appid.txt` et réglages d'émulateur, puis en dernier `RealAppId` d'un `steamfix.ini` (22/12/2026, une édition de Backrooms Lost Runners : `steamfix64.dll` et un `winmm.dll` mandataire, sans `steam_appid.txt`). `FakeAppId` (480, Spacewar) n'est jamais retenu ; le mandataire `winmm.dll` reste écarté par `winmm=b`, comme pour les autres éditions ;
- le correctif réseau de l'édition, son chargeur et la protection SteamStub ;
- EOS (EOS Reimagined), Photon (serveur Photon local) et le moteur : arguments de fenêtre de Unity, Unreal (1 à 5), Godot, Source, id Tech 3 et 4, Call of Duty 2 à World at War, CryEngine ; `-nointro` pour X-Ray (tableau de l'[étape 1](#1-identifier-le-moteur-et-lexécutable)) ;
- les manettes que le jeu lit (`pad_api.py`) : tables d'importation (et de chargement différé) et chaînes de l'exécutable et des bibliothèques de son dossier et de ses sous-dossiers `bin*`, 32 fichiers et 64 Mo par fichier au plus. Unity, Unreal et Godot ne sont pas lus : leur moteur gère la manette.
  - XInput, Windows.Gaming.Input, GameInput ou SDL : la manette du jeu est gardée ;
  - DirectInput ou joystick WinMM seulement : la manette du jeu est gardée ; la variante `@kbm` la convertit si elle ne répond pas ;
  - aucune de ces interfaces : toutes les variantes reçoivent `splitdeck_input_map: "generic"` et `splitdeck_input_map_only: true`. La manette de chaque joueur pilote un pointeur et le clavier dans sa propre case. Si les manettes ne répondent pas, choisir **La manette ne répond pas** à la fin de l’essai. SplitDeck prépare la même variante avec `@kbm`, en conservant le mode de jonction et les réglages de rendu. On peut garder le réglage après un essai réussi. `@pad` rétablit les entrées natives. Un handler enregistré se règle avec `splitdeck_input_map` ;
- la fenêtre de configuration Unity (`<exe>_Data/ScreenSelector.bmp` ou `.png`) : toutes les variantes reçoivent `splitdeck_unity_dialog` ;
- une fenêtre de lancement dans les ressources de l'exécutable (jeux non Unity) : toutes les variantes reçoivent `splitdeck_launch_dialog: true` et `splitdeck_keep_window`. Le critère est plus strict qu'à l'exécution : uniquement des boutons, des textes et des listes déroulantes, au moins un bouton radio ou une liste, `IDOK` présent, `IDCANCEL` au plus en plus. Les exécutables de plus de 64 Mo ne sont pas lus. Sur la machine d'essai, seul `shogun2.exe` (« DirectX 9 / DirectX11 / DirectX10 · OK ») répond à ce critère parmi 1 675 exécutables de jeux et de Proton ;
- les éditions Microsoft Store (GDK ou UWP), voir plus bas ;
- les éditions qu'aucune variante ne peut lancer, signalées avant tout essai : GDK qui appelle `xgameruntime.dll`, Epic seul, SteamStub sans chargeur ni bibliothèque Steam d'origine.
- un jeu sans API Steam ni correctif réseau (paquet GOG, ancien jeu LAN) reçoit la variante `lan` : multijoueur LAN ou IP du jeu, sans émulateur, réseau séparé par joueur.
- un moteur qui héberge et rejoint par sa ligne de commande (`py_modules/splitdeck/meet.py`, depuis le 10 décembre 2026) : le joueur 1 héberge par `splitdeck_host_args`, les autres rejoignent par `$SERVER`, sans passer par les menus. La variante passe avant celle des menus, qui reste le repli :
  - **X-Ray** (S.T.A.L.K.E.R., `fsgame.ltx` et `bin/xrEngine.exe` ou `bin/XR_3DA.exe`) : variante `lan-cli`. Le moteur est lancé directement, pas le lanceur, avec `-nointro -r2`. Le joueur 1 lance `-start server(mp_pool/dm/public=0/maxplayers=4/hname=SplitDeck/portsv=5445) client(localhost/name=$PROFILE)` (`testers_mp_factory/deathmatch` pour Shadow of Chernobyl), les autres `-start client($SERVER_HOST/port=5445/name=$PROFILE)`. Le dossier de données que nomme `fsgame.ltx` (`_appdata_` des paquets GOG) est copié pour chaque joueur s'il existe ;
  - **SWAT 4** (`Content/System/Swat4.exe` ou `ContentExpansion/System/Swat4X.exe`, avec leurs INI) : variante `lan-cli`. Le joueur 1 ouvre `SP-FairfaxResidence?listen`, les autres l'adresse `$SERVER` (UDP 10480). Pour la session, `SwatGUIState.ini` passe en coopération LAN (`GameType=MPM_COOP`, `bLAN=True`) et `Swat4.ini` en fenêtre 1280×800 (`splitdeck_ini_values`) ;
  - **Source** (`<mod>/gameinfo.txt` et des cartes dans `<mod>/maps`, avec une API Steam) : variante `api+host`, juste après l'API isolée. Le joueur 1 lance `+sv_lan 1 +maxplayers 4 +map <carte>` (une carte connue, sinon la première qui n'est pas un fond de menu), les autres `+connect $SERVER` par l'adresse de la console (`splitdeck_join_lan`), comme les handlers Counter-Strike: Source et Insurgency.

  Ces recettes restent des hypothèses tant qu'une session ne les a pas confirmées.
- sans bibliothèque Steam de Valve (seulement l'émulateur livré avec l'édition, comme dans une édition de The Darkness II) : les versions d'interfaces de l'époque du jeu, lues dans une liste de l'émulateur de l'édition (`steam_interfaces.txt`, `steam_api.ini`, `rld.ini`, `SmartSteamEmu.ini`…), sinon dans l'exécutable lui-même (32 Mio au plus), au moins trois noms. Sans elles, l'émulateur répond avec les interfaces d'aujourd'hui.
- le moteur X-Ray (S.T.A.L.K.E.R. : `bin/xrEngine.exe` ou `bin/XR_3DA.exe` sous un dossier qui contient `fsgame.ltx`) : le jeu démarre depuis le dossier de `fsgame.ltx`, avec `-nointro -r2` (DirectX 9). Un lanceur posé à côté (`Stalker-COP.exe` du paquet GOG, qui rend la main aussitôt) cède la place au moteur. Quand `xrRender_R4.dll` est livré, une seconde variante `lan+r4` essaie `-r4` (DirectX 11).
- le code Unity du jeu lit `+connect_lobby` (`Assembly-CSharp.dll` ou `global-metadata.dat`, 128 Mio lus au plus par fichier) : la variante `api+lobby` (`splitdeck_steam_join_lobby`) est proposée en premier ; l'hôte crée sa partie, l'invité démarre dans son salon (CRACK, Schedule I, Invokyr).
- des sauvegardes ou des réglages dans le dossier du jeu : un dossier `Save`, `Saves`, `Savegame(s)`, `SaveData`, `Saved`, `Profile(s)`, `UserData`… à la racine, à côté de l'exécutable ou un niveau sous la racine (`<exe>_Data/SaveData`), ou un fichier `settings.json`, `options.ini`, `config.ini`, `*.sav`… à la racine ou à côté de l'exécutable. Toutes les variantes reçoivent `splitdeck_game_overlay: true`. Les journaux seuls ne comptent pas : les partager est sans conséquence ;
- la ligne `single-instance=` de Unity dans `<exe>_Data/boot.config` (désactivée pour la session, voir [Deux copies du même jeu](#deux-copies-du-même-jeu)) ;
- EasyAntiCheat ou BattlEye : un lanceur anti-triche choisi (`start_protected_game.exe`, `<Jeu>_BE.exe`…) cède la place à l'exécutable du jeu, nommé par `EasyAntiCheat/Settings.json` ou trouvé à côté ; confiance réduite.
- jusqu’à quatre redistribuables de l’édition (`_CommonRedist`, `_Redist`, `redist`…), dont Visual C++ (`vcredist*`, `VC_redist*`, `/q`), MSXML 4 (`msxml4*.exe`, `/quiet`) et OpenAL (`oalinst.exe`, `/s`). Les redistribuables 64 bits sont réservés aux jeux 64 bits. Proton fournit DirectX.
- un argument du jeu qui saute son propre avertissement Proton ou Linux (depuis le 22 décembre 2026) : `-` suivi de `No`, `Skip`, `Hide` ou `Disable`, de `Proton`, `Linux` ou `Wine`, puis de `Information`, `Info`, `Warning`, `Message`, `Dialog` ou `Popup`, en ASCII ou en UTF-16, respect de la casse, dans l'exécutable lancé (512 Mio lus au plus). Il est ajouté une fois aux `args` de toutes les variantes. Pioneers of Pagonia (.NET NativeAOT) ouvre sinon sa propre fenêtre « The game is currently running on Proton. », à laquelle personne ne peut répondre dans la session ; `-NoProtonInformation` la saute ;
- un écran partagé local déjà présent dans l'édition (depuis le 22 décembre 2026) : « Split Screen », « Split-Screen », « Local Co-op », « Couch Co-op » (avec ou sans tiret, toute casse, ASCII ou UTF-16) et, hors Unreal, le mot `Splitscreen`, dans les fichiers du jeu. Unity : `resources.assets`, `level*` et `sharedassets*.assets` de `<exe>_Data` ; Unreal : les `.pak` de `<Projet>/Content/Paks`, jamais l'exécutable ni `Engine/` (chaque build Unreal contient `SplitScreen` et `bDisableSplitScreen`) ; Godot : le `.pck` et l'exécutable ; autres moteurs : l'exécutable. 24 fichiers, 16 Mio depuis le début de chaque fichier et 64 Mio en tout au plus. Le fait `native_split_screen` et une raison en tête de liste le signalent (Mother Machine : « Play Split Screen » au menu) : pas de profil réseau si l'édition joue déjà à deux sur un écran. Ce n'est qu'un indice : aucune variante n'est retirée.
- les catégories de la fiche Steam (depuis le 23 décembre 2026) : quand l'App ID est connu, la boutique Steam est interrogée une fois (`https://store.steampowered.com/api/appdetails?appids=<App ID>&filters=categories`, 5 s au plus, seul l'App ID est envoyé, User-Agent générique). « Shared/Split Screen », « Shared/Split Screen Co-op » ou « Shared/Split Screen PvP » (catégories 24, 39, 37) passent en tête : `native_split_screen` vaut alors « catégorie Steam : … » et sa raison précède celle des fichiers. Slip & Skid et WheelMates proposent « Play Locally » / « Play Local » dans des paquets IoStore compressés que la lecture des fichiers ne voit pas. La réponse est gardée avec sa date dans `steam-categories.json` (dossier de données du plugin) et n'est pas redemandée ; un échec est silencieux (une ligne de journal), retenté au plus tôt un jour après. Même règle que l'indice des fichiers : aucune variante retirée, aucun avertissement avant lancement. Désactivé par `"enabled": false` dans `steam-categories.json` ou `SPLITDECK_STEAM_CATEGORIES=0` dans l'environnement de Decky. L'App ID 480 (Spacewar) n'est jamais demandé. Depuis le 24 décembre 2026, la même réponse sert aussi à la réalité virtuelle : « VR Only » (catégorie 54) bloque la mise en place automatique (Beyond Sandbox : hub en vue plate sans commande), « VR Supported » (53, 31) ajoute seulement une raison ; aucune requête de plus.
- le lanceur batch de l'édition (depuis le 23 décembre 2026) : les `.bat` et `.cmd` du dossier de l'exécutable et des deux dossiers au-dessus (jamais au-dessus du dossier du jeu ; 8 fichiers, 4 Ko par fichier au plus) sont lus, jamais exécutés. Ceux d'installateurs ou de redistribuables (`setup`, `install`, `vc_redist`, `dxsetup`, `_CommonRedist`…) sont ignorés. Si **un seul** lance l'exécutable choisi (chemin relatif au `.bat`, casse et `\` ou `/` indifférents, `%~dp0`, `start "" …`, `start /d`, `cd /d` ou `pushd` avant), le jeu démarre comme lui : dans le dossier du `.bat` (ou celui du dernier `cd`), avec ses arguments fixes placés avant ceux de fenêtre. `%*`, `%1`… et les redirections (`> log.txt`, `2>&1`) sont retirés. Un `.bat` qui fait autre chose (`set`, `call`, `if`, `&&`, un autre programme, une variable dans les arguments) n'est pas retenu, deux lanceurs candidats non plus. Le fait `bat_start` et la raison « lancé comme START.bat : dossier « … », arguments « … » » le signalent. Aquapark Tycoon : `START.bat` lance `bin\TycoonGame.exe --watermark %*` ; démarré depuis `bin`, le jeu s'arrêtait sur « Could not load Aquapark Tycoon data files ». Le dossier de X-Ray (`fsgame.ltx`) et celui d'Unreal quand l'exécutable `Shipping` remplace l'amorce restent ceux du moteur ; seuls les arguments sont repris.

**Les variantes, essayées dans cet ordre** :
1. API isolée ;
2. API isolée sans le serveur Photon local ;
3. API isolée avec EOS Reimagined ;
4. API isolée et chargeur du correctif réseau ;
5. Steam émulé avec l'API d'origine ;
6. chargeur du correctif réseau et Steam émulé ;
7. API expérimentale avec invitations ;
8. client Steam partagé.

Une édition protégée par SteamStub saute directement aux recettes qui gardent le chargeur. Quand la bibliothèque du correctif réseau contient le message « Steam is not launched » (anciens correctifs 32 bits), ces recettes reçoivent `splitdeck_steam_window` : le jeu démarre par le `steam.exe` de Proton, qui fournit la fenêtre « Steam » attendue. Sans chargeur, si le jeu garde sa bibliothèque Steam d'origine, la variante `steamclient` est proposée avec `splitdeck_steam_window` : le client émulé, démarré par `steam.exe`, passe SteamStub (Sniper Elite 3). Un correctif réseau « en enveloppe » (`ValveDll32` dans son `.ini`, sans `winmm`) reçoit la même variante avant le client Steam partagé ; si un `winmm.dll` est posé à côté de ce `.ini`, il est gardé (`winmm=n,b`), comme dans la recette GameDeck de Stronghold Crusader 2. Le jeu démarre dans le dossier de son exécutable, sauf si sa bibliothèque Steam est dans un dossier parent : il démarre alors dans ce dossier, comme avec Steam. Une instance tuée faute de mémoire est relancée en 960×600. Si tout échoue et qu'UMU-Proton 10 est installé, la chaîne reprend avec lui. Un jeu dont l'exécutable ou le `libcef.dll` importe `dxva2.dll`, absent de GE-Proton11-12 en 64 bits, reprend l'essai échoué sous UMU-Proton 10 avant toute autre variante (Blazing Sails). Une compilation Unreal de développement (`<Projet>.exe` dans `Binaries/Win64`) laissée à côté de `<Projet>-Win64-Shipping.exe` cède la place à ce dernier, sauf si `Manifest_NonUFSFiles_Win64.txt` la nomme (Trail & Error : « ObjectSerializationError … Bad export index »).

**Éditions Microsoft Store (GDK, UWP)**. Une édition avec correctif réseau est parfois celle du Microsoft Store plutôt que l'édition Steam (Mount & Blade: Warband 1.174, Rise of Nations: Extended Edition 1.0.16.2). Son jeu en ligne passe par Xbox Live, avec un vrai compte Microsoft par joueur : le `.ini` du correctif réseau de ces paquets ne contient qu'un `ProductId` (la licence du Store), et `GDK_Helper.bat` ou `UWP_Helper.bat` enregistrent le paquet sous Windows en mode développeur. Proton n'a ni Gaming Services ni connexion Xbox, et aucun émulateur libre ne donne une identité Xbox à chaque instance.

| Indice | Édition |
|---|---|
| `MicrosoftGame.config`, `XGameRuntime.Thunks.dll`, `XCurl.dll`, exécutable `WinGDK` | GDK |
| `AppxManifest.xml`, `AppxBlockMap.xml`, `AppxSignature.p7x` sans les précédents | UWP |
| `delivered_edition: "microsoft-store"` de la fiche GameDeck (rc853), sans ces fichiers | Microsoft Store |

Ce que fait le réglage automatique :
- **GDK qui appelle `xgameruntime.dll`** (fichier `XGameRuntime.Thunks.dll`, exécutable `WinGDK` ou nom de la bibliothèque dans l'exécutable), sans `xgameruntime.dll` dans le dossier : refusé. Windows fournit ce runtime par le paquet Gaming Runtime ; il manque sous Proton et le jeu s'arrête avant son menu (PEAK GDK : « Failed to load xgameruntime.dll. Error code: 126 »).
- **Sinon, sans API Steam** : variante `store-lan`, confiance faible. Pas d'émulateur Steam, le correctif réseau gardé tel que l'édition le charge (`onlinefix64=n`, `winmm=n,b` si son chargeur est là), et chaque joueur dans son propre réseau (`splitdeck_isolated_network`). Elle ne sert qu'aux jeux qui ont leur propre mode LAN ou IP directe.
- **`.ini` du correctif réseau qui nomme des App ID Steam** (`RealAppId`, `FakeAppId`) avec le chargeur : variante `store-steam` d'abord, chargeur gardé et Steam émulé par joueur, comme `of-steamclient`.
- **API Steam présente** (fichier Microsoft Store égaré dans une édition Steam, comme 7 Days to Die) : les recettes Steam habituelles.

Un échec « Failed to load xgameruntime.dll » est reconnu dans le journal (`gdk-runtime`).

**Après la session**, SplitDeck demande si les joueurs ont joué ensemble :
- « joué » : le réglage est enregistré comme handler dans `~/.local/share/splitdeck/handlers/auto-<jeu>/`. Un handler écrit à la main n'est jamais remplacé ;
- « rien » (le jeu n'a pas démarré) ou « séparés » (chacun dans sa partie) : la variante suivante est proposée.
- « séparés » : la même variante est d'abord relancée avec un réseau par joueur (`@net`), puis, si elle utilise l'émulateur Steam, avec les invitations automatiques (`@invite` : `splitdeck_steam_auto_send_invite` et `splitdeck_steam_auto_accept_invite`). L'émulateur de l'hôte invite les autres joueurs quand le jeu ouvre le dialogue d'invitation de Steam ; ceux des invités acceptent seuls. La variante « API expérimentale avec invitations » reçoit aussi l'envoi automatique. Toujours séparés : la même variante est relancée avec la jonction au salon de l'hôte (`@lobby` : `splitdeck_steam_join_lobby`). Les invités attendent le salon de l'hôte, puis démarrent avec `+connect_lobby <identifiant>`. Encore séparés : l'invitation au salon de l'hôte (`@friend` : `splitdeck_steam_lobby_invite`), pour les jeux qui ne rejoignent que par la liste d'amis Steam ; puis le réseau par joueur et, en dernier, `@net@friend`.
- une instance tuée faute de mémoire : la même variante en 960×600 (`@960`), puis avec la mémoire réduite (`@low`) : qualité la plus basse du moteur sur sa ligne de commande (Unity : `-screen-quality` suivi du niveau le plus bas que le jeu déclare dans `globalgamemanagers`, dans l’ordre `Very Low`, `Lowest`, `Low`, `Performant`, `Performance`, `Fastest`, `Fast` ; `Very Low` à défaut. Unity ignore un nom absent : Dirty Business, gabarit URP `High Fidelity`/`Balanced`/`Performant`, restait en `High Fidelity`) et mémoire vidéo annoncée par DXVK ramenée à 1 Gio (`DXVK_CONFIG=dxgi.maxDeviceMemory=1024;dxgi.maxSharedMemory=1024`), pour que le jeu choisisse des textures plus petites. Unreal : groupes `sg.*` à 0 par `-ExecCmds` ; `sg.ShadowQuality` n'y descend que sur un Unreal Engine 4 reconnu (`++UE4+`, version `4.N.N-…+++` dans l'exécutable, ou `Engine/Build/Build.version` en version majeure 4) et reste à 1 sinon : à 0, We Are So Dead (UE5) s'arrêtait en 15 s sur une assertion de `ShadowRendering.cpp` (22/12/2026). Preuves d'Unreal Engine 5 (23/12/2026, WheelMates, projet Lyra non reconnu) : nom de branche `++UE5+` ou `+UE5-`, chaîne de version `5.N.N-<changelist>+++<branche>` quel que soit le nom de branche, variables de console `r.Lumen.` / `r.Nanite.` (ANSI ou UTF-16, 512 Mo de l'exécutable lus au plus), table IoStore `.utoc` de `<Projet>/Content/Paks` en version 4 ou plus (Unreal 4.26 et 4.27 écrivent 2 et 3 : un `.utoc` seul ne prouve rien), `Engine/Build/Build.version` en version majeure 5. Version non établie : ombres à 1, le niveau le plus bas sans risque pour les deux moteurs.
- carte graphique presque pleine (22/12/2026, `vram`) : pendant la session, l'exécuteur relève la mémoire vidéo occupée toutes les 5 s par le sysfs d'amdgpu (`/sys/class/drm/card*/device/mem_info_vram_used` et `mem_info_vram_total`), sinon toutes les 10 s par `nvidia-smi` (lancé sans l'attendre, arrêté au-delà de 3 s ; rien n'est relevé si l'outil manque). Le pic est gardé dans `session.json` (`vram_peak` : `used_mib`, `total_mib`) et le journal de session écrit une seule ligne dès 94 % de la carte (« mémoire vidéo presque pleine : 7 773 / 8 192 Mio »). Un essai en échec (arrêt précoce, image noire, « rien », erreur) avec un tel pic suit la même échelle qu'une instance tuée : `@960`, puis `@low`. Une session réussie ou indécise n'est pas touchée, et une cause lue dans un journal ou une bibliothèque manquante reste prioritaire. Origine : deux Pioneers of Pagonia (D3D12 par vkd3d) occupaient 7,8 des 8 Go d'une carte NVIDIA ; l'interface de Steam (steamwebhelper) s'est arrêtée dans le pilote NVIDIA puis a redémarré, les jeux continuaient. Ce plantage de Steam n'est pas détecté.
- jeux arrêtés seuls en moins de 120 s (`early-exit`) : si l'édition livre des redistribuables, la même variante est d'abord relancée une fois avec le suffixe `@redist` (`splitdeck_prefix_setup`). Ils restent installés dans le préfixe de chaque joueur pour les variantes suivantes.
- boîte « INTERFACE=… CALLER FN=… » de l'émulateur dans le journal (`steam-interface`) : la même variante est relancée une fois avec le suffixe `@exe`, interfaces lues dans l'exécutable.
- « rien » alors que les jeux ont tourné (ils ne se sont pas arrêtés seuls avant 120 s) : une fenêtre attendait peut-être chez chaque joueur. La même variante est d'abord relancée avec le suffixe `@dialog` (`splitdeck_launch_dialog: true` et `splitdeck_keep_window`), une fois par série d'essais. Elle n'est pas proposée quand le réglage répond déjà à une fenêtre (Unity ou ressources).
- « l'image reste noire, blanche ou figée » alors que les jeux ont tourné : la même variante est relancée avec une seule variante graphique à la fois, puis la chaîne reprend avec les variantes suivantes. Ordre :
  1. `@60` : sans la limite de 30 images par seconde. L'écran virtuel de gamescope passe de 29,83 Hz à 60 Hz ; d'anciens jeux choisissent leur mode d'affichage par sa fréquence (Resident Evil 5 : `RefreshRate=60Hz`). C'est la seule piste qui vaut pour tous les rendus, d'où sa place ;
  2. `@d3dx` : le DirectX du jeu (`DXSETUP.exe /silent`, livré dans `_CommonRedist`, `Redist` ou `DirectX` avec ses archives d3dx ou d3dcompiler), installé une fois dans le préfixe de chaque joueur par `splitdeck_prefix_setup`, avec `d3dx9_NN` et `d3dcompiler_NN` en natif d'abord (`n,b`). Proposée seulement quand l'exécutable nomme ces bibliothèques. Piste connue pour les effets compilés au démarrage (Mount & Blade: Warband, fenêtre « postFX.fx ») ;
  3. `@defer` : DXVK crée ses surfaces au premier affichage (`d3d9.deferSurfaceCreation`, `dxgi.deferSurfaceCreation` dans `DXVK_CONFIG`), pour les jeux qui créent leur rendu sur une fenêtre pas encore visible ;
  4. `@wined3d` : rendu WineD3D (OpenGL) à la place de DXVK (`PROTON_USE_WINED3D=1`).

  Un jeu Godot essaie d'abord `@vulkan` : `--rendering-driver vulkan` à la place d'un autre pilote de rendu. Un Godot 4 livré en Direct3D 12 reste noir sous Proton (Slay the Spire 2, version 0.111 : `swap_chain_resize … ERR_CANT_CREATE` dans `godot.log`) ; en Vulkan, les deux joueurs ont atteint le menu (22/12/2026). La variante n’est jamais appliquée d’office.

  Les bibliothèques que l'exécutable nomme (`d3d9.dll`, `dxgi.dll`, `opengl32.dll`…) sont lues dans l'exécutable, sans rien exécuter : un jeu OpenGL ou Vulkan ne reçoit que `@60`. Les autres suffixes de l'essai (`@960`, `@net`, Proton) sont gardés.

**Limites** :
- La conversion manette ne vise que les jeux sans aucune lecture de manette : un profil sur mesure (touches du jeu) reste plus confortable que `generic`.
- Le parcours de jonction dans le jeu (héberger, code, invitation) reste à faire par les joueurs.
- Les services d'éditeur (PlayFab, comptes) sont seulement signalés.
- Les sauvegardes rangées ailleurs que dans les dossiers et fichiers ci-dessus ne sont pas détectées. Les prérequis Visual C++ ne le sont que s'ils sont livrés dans le dossier du jeu.

Premier jeu qualifié par cette voie : Shieldwall (9 décembre 2026), lancé avec la première variante.

**Repère « Prêt à deux »** (0.3.316) : chaque jeu de `get_state` porte un booléen `ready_for_two`, lisible par un autre plugin via `get_state`. Il vaut `true` pour un jeu essayé à deux sur la console et jouable à la manette sans pointeur : un handler fourni avec SplitDeck qui porte sa note de qualification (`splitdeck_notes`), ou un réglage automatique enregistré après la réponse « Oui, on a joué ensemble » (source `auto`). Il vaut `false` pour un handler en erreur, un handler du joueur ou de PartyDeck, les profils automatiques non enregistrés, et les jeux dont la conversion manette pilote un pointeur (A fait le clic gauche, comme `generic`). Depuis 0.3.327, il vaut aussi `false` pour un jeu dont le profil déclare `splitdeck_needs_mouse` ; `tried_for_two` dit alors seulement que le jeu a été essayé à deux, et `needs_mouse` qu'une souris est nécessaire.

## Exemples commentés

### R.E.P.O. — Unity Mono, Photon PUN (`repo-network`)

- API isolée sur `REPO_Data/Plugins/x86_64/steam_api64.dll`, qui est l'original : il sert aussi de source d'interfaces.
- `onlinefix64=d` coupe le chargeur du correctif réseau et son `PhotonIntegration`.
- `splitdeck_photon_server: true` : les deux joueurs passent par le serveur Photon de la console.
- « JOIN FRIEND » ouvre l'overlay Steam : les notes renvoient à la liste publique des serveurs.

### House Flipper 2 — Unity IL2CPP, Photon Realtime (`house-flipper-2-network`)

- Même recette que R.E.P.O.
- Sur le nuage Photon, l'API isolée échouait avec « CustomAuthenticationFailed » ; le serveur local règle ce refus.
- Jonction par code de salon à six lettres.

### Hammerting — moteur maison, EOS (`hammerting-network`)

- API isolée sur `steam_api64.dll` à la racine, interfaces lues dans `steam_api64.cdx`.
- `splitdeck_eos_paths: ["EOSSDK-Win64-Shipping.dll"]` : sans EOS Reimagined, « Create Lobby » ne fait rien.
- Jeu à la souris : `splitdeck_input_map: "hammerting"` et `splitdeck_input_map_only: true`.
- L'invité rejoint le salon **avant** que l'hôte lance la partie.

### Out of Ore — Unreal Engine 4, sessions Steam (`out-of-ore-network`)

- `exec` vise directement `OutOfOre/Binaries/Win64/OutOfOre-Win64-Shipping.exe`, arguments Unreal.
- API isolée sur `Engine/Binaries/ThirdParty/Steamworks/Steamv151/Win64/steam_api64.dll`, interfaces dans `steam_api64_o.dll`.
- Conversion `outofore` exclusive.

### Roots of Pacha — Unity Mono, Photon PUN (`roots-of-pacha-network`)

- Même recette que R.E.P.O., manettes natives.
- Avec le nuage Photon, l'invité chargeait puis revenait au menu ; le serveur local l'a résolu.
- Jonction par le « Cave ID » à six lettres.

### Slay the Spire 2 — Linux natif, Godot (`slay-the-spire-2-network`)

- `exec: "SlayTheSpire2"` : jeu natif, pas de Proton.
- `splitdeck_steam_api_paths: ["data_sts2_linuxbsd_x86_64/libsteam_api.so"]` : l'émulateur choisit la version 32 ou 64 bits d'après le fichier du jeu.
- `--resolution $WIDTHx$HEIGHT` : remplacement textuel des variables.
- Rendu `[960, 600]`, 30 images/s, départs espacés de 8 s.

### Killing Floor — Linux natif, serveur dédié (`killingfloor-network`)

- `splitdeck_workdir: "System"` : le jeu démarre depuis son dossier `System`.
- `splitdeck_server` lance le serveur du jeu avec la bibliothèque Steam de l'émulateur (`$STEAM_EMULATOR/api32`) et ses propres réglages dans `$SERVERHOME`.
- `splitdeck_join` UDP 7707 et `args: "$SERVER?Name=$PROFILE"` : connexion automatique, et la partie est annoncée à DeckLink.
- API isolée sur `System/libsteam_api.so` ; conversion `killingfloor` (le jeu ne lit aucune manette sous Linux).

## Dépannage

Le journal de la dernière session est `session.log`, dans le dossier de données de SplitDeck (`~/homebrew/data/SplitDeck/` sous Decky) ; les trois précédentes sont gardées en `.1` à `.3` (`runner.rotate_log`). Chaque joueur a son `player<N>.log`, le serveur son `server.log`.

### Avis affichés avant la session

| Avis | Cause | Que faire |
|---|---|---|
| « Exécutable protégé par SteamStub … (« Application load error 3:0000065432 ») » | section `.bind` dans l'exécutable (`steam_api.steamstub`) | recette SteamStub : garder le chargeur du correctif réseau (`winmm=n,b;onlinefix64=n`) avec l'API isolée ; sinon Steam partagé |
| « Édition … liée à un compte Epic (EOSAuthWrapper) … » | `[EOSAuthWrapper]` dans le `.ini` du correctif réseau ou `EOSAuthLauncher.exe` (`steam_api.eos_auth`) | `splitdeck_eos_paths` ; l'avis disparaît alors |
| « Le paquet indique un lancement par « … » (launch_data.of) » | l'exécutable ou les arguments diffèrent de `launch_data.of` | reprendre l'exécutable et les arguments indiqués |
| « Le jeu passe par Photon (salons PUN/Realtime) … » | fichiers ou métadonnées Photon (`services.detect`) | `splitdeck_photon_server` |
| « <fichier>.ini force le mode hors ligne de Photon ([Photon] OfflineMode) … » | INI du jeu avec `[Photon] OfflineMode` autre que `false`, serveur Photon local actif (`services.offline_notices`) | `splitdeck_ini_values` avec `OfflineMode` à `false` |
| « Photon Fusion, Bolt ou Quantum … » | couche non couverte | peu de chances |
| « Photon Chat présent … » | Photon Chat livré avec PUN (`services.detect`) | si les groupes ou codes échouent : salle par liste ou nom, sinon peu de chances |
| « Unity Relay ou Lobby … » | salons du nuage Unity | essayer tel quel ; aucune solution locale |
| « Mirror, FishNet ou Netcode for GameObjects sans transport Steam reconnu … » | cadriciel réseau sans transport Steam | Host/Join par IP ou liste LAN du jeu ; `splitdeck_isolated_network` si port fixe |
| « GameSpy : ses serveurs maîtres sont fermés … » | SDK GameSpy dans l'exécutable ou une DLL | LAN du jeu avec `splitdeck_isolated_network` ; `splitdeck_hosts` |
| « PlayFab : … » ; « Unity Gaming Services … » | service qui exige un vrai ticket Steam | peu de chances |
| « Édition Microsoft Store (GDK ou UWP) … » | jeu en ligne par Xbox Live | mode LAN ou IP du jeu avec `splitdeck_isolated_network` ; sinon l'édition Steam |
| « Anti-triche (EasyAntiCheat ou BattlEye) présent … » | dossier `EasyAntiCheat`/`BattlEye` ou leurs bibliothèques dans le dossier du jeu (`anticheat.detect`) | rien : le jeu tourne sans ; ses serveurs officiels refusent les joueurs, son LAN ou le correctif de l'édition peut les réunir |
| « Unity « instance unique » (boot.config) : désactivée pour la session … » | ligne `single-instance=` dans `<exe>_Data/boot.config` (`single_instance.prepare`) | rien : une copie sans cette ligne est montée en lecture seule ; un handler qui substitue lui-même `boot.config` garde son fichier |

### Messages fréquents

| Message ou symptôme | Cause | Que faire |
|---|---|---|
| « Application load error 3:0000065432 » | protection SteamStub sans vrai client | recette SteamStub ; sinon `splitdeck_share_steam_client` |
| Chaque joueur reste devant une fenêtre « <Jeu> Configuration » (« Play! », « Quit ») | fenêtre de configuration d'un jeu Unity 4.x à 2019.2 ; aucun argument ne la saute | `splitdeck_unity_dialog: true` |
| Chaque joueur reste devant une petite fenêtre de choix (moteur de rendu, résolution) et son bouton « OK » | fenêtre de lancement du jeu (Total War: SHOGUN 2 : « DirectX 9 » / « DirectX11 ») | `splitdeck_launch_dialog: true` ; sans bouton radio ni liste, `{"button": "…"}` |
| Boîte « Error : Steam is not launched. » au démarrage | ancien chargeur de correctif réseau 32 bits : il cherche une fenêtre « Steam » que `umu.exe` ne crée pas | `splitdeck_steam_window: true` |
| « CustomAuthenticationFailed » (code 32755) | le nuage Photon vérifie un ticket Steam que l'émulateur ne produit pas | `splitdeck_photon_server` ; garder `onlinefix64=d` |
| « MaxCcuReached » | le compte Photon partagé du correctif réseau de l'édition est plein | même réponse : serveur Photon local |
| « DnsExceptionOnConnect », régions remplacées par des identifiants | observé avec le chargeur du correctif réseau de R.E.P.O. | couper le chargeur (`onlinefix64=d`) et utiliser le serveur local, comme `repo-network` |
| « Ticket for other app », « AuthenticateUserTicket error » | PlayFab | pas de remplaçant |
| Le jeu se relance et quitte avec le code 0 | mauvais `steam_appid` | reprendre `RealAppId` du `.ini` du correctif réseau |
| Erreur `GetSteamController` / interfaces au démarrage | versions d'interface absentes | `splitdeck_steam_interfaces_source` vers la bibliothèque d'origine |
| « Library dxva2.dll … not found » | absent de GE-Proton11-12 | `splitdeck_proton: "UMU-Proton-10.0-4"` |
| « Émulateur Steam demandé sans identifiant Steam du jeu » | `steam_appid` absent ou écrit entre guillemets | nombre entier sans guillemets |
| « API Steam absente du jeu : … » | chemin faux ou casse différente | recopier le chemin exact |
| « La source choisie ne contient aucune interface Steam reconnue » | la source est un chargeur | choisir le fichier `.of`, `.cdx`, `.org`, `_o.dll`… |
| « Proton introuvable : … » | version absente de la console | l'installer, ou changer `splitdeck_proton` |
| « Deux joueurs auraient le même profil » | noms de joueurs identiques une fois nettoyés | noms distincts |
| « Initialisation du joueur N échouée » | `splitdeck_first_run_args` n'a pas rendu 0 en 90 s | vérifier `player<N>-first-run.log` |
| « Lanceur anti-triche (EasyAntiCheat ou BattlEye) : … choisir l’exécutable du jeu : « … » » | l'exécutable du handler est le lanceur anti-triche, sans correctif réseau à côté | mettre dans `exec` l'exécutable indiqué |
| Le second joueur quitte aussitôt (« already running », « SingleInstance ») | jeu natif Linux qui se veut seul ; sous Proton chaque joueur a déjà son `wineserver` | voir [Deux copies du même jeu](#deux-copies-du-même-jeu) |
| Les joueurs partagent réglages ou sauvegardes ; l'un écrase l'autre | le jeu écrit dans son propre dossier | `splitdeck_game_overlay: true`, ou `splitdeck_profile_dirs` pour quelques dossiers connus |
| Fenêtre d'un terminal dans l'écran d'un joueur | ancienne version : `xdg-open` sans navigateur | corrigé : `BROWSER=true` est imposé |
| Un client Steam complet s'installe dans le profil d'un joueur | ancienne version : clavier Steam de SDL3 ou lanceur Steam appelé depuis le bac à sable | corrigé : SplitDeck retire `SDL_ENABLE_STEAM_SCREEN_KEYBOARD` et remplace les lanceurs Steam par `/dev/null` (`plan.build`) |

### Un invité ne voit pas l'hôte

Vérifier dans cet ordre :

1. **Même identité.** Avec `splitdeck_share_steam_client`, les deux joueurs ont le même compte Steam ; beaucoup de jeux refusent alors l'invité (« UserId … already joined »). Passer à l'API isolée.
2. **Filtre réseau local.** L'émulateur filtre les connexions hors réseau local : un service en ligne (Photon, réglages) n'est pas joint. Ajouter `splitdeck_steam_allow_internet: true` (Content Warning).
3. **Service de l'éditeur.** Le nuage Photon, PlayFab ou un serveur maison ne voient pas les identités émulées (Roots of Pacha avant le serveur Photon local). Le journal du jeu nomme le service.
4. **Ordre des actions.** Certains salons se ferment quand l'hôte lance la partie : l'invité rejoint avant (Hammerting).
5. **Invitation seulement.** Sans liste ni code, il faut l'overlay : `splitdeck_steam_api_variant: "experimental"`, `splitdeck_steam_overlay: true`, éventuellement `splitdeck_steam_auto_send_invite` et `splitdeck_steam_auto_accept_invite`. Sans overlay : `splitdeck_steam_join_lobby`, si le jeu lit `+connect_lobby` (chercher cette chaîne dans l'exécutable ou, pour Unity IL2CPP, dans `global-metadata.dat`). Sinon, si le jeu ne rejoint que par la liste d'amis (`OnGameLobbyJoinRequested`, `GameLobbyJoinRequested_t`) : `splitdeck_steam_lobby_invite`.
6. **Adresse locale.** Un moteur Source refuse 127.0.0.1 : `splitdeck_join_lan`. Un moteur qui confond deux clients de la même adresse : `splitdeck_local_hosts`.
7. **Conflit de port.** Deux préfixes Wine sur le même port client : passer l'un par une autre adresse (Tinkertown : boucle locale et adresse réseau,).
8. **Ami à distance.** Les salons de l'émulateur se découvrent par diffusion sur le réseau local : un ami chez lui ne les voit pas.

### Deux copies du même jeu

Ce qui sépare déjà deux instances, et ce qui reste à la charge du handler. Wine ouvre un serveur par préfixe, nommé d'après le périphérique et l'inode du préfixe (`/tmp/.wine-<uid>/server-<périphérique>-<inode>`) : lors d'un essai, chacun des 66 préfixes de joueurs avait le sien.

| Collision | Chez SplitDeck | Si le jeu bute quand même |
|---|---|---|
| Mutex nommé (`CreateMutex`), recherche de fenêtre par classe ou titre (`FindWindow`), objets `Global\` | un préfixe Proton par joueur, donc un `wineserver` par joueur : ces objets n'existent que dans le serveur du joueur. Aucun réglage nécessaire | — |
| Registre (réglages, `PlayerPrefs` Unity sous Windows, clés de produit) | `user.reg` et `system.reg` dans le préfixe de chaque joueur | rien n'est recopié du préfixe de GameDeck : une clé qu'un installateur y a posée manque au joueur ; un programme du jeu lancé par `splitdeck_prefix_setup` peut la reposer, ou `splitdeck_registry` l'écrire directement |
| Fichiers de `HOME`, `AppData`, `Documents`, `PlayerPrefs` Unity sous Linux (`~/.config/unity3d`) | un `HOME` et un préfixe par joueur | — |
| Fenêtres X11 d'un jeu natif (recherche de fenêtre, sélections) | un serveur X (gamescope) par joueur | — |
| Instance unique de Unity (`single-instance=` dans `boot.config`) | désactivée pour la session, par une copie montée en lecture seule (Across the Obelisk) | — |
| Verrous et sockets dans `/tmp` | — | `splitdeck_private_tmp` |
| Fichiers écrits dans le dossier du jeu (réglages, sauvegardes, verrous) | le réglage automatique pose `splitdeck_game_overlay` quand il les voit | `splitdeck_game_overlay`, `splitdeck_profile_dirs`, `splitdeck_profile_workdir` |
| Port fixe, adresse IP, sockets abstraits | — | `splitdeck_isolated_network` (un réseau par joueur), `splitdeck_local_hosts` |
| Identité Steam | un émulateur Steam par joueur (`use_goldberg`) | `splitdeck_share_steam_client` donne au contraire le même compte aux deux |
| Cache de shaders | Mesa : un cache commun, conçu pour plusieurs processus (le second joueur profite du premier). DXVK 3 (GE-Proton 11) n'a plus de cache d'état. vkd3d-proton (Direct3D 12) écrit `vkd3d-proton.cache` dans le dossier courant, commun aux joueurs | `splitdeck_game_overlay` : un cache par joueur |
| Clé de produit identique, vérifiée par le serveur du jeu (Call of Duty 2 et 4 : « Key Code is not valid ») | — | aucune réponse générique : il faut deux clés |
| Anti-triche EasyAntiCheat ou BattlEye | lanceur refusé, présence signalée | voir l'avis ci-dessus |
| Nom de machine, service D-Bus de session | communs aux joueurs | aucun cas observé ; non traité |

### Mémoire insuffisante (OOM)

Symptôme : la session s'arrête d'un coup. SplitDeck note le compteur `oom_kill` du noyau au début de la session ; s'il a augmenté quand l'exécuteur disparaît, il écrit « session arrêtée par le système : mémoire insuffisante (OOM du noyau) » (`runner.oom_kills`, `runner.reconcile_status`).

Ce que SplitDeck fait déjà :

- attend jusqu'à 60 s que 3 Gio soient libres avant chaque joueur ;
- crée les préfixes Proton l'un après l'autre.

Ce que le handler peut faire :

- réduire `splitdeck_render_size` (`[960, 600]`) et garder `splitdeck_fps_limit: 30` ;
- allonger `pause_between_starts` pour que le premier jeu finisse de charger ;
- indiquer dans `splitdeck_notes` la qualité graphique à choisir (Low) dans chaque instance.

Côté console : fermer les autres applications ; un échange (swap) temporaire a été nécessaire pour plusieurs jeux lourds. Un handler n'en ajoute jamais.

### Pour aller plus loin

- [Choisir l'installation d'un jeu](INSTALLATIONS.md) : GameDeck, handler personnel.
- [README](../README.md) : installation et utilisation.
