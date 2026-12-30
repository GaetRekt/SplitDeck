# Changelog

**Français** · [English](CHANGELOG.en.md)

Les changements de chaque version, de la plus récente à la plus ancienne.

## 0.3.328 — la liste des jeux libres revient dans le dépôt public (30 décembre 2026)

### Corrections

- La liste des jeux libres en réseau (`docs/sources/jeux-libres-reseau.json`), que GameDeck lit sur la branche `main`, revient dans le dépôt public : la 0.3.327 l’avait retirée et six jeux (Hypersomnia, Veloren, Warsow, World of Padman, IONFALL, Tinybox) ne s’installaient plus.


## 0.3.327 — correctifs après les essais sur console, cinq jeux de plus (30 décembre 2026)

### Ajouts

- Nouveaux profils de jeu : Pumping Simulator, A House of Thieves, First Class Escape: The Train of Thought, Fear Therapy, Hellcoming.

### Modifications

- **slirp4netns 1.3.8** : le réseau propre à chaque joueur utilise slirp4netns `v1.3.8` (au lieu de `v1.3.7`), construit sur libslirp 4.9.8 ; aucun changement de fonctionnement annoncé en amont. Il est téléchargé de nouveau à la première session qui en a besoin.
- **Disposition à la plus grande image** : à deux joueurs, la page présélectionne la disposition où l’image du jeu couvre le plus l’écran, d’après sa taille de rendu. Veloren (960×600) occupait 45 % de la largeur en haut/bas sur un écran 1920×1080 : il s’ouvre maintenant en gauche/droite. Un jeu rendu à la taille de sa case garde haut/bas ; une disposition choisie par les joueurs reste la leur.
- **Présence DeckLink** : le nom annoncé est le titre du jeu seul (« Hypersomnia » au lieu de « Hypersomnia (network) (écran partagé · 2 joueur(s)) ») ; « Écran partagé · 2 joueurs » passe dans un champ à part (`activity.mode`) et en tête de `joinReason`, sans « joueur(s) ». `releaseInfo` porte la version du jeu installé (build Steam) et n’est plus envoyé quand elle est inconnue ; la version de SplitDeck reste `providerVersion`. `lanInfo.game` garde le nom du profil, qui sert à la jonction.
- **GE-Proton11-20 pour les vidéos d’introduction Unreal** : le réglage automatique lance un jeu Unreal à vidéos Media Foundation sous GE-Proton11-20 quand il est installé (vidéos qui saccadaient ou restaient figées, gels aléatoires des programmes à plusieurs fenêtres X11 corrigés en amont), sinon sous GE-Proton11-19 comme avant. L’avis affiché quand aucun des deux n’est installé les nomme tous les deux. Le Proton par défaut reste GE-Proton11-12.

### Corrections

- **Manettes renumérotées et raccourci « Jeu à deux »** : le raccourci Steam, qui rejoue la dernière préparation, retrouve chaque manette avant de lancer (même numéro de série, sinon même port et même modèle, sinon même modèle dans l’ordre d’origine pour des manettes identiques) et réécrit ses nœuds `eventN`, `jsN` et `hidrawN` dans le plan. Après un redémarrage ou un rebranchement, la partie ne s’arrête plus aussitôt et ne donne plus une manette au mauvais joueur. Une manette introuvable arrête la session avant tout lancement, avec une ligne de `session.log` et un message à l’écran : « Manette du joueur 2 introuvable : repassez par Jeu à deux › Lancer ». Les plans préparés avant cette version se rejouent comme avant tant que leurs nœuds existent.
- **Sauvegardes gardées quand Steam change de langue** : les profils portaient le nom affiché (« Joueur 1 » ou « Player 1 ») ; après un changement de langue, chaque jeu repartait de zéro. SplitDeck reprend maintenant les sauvegardes existantes, quelle que soit la langue. Si les deux dossiers existent déjà, celui de la langue actuelle est utilisé, comme avant ; rien n’est déplacé ni fusionné, et le journal de session le signale.
- **Aucune manette branchée à l’ouverture de la page** : la section « 3 · Manettes » restait vide, sans la ligne « il en manque », et Lancer restait actif ; les joueurs et le nombre de manettes manquantes s’affichent maintenant, et Lancer attend une manette par joueur.
- **Applications Flatpak qui se fermaient après une session (RetroArch)** : le KWin imbriqué prenait la prise d’affichage par défaut `wayland-0` et la laissait, sans rien derrière, à la fin de la session ; une application Flatpak qui accepte Wayland (RetroArch) s’y connectait et se fermait en deux secondes. KWin reçoit maintenant un nom de prise propre à la session (`splitdeck-<numéro>`, si la version installée l’accepte), et les prises et verrous laissés par la session (KWin, gamescope des joueurs, Xwayland) sont retirés à la fin de la session, au lancement suivant et au chargement du plugin, même après un arrêt forcé ; une prise encore servie n’est jamais retirée. À l’arrêt, les jeux sont fermés avant leur gamescope (jusqu’à 1,5 s), pour qu’il se termine de lui-même.
- **Affichage des performances de Steam perdu après une session** : à la fin d’une session, s’il est trouvé arrêté (`gamescope-mangoapp.service` en échec), il est relancé et le journal de session le dit. Les gamescope des joueurs démarrent depuis un dossier à eux, pour ne plus écrire dans la file de messages lue par celui du mode Jeu ; ce lien avec les plantages observés reste à confirmer.
- **Édition Linux lancée comme l’édition Windows** : SpeedRunners installé par Steam en édition Linux (`SpeedRunners.bin.x86_64`, `lib64/libsteam_api.so`) partait sous Proton avec `SpeedRunners.exe`, affichait « There was a problem initializing Steam » et la session restait en cours. Avant tout lancement, SplitDeck vérifie maintenant l’édition installée : un exécutable absent, ou une édition Linux (lanceur natif du même nom avec un `.exe` .NET ou la seule bibliothèque Steam Linux), refuse la session avec la raison, affichée sur la page avant « Lancer » : « Édition Linux installée (SpeedRunners.bin.x86_64) : ce profil de jeu lance l’édition Windows (SpeedRunners.exe) sous Proton… ». Aucun autre profil n’est pris à sa place.
- **Souris nécessaire dite avant « Lancer »** : la fiche du jeu affiche « souris nécessaire » ou « à la manette » à côté de « Essayé à deux sur cette console ». Nouvelle clé de profil `splitdeck_needs_mouse`, posée pour Veloren (réseau), qui n’est plus marqué « Prêt à deux ».
- **Aide de saisie de texte** : l’explication de Select + Y ne s’affiche que si la console peut taper (xdotool présent) ; sinon la page dit « Saisie de texte à la manette indisponible : xdotool absent de la console ».


## 0.3.326 — seize jeux de plus, jonction EOS automatique (29 décembre 2026)

### Ajouts

- Nouveaux profils de jeu : Dollhouse, Mad Experiments 2: Escape Room, Entropy Survivors, Parkour Tag, Survival Vacancy, Constructor Plus, Dungeon of the Endless, Escape from Kyoto House, Your Only Move is Hustle, Bombernauts, DeadPoly, Deducto 2, Zombie Builder Defense 2, Everwind, Good Company, Bladenet.
- **Émulateur EOS à jour** : SplitDeck livre EOS Reimagined `v0.1.0-alpha.2-splitdeck.8`, bâti sur la dernière version publiée en amont (`v0.1.0-alpha.2`) au lieu de `v0.1.0-alpha.1`. Apports de l’amont pour les jeux Epic : salons refaits (jonction confirmée par l’hôte et répétée en cas de perte, la partie ne s’ouvre qu’avec l’état complet du salon, changement d’hôte), recherches de salons et de sessions plus complètes (listes, parties de texte, expressions régulières, tri par distance), connexions P2P qui survivent à une coupure brève du réseau et préviennent le jeu (`ConnectionInterrupted`), joueurs qui se retrouvent plus vite au lancement, appels Connect par identifiant d’appareil (`CreateDeviceId`, `CreateUser`) et jetons d’identité signés et vérifiables, un ami parti reste dans la liste (un jeu Unreal plantait quand le même joueur partait deux fois), arrêt du jeu sans plantage de la bibliothèque. Sept des treize corrections propres à SplitDeck restent nécessaires et sont reportées ; les six autres sont désormais faites en amont. Un joueur muet reste 60 s sur le réseau, le temps qu’un jeu Unreal charge un niveau (réglable par jeu avec `EOSR_PEER_TIMEOUT_SECONDS`). Les consoles d’une même partie doivent toutes avoir cette version. Premier gain vérifié : Entropy Survivors, dont l’invité restait sur « Connecting to », rejoint maintenant la partie de l’hôte.
- **Archive gardée par l’installeur** : une grande archive à côté du jeu ne bloque plus le lancement quand le programme de désinstallation de l’installeur (`unins000`) est présent ; le jeu lit ses données dans l’archive (Block Fortress 2, `assets/main.zip`). Un simple avertissement reste affiché.
- **Jonction EOS automatique** : nouvelle clé `splitdeck_eosr_auto_join`, pour les jeux Epic dont l’invité ne rejoint que par un code d’invitation tapé à la main ou par l’overlay Epic. Une fois les jeux lancés, SplitDeck s’adresse au service de contrôle local d’EOS Reimagined de chaque invité, attend que le salon du joueur 1 y apparaisse, puis le fait rejoindre, comme une invitation acceptée. Une ligne de `session.log` donne le résultat pour chaque invité ; jusqu’à quatre joueurs. Vérifié à la main avec Everwind.

### Corrections

- **Réglages en lecture seule d’une session précédente** : un réglage que SplitDeck verrouille dans le préfixe d’un joueur est retiré à la session suivante qui ne le déclare plus, s’il n’a pas changé depuis (rendu seulement modifiable sinon). Les joueurs génériques gardent leur préfixe d’une variante à l’autre : le `Engine.ini` de la variante `@ipnet` (sockets P2P coupés) restait chez Everwind lancé ensuite en `api+eosr`, et chaque jonction échouait (« AddressResolutionFailed »).


## 0.3.325 — seize jeux de plus, multijoueur GOG Galaxy (28 décembre 2026)

### Ajouts

- Nouveaux profils de jeu : Krampus is Home, The Experiment: Escape Room, Fireworks Mania, Powerlust, Volcanoids, Escape First 2, Forsaken Frontiers, Everdream Valley, iDigging, Monster Care Simulator, Dagger Directive, Rival Stars Horse Racing: Desktop Edition, REKKR: Sunken Land, Praetorians HD Remaster, No Fair Play.
- **Éditions GOG en multijoueur Galaxy** : nouvelle clé `splitdeck_galaxy_lan`. SplitDeck lit la version du SDK GOG Galaxy du jeu, télécharge UniverseLAN (MIT) construit pour cette version, monte sa bibliothèque à la place de celle du jeu pendant la session, donne à chaque joueur son nom et son identifiant Galaxy, et lance son serveur sur la console, sans fenêtre. Aucun compte GOG ni client Galaxy. Le réglage automatique le propose en premier pour une édition GOG dont la version du SDK est prise en charge, et après un refus de connexion Galaxy. La session annonce son serveur à DeckLink (UDP 19486) ; la jonction depuis une autre console n’a pas encore été essayée.
- Nouveaux profils : Core Keeper (édition GOG, multijoueur Galaxy), jonction par le Game ID de l’hôte ; Aragami (édition GOG), salon public de l’hôte.
- **Photon sans Steam** : pour un jeu sans bibliothèque Steam dont les salons passent par Photon (Powerlust), le réglage automatique propose d’abord le serveur Photon local, puis le nuage Photon de l’éditeur, avant le LAN avec un réseau par joueur ; il ne proposait que ce dernier.
- **Jeux GZDoom** : le réglage automatique reconnaît un jeu livré sur GZDoom (`gzdoom.pk3` à côté de l’exécutable) ; le joueur 1 héberge par `-host`, les autres le rejoignent par `-join`, et la partie coopérative démarre seule (REKKR: Sunken Land).
- **Édition Epic du catalogue** : quand le jeu attend les arguments du lanceur Epic (« No argument named -epicusername », Verdun avec correctif réseau), le réglage automatique s’arrête avec la raison connue au lieu d’enchaîner les recettes Steam.
- Avec UniverseLAN, la session ne montre plus l’avertissement sur le ticket Steam du nuage Photon, ni le réglage automatique celui qui disait Galaxy irremplaçable.

## 0.3.324 — seize jeux de plus, saisie de texte à la manette (28 décembre 2026)

### Ajouts

- Nouveaux profils de jeu : Stuffed, School Labyrinth, Observe and Report, Hospital 666, Backrooms Rec., The Anomaly Project, Remnant Records, TerraTech Worlds, Rogue Shift, RWBY: Grimm Eclipse, Collapsed, BBQ Simulator: The Squad, Niffelheim, Jianghu Survivor, Welcome to Princeland, Yu-Gi-Oh! Legacy of the Duelist.
- **Saisie de texte à la manette** : dans chaque session, un joueur tape un code de salon, une adresse ou un nom avec sa seule manette, dans sa seule fenêtre (maintenir Select et appuyer sur Y ; croix haut/bas pour le caractère, LB/RB pour chiffres, lettres et symboles, A ou droite pour le garder, B ou gauche pour effacer, X/Y pour changer de champ, Start pour valider). Le jeu ne voit pas la manette pendant la saisie. Nouvelle clé `splitdeck_text_entry` pour la couper dans un jeu.

### Corrections

- **Vue à la souris** : dans certains jeux (The Anomaly Project, Hospital 666), la vue ne s'arrête plus de tourner quand le pointeur atteint le bord de la fenêtre ; il est ramené au centre sans saut de caméra. Nouvelle clé `splitdeck_look_recenter` pour le couper dans un jeu.
- **Jonction par adresse IP (Unreal)** : la variante `@ipnet` écrit sa configuration dans le dossier du projet (celui qui contient `Binaries/Win64`), et non d’après le nom de l’exécutable ; TerraTech Worlds (`TT2EOS-Win64-Shipping.exe`, réglages dans `TT2`) restait sinon en P2P EOS. Pour un jeu Unreal 4, elle écrit dans `Saved/Config/WindowsNoEditor`, le dossier que lit ce moteur (les deux dossiers si la version n’est pas reconnue).
- **PlayFab local** : le statut d'activation Steam envoyé à la connexion porte le nom défini par PlayFab (`ActivatedSteam`) ; le kit PlayFab de Stuffed refusait l'ancien nom et le jeu restait hors ligne.
- **Presse-papiers partagé** : il n'est plus actif par défaut. Il ne tourne que pour les profils dont l'invité colle un code copié par l'hôte (Pizza House Simulator, Dawson Oaks Trailer Park, Dub Together, Escape Simulator, Fast Food Simulator, Frog Jump, How to Fish, Len's Island, Globulation2, Machine Party, Roboquest, Dice Kingdoms, Salt 2, Sledding Game, MIMESIS, The Planet Crafter, Supermarket Simulator), par `"splitdeck_share_clipboard": true`. Le réglage automatique l'active dès le premier essai pour un jeu Unity Mono dont le code propre copie et colle lui-même un texte (Remnant Records : « Copy room code », puis bouton coller chez l'invité) ; sinon par la variante `@clip`, dernière étape de jonction proposée quand les joueurs ne se sont pas retrouvés.
- **Ticket Steam refusé par l’éditeur** : « Could not validate ticket with steam » arrête le réglage automatique pour cette édition (Demeo), comme les autres tickets d’API web que l’émulateur ne fournit pas.
- **Plantage de Wine** : quand une instance plante avec « GetThreadContext failed », le réglage automatique refait le même essai sous UMU-Proton 10. Sous GE-Proton 11, le second joueur de Collapsed figeait ou plantait en arrivant à la base.
- **Photon sans réponse** : quand le jeu écrit `ClientTimeout` en se connectant à Photon, le réglage automatique passe à l’autre réseau Photon (serveur local ou nuage de l’éditeur). Rogue Shift expirait sur le serveur local et joue par le nuage.
- **Arrêt du plugin** : quand Decky arrête ou recharge le plugin, celui-ci s'arrête de lui-même, au lieu d'être tué au bout de 5 s.

## 0.3.323 — seize jeux de plus, réglage automatique adapté à la machine (27 décembre 2026)

### Ajouts

- Nouveaux profils de jeu : Pic-Me!, Odd Remedy, Survivor World, Pathless Woods, Subterror, Arcane Blast, Underward, Eggstraction, Multiplayer Platform Golf, Spanky!, Dice Kingdoms, Bunker Invaders, Panic in the Woods, Spectral Scream, Dungeon Done, BROKE PROTOCOL (serveur dédié local lancé avec la session ; chaque joueur peut rejoindre l'autre par Téléporter ou Invoquer, sans droits d'administration).
- Nouvelle clé `splitdeck_steam_owned_items` : chaque joueur possède un exemplaire de chaque objet du jeu (Dice Kingdoms débloque ses civilisations par des objets possédés) ; posée par le réglage automatique quand l'édition gère son inventaire.
- Nouvelle clé `splitdeck_steam_unknown_stats` : l'émulateur de chaque joueur accepte les statistiques Steam sans définition (Dungeon Done y garde l'inscription et l'apparence du joueur) ; posée par le réglage automatique quand l'édition gère les statistiques (`UserStats=true`).
- Nouvelle clé `splitdeck_steam_items` : l'émulateur Steam reçoit les définitions d'objets du jeu (inventaire), lues dans l'édition quand elle les fournit.

### Corrections

- **Manettes** : les profils de BROKE PROTOCOL, Survivor World, Pic-Me! et Odd Remedy convertissent la manette en pointeur et touches (ces jeux ne lisent aucune manette) ; les autres profils du lot ont été vérifiés à la manette de chaque joueur.
- **Bibliothèque GameDeck** : un profil Unreal fourni reconnaît une installation dont GameDeck a retenu le lanceur racine du jeu (Spanky!, Eggstraction, Underward).
- **Handlers** : nouvelle variable `$SPLITDECKDIR` (scripts du plugin) ; les handlers fournis qui lancent un serveur local l'utilisent, et une copie dans `~/.local/share/splitdeck/handlers/` démarre encore son serveur.
- **Réglage automatique** : la taille d'image se calcule sur la machine qui lance la session (écran, nombre de joueurs, mémoire vidéo) à partir d'une hauteur minimale propre au moteur (720 px pour Unreal, 540 pour Unity, Godot, Source…), au lieu d'une taille fixe.
- **Réglage automatique** : un jeu dont la page Steam n'annonce aucune prise en charge de la manette reçoit d'emblée la conversion manette (pointeur et touches) ; « la manette ne répond pas » revient à la manette du jeu.
- **Réglage automatique** : un jeu Unreal à vidéos d'introduction (Media Foundation) démarre sous GE-Proton11-19 quand il est installé ; un jeu Unreal connecté à PlayFab démarre avec le PlayFab local ; après une image noire et les variantes graphiques, l'autre Proton est essayé.
- **Réglage automatique** : une édition dont le correctif réseau gère lui-même l’inventaire Steam (`Inventory=true` et `inventory.json`) essaie d’abord son propre chargeur ; avec l’émulateur seul, certains jeux attendaient sans fin leurs objets.
- **Réglage automatique** : un jeu Unity, Unreal ou Godot ne reçoit plus DirectPlay par erreur (les identifiants que porte un exécutable Godot faisaient croire à DirectPlay).

## 0.3.322 — seize jeux de plus et des sessions plus solides (25 décembre 2026)

### Ajouts

- Nouveaux profils de jeu : Planet Centauri, Girls vs Zombies, Farm Manager World, Subterranauts, Werewolf Party, Paranormal Cleanup, Terrorbytes, Knockout Party, Rogue Masters, Aground, Just Die Already, Unpossess: Exorcism Simulator, Hover, Dungeon Defenders: Going Rogue, Force of Nature, Folklore Hunter.
- **Modification d'octets fixée** (`splitdeck_byte_patches`) : quelques octets d'un fichier du jeu changés pour la session seulement, sur une édition reconnue par son empreinte SHA-256 ; le fichier du jeu n'est jamais écrit. Knockout Party l'utilise pour passer par le relais Photon (les serveurs STUN de son moteur réseau ne répondent plus).
- **PlayFab local** : réponses de scripts CloudScript données par le profil (`cloudscript`), et informations de compte complètes ; Dungeon Defenders: Going Rogue s'y connecte en ligne.
- **Bibliothèques Microsoft de juin 2010** : `d3dx9_43` et `d3dcompiler_43` du redistribuable DirectX, vérifiés par empreinte, posés dans le préfixe de chaque joueur ; le réglage automatique les propose quand le compilateur de Wine s'arrête (« E5017 »).
- **EOS Reimagined splitdeck.7** : les jeux EOS retrouvent le compte Epic de chaque joueur, et la connexion directe survit à la pause d'un chargement de niveau.
- **Réglage automatique** : les jeux Unity qui jouent en ligne par Netcode et Steam essaient d'abord l'invitation au salon de l'hôte ; le journal du PlayFab local nomme les scripts CloudScript demandés.

### Corrections

- Une partie lancée, un arrêt ou une jonction ne figent plus les autres plugins de Decky pendant le nettoyage d'une session interrompue ; le PlayFab local répond à tous les joueurs même si une connexion reste muette, et son journal ne grossit plus sans fin ; les échecs d'installation (émulateur Steam, DirectPlay, D3DX9) donnent le message de l'outil d'extraction ; une erreur interne pendant la préparation d'une session est notée dans le journal.
- Page : installations choisies repliées, détails techniques sous le jeu, B annule l'identification de la manette, journal de session défilable à la manette, résumé d'image sans doublon, liste des jeux en grille.
- **Manettes converties en clavier et souris** : le pointeur à la croix (Murky Divers, Dale & Dawson Stationery Supplies, LOCKDOWN Protocol, Fast Food Simulator, Goblin Company, Scam Line) garde une vitesse régulière ; deux appuis rapprochés (un double clic, par exemple) donnent bien deux appuis ; une manette posée ne réveille plus la conversion 60 fois par seconde.
- **Réglage automatique gardé** : deux jeux au titre sans lettre latine (japonais, cyrillique…), ou aux 48 premiers caractères identiques, ne s’écrasent plus l’un l’autre ; les dossiers déjà gardés restent en place.
- Les profils de jeu fournis ne sont plus relus à chaque ouverture de page : le bloc « Jouer à deux » des pages Steam s’affiche plus vite.
- **Manettes converties en clavier et souris** : une perte d’événements pendant un gros chargement ne ferme plus le jeu, l’état de la manette est relu ; une manette rebranchée sur un autre port, ou passée du câble au Bluetooth, est reprise par son numéro de série, ou, sans numéro, par son modèle quand elle réapparaît.
- **Identifier** : avec Steam ouvert, la vraie manette est choisie plutôt que sa copie virtuelle ; une manette débranchée pendant l’attente n’occupe plus tout un cœur du processeur.
- Après une session interrompue brutalement, le réseau isolé des joueurs et les copies du jeu ne restent plus en place.
- **DirectPlay et D3DX9 Microsoft** : un téléchargement en échec (hors ligne, archive indisponible, 7z ou cabextract absent) est signalé au lieu d’annoncer « en cours de téléchargement » sans fin ; pendant le téléchargement, la quantité reçue est indiquée.
- **Serveur arrêté pendant la partie** : DeckLink ne propose plus une partie injoignable ; le journal et la page le signalent, comme l’arrêt du réseau isolé des joueurs.
- **Jouer à deux avec un autre jeu** : l’analyse d’un grand jeu ne prend plus 7 à 23 s sans rien à l’écran ; elle est bien plus rapide, la page affiche « Analyse du jeu… », et la réponse donnée après une partie ne relit plus tout le jeu.
- Une sauvegarde reprise dans un nouveau préfixe Proton n’est plus gardée à moitié copiée après une coupure, un disque plein ou un arrêt : la copie reprend à la session suivante. Une ancienne copie peut-être coupée est signalée dans le journal, sans rien remplacer.
- Un jeu dont la copie par joueur était restée montée après un arrêt brutal démarre de nouveau, sans redémarrer la console.

## 0.3.321 — plus de pannes reconnues seules (24 décembre 2026)

### Ajouts

- Nouveaux profils de jeu : Backrooms: Escape Together, Don't Scream Together, Heist Kitty, Store Wars: Multiplayer Shop Simulator, Horror Squad, Midnight Heist, Idle King: Loot Together, Hand Simulator: Horror, Hand Simulator: Survival, Pirates Journey, We Are So Dead, S.O.N.A.R., Tower Networking Inc., Driving Rogue, Deep Dish Dungeon, CASE 2: Animatronics Survival.
- **Réglage automatique** : plus d'erreurs lues dans les journaux des jeux mènent directement à la bonne solution :
  - l'arrêt de l'affichage pendant la fenêtre de démarrage d'un jeu Unity ;
  - le chargeur d'une édition qui exige le vrai client Steam ;
  - la mémoire vidéo épuisée ;
  - le refus PlayFab du ticket Steam ;
  - le refus d'un salon EOS ;
  - un jeu qui vérifie sa propre bibliothèque Steam (« steamlib tampered »).
- **Joueurs séparés** : quand les deux joueurs démarrent mais ne se retrouvent pas, le réglage automatique essaie d'abord une variante adaptée au réseau du jeu (un réseau par joueur pour Photon Bolt, par exemple).
- **Une instance qui quitte seule** est notée et traitée comme un manque probable de mémoire vidéo.
- **Jeux VR seulement** : les jeux classés « VR uniquement » sur Steam sont signalés au réglage automatique au lieu d'être essayés.

### Corrections

- La fiche d'un jeu de la page Steam dit « Jouable à deux une fois installé » au lieu de « introuvable ».
- Pendant un essai signalé par la console, SplitDeck n'envoie aucune notification ; une marque d'essai restée posée est effacée au chargement. Avec la marque « réveil », la notification passe seulement par la file de la console.
- Le PlayFab local note le nom de la fonction appelée par le jeu (jamais ses arguments), ce qui aide à comprendre un blocage.

## 0.3.320 — presse-papiers partagé, écran partagé natif signalé (23 décembre 2026)

### Ajouts

- Nouveaux profils de jeu : Crazy Hotel Together, Moo Who?, Dig, Dig, Die, Mazebound, Backrooms Lost Runners, Pizza House Simulator, Funnel Runners, Dawson Oaks Trailer Park, Dub Together, Aquapark Tycoon, Airport Security Sucks!, Lucid Cats, Water You Doing?, Football Pitch Simulator, Endless Alice, Teamfight Manager 2.
- **Presse-papiers partagé** : un texte court copié dans le jeu d’un joueur (un code d’invitation, par exemple) peut être collé avec Ctrl+V chez les autres joueurs. Actif par défaut, désactivable par `splitdeck_share_clipboard`.
- **Écran partagé natif signalé** : le réglage automatique lit les catégories de la fiche Steam et les textes du jeu, et indique quand le jeu propose déjà son propre écran partagé.

### Corrections

- Les jeux Unreal Engine 5 sont mieux reconnus ; avec la qualité basse, leurs ombres ne sont plus coupées.
- Un jeu livré avec un seul lanceur `.bat` démarre comme ce lanceur (dossier et arguments), ce qui corrige le démarrage d’Aquapark Tycoon.
- Un jeu qui affiche sa propre fenêtre d’avertissement Proton la saute désormais au démarrage.

### Modifications

- La mémoire vidéo est surveillée pendant une partie : une carte pleine fait essayer des réglages plus légers, comme un manque de mémoire.

## 0.3.319 — Pioneers of Pagonia, Gladius, jeux Godot en Vulkan, arrêt sous Decky 4 (22 décembre 2026)

### Ajouts

- Nouveaux profils de jeu : Quake III Arena (Linux, ioquake3), Scam Line, Machine Party, Nine-Ball Roulette, Old Market Simulator, Voodoo Fishin', Backrooms Cleanup Crew, Bookshop Simulator, Omega Crafter, Goblin Company, Phantom Squad, Serpent's Gaze, Stolen Realm, Shoulders of Giants, Pioneers of Pagonia, Warhammer 40,000: Gladius.

### Corrections

- **Jeux Godot à l’image noire** : le réglage automatique essaie d’abord le rendu Vulkan.
- **Arrêt du plugin** : SplitDeck s’arrête en moins d’une seconde sous Decky Loader 4.0 et ne reste plus en marche après un redémarrage de Decky ; une partie en cours continue.
- Un refus du verrou de veille n’est plus répété à chaque session.

### Modifications

- **Raccourci Steam « Jeu à deux »** : le raccourci qui lance les sessions est renommé (« Two-player game » en anglais), en gardant son App ID, ses illustrations et ses options de lancement.
- Les écrans, notifications et messages nomment le lieu ou l’action plutôt que le nom du plugin.

## 0.3.318 — Lignes de console tapées dans le jeu, jeux GoldSrc et Quake natifs Linux

### Ajouts

- Nouveaux profils de jeu : Over the Hill, Sanctum 2, Mad Experiments: Escape Room, Knights Within, Warden's Will, Species: Unknown, Ground Branch, Star Wars Jedi Knight: Jedi Academy, Half-Life, Counter-Strike 1.6 (Xash3D, Linux), Day of Defeat, Team Fortress Classic, Counter-Strike: Condition Zero, Ricochet (Linux), Heretic II (Linux), Medal of Honor: Allied Assault (Linux).
- **Lignes de console tapées dans le jeu** (`splitdeck_console`) : pour les jeux qui n’hébergent ou ne rejoignent que par leur console, SplitDeck tape les commandes dans la fenêtre de chaque joueur (nécessite xdotool).
- **Réglage automatique** : beaucoup de nouvelles règles tirées des échecs passés (mémoire, bibliothèques Windows manquantes, résolution trop petite, anti-triche, éditions GOG, Epic ou Microsoft Store, manette des jeux Unity et Unreal, cartes des jeux Unreal Engine 3), avec une raison claire quand aucune autre variante n’est possible.

### Corrections

- Dans un jeu dont les réglages Steam sont fournis avec l’édition, chaque joueur garde son propre nom.
- L’avertissement « Fix Repair » ne s’affiche plus quand le correctif est déjà appliqué.
- EOS Reimagined : Warden's Will et Species: Unknown réunissent désormais les deux joueurs dans la même partie.
- Deux joueurs ne génèrent plus le même monde dans un dossier partagé (Rising World).

### Modifications

- Aucune session ne démarre pendant une installation GameDeck en cours, pour ne pas épuiser la mémoire.
- Le verrou de veille fonctionne sans droits administrateur ; interface compatible avec le client Steam de décembre 2026.
- Plus de coches dans les textes : le choix en cours est marqué par un trait d’accent, distinct du focus.

## 0.3.317 — Image au choix par fenêtre, nouvelles relances automatiques

### Ajouts

- Nouveaux profils de jeu : Skater XL, Storm Chasers, Carmageddon Max Pack, Nienix (Linux), Into the Flames, Oddsparks, Outpath, Perfect Heist 2, Alchemist: Journey of the Soul, Shop Simulator: Supermarket, Driftwood, Backseat Drivers, Zeno Clash II, Sugar Shack, Alchemist's Awakening, Astro Colony.
- **Image au choix** : résolution du jeu (selon le jeu, taille de la case, 540p, 720p, 900p, 1080p) et affichage dans la case (garder les proportions, étirer, remplir et rogner), en réglage général, par jeu et par fenêtre de joueur.

### Modifications

- Le réglage automatique relance en 1280 × 720 quand le jeu refuse la résolution, et signale avant le lancement une édition GOG dont le multijoueur exige GOG Galaxy.

## 0.3.316 — « Jeu à deux » : écran unique à la manette, présentation revue

### Ajouts

- Bouton « Faire vibrer » pour identifier une manette, et une couleur par joueur reprise dans le schéma de disposition.
- Repère « Essayé à deux sur cette console » pour les profils confirmés.
- Pendant une partie, la mise en veille est bloquée et chaque joueur a son propre flux audio nommé.

### Modifications

- **Un seul écran de préparation** : jeu, joueurs et disposition, manettes, puis « Lancer », visible sans défiler ; les autres options passent dessous.
- Lisible sur une télévision : textes plus grands, focus de la console, détails techniques et mises à jour repliés dans « Paramètres ».
- Notifications par la file de la console ; les réglages automatiques rendent à la taille de leur case.

## 0.3.315 — Composant D3DX9, PlayFab local complété, clé de registre

### Ajouts

- Nouveaux profils de jeu : Topple Tactics, Software Inc., Smack Talk, Slackers – Carts of Glory, Bad Guys at School, Strike Force Heroes, Gone Fishing, Scam Line, Unreal Gold 227 (Linux), Original War, Ultimate Zombie Defense, Age of Empires III Complete, Rune Gold (Linux), Peekaboo, Total Annihilation: Commander Pack, Hand Simulator.
- **D3DX9 de Microsoft par jeu** : installé dans le préfixe de chaque joueur quand le jeu en a besoin, ce qui corrige les mondes 3D noirs (Age of Empires III).
- **Valeurs de registre** (`splitdeck_registry`) écrites pour chaque joueur, pour les jeux installés sans leur installeur.
- Le réglage automatique gère jusqu’à quatre joueurs, pour les jeux qui en exigent trois.

### Modifications

- PlayFab local plus complet (scripts cloud, données de titre).
- Le réglage automatique trouve l’exécutable réel derrière un lanceur `.bat` et reconnaît de nouveaux refus (GOG Galaxy exigé, authentification Steam, jeu mal installé).

## 0.3.314 — EOS Reimagined corrigé, PlayFab local

### Ajouts

- Nouveaux profils de jeu : Blazing Sails, Eden Crafters, Parkitect, Age of Mythology: Extended Edition, Independence War 2, Witch It, Abiotic Factor, Garden Paws, A Game About Chopping Trees, Fortified, Plains of Pain, PowerWash Simulator, Nomad Drive, Raft, Shotgun Farmers, Fireworks Mania.
- **PlayFab local** (`splitdeck_playfab`) : SplitDeck répond lui-même à la connexion PlayFab, pour les jeux qu’elle bloque avec l’émulateur Steam (Shotgun Farmers, Raft).
- **EOS Reimagined livré avec SplitDeck**, avec des corrections de jonction (Nomad Drive se joue à deux par code de salon).
- **Anti-triche pris en charge par Proton** : quand le jeu le permet, le runtime EasyAntiCheat ou BattlEye de Proton est utilisé pour chaque joueur ; la session indique l’outil Steam à installer s’il manque.
- **Anciens jeux** : DirectPlay installé pour chaque joueur quand le jeu l’utilise ; Independence War 2 se joue à deux en réseau local.
- Invitation Steam retardée pour les jeux à longue introduction (`splitdeck_steam_lobby_invite_after`).

### Modifications

- **Réglage automatique** : lit les journaux du jeu pendant la session pour choisir la variante suivante, gère les jeux Unreal en IP directe, Photon, les correctifs réseau et le choix de Proton, et vérifie l’installation (démo, archive non extraite, installation inachevée) avant toute session.
- Interface à la manette revue pour la télévision ; « Session arrêtée » n’est annoncé qu’une fois l’arrêt confirmé.
- Paquet plus léger et préparation de session qui ne bloque plus le plugin.

## 0.3.313 — Trail & Error à deux

### Ajouts

- Nouveau profil de jeu : Trail & Error (jonction par la liste des parties, manettes converties en clavier et souris).

## 0.3.312 — Jonction par la liste d’amis Steam : Burglin’ Gnomes

### Ajouts

- **Jonction par la liste d’amis Steam** (`splitdeck_steam_lobby_invite`) : pour les jeux qui ne rejoignent un ami que par « Rejoindre », l’invité reçoit l’invitation de l’hôte. Proposée aussi par le réglage automatique (`@friend`).
- Nouveau profil de jeu : Burglin’ Gnomes (l’invité rejoint seul la partie privée de l’hôte).

## 0.3.311 — Réglage automatique : exécutable Unreal, build Steam et qualité basse

### Corrections

- **Exécutable Unreal** : le réglage automatique choisit l’exécutable Shipping plutôt qu’une compilation de développement livrée à côté (Trail & Error).
- Un jeu qui dépend de `dxva2.dll` est relancé sous UMU-Proton 10 après un premier échec (Blazing Sails).

### Modifications

- Le numéro de build Steam de l’édition est transmis à l’émulateur Steam de chaque joueur.
- `@low` sur Unity choisit le niveau de qualité le plus bas que le jeu déclare réellement.

## 0.3.310 — Nouveaux jeux réseau

### Ajouts

- Nouveaux profils de jeu : Chasm: The Rift, SiN Gold, MycoRelic, Pushing It! Together, Kingdom Gun, Bloons TD 5, Golfie, Mama’s Sleeping Angels, The Horde Wants You Dead, Star Wars: Episode I Racer.
- Nouveaux profils de jeu : Stronghold Crusader HD, DethKarz, Grand Theft Auto 2 (DirectPlay), Mysteries of the Sith et Jedi Knight: Dark Forces II (OpenJKDF2), Hexen II (moteur Linux).

### Modifications

- Chasm: The Rift et SiN Gold hébergent et rejoignent automatiquement, sans port à saisir.
- Les jeux DirectPlay ferment proprement les deux joueurs à la fin de la partie.

## 0.3.309 — Nouveaux jeux réseau

### Ajouts

- Nouveaux profils de jeu : Unreal Tournament GOTY, Heretic, Hexen (moteurs Chocolate), BOMBANANA!, Frog Jump, Storage Hunter Simulator, Inkwellers.
- Nouveaux profils de jeu : Rolling Line, Romestead, DUSKWorld, Descent, Eradicator (DOSBox et IPX), Flock, Data Center, Placid Plastic Duck Simulator, Survivalist: Invisible Strain, Knightfall: A Daring Journey.
- Un profil peut exiger un nombre minimal de joueurs (BOMBANANA! démarre à trois).

## 0.3.308 — Nouveaux jeux réseau

### Ajouts

- Nouveaux profils de jeu : Megastore: Tidy Up Together, Mall: Tidy Up Together, What the Fog, Wild Indigo Ranch, LORT, From Space, Octagon.
- Nouveaux profils de jeu : Din’s Legacy, Unepic, POSTAL Redux et Drox Operative (Linux natifs), Rising Lords, Sledders, Puzzle Compound, Half Dead 2, Among Us (jusqu’à quatre manettes).
- Nouveau profil de jeu : Bulletstorm: Full Clip Edition, avec une image étirée par gamescope pour afficher le HUD en disposition horizontale (`splitdeck_gamescope_stretch`).

## 0.3.307 — Nouveaux jeux à deux

### Ajouts

- Nouveaux profils de jeu : Grain Rot, Desecrators, Cozy Island, Goofy Gorillas, ZED ZONE, Trackline Express, Dimraeth, Cluckmech Oasis, Finals Week.
- Nouveaux profils de jeu : Feel the Snow, Allumeria, Friendly Steps, Arctico, TerraScape, Rise of the Triad: Ludicrous Edition, Spirit of the Island.
- Le redistribuable OpenAL livré avec certains jeux est détecté.
- Les profils peuvent préparer les commandes Steam Input et l’API Steam dans la copie de chaque joueur.

## 0.3.306 — Scrapnaut

### Ajouts

- Nouveau profil de jeu : Scrapnaut (serveur Photon local, même vaisseau pour les deux joueurs).

## 0.3.305 — Portal Dungeon et A World of Keflings

### Ajouts

- Nouveaux profils de jeu : Portal Dungeon, A World of Keflings (jonction automatique de l’invité).

## 0.3.304 — Rail Route et Mining Merchant

### Ajouts

- Nouveaux profils de jeu : Rail Route, Mining Merchant (jonction automatique de l’invité).

### Modifications

- La jonction automatique est proposée aussi pour les jeux Unity qui la gèrent dans l’assembly portant le nom de l’exécutable.

## 0.3.303 — Galaxy Burger

### Ajouts

- Nouveau profil de jeu : Galaxy Burger (l’invité arrive directement dans le salon de l’hôte).

## 0.3.302 — Hammerwatch II

### Ajouts

- Nouveau profil de jeu : Hammerwatch II (invitation depuis l’overlay de l’hôte).

## 0.3.301 — Invitation automatique dans No Alibi

### Modifications

- No Alibi : l’invité rejoint automatiquement quand l’hôte utilise le téléphone du repaire.

## 0.3.300 — No Alibi

### Ajouts

- Nouveau profil de jeu : No Alibi (salon réservé aux amis).

## 0.3.299 — YOKAI EVICTION, Tinybox et découverte des profils

### Ajouts

- Nouveaux profils de jeu : YOKAI EVICTION (démo Linux, découverte LAN), Tinybox (Linux).

### Corrections

- Les profils utilisateur restent accessibles au-delà du 500ᵉ dossier.

## 0.3.298 — BITROT et IONFALL

### Ajouts

- Nouveaux profils de jeu : BITROT, IONFALL (Linux, jonction automatique).
- Les profils peuvent donner des arguments différents à l’hôte et aux invités pour une jonction locale à adresse fixe.

## 0.3.297 — Castle Story

### Ajouts

- Nouveau profil de jeu : Castle Story (WineD3D et conversion manette).

## 0.3.296 — Boba Cafe Simulator et Carry On Together

### Ajouts

- Nouveaux profils de jeu : Boba Cafe Simulator, Carry On Together (jonction automatique de l’invité).

## 0.3.295 — Secrets of Grindea et Airships

### Ajouts

- Nouveaux profils de jeu : Secrets of Grindea (jonction par IP), Airships: Conquer the Skies (LAN, pointeurs à la manette).

## 0.3.294 — Starground et Motor Town

### Ajouts

- Nouveaux profils de jeu : Starground (LAN), Motor Town: Behind the Wheel (jonction automatique).

## 0.3.293 — Circle Empires Rivals

### Ajouts

- Nouveau profil de jeu : Circle Empires Rivals (LAN, affichage 1280 × 800).

## 0.3.292 — Wayward

### Ajouts

- Nouveau profil de jeu : Wayward (sauvegardes et réseau séparés par joueur, jonction directe).

## 0.3.291 — Détection GameDeck d’Exit Together

### Corrections

- Exit Together est détecté depuis le lanceur GameDeck.

## 0.3.290 — Exit Together

### Ajouts

- Nouveau profil de jeu : Exit Together (l’invité arrive directement dans le salon privé).

## 0.3.289 — KallaX et Drox Operative 2

### Ajouts

- Nouveaux profils de jeu : KallaX, Drox Operative 2 (navigateur LAN).

## 0.3.288 — Junk Jack et Brazilian Drug Dealer 3

### Ajouts

- Nouveaux profils de jeu : Junk Jack (jonction par IP), Brazilian Drug Dealer 3 (connexion automatique de l’invité).

## 0.3.287 — Brazilian Drug Dealer Before 4

### Ajouts

- Nouveau profil de jeu : Brazilian Drug Dealer Before 4 (coopération, connexion automatique de l’invité).

## 0.3.286 — Far Far West, Echo Point Nova et Stonewards

### Ajouts

- Nouveaux profils de jeu : Far Far West, Echo Point Nova, Stonewards.

## 0.3.285 — Unicycle Together

### Ajouts

- Nouveau profil de jeu : Unicycle Together (jonction automatique après invitation).

## 0.3.284 — Diagnostic du pilote Vulkan

### Ajouts

- Quand gamescope ne trouve aucun pilote Vulkan compatible, SplitDeck l’indique et n’essaie pas d’autres variantes.

### Modifications

- Paver: Tidy Up Together : l’invitation lance le chargement chez le deuxième joueur.

## 0.3.283 — Dark Deception: Monsters & Mortals

### Ajouts

- Nouveau profil de jeu : Dark Deception: Monsters & Mortals (code de salon).

## 0.3.282 — Paver et détection du lanceur GameDeck

### Ajouts

- Nouveau profil de jeu : Paver: Tidy Up Together.

### Modifications

- Paver et Crime Simulator sont reconnus depuis le lanceur GameDeck.

## 0.3.281 — Crime Simulator et relance par invitation Steam

### Ajouts

- Nouveau profil de jeu : Crime Simulator.

### Modifications

- Quand les joueurs restent séparés, le réglage automatique essaie l’invitation puis la jonction directe au salon Steam, avant les variantes réseau.

## 0.3.280 — Jonction automatique pour Dungeonbound

### Ajouts

- Nouveau profil de jeu : Dungeonbound (jonction automatique après invitation).

## 0.3.279 — Homeworld: Deserts of Kharak

### Ajouts

- Nouveau profil de jeu : Homeworld: Deserts of Kharak (pointeur à la manette, navigateur LAN).

## 0.3.278 — Rejeu allégé après un manque de mémoire vidéo

### Modifications

- Après un manque de mémoire vidéo, le réglage automatique propose un rendu plus petit en gardant le mode réseau et les commandes.

## 0.3.277 — Wand & Order et conversion manette

### Ajouts

- Réponse « La manette ne répond pas » après un lancement automatique : nouvel essai avec conversion clavier/souris.
- Nouveau profil de jeu : Wand & Order: Tidy Up the Magic Shop!.

## 0.3.276 — HOOD et Anime Shop Simulator à deux

### Ajouts

- Nouveaux profils de jeu : HOOD (adresse LAN), Anime Shop Simulator (conversion clavier/souris).

### Corrections

- La conversion manette prend en compte les appuis très brefs.

## 0.3.275 — Zombies Aren’t Real à deux manettes

### Ajouts

- Nouveau profil de jeu : Zombies Aren’t Real (conversion manette).

## 0.3.274 — Détection des jeux GameDeck installés

### Ajouts

- Les jeux GameDeck installés qui correspondent à un profil fourni sont retrouvés automatiquement.
- Nouveau profil de jeu : We Gotta Go.

## 0.3.273 — Brick by Brick à deux

### Ajouts

- Nouveau profil de jeu : Brick by Brick: Tidy Up the Small Town!.

## 0.3.272 — Jonction automatique dans trois jeux

### Ajouts

- Nouveaux profils de jeu : How They Built the Pyramids, SHRED A BILLION, Trash Day (jonction automatique de l’invité).

## 0.3.271 — Trois profils pour jouer à deux (10 décembre 2026)

### Ajouts

- Nouveaux profils de jeu : Paint the Town Red, Drive Together, Supermarket Chaos.

## 0.3.270 — No Asteroids à deux sur le même vaisseau (10 décembre 2026)

### Ajouts

- Nouveau profil de jeu : No Asteroids.

## 0.3.269 — Jonction automatique dans Crashout Crew et Pyramidion (10 décembre 2026)

### Ajouts

- Nouveaux profils de jeu : Crashout Crew, Pyramidion (jonction automatique de l’invité).

## 0.3.268 — Lancement automatique en une sélection et Split Brain à deux (10 décembre 2026)

### Ajouts

- Avec deux manettes et les composants prêts, choisir un jeu GameDeck dans le réglage automatique lance directement les deux joueurs.
- Nouveau profil de jeu : Split Brain.

### Corrections

- L’identifiant Steam du jeu et les réglages DLL de GameDeck sont conservés jusqu’à la sauvegarde du profil.
- La disposition s’applique sans attendre quand l’invité attend le salon Steam de l’hôte.

## 0.3.267 — Shift at Midnight à deux (10 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Shift at Midnight.

### Corrections

- Une édition Steam livrant aussi des bibliothèques Xbox optionnelles n’est plus prise pour une édition Microsoft Store.

## 0.3.266 — Moon Sweepers à deux (10 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Moon Sweepers.

## 0.3.265 — Big Walk à deux (10 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Big Walk (une identité Epic par joueur ; l’hôte doit définir un mot de passe pour héberger).

## 0.3.264 — Mall Rivals à deux, Photon Fusion repéré plus profondément (10 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Mall Rivals.

### Modifications

- Le réglage automatique repère Photon Fusion et PlayFab dans plus de jeux Unity IL2CPP, et prévient que leur authentification Steam peut être refusée.

## 0.3.263 — Scam With Your Friends à deux (10 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Scam With Your Friends.

## 0.3.262 — The House Always Wins à deux, jonction au salon pour les jeux Unreal (10 décembre 2026)

### Ajouts

- Nouveau profil de jeu : The House Always Wins (l’invité rejoint sans rien faire).

### Modifications

- Jeux Unreal : le réglage automatique propose la jonction au salon de l’hôte (`api+lobby`) quand le jeu la gère.
- Jeux Unreal : les sauvegardes rangées à côté de l’exécutable sont trouvées, chaque joueur reçoit sa copie du jeu.

## 0.3.261 — Mall Together et Tobacco Shop Simulator à deux (10 décembre 2026)

### Ajouts

- Nouveaux profils de jeu : Mall Together, Tobacco Shop Simulator.

## 0.3.260 — Sauvegardes Unreal dans le dossier du jeu (10 décembre 2026)

### Corrections

- Le réglage automatique repère les sauvegardes écrites dans le dossier du jeu (Unreal) : chaque joueur reçoit sa propre copie au lieu de partager la même sauvegarde.

## 0.3.259 — Gamble With Your Friends et Salt 2 à deux (10 décembre 2026)

### Ajouts

- Nouveaux profils de jeu : Gamble With Your Friends, Salt 2: Shores of Gold.
- **Gamble With Your Friends** : un clic de l'hôte sur « + » suffit, l'invité rejoint seul. Au démarrage, répondre NO à « Are you feeling lucky? ».

### Corrections

- **Réglage automatique** : un lanceur posé à côté d'un jeu Unity cède la place au jeu lui-même (Crime Simulator).

## 0.3.258 — CRACK à deux, jonction au salon proposée d'office (10 décembre 2026)

### Ajouts

- Nouveau profil de jeu : CRACK (les boutons du menu sont des œufs à frapper plusieurs fois).

### Modifications

- **Réglage automatique** : un jeu Unity qui lit `+connect_lobby` se voit proposer d'abord la jonction au salon Steam de l'hôte (CRACK, Schedule I, Invokyr).
- **Réglage automatique** : un mot écarté présent dans le chemin de l'exécutable choisi n'écarte plus le jeu.

## 0.3.257 — CRACK reconnu par le réglage automatique (10 décembre 2026)

### Corrections

- **Réglage automatique** : un jeu dont le dossier porte un mot écarté (CRACK) n'est plus traité comme une copie suspecte ; toutes les variantes sont de nouveau proposées.

## 0.3.256 — Schedule I à deux, jonction au salon Steam de l’hôte (10 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Schedule I (un seul clic de l'hôte suffit).
- **Jonction au salon Steam de l’hôte sans overlay** (`splitdeck_steam_join_lobby`, variante `@lobby`) : le jeu de l'invité attend le salon de l'hôte puis démarre avec `+connect_lobby`, comme « Rejoindre la partie » de Steam.

### Modifications

- **Réglage automatique** : des joueurs toujours séparés après `@invite` déclenchent un nouvel essai avec `@lobby`.

## 0.3.255 — Tick Tock à deux (10 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Tick Tock: A Tale for Two (deux copies côte à côte, sans réseau).

## 0.3.254 — How to Fish à deux, jeux protégés par SteamStub (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : How to Fish (jonction par l'identifiant du salon).

### Corrections

- **Client Steam d'origine introuvable** (« Failed to load original steamclient », erreur 126) : les clés de registre Steam de chaque joueur sont remises sur le Steam émulé avant la session.
- **Jeu qui quitte sur « The reported AppId is not as expected »** : chaque joueur reçoit une copie du réglage du correctif avec le vrai App ID ; le fichier du jeu n'est pas modifié.
- **Boîtes de message Windows** : leur texte est écrit dans le journal du joueur, et le réglage automatique passe à la variante suivante au lieu de croire le jeu lancé.

## 0.3.253 — Invokyr à deux (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Invokyr, trouvé par le réglage automatique au premier essai.

## 0.3.252 — Réglage automatique : lancement, deux copies, manettes, rencontre (9 décembre 2026)

### Ajouts

- **Noms d'hôte pour la session** (`splitdeck_hosts`) : un nom de serveur que cherche le jeu (serveur GameSpy fermé, service de salons) peut pointer vers la console, le joueur 1 ou une adresse.
- **Copie du jeu par joueur sans fuse-overlayfs** : `splitdeck_game_overlay` accepte l'overlayfs du noyau ; 1 Gio libre est exigé avant la session.
- **Conversion manette `generic`** : la manette pilote un pointeur et le clavier dans la case du joueur, pour les jeux qui ne lisent aucune manette ; variantes `@kbm` et `@pad`.
- **Image noire, blanche ou figée** : nouvelle réponse après un essai, qui relance avec des variantes graphiques (`@60`, `@d3dx`, `@defer`, `@wined3d`).
- **Arguments de fenêtre des anciens moteurs** : Source, id Tech 3 et 4, Call of Duty 2 à World at War, Unreal 1 à 3, CryEngine.
- **Moteurs qui hébergent par la ligne de commande** (S.T.A.L.K.E.R., SWAT 4, jeux Source) : le joueur 1 héberge et les autres rejoignent seuls.
- **Avant la session** : signalement de Photon Chat, Unity Relay/Lobby, Mirror, FishNet, Netcode for GameObjects sans transport Steam et GameSpy.

### Corrections

- **Serveur Photon local** : configuration propre à chaque session ; les salles volumineuses ne sont plus fermées sous les joueurs.
- **Photon avec un réseau par joueur** : les deux réglages se combinent désormais.
- **Instance unique de Unity** : le second joueur ne quitte plus sur « Player is already running » (Across the Obelisk).
- **Interfaces Steam** : une liste laissée par un jeu précédent n'est plus réutilisée (The Darkness II).
- **Dossier du jeu contenant une virgule** : la copie par joueur fonctionne (Dawn of War - Soulstorm).
- **Conversion manette** : chaque appui dure au moins 0,1 s, pour les jeux qui manquaient les appuis brefs.

### Modifications

- **Réglage automatique** : interfaces Steam lues dans l'émulateur livré avec le jeu, moteur X-Ray (S.T.A.L.K.E.R.), redistribuables Visual C++/MSXML du jeu après un arrêt rapide, sauvegardes rangées dans le dossier du jeu copiées par joueur.
- **Réglage automatique** : joueurs séparés → invitations Steam automatiques (`@invite`) ; manque de mémoire → qualité réduite (`@low`).
- **Anti-triche** : un lanceur EasyAntiCheat ou BattlEye est refusé avec l'exécutable du jeu à choisir, et signalé avant la session.

## 0.3.251 — PEAK à deux (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : PEAK, avec le serveur Photon local et invitation automatique.
- **Valeurs d'INI pour la session** (`splitdeck_ini_values`) : chaque joueur reçoit une copie d'un INI du jeu où seules les clés citées changent ; le fichier du jeu n'est jamais écrit.

### Modifications

- **Avant la session** : un INI qui force le mode hors ligne de Photon est signalé ; le réglage automatique corrige la clé de lui-même.

## 0.3.250 — Journal des modifications corrigé (9 décembre 2026)

### Corrections

- Titre de la version 0.3.249 corrigé dans ce journal.

## 0.3.249 — Fenêtres de lancement des jeux, détection affinée (9 décembre 2026)

### Ajouts

- **Fenêtres de lancement** (`splitdeck_launch_dialog`) : les fenêtres de choix qui attendent « OK » avant le jeu sont validées seules (Total War: SHOGUN 2) ; jamais une boîte d'erreur.

### Modifications

- **Réglage automatique** : détecte ces fenêtres dans l'exécutable ; nouvelle variante `@dialog`.
- **Réglage automatique** : jeux Unreal rangés dans un dossier d'emballage lancés par le bon exécutable (Bus Simulator 18) ; émulateurs de rechange d'un dossier `NoDVD` ignorés.

## 0.3.248 — Civilization: Beyond Earth à deux (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Civilization: Beyond Earth.

## 0.3.247 — Battle Realms à deux (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Battle Realms: Zen Edition.

## 0.3.246 — Supreme Commander 2 à deux (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Supreme Commander 2.

## 0.3.245 — Éditions Epic à lanceur de correctif réseau reconnues (9 décembre 2026)

### Modifications

- **Réglage automatique** : une édition Epic Games Store qui exige un compte Epic est refusée avec cette raison, au lieu d'une variante qui ne pouvait pas la lancer.

## 0.3.244 — Serious Sam II en coopération à deux (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Serious Sam II (coopération).

## 0.3.243 — Correctifs réseau chargés par leur API (9 décembre 2026)

### Corrections

- **Réglage automatique** : un correctif réseau chargé par l'API Steam du jeu est gardé (variante `of-steamclient` en premier) ; le jeu ne quitte plus au lancement (Farming Simulator 19).

## 0.3.242 — Fenêtres de lancement, TerraTech à deux (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : TerraTech.
- **Fenêtre de configuration des jeux Unity** (`splitdeck_unity_dialog`) : « Windowed » coché et « Play! » validé seuls pour chaque joueur ; posé d'office par le réglage automatique.

### Corrections

- **gamescope qui s'arrêtait** quand un jeu passait d'une fenêtre à une autre : fenêtre de transition ajoutée d'office, et relance automatique avec `@keep` quand l'arrêt est reconnu.

## 0.3.241 — Réglage automatique : variante LAN pour les jeux sans Steam (9 décembre 2026)

### Modifications

- **Réglage automatique** : un jeu sans API Steam (paquet GOG, ancien jeu LAN) n'est plus refusé ; nouvelle variante `lan` avec un réseau par joueur.

## 0.3.240 — Réglage automatique plus large, Sniper Elite 3 à deux (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Sniper Elite 3.

### Modifications

- **Réglage automatique** : jeux protégés par SteamStub lancés par Steam émulé au lieu d'être refusés ; nouveau format de correctif réseau reconnu ; démarrage dans le dossier de la bibliothèque Steam quand elle est plus haut que l'exécutable.

## 0.3.239 — Rainbow Six Vegas 2 en coopération à deux (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Rainbow Six Vegas 2 (coopération en LAN).

## 0.3.238 — Anciens correctifs réseau 32 bits et Return to Castle Wolfenstein (9 décembre 2026)

### Ajouts

- Nouveaux profils de jeu : Return to Castle Wolfenstein, Men of War: Assault Squad 2.
- **Fenêtre Steam pour les anciens correctifs** (`splitdeck_steam_window`) : le jeu démarre par le `steam.exe` de Proton, avec un Steam émulé par joueur.

### Corrections

- Les anciens correctifs réseau 32 bits ne s'arrêtent plus sur « Steam is not launched. » ; le réglage automatique pose la clé de lui-même.

## 0.3.237 — Jedi Outcast à deux (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Star Wars Jedi Knight II: Jedi Outcast (l'hôte lance une partie, l'invité s'y connecte seul).

## 0.3.236 — Splinter Cell: Chaos Theory en coopération à deux (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Splinter Cell: Chaos Theory, coopération par le LAN du jeu, sans Steam.

## 0.3.235 — Far Cry 2 en LAN à deux (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Far Cry 2, en LAN.

## 0.3.234 — Éditions Microsoft Store et index des jeux à deux par jeu de base (9 décembre 2026)

### Modifications

- **Réglage automatique** : les éditions Microsoft Store ne sont plus refusées d'office ; nouvelles variantes `store-lan` (LAN ou IP directe, un réseau par joueur) et `store-steam` (Steam émulé par joueur).
- Une édition qui exige le runtime Xbox (absent sous Proton) reste refusée, avec la raison affichée.
- L'index des jeux jouables à deux liste un jeu sous l'App ID de son jeu de base plutôt que sous un App ID générique.

## 0.3.233 — Railroader à deux (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Railroader.

## 0.3.232 — FlatOut 2 en LAN à deux (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : FlatOut 2, en LAN, avec des sauvegardes propres à chaque joueur.

## 0.3.231 — Saints Row IV à deux (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Saints Row IV: Re-Elected.

## 0.3.230 — Rooftops & Alleys en LAN grâce au réseau séparé (9 décembre 2026)

### Ajouts

- Rooftops & Alleys : le mode LAN fonctionne aussi, grâce au réseau séparé par joueur.

## 0.3.229 — Index des jeux jouables à deux pour GameDeck (9 décembre 2026)

### Ajouts

- SplitDeck tient un index des jeux qu'il sait lancer à deux sur la console ; GameDeck peut ainsi afficher « Peut se jouer à deux ».

### Modifications

- Réglage automatique : l'App ID fourni par GameDeck est pris en premier.

## 0.3.228 — Réseau séparé par joueur, Saints Row: The Third à deux (9 décembre 2026)

### Ajouts

- **Réseau séparé par joueur** (`splitdeck_isolated_network`) : chaque joueur a sa propre adresse, pour les jeux qui écoutent sur un port fixe. Sans droits administrateur, rien ne reste installé après la session.
- Nouveau profil de jeu : Saints Row: The Third.

### Modifications

- Réglage automatique : quand les joueurs répondent « séparés », la même variante est relancée avec un réseau par joueur.

## 0.3.227 — Conclusion du réglage automatique plus juste (9 décembre 2026)

### Corrections

- Réglage automatique : un avertissement de SplitDeck n'est plus pris pour une erreur du jeu.

### Modifications

- Réglage automatique : un arrêt par manque de mémoire est reconnu et la variante suivante est relancée en 960×600.

## 0.3.226 — MudRunner à deux, réglage automatique plus fiable (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : MudRunner.

### Corrections

- Réglage automatique : le jeu démarre dans le dossier de son exécutable, comme sous Windows, et l'App ID Steam est trouvé de façon plus sûre.

## 0.3.225 — Left 4 Dead à deux, réglage automatique plus large (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Left 4 Dead (l'hôte lance une campagne, l'invité s'y connecte seul).

### Modifications

- Réglage automatique : l'App ID est cherché dans tous les fichiers d'émulateur du jeu.

## 0.3.224 — Civilization V à deux, par le réglage automatique (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Sid Meier's Civilization V, avec un écran par joueur et des tours simultanés.

## 0.3.223 — Counter-Strike: Source à deux (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Counter-Strike: Source (l'hôte lance un serveur, l'invité s'y connecte seul).

## 0.3.222 — Lancer à deux sans handler (9 décembre 2026)

### Ajouts

- **Réglage automatique « Lancer à deux (auto) »** : un jeu Windows installé par GameDeck sans profil peut être lancé à deux ; SplitDeck analyse le jeu, essaie la variante la plus probable puis les suivantes, et garde celle qui a marché.
- Les éditions qui ne peuvent pas fonctionner (Microsoft Store, Epic seul, protection SteamStub sans chargeur) sont signalées avant tout essai.
- Nouveau profil de jeu : Shieldwall.

## 0.3.221 — Garry's Mod à deux, sans menu (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Garry's Mod (l'hôte lance un serveur, l'invité s'y connecte seul, sans passer par le menu), avec sa conversion manette.

## 0.3.220 — Documentation des handlers refaite, notes affichées en entier (9 décembre 2026)

### Modifications

- Guide des handlers réécrit et traduit en anglais, avec exemples et dépannage.
- Les notes d'un handler s'affichent jusqu'à 1 600 caractères au lieu de 600.

## 0.3.219 — ASKA à deux, envoi automatique des invitations (9 décembre 2026)

### Ajouts

- **Envoi automatique des invitations** (`splitdeck_steam_auto_send_invite`) : pour les jeux qui ne se rejoignent que par une invitation Steam.
- Nouveau profil de jeu : ASKA.

## 0.3.218 — Deadly Quiet grâce au serveur Photon local (9 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Deadly Quiet, avec le serveur Photon local.

### Modifications

- Photon Quantum mieux reconnu dans les fichiers du jeu.

## 0.3.217 — Photon Quantum signalé (8 décembre 2026)

### Modifications

- Les jeux qui utilisent Photon Quantum sont signalés : le serveur Photon local ne le prend pas en charge.

## 0.3.216 — The Last Plague: Blight à deux (8 décembre 2026)

### Ajouts

- Nouveau profil de jeu : The Last Plague: Blight.

## 0.3.215 — House Flipper 2, Roots of Pacha et Out of Ore à deux (8 décembre 2026)

### Ajouts

- Nouveaux profils de jeu : House Flipper 2 et Roots of Pacha (avec le serveur Photon local), Out of Ore.

## 0.3.214 — Couches réseau détectées, Godsworn à deux (8 décembre 2026)

### Ajouts

- Avant chaque session, SplitDeck signale les couches réseau autres que Steam (Photon, PlayFab, Unity Gaming Services, éditions Microsoft Store) et ce qu'elles impliquent.
- Nouveau profil de jeu : Godsworn.

## 0.3.213 — Squirreled Away à deux (8 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Squirreled Away.

## 0.3.212 — Frozenheim à deux (8 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Frozenheim.

## 0.3.211 — From the Depths à deux (8 décembre 2026)

### Ajouts

- Nouveau profil de jeu : From the Depths.

## 0.3.210 — Hammerting à deux (8 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Hammerting, avec EOS Reimagined et une conversion manette.

## 0.3.209 — R.E.P.O. à deux avec le serveur Photon local (8 décembre 2026)

### Ajouts

- Nouveau profil de jeu : R.E.P.O., avec le serveur Photon local.

## 0.3.208 — Serveur Photon local : Easy Red 2 à deux (8 décembre 2026)

### Ajouts

- **Serveur Photon local** (`splitdeck_photon_server`) : pour les jeux dont le multijoueur passe par le nuage Photon, SplitDeck démarre un serveur Photon sur la console pendant la session, sans toucher au jeu ni au système.
- Nouveau profil de jeu : Easy Red 2.

## 0.3.207 — SimplePlanes 2 à deux (8 décembre 2026)

### Ajouts

- Nouveau profil de jeu : SimplePlanes 2.

## 0.3.206 — Door Kickers 2 à deux (8 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Door Kickers 2, avec une conversion manette pour ce jeu à la souris.

## 0.3.205 — Choisir une installation GameDeck sélectionne le jeu, fin de session toujours consignée (8 décembre 2026)

### Corrections

- « Choisir une installation GameDeck » et « Détection automatique » sélectionnent bien le jeu choisi, au lieu de relancer le précédent.
- Une session arrêtée depuis la page n'est plus annoncée ensuite comme « interrompue sans résultat ».

## 0.3.204 — Stronghold: Crusader DE à deux (8 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Stronghold: Crusader DE.

## 0.3.203 — NEBULOUS: Fleet Command à deux (8 décembre 2026)

### Ajouts

- Nouveau profil de jeu : NEBULOUS: Fleet Command.

## 0.3.202 — Railroads Online à deux (8 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Railroads Online.

## 0.3.201 — Pas de terminal ni de navigateur pendant une session (8 décembre 2026)

### Corrections

- Un jeu qui ouvre une page web n'affiche plus de terminal dans l'écran des joueurs.

## 0.3.200 — Desynced à deux (8 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Desynced.

## 0.3.199 — Cosmoteer à deux (8 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Cosmoteer, avec une conversion manette (pointeur, clics, zoom).

## 0.3.198 — Avorion à deux (8 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Avorion, avec une conversion manette.

## 0.3.197 — Avertissement Epic juste (8 décembre 2026)

### Corrections

- L'avertissement « édition liée à un compte Epic » ne s'affiche plus pour un jeu qui utilise EOS Reimagined.

## 0.3.196 — Escape the Backrooms à deux (8 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Escape the Backrooms.

## 0.3.195 — Carrier Command 2 à deux (8 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Carrier Command 2, avec une conversion manette.

## 0.3.194 — Dépôt public remis au propre (8 décembre 2026)

### Modifications

- README français et anglais réécrits ; EOS Reimagined ajouté aux mentions tierces.

## 0.3.193 — Un préfixe par version de Proton quand il le faut (7 décembre 2026)

### Corrections

- Un jeu qui exige un Proton plus ancien que celui du préfixe du joueur reçoit son propre préfixe, avec les sauvegardes et réglages du joueur.

## 0.3.192 — Messages en anglais (7 décembre 2026)

### Ajouts

- Les messages que le joueur peut rencontrer s'affichent en anglais quand Steam est en anglais.

## 0.3.191 — Serveur attendu pour de vrai, hôte proposé à DeckLink (7 décembre 2026)

### Corrections

- Une session dont le joueur 1 héberge la partie est bien proposée aux amis DeckLink.

### Modifications

- Les joueurs partent dès que le serveur écoute, au lieu d'une pause fixe.

## 0.3.190 — Joueurs placés dès leur lancement (7 décembre 2026)

### Modifications

- Chaque joueur est placé dans sa case dès son lancement, sans attendre le dernier.

## 0.3.189 — Manette reconnectée, arrêt plus propre (7 décembre 2026)

### Corrections

- Une manette qui se déconnecte ne ferme plus le jeu ; elle est reprise à son retour.
- Plus de « Game already running » dans Steam après un arrêt brutal de la session.
- L'émulateur Steam reçoit la langue choisie dans Steam.

### Modifications

- Cache de shaders commun à tous les joueurs : le deuxième réutilise ce que le premier a compilé.
- Nouvelle tuile du raccourci, plus lisible sur une télé ; la sélection suit la couleur d'accent de la console.

## 0.3.188 — Techtonica à deux (7 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Techtonica (l'invité rejoint l'hôte depuis la liste d'amis de l'écran titre).

## 0.3.187 — Liste des jeux EOS Reimagined pour GameDeck (7 décembre 2026)

### Ajouts

- SplitDeck publie la liste des jeux qui se jouent à deux avec EOS Reimagined, pour que GameDeck puisse l'indiquer sur ces jeux.

## 0.3.186 — Jump Space à deux avec EOS Reimagined (7 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Jump Space, avec EOS Reimagined (l'invité trouve le hangar de l'hôte dans le Lobby Browser).

## 0.3.185 — Temtem: Swarm à deux avec EOS Reimagined (7 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Temtem: Swarm, avec EOS Reimagined.

## 0.3.184 — Plus de « Game already running » après une session (7 décembre 2026)

### Corrections

- Les processus de jeu Wine restés à moitié fermés sont arrêtés en fin de session : Steam ne refuse plus de relancer une session avec « Game already running ».

## 0.3.183 — Jeux Epic à deux avec EOS Reimagined, Shape of Dreams (7 décembre 2026)

### Ajouts

- **EOS Reimagined** (`splitdeck_eos_paths`) : remplace le temps de la session les bibliothèques Epic Online Services du jeu, une identité Epic par joueur sur le réseau local, sans compte Epic. Téléchargé et vérifié au premier besoin.
- Nouveau profil de jeu : Shape of Dreams.

## 0.3.182 — Len's Island à deux, dossiers préparés dans le profil Windows (7 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Len's Island (l'invité colle le code d'invitation de l'hôte).
- Clé de handler `splitdeck_windata_dirs` : dossiers créés dans le profil Windows de chaque joueur avant le lancement.

### Modifications

- Un nouveau profil de joueur reçoit dès sa création un identifiant Steam émulé stable d'une session à l'autre.

## 0.3.181 — Mars First Logistics à deux (7 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Mars First Logistics (invitation depuis le panneau Friends du menu de pause).

## 0.3.180 — Nuclear Option à deux (7 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Nuclear Option.

## 0.3.179 — Escape Simulator 2 à deux (7 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Escape Simulator 2 (l'invité saisit le code de serveur de l'hôte).

## 0.3.178 — Slay the Spire 2 à deux (7 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Slay the Spire 2 (version Linux, jonction par « Choose Friend to Join »).

## 0.3.177 — Session arrêtée faute de mémoire : la cause est dite (7 décembre 2026)

### Modifications

- Quand le système arrête une session faute de mémoire, SplitDeck l'affiche (« arrêtée par le système faute de mémoire ») et l'écrit dans le journal.

## 0.3.176 — 100% Orange Juice à deux (7 décembre 2026)

### Ajouts

- Nouveau profil de jeu : 100% Orange Juice ; chaque manette pilote son propre pointeur de souris (stick gauche, A et B pour cliquer).

## 0.3.175 — Éditions liées à un compte Epic signalées avant le lancement (7 décembre 2026)

### Ajouts

- Avertissement avant le lancement quand l'édition du jeu exige une connexion à un compte Epic, qui bloque en général la partie à deux.

## 0.3.174 — 9-Bit Armies à deux, journaux des trois dernières sessions (7 décembre 2026)

### Ajouts

- Nouveau profil de jeu : 9-Bit Armies (partie LAN).

### Modifications

- Les journaux des trois dernières sessions sont conservés.

## 0.3.173 — 10 Miles to Safety à deux (6 décembre 2026)

### Ajouts

- Nouveau profil de jeu : 10 Miles to Safety.

### Corrections

- L'illustration large du raccourci est recentrée et montre les quatre quarts dans la tuile de l'accueil.

## 0.3.172 — Page faite pour la manette (6 décembre 2026)

### Modifications

- **Focus à l'ouverture** sur le jeu demandé depuis sa page Steam, sinon le dernier choisi, sinon le premier prêt.
- **Jeux installés seulement**, triés par nom ; les autres derrière « Afficher les N jeux non installés ».
- La variante du jeu s'affiche sous son nom, dans la langue de Steam.
- Une session arrêtée en erreur indique sa date et son heure ; le menu rapide n'affiche plus une fin de plus de 6 heures.
- Nouvelle illustration large du raccourci, un écran partagé en quatre, posée automatiquement.

## 0.3.171 — Gloomhaven à deux (6 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Gloomhaven (session de guilde par code d'invitation ; arrêter la session depuis SplitDeck si la sortie du jeu bloque, la sauvegarde est gardée).

## 0.3.170 — Arguments de lancement du paquet signalés (6 décembre 2026)

### Ajouts

- Avertissement avant le lancement quand le profil lance un autre exécutable ou oublie des arguments attendus par le correctif réseau du jeu.

## 0.3.169 — Une copie du dossier de jeu par joueur (6 décembre 2026)

### Ajouts

- Clé de handler `splitdeck_game_overlay` : chaque joueur a sa propre copie du dossier du jeu ; le dossier d'origine n'est jamais modifié et seules les modifications occupent de la place.

## 0.3.168 — Astuces reprises de PartyDeck (6 décembre 2026)

### Ajouts

- Options compatibles PartyDeck : manettes PlayStation vues comme XInput (`ps_xinput`, actif par défaut), SDL2 du système (`sdl2_override`), `/tmp` propre à chaque joueur, fichiers remplacés et fichiers initiaux du profil fournis par un handler. Les handlers PartyDeck qui s'en servent fonctionnent dans SplitDeck.

## 0.3.167 — 7 Days to Die à deux (6 décembre 2026)

### Ajouts

- Nouveau profil de jeu : 7 Days to Die (jonction par « Connect to IP »).

## 0.3.166 — Invitations acceptées seules par le second joueur (6 décembre 2026)

### Ajouts

- Clé de handler `splitdeck_steam_auto_accept_invite` : avec l'émulateur Steam, l'invité accepte seul les invitations de l'hôte. Désactivée par défaut.

## 0.3.165 — Avertissement SteamStub (6 décembre 2026)

### Ajouts

- Avertissement avant le lancement quand l'exécutable est protégé par SteamStub alors que le profil isole l'API Steam (erreur « Application load error 3:0000065432 » attendue).

## 0.3.164 — Orcs Must Die! 3 à deux (6 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Orcs Must Die! 3 (partie trouvée par Find Game).

## 0.3.163 — Last Train Outta' Wormtown à deux (6 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Last Train Outta' Wormtown (salon privé par code).

## 0.3.162 — Maintenance (6 décembre 2026)

### Modifications

- Aucun changement visible pour le joueur.

## 0.3.161 — Drive Beyond Horizons (5 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Drive Beyond Horizons (invitation dans le jeu, garage commun).

## 0.3.160 — Cooking Simulator à deux (5 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Cooking Simulator (mode multijoueur Poltergeist).

## 0.3.159 — Amis à distance : ce que chaque jeu permet (5 décembre 2026)

### Modifications

- Les fiches d'Escape First Alchemist, Granny: Escape Together, Lost Skies et Sledding Game indiquent si un ami peut rejoindre depuis chez lui.

## 0.3.158 — Lost Skies à deux (5 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Lost Skies (très gourmand en mémoire).

## 0.3.157 — Granny: Escape Together à deux (5 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Granny: Escape Together.

## 0.3.156 — Sledding Game à deux (5 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Sledding Game (salon par code et mot de passe, client Steam partagé).

## 0.3.155 — Escape First Alchemist à deux, stabilité des sessions (5 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Escape First Alchemist (qualité Low conseillée dans chaque instance).

### Corrections

- Deux joueurs dont les noms donneraient le même dossier de profil sont refusés.
- La page de saisie au téléphone ferme une connexion muette après 10 s.

### Modifications

- Journaux des joueurs et du serveur plafonnés : au-delà de 8 Mio, seul le dernier Mio est gardé.

## 0.3.154 — Ghost Exile : commandes (4 décembre 2026)

### Ajouts

- Profil de commandes à la manette pour Ghost Exile.

## 0.3.153 — Saleblazers à deux (4 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Saleblazers.
- Profils de commandes à la manette pour Saleblazers et Demonologist.

### Modifications

- README français et anglais réorganisés : sommaire en tête, historique et galerie repliables.

## 0.3.152 — Safe House, cadenas partagé et manettes (4 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Escape Memoirs: Safe House (jonction par invitation).
- Profils de commandes à la manette pour Escape Memoirs et The Long Drive.

## 0.3.151 — Longvinter, serveur local et deux explorateurs (4 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Longvinter (serveur lancé par l'hôte, connexion directe de l'invité, sauvegardes du serveur par profil, réglages graphiques initiaux réduits).

## 0.3.150 — Supermarket Simulator, rayonnage partagé (4 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Supermarket Simulator.

## 0.3.149 — The Escape: Together, Browns’ House à deux (4 décembre 2026)

### Ajouts

- Nouveau profil de jeu : The Escape: Together (invitation par l'overlay).

## 0.3.148 — PILGRIM, deux joueurs et leurs lanternes (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : PILGRIM, avec commandes à la manette (X lanterne, RT pour l'allumer, Start réglages).

## 0.3.147 — Rooftops & Alleys, parkour à deux (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Rooftops & Alleys (navigateur Online, menus à la manette).

## 0.3.146 — My Supermarket, magasin commun (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : My Supermarket, avec commandes à la manette (Y tablette, RT pose, Start pause).

## 0.3.145 — Scrap Mechanic, construction commune (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Scrap Mechanic (mode Creative, invitation par menu contextuel).

## 0.3.144 — Kingdoms Reborn, ville coopérative (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Kingdoms Reborn (menus et construction au pointeur).

## 0.3.143 — Grocery Store Simulator (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Grocery Store Simulator (jonction par invitation).

## 0.3.142 — Blood and Bacon en coopération (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Blood and Bacon.

## 0.3.141 — Golf Gang à deux (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Golf Gang.

## 0.3.140 — Monde coopératif Mechanica (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Mechanica (monde commun, déplacements et inventaires indépendants, sauvegarde de l’hôte conservée).
- LB+Y ouvre et ferme la surcouche d’invitation dans Mechanica.

## 0.3.139 — Substitutions compatibles avec une API isolée (3 décembre 2026)

### Modifications

- Les bibliothèques d’origine du jeu peuvent rester en place, en lecture seule, à côté d’une API Steam isolée.

## 0.3.138 — Besiege : construction commune (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Besiege (monde LAN partagé, caméras, construction et simulation séparées).

## 0.3.137 — Brick Rigs : bac à sable commun (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Brick Rigs (cartes Bricksville et Grid Map à deux, commandes séparées).

## 0.3.136 — Stormworks : monde commun (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Stormworks (sauvegarde commune, manette convertie en clavier et souris par joueur).

## 0.3.135 — CUFFBUST : prison commune (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : CUFFBUST (manette convertie en clavier et souris par joueur).

## 0.3.134 — Murky Divers : pilotage et réparation (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Murky Divers (sous-marin commun, pilotage et réparation à la manette).

## 0.3.133 — BOKURA: planet à deux (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : BOKURA: planet (salon rejoint par code, reprise de la partie possible ; service en ligne du jeu requis).

### Modifications

- Prise en charge de Plutonium étendue aux prérequis de Black Ops ; World at War garde sa recette.

## 0.3.132 — The Break-In nonVR à deux (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : The Break-In (non VR), salon public ou privé, manette convertie par joueur.

## 0.3.131 — Journey to the Savage Planet en coopération (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Journey to the Savage Planet (invitation du jeu, identités Steam séparées, pause indépendante).

## 0.3.130 — World at War Zombies à la manette (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Call of Duty: World at War Zombies avec Plutonium (Back lance Nacht chez l’hôte, l’invité rejoint quand l’hôte est prêt).

### Modifications

- Plus d’attente après le lancement du dernier joueur : disposition et état « en cours » disponibles immédiatement.

## 0.3.129 — World at War Zombies et diagnostic BO2 (3 décembre 2026)

### Modifications

- Notes de compatibilité sur World at War Zombies (Plutonium) et Black Ops II mises à jour.

## 0.3.128 — Labyrinthine (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Labyrinthine (profil manette dédié, démarrages espacés et graphismes bas pour limiter la mémoire).

## 0.3.127 — Comparaison DirectX 11 (3 décembre 2026)

### Modifications

- Notes de compatibilité mises à jour (Smalland en DirectX 11).

## 0.3.126 — Commandes traduites sans double entrée (3 décembre 2026)

### Ajouts

- Option `splitdeck_input_map_only` : le jeu ne voit que la manette convertie de son joueur, sans double entrée.
- Profil de commandes `murky` pour Murky Divers.

## 0.3.125 — R.E.P.O. 0.5.1 (3 décembre 2026)

### Modifications

- Notes de compatibilité sur R.E.P.O. 0.5.1 mises à jour.

## 0.3.124 — Diagnostics de lancement et d’invitation (3 décembre 2026)

### Modifications

- Notes de compatibilité sur The FriendShip, PILGRIM et My SuperMarket mises à jour.

## 0.3.123 — Comparaisons Smalland et PILGRIM (3 décembre 2026)

### Modifications

- Notes de compatibilité sur Smalland et PILGRIM mises à jour.

## 0.3.122 — Oh Deer à deux (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Oh Deer (serveurs locaux, deux identités, commandes clavier et souris adaptées aux manettes).

## 0.3.121 — The Spell Brigade à deux (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : The Spell Brigade (jonction par code, personnages indépendants).
- Variable de handler `$HOSTHOME` : dossier personnel de l’utilisateur de la console.

## 0.3.120 — Diagnostics des correctifs réseau et de Plutonium (3 décembre 2026)

### Modifications

- Notes de compatibilité sur World at War (Plutonium) et Witch It mises à jour.

## 0.3.119 — Sélection du jeu à rejoindre (3 décembre2026)

### Corrections

- Une jonction DeckLink choisit le profil compatible et installé (port, protocole, mode) au lieu du premier du catalogue.
- Un identifiant Steam explicite ne mène plus à un autre jeu du même nom ; en cas de doute, la jonction est refusée avec un message clair.

## 0.3.118 — Dig or Die et build par session (3 décembre2026)

### Ajouts

- Nouveau profil de jeu : Dig or Die (même monde, commandes et inventaires indépendants).
- Option `splitdeck_steam_build_id` : numéro de build Steam annoncé au jeu, pour les éditions qui quittent avant le menu.

## 0.3.117 — Super Battle Golf (3 décembre2026)

### Ajouts

- Nouveau profil de jeu : Super Battle Golf (salon local, parcours partagé).

## 0.3.116 — Pratfall et invitations locales (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Pratfall.
- Un profil peut demander l’API Steam expérimentale de l’émulateur ; l’interface propose de l’installer avant le lancement.

## 0.3.115 — Wildmender (3 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Wildmender (connexion directe ; l’hôte termine l’introduction avant d’inviter).

## 0.3.114 — Tinkertown (2 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Tinkertown (serveur dédié en arrière-plan, connexion par IP ; GE-Proton requis).
- Variable de serveur `$PROTON` : le Proton choisi pour la session.

## 0.3.113 — suivi des sessions interrompues (2 décembre 2026)

### Corrections

- Une session dont le lanceur a disparu est bien marquée terminée, sans joueur actif, avec un message indiquant qu’aucun résultat de sortie n’est connu.

## 0.3.112 — ATLYSS (2 décembre 2026)

### Ajouts

- Nouveau profil de jeu : ATLYSS (profil manette `atlyss`, sauvegardes par joueur).

## 0.3.111 — client Steam partagé et Proton 11 (2 décembre 2026)

### Corrections

- Avec GE-Proton 11, le partage du client Steam reste actif même quand un ancien profil fournit `UMU_ID=0`.

## 0.3.110 — In Silence (2 décembre 2026)

### Ajouts

- Nouveau profil de jeu : In Silence (profil manette `insilence`, converti en clavier et souris par joueur).

## 0.3.109 — Sons Of The Forest (2 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Sons Of The Forest (très gourmand en mémoire : 16 Go de RAM et un fichier d’échange conseillés).

## 0.3.108 — Dinkum LAN (2 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Dinkum (LAN ; une première journée sauvegardée est nécessaire).

## 0.3.107 — The Headliners et Nuclear Nightmare (2 décembre 2026)

### Ajouts

- Nouveaux profils de jeu : The Headliners, Nuclear Nightmare (qualité basse et fichier d’échange conseillés).

## 0.3.106 — V Rising LAN (2 décembre 2026)

### Ajouts

- Nouveau profil de jeu : V Rising (serveur LAN ; qualité basse et fichier d’échange conseillés).

## 0.3.105 — Satisfactory IP (2 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Satisfactory (connexion par IP, inventaires séparés, sauvegarde).

## 0.3.104 — Green Hell et Risk of Rain 2 (2 décembre 2026)

### Ajouts

- Nouveaux profils de jeu : Green Hell, Risk of Rain 2.

## 0.3.103 — The Forest : interfaces Steam et partie commune (2 décembre 2026)

### Ajouts

- Nouveau profil de jeu : The Forest.
- Option `splitdeck_steam_interfaces_source` : versions des interfaces Steam lues dans une bibliothèque d’origine du jeu.

## 0.3.102 — Veloren : monde commun et sauvegardes (2 décembre 2026)

### Ajouts

- Nouveau profil de jeu : Veloren (client et serveur Linux officiels, monde et personnages conservés).

## 0.3.101 — World of Padman confirmé (1er décembre 2026)

### Modifications

- Notes de compatibilité de World of Padman mises à jour ; aucun changement du plugin.

## 0.3.100 — Hypersomnia et Warsow confirmés (1er décembre 2026)

### Modifications

- Notes de compatibilité de Hypersomnia et Warsow mises à jour ; aucun changement du plugin.

## 0.3.99 — Insurgency ; un joueur héberge la partie (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Insurgency (coop Checkpoint contre des bots, hébergée par le joueur 1).
- **Hôte joueur** : `splitdeck_host_args` fait héberger la partie par le jeu du joueur 1, les autres le rejoignent (jeux sans serveur séparé).
- **Jonction LAN** : `splitdeck_join_lan` rejoint par l'adresse réseau locale de la console (moteur Source).

### Modifications

- La pause entre les démarrages des joueurs peut monter jusqu'à 120 secondes, le temps qu'un hôte charge sa carte.

## 0.3.98 — Plus de client Steam installé par une protection de jeu (30 novembre 2026)

### Corrections

- Un jeu protégé par SteamStub ne fait plus installer un client Steam complet dans le profil d'un joueur.

## 0.3.97 — Killing Floor ; serveurs avec l'émulateur Steam (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Killing Floor (édition Linux, serveur dédié local), avec sa traduction manette.
- Les serveurs dédiés peuvent charger l'émulateur Steam.

### Corrections

- L'émulateur Steam reçoit les versions d'interfaces du jeu d'origine : Killing Floor ne plante plus dans ses statistiques.

## 0.3.96 — Jeux Steam : redistribuables, API Steam Linux, certificats (30 novembre 2026)

### Ajouts

- **Redistribuables** : ceux qu'installe Steam avec le jeu (Visual C++) sont installés une fois dans le préfixe Proton de chaque joueur (`splitdeck_prefix_setup`).
- L'émulateur Steam prend aussi en charge l'API Steam des jeux Linux (32 et 64 bits).

### Corrections

- Téléchargements de l'émulateur et des mises à jour avec les certificats du système (erreur CERTIFICATE_VERIFY_FAILED sur CachyOS).

## 0.3.95 — World of Padman ; plus de client Steam installé dans les profils (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : World of Padman (serveur dédié local).

### Corrections

- Une saisie de texte dans un jeu ne fait plus installer un client Steam complet dans le profil du joueur (clavier visuel de Steam désactivé par instance).

## 0.3.94 — World of Padman dans la source de jeux libres (30 novembre 2026)

### Ajouts

- Source « Jeux libres en réseau » : World of Padman 1.7.0.

## 0.3.93 — Warsow (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Warsow (serveur privé, deux joueurs connectés automatiquement, manette native).

## 0.3.92 — Warsow dans la source de jeux libres (30 novembre 2026)

### Ajouts

- Source « Jeux libres en réseau » : Warsow 2.1.2.

## 0.3.91 — Hypersomnia (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Hypersomnia (serveur local avec bots, équipes opposées), avec sa traduction manette.

## 0.3.90 — Source de jeux libres en réseau (30 novembre 2026)

### Ajouts

- Nouvelle source GameDeck « Jeux libres en réseau » : fichiers officiels de jeux libres ou gratuits, avec taille et empreinte SHA-256.

## 0.3.89 — Manettes gérées par Steam Input (30 novembre 2026)

### Corrections

- Chaque jeu voit de nouveau la manette de son joueur quand Steam Input gère les manettes (DDNet restait immobile).

### Modifications

- DDNet : sur un écran 16:9, préférer la disposition haut/bas.

## 0.3.88 — Heroes of Hammerwatch (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Heroes of Hammerwatch. Si la liste des serveurs est vide, l'actualiser après le chargement de l'hôte.

## 0.3.87 — Heroes of Hammerwatch II (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Heroes of Hammerwatch II. Attendre le chargement de l'hôte avant d'ouvrir la liste en ligne de l'invité.

## 0.3.86 — Keplerth (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Keplerth (coop par IP locale), avec une traduction manette propre à chaque joueur. Rejoindre après le chargement du monde de l'hôte.

## 0.3.85 — We Were Here Together (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : We Were Here Together.

## 0.3.84 — We Were Here Too (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : We Were Here Too.

## 0.3.83 — UpGun (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : UpGun (salon sur invitation).

## 0.3.82 — Operation: Tango (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Operation: Tango (les deux rôles dans la même mission). La vidéo d'introduction s'affiche en mire colorée : A la passe.

## 0.3.81 — In Sink (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : In Sink.

## 0.3.80 — Wizard with a Gun (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Wizard with a Gun.

## 0.3.79 — Ale & Tale Tavern (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Ale & Tale Tavern.

### Modifications

- Les sauvegardes séparées par joueur peuvent coexister avec l'API Steam d'origine du jeu.

## 0.3.78 — FOREWARNED (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : FOREWARNED.

## 0.3.77 — Lunch Lady et Tinkerlands (30 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : Lunch Lady, Tinkerlands.

### Corrections

- Chemin d'installation de Windblown retrouvé.

## 0.3.76 — Gatekeeper (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Gatekeeper.

## 0.3.75 — Luma Island et illustrations des raccourcis existants (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Luma Island.

### Modifications

- Le raccourci Steam existant reçoit ses illustrations dès le chargement du plugin.
- L'API Steam d'origine, quand un jeu en a besoin, est téléchargée depuis une archive officielle vérifiée et montée en lecture seule.

## 0.3.74 — Illustrations du raccourci Steam (30 novembre 2026)

### Ajouts

- Couverture, fond, logo et vignette générés localement pour le raccourci Steam des sessions, sans téléchargement.

## 0.3.73 — Dark Hours (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Dark Hours.

## 0.3.72 — We Need To Go Deeper (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : We Need To Go Deeper (LAN natif).

## 0.3.71 — HELLCARD (30 novembre 2026)

### Ajouts

- Nouveau profil de jeu : HELLCARD. Limite connue : le retour au salon après une déconnexion plante ; quitter par la pause sur les deux instances.

## 0.3.70 — APICO (29 novembre 2026)

### Ajouts

- Nouveau profil de jeu : APICO (édition Linux), avec sa traduction manette.

## 0.3.69 — Zort (29 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Zort (LAN natif).

## 0.3.68 — PULSAR (29 novembre 2026)

### Ajouts

- Nouveau profil de jeu : PULSAR, avec sa traduction manette et des réglages et sauvegardes séparés par joueur.

## 0.3.67 — Sun Haven (29 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Sun Haven (jonction par invitation).

## 0.3.66 — KLETKA (29 novembre2026)

### Ajouts

- Nouveau profil de jeu : KLETKA (jonction par la liste d'amis du jeu).

## 0.3.65 — Deep Rock Galactic (29 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Deep Rock Galactic (invitation par l'overlay ; préparation au clavier et pointeur).

## 0.3.64 — Escape Simulator (29 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Escape Simulator (invitation privée), avec sa traduction manette.

## 0.3.63 — Fast Food Simulator (29 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Fast Food Simulator (RT interagit, RB + croix déplace le pointeur, Start ouvre le menu).

## 0.3.62 — LOCKDOWN Protocol (29 novembre2026)

### Ajouts

- Nouveau profil de jeu : LOCKDOWN Protocol, avec des réglages graphiques allégés au lancement.

## 0.3.61 — The Planet Crafter (29 novembre2026)

### Ajouts

- Nouveau profil de jeu : The Planet Crafter (jonction par code).

## 0.3.60 — Dale & Dawson (29 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Dale & Dawson (LAN). Maintenir X pour les options, A confirme, X ou RB avec la croix déplace le pointeur.

## 0.3.59 — MIMESIS (29 novembre2026)

### Ajouts

- Nouveau profil de jeu : MIMESIS (code privé). Maintenir LT pour interagir ; tous les joueurs à bord avant le départ.

## 0.3.58 — Liar’s Bar (29 novembre2026)

### Ajouts

- Nouveau profil de jeu : Liar's Bar, avec sa traduction manette.

## 0.3.57 — Buckshot Roulette (29 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Buckshot Roulette, avec un pointeur dédié. RT valide les boutons des menus.

## 0.3.56 — Gunfire Reborn (29 novembre2026)

### Ajouts

- Nouveau profil de jeu : Gunfire Reborn. Ouvrir l'overlay de l'invité avant l'invitation.
- Overlay Steam activable par profil pour les jeux Windows, sans toucher aux réglages d'origine.

## 0.3.55 — Content Warning (29 novembre2026)

### Ajouts

- Nouveau profil de jeu : Content Warning.
- Option réseau externe par jeu Windows utilisant l'émulateur Steam, montée en lecture seule.

## 0.3.54 — Crab Champions et Factorio (29 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : Crab Champions (invitation), Factorio (LAN, préparation au clavier et pointeur).

## 0.3.53 — WEBFISHING et Pacify (29 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : WEBFISHING, Pacify.
- Un fichier du jeu peut être remplacé le temps d'une session, en lecture seule, sans être modifié sur le disque.

## 0.3.52 — BOKURA, coopération et reprise (29 novembre 2026)

### Ajouts

- Nouveau profil de jeu : BOKURA (connexion par code, reprise au point de contrôle).

### Corrections

- L'état de préparation de la session est écrit d'un bloc, pour ne jamais être lu vide.

## 0.3.51 — Barotrauma et nettoyage des arrêts (29 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Barotrauma.

### Corrections

- Les processus Wine détachés d'une session sont arrêtés de façon fiable, sans toucher aux autres processus.

## 0.3.50 — Core Keeper à30 FPS (29 novembre 2026)

### Modifications

- Core Keeper : profil plafonné à 30 images/s ; le joueur qui reste continue quand l'autre quitte.

## 0.3.49 — Wildermyth en LAN (29 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Wildermyth (LAN, sauvegarde chez l'hôte).

## 0.3.48 — Réglage FPS et priorité coop moderne (29 novembre 2026)

### Ajouts

- **Limite d'images par jeu** (`splitdeck_fps_limit`) : appliquée séparément à chaque instance, rien ne change par défaut.

## 0.3.47 — XPilot NG (29 novembre 2026)

### Ajouts

- Nouveau profil de jeu : XPilot NG (serveur privé, jonction automatique).

## 0.3.46 — Tiberian Dawn, Dune 2000 et Teeworlds à trois (29 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : OpenRA Tiberian Dawn, OpenRA Dune 2000.

### Modifications

- OpenRA Red Alert : réglages initiaux corrigés, annonce publique et télémétrie désactivées par défaut.
- Teeworlds : un ami peut rejoindre la partie avec DeckLink.

## 0.3.45 — Bos Wars et Freeciv (29 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : Bos Wars, Freeciv (chaque nouveau monde a son propre dossier de sauvegardes).

## 0.3.44 — Tremulous, Urban Terror, Warfork (29 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : Tremulous, Tesseract, Urban Terror, Warfork.
- Réglage `splitdeck_local_hosts` pour les jeux qui ont besoin d'une adresse locale par joueur.

## 0.3.43 — Trois jeux réseau et clavier SDL3 (29 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : Smokin' Guns, OpenDungeons, Quetoo.

### Corrections

- Le clavier Steam ne s'ouvre plus de lui-même dans Globulation 2 et Quetoo.

## 0.3.42 — Cinq jeux réseau supplémentaires (29 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : Marathon 2, Marathon Infinity, OpenSoldat, EmptyEpsilon, Globulation 2.

## 0.3.41 — Lix et Marathon (29 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : Lix (jouable à la manette), Marathon (Aleph One).
- Réglage `splitdeck_proton_defaults` : fichiers de configuration initiaux dans le profil Windows de chaque joueur, sans écraser l'existant.

## 0.3.40 — Seven Kingdoms, OpenSpades et netPanzer (29 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : Seven Kingdoms: Ancient Adversaries, OpenSpades, netPanzer.

## 0.3.39 — FreeOrion, OpenHV, FreeDM et Unvanquished (29 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : FreeOrion, OpenHV, FreeDM, Unvanquished.
- OpenHV et OpenRA : L3 sélectionne les unités, R3 recentre sur la base.

## 0.3.38 — Jeux Java et premier invité DeckLink (29 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : Nexuiz Classic, Mindustry, Necesse, OpenRA Red Alert.
- **Jeux Java** : lancement direct des `.jar` avec le Java du système et un dossier par joueur ; un Java absent est signalé.
- DDNet : un ami peut rejoindre la partie avec DeckLink.

## 0.3.37 — Alien Arena et trois jeux de stratégie (29 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : Alien Arena, MegaGlest, 0 A.D., Widelands.

## 0.3.36 — BZFlag, OpenTTD et Warzone2100 (29 novembre2026)

### Ajouts

- Nouveaux profils de jeu : BZFlag, OpenTTD (sauvegarde et reprise automatiques), Warzone 2100.
- Réglages initiaux par joueur (noms propres à chacun), sans écraser une configuration existante.

## 0.3.35 — Cinq jeux réseau supplémentaires (29 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : Valheim, AssaultCube, Sauerbraten, Red Eclipse, Minetest/Luanti.
- Variables `$SERVER_HOST` et `$SERVER_PORT` pour les jeux qui demandent l'adresse et le port séparément.

## 0.3.34 — OpenArena en réseau local (29 novembre 2026)

### Ajouts

- Nouveau profil de jeu : OpenArena (serveur local, jonction automatique, commandes manette dédiées).

## 0.3.33 — Roboquest à deux (29 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Roboquest (jonction par code).

## 0.3.32 — Identités de profil conservées (29 novembre 2026)

### Corrections

- L'identité et les réglages de chaque joueur pour le client hors ligne sont conservés d'une relance à l'autre.

### Modifications

- Necesse : commandes manette adaptées au jeu.

## 0.3.31 — Torchlight II et Starbound (29 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : Torchlight II, Starbound (commandes manette par joueur).
- Core Keeper : profil expérimental.

## 0.3.30 — Duck Game (29 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Duck Game.

### Corrections

- Portal 2 : instructions manette corrigées (X depuis Co-op Mode).

## 0.3.29 — Progression et reprises à deux (29 novembre 2026)

### Modifications

- Borderlands 2 : rendu 1280×800 pour que la confirmation du personnage reste visible.
- Notes de jeu enrichies : Cuphead, Spelunky 2, SpeedRunners, Castle Crashers, RV There Yet?, Terraria, Broforce, Stardew Valley, Left 4 Dead 2, Human: Fall Flat, Don't Starve Together.

## 0.3.28 — Manettes isolées pour Muck (28 novembre 2026)

### Ajouts

- **Conversion manette vers clavier et souris par instance**, sans clavier virtuel global ; débrancher une manette ne ferme que son instance.
- Nouveau profil de jeu : Muck.

## 0.3.27 — Commandes (28 novembre 2026)

### Corrections

- Xonotic : axes de visée corrigés, saut, accroupissement et scores à la manette.

### Modifications

- Notes de jeu précisées : SuperTuxKart, Muck, Lethal Company, ROUNDS, Overcooked 2.

## 0.3.26 — Catalogue et fiches Steam allégés (28 novembre 2026)

### Modifications

- Catalogue et fiches Steam plus rapides et plus légers ; aucune requête pour les jeux non pris en charge.
- Teeworlds : commandes manette par défaut pour les nouveaux profils.

## 0.3.25 — Arrêt fiable et suivi des manettes (28 novembre 2026)

### Corrections

- Arrêter pendant le démarrage ferme tout ce qui a été lancé, sans démarrer de joueur supplémentaire.
- Placement des fenêtres : erreur claire au lieu d'une attente sans fin.
- Une seule installation de l'émulateur à la fois.

### Modifications

- État de la session et manettes actualisés toutes les deux secondes, noms et affectations conservés au branchement.
- Taille du journal limitée.
- DDNet : commandes manette par défaut pour les nouveaux profils.

## 0.3.24 — Cinq jeux supplémentaires et dossier de travail isolé (28 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : Left 4 Dead 2, Heave Ho, Spelunky 2, Cuphead, SpeedRunners.
- Réglage `splitdeck_profile_workdir` : dossier de travail propre à chaque joueur, pour les jeux qui écrivent dans leur propre dossier.

### Corrections

- Un profil de jeu invalide n'empêche plus l'affichage du catalogue.
- Les chemins contenant espaces, apostrophes ou antislashs sont conservés dans les arguments.
- Left 4 Dead 2 : le raccourci Back n'est plus écrasé par les commandes manette.

## 0.3.23 — Sept jeux locaux (28 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : Ultimate Chicken Horse, Enter the Gungeon, PlateUp!, Lovers in a Dangerous Spacetime, Ember Knights, Moving Out, Portal 2.

## 0.3.22 — Trois jeux locaux et choix de Proton (28 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : Castle Crashers, Trine 2, Overcooked 2.
- Réglage `splitdeck_proton` : version de Proton imposée par un jeu ; si elle manque, la préparation s'arrête avec un message.

### Modifications

- Les jeux à caméra commune sont distingués des modes à plusieurs vues.

## 0.3.21 — Call of Duty 2 (28 novembre 2026)

### Corrections

- Le compteur de joueurs n'annonce plus de joueur actif après la fin d'une session.

### Modifications

- Call of Duty 2 : deux instances démarrent, mais la jonction est refusée par le jeu (« Key Code is not valid ») ; pas de profil pour l'instant.

## 0.3.20 — Broforce et sauvegardes par profil (28 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : Broforce (Linux), Barony.
- **`splitdeck_profile_dirs`** : sauvegardes écrites à côté de l'exécutable conservées par joueur, sans toucher aux fichiers d'origine.

## 0.3.19 — Terraria en écran partagé (28 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Terraria (édition Windows 1.4.5), personnages et monde sauvegardés séparément.

## 0.3.18 — RV There Yet? en LAN (28 novembre 2026)

### Ajouts

- Nouveau profil de jeu : RV There Yet? (hôte, découverte LAN, deux joueurs dans le camping).

## 0.3.17 — Project Zomboid et résolution interne (28 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Project Zomboid (Linux), sauvegardes par joueur.
- **`splitdeck_render_size`** : résolution interne fixe, quel que soit le format de la case.

## 0.3.16 — Pilote SDL des jeux Windows (28 novembre 2026)

### Corrections

- Les jeux Windows ne reçoivent plus le pilote SDL x11 du système (Terraria n'atteignait pas son menu sous Proton) ; les choix des profils restent prioritaires.

## 0.3.15 — ROUNDS, Lethal Company, Stardew Valley (28 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : ROUNDS, Lethal Company, Stardew Valley (écran partagé natif).

### Modifications

- DeckLink indique quand la jonction à distance n'est pas configurée pour une session, sans présenter le jeu comme incapable de multijoueur.

## 0.3.14 — Lanceurs et client Steam (28 novembre 2026)

### Ajouts

- **`splitdeck_keep_window`** : garde une fenêtre ouverte pendant le passage d'un sélecteur au jeu.
- **`splitdeck_share_steam_client`** : le client Steam connecté est visible du joueur en lecture seule, sans copie de jeton (incompatible avec l'émulateur Steam).

## 0.3.13 — Suivi des instances pendant la partie (28 novembre 2026)

### Ajouts

- Une instance arrêtée s'affiche aussitôt avec son code de sortie ; les autres joueurs continuent et « Arrêter » reste disponible.
- Le nombre de joueurs encore actifs est transmis à DeckLink.

## 0.3.12 — Dossier de lancement des jeux (28 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Don't Starve Together (LAN hors ligne).
- **`splitdeck_workdir`** : lancement depuis un sous-dossier du jeu.

## 0.3.11 — Sessions après un redémarrage (28 novembre 2026)

### Corrections

- Un numéro de processus réutilisé après un redémarrage ne bloque plus le lancement et n'est plus pris pour la session à arrêter.

## 0.3.10 — Fin de partie et arrêt depuis Steam (28 novembre 2026)

### Corrections

- Le code de sortie de chaque instance est conservé : un plantage de gamescope n'est plus masqué, et un arrêt demandé reste distinct d'un échec.
- « Arrêter » reste accessible au démarrage et quand le jeu est fini mais que Steam garde le raccourci actif ; un message donne le code d'erreur.

## 0.3.9 — Installations GameDeck avec lanceur (28 novembre 2026)

### Ajouts

- Reconnaissance des installations GameDeck livrées avec un lanceur `start` et un préfixe Wine intégré.

## 0.3.8 — Choisir l'installation GameDeck (28 novembre 2026)

### Ajouts

- Choix d'une installation précise depuis la bibliothèque GameDeck, sans éditer de profil ; retour possible à la détection automatique.

### Modifications

- Le choix est conservé au redémarrage, et refusé pendant une session ; une copie disparue ne change pas de jeu en silence.

## 0.3.7 — Écran partagé natif et Human Fall Flat (28 novembre 2026)

### Ajouts

- **`splitdeck_native_split`** : une seule instance reçoit toutes les manettes, le jeu gère lui-même son écran partagé.
- Nouveau profil de jeu : Human Fall Flat (écran partagé natif).

### Modifications

- Un jeu limité à deux joueurs réduit la sélection de trois ou quatre joueurs.

## 0.3.6 — Mises à jour et saisie au téléphone (28 novembre 2026)

### Ajouts

- Mises à jour depuis un dépôt GitHub ou Gitea : aperçu, confirmation, vérification SHA-256 et installation par Decky Loader, refusée pendant une session.
- QR code temporaire (cinq minutes, usage unique) pour saisir l'adresse du dépôt au téléphone.
- Interface en français et en anglais.

## 0.3.5 — Borderlands 2 et protection des sessions (28 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Borderlands 2 (disposition haut/bas recommandée).

### Corrections

- Impossible de préparer une nouvelle session pendant qu'une autre démarre ou tourne.

## 0.3.4 — Profils personnels (28 novembre 2026)

### Ajouts

- Nouveau profil de jeu : Muck.
- README avec logo, captures, guide des profils et tableau de compatibilité.

### Modifications

- Un profil personnel remplace le profil fourni de même nom ; un profil personnel invalide ne masque plus le profil fourni.

## 0.3.3 — Xonotic à plusieurs, DDNet à 4 (28 novembre 2026)

### Corrections

- Xonotic : le deuxième joueur peut enfin se connecter au serveur local, et la question des statistiques au premier lancement ne s'affiche plus.

### Modifications

- DDNet fonctionne à quatre joueurs en quarts d'écran. L'accueil du serveur Xonotic se valide encore à la souris.

## 0.3.2 — SuperTuxKart, Teeworlds, Xonotic (28 novembre 2026)

### Ajouts

- Nouveaux profils de jeu : SuperTuxKart, Teeworlds, Xonotic (Teeworlds et Xonotic peuvent être rejoints à distance par DeckLink).
- **`splitdeck_min_height`** (hauteur de rendu minimale) et **`splitdeck_first_run_args`** (premier lancement par joueur).

### Modifications

- Un dossier de cache par joueur ; le serveur de jeu a son propre dossier et n'écrit plus dans la configuration d'un joueur.
- Avant chaque joueur, attente que la mémoire libre repasse au-dessus de 3 Gio (une minute au plus).

## 0.3.1 — Jeux Steam en sous-dossier, bibliothèques sur un autre disque (27 novembre 2026)

### Corrections

- Un jeu Steam rangé dans un sous-dossier (DDNet) est trouvé.
- Les bibliothèques Steam sur une carte ou un second disque sont lues.

## 0.3.0 — Bouton « Écran partagé » sur les fiches Steam, émulateur Steam par joueur (27 novembre 2026)

### Ajouts

- Bloc « Écran partagé » sous « Jouer » sur la fiche Steam des jeux compatibles, accessible à la manette ; il signale ce qui manque.
- Émulateur Steam par joueur (gbe_fork), installé à la demande et vérifié : chaque joueur a son Steam émulé à son nom, les instances se trouvent comme sur un même réseau ; la vraie installation Steam n'est pas modifiée.
- Nouveaux profils de jeu : Borderlands 2, Borderlands: The Pre-Sequel, Borderlands 2 Game of the Year Enhanced (émulateur Steam).

### Modifications

- Les préfixes Proton des joueurs sont créés l'un après l'autre, avec attente de mémoire libre, pour ne pas figer la console.

## 0.2.0 — Un ami à distance rejoint la partie avec DeckLink (27 novembre 2026)

### Ajouts

- La session est annoncée à DeckLink (jeu, nombre de joueurs, serveur) ; un ami la rejoint depuis sa console, sur le réseau local ou par Internet.
- **`splitdeck_join`** et variable `$SERVER` pour les profils ; la page indique les jeux joignables à distance.

## 0.1.0 — Première version (27 novembre 2026)

### Ajouts

- Écran partagé local de 2 à 4 joueurs depuis le Game Mode, entièrement à la manette : jeu, nombre de joueurs, disposition avec aperçu, une manette par joueur (appui sur A).
- Une fenêtre gamescope par joueur, chaque jeu isolé avec sa seule manette, un profil et un préfixe Proton par joueur.
- Profils au format PartyDeck (spec 3) avec serveur LAN optionnel ; profil fourni : DDNet.
