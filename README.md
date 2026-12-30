<p align="center">
  <b>Français</b> · <a href="README.en.md">English</a>
</p>

<p align="center">
  <img src="res/logo.svg" width="70%" alt="SplitDeck — un écran, toute la bande">
</p>

<p align="center">
  <a href="https://github.com/GaetRekt/SplitDeck/releases"><img alt="Statut : expérimental" src="https://img.shields.io/badge/statut-exp%C3%A9rimental-edb85b?style=for-the-badge&labelColor=101820"></a>
  <img alt="Decky Loader" src="https://img.shields.io/badge/Decky%20Loader-plugin-59b8e8?style=for-the-badge&labelColor=101820">
  <a href="LICENSE"><img alt="Licence MIT" src="https://img.shields.io/badge/licence-MIT-8cda6a?style=for-the-badge&labelColor=101820"></a>
</p>

<p align="center"><b>L'écran partagé local pour les jeux qui n'en ont pas, depuis le mode Jeu de Steam.</b></p>

<!-- ai-notice -->
> [!IMPORTANT]
> **Projet réalisé avec l'IA, à l'état d'ébauche.** Le code et la documentation de ce dépôt ont été écrits avec l'aide de l'intelligence artificielle. Ce n'est pas un produit fini : il sert à proposer des idées et à montrer ce qu'il est possible de faire. Libre à vous de l'essayer et de le reprendre ; il est fourni sans garantie ni suivi promis.

> [!WARNING]
> ⚠️ **Projet expérimental, pas pour la production.** Sauvegardez vos données et vos parties avant toute mise à jour
> et attendez-vous à des défauts.
> Aucune garantie n'est donnée.

## Sommaire

- [Présentation](#présentation)
- [Fonctionnalités](#fonctionnalités)
- [Captures](#captures)
- [Installation](#installation)
- [Utilisation](#utilisation)
- [Réglages](#réglages)
- [Compatibilité et limites](#compatibilité-et-limites)
- [Confidentialité](#confidentialité)
- [Dépannage](#dépannage)
- [Plugins associés](#plugins-associés)
- [Construction depuis les sources](#construction-depuis-les-sources)
- [Licence](#licence)
- [Crédits](#crédits)

## Présentation

**SplitDeck ajoute un écran partagé local aux jeux qui ne proposent que du multijoueur en réseau local ou en ligne.** Depuis le mode Jeu de Steam, choisissez un jeu installé, les joueurs, leurs manettes et la disposition : SplitDeck lance une instance du jeu par joueur, chacune dans sa fenêtre, avec sa manette et son profil, puis les réunit dans la même partie. C'est l'idée de PartyDeck ou Nucleus Co-op, pensée pour la console et la manette.

**Pour qui ?** Deux à quatre personnes devant le même écran (PC de salon, console Linux, Steam Deck branchée à une télé) qui veulent jouer ensemble à un jeu prévu pour plusieurs machines.

**Quel problème ?** Beaucoup de jeux coopératifs récents n'ont pas d'écran partagé : il faudrait une machine et un compte par joueur. SplitDeck isole chaque joueur (manette, dossier personnel, préfixe Proton, sauvegardes) et prépare la jonction réseau entre les instances, jeu par jeu, grâce à des *handlers*.

**Plus de 500 handlers fournis.** Chacun décrit une édition précise d'un jeu et la façon de réunir les joueurs. La plupart sont prévus pour deux joueurs, environ un quart pour quatre. Ses notes, en anglais, sont dans **Détails techniques**, sous le jeu choisi : qui héberge, qui rejoint, ce qui n'a pas été vérifié. Un jeu Windows sans handler peut être essayé par le réglage automatique.

## Fonctionnalités

**Écran partagé**

- Deux joueurs en haut/bas ou gauche/droite, trois joueurs avec plusieurs dispositions, quatre joueurs en quadrants, selon le handler et les ressources disponibles.
- Une fenêtre gamescope par joueur dans un KWin imbriqué, placement automatique, limite d'images par seconde facultative par instance.
- **Image au choix** : résolution du jeu (taille de la case, 540 p, 720 p, 900 p ou 1080 p minimum) et affichage dans la case (proportions gardées, étiré pour remplir sans rien couper, rempli et rogné), pour tous les jeux, jeu par jeu ou fenêtre par fenêtre, selon la puissance disponible. [Rendu et cadence](docs/HANDLERS.md#rendu-et-cadence).
- Sortie propre : suivi des joueurs encore actifs, arrêt borné, nettoyage des processus et du serveur.

**Isolation de chaque joueur**

- Manette réservée à son instance (bac à sable bubblewrap qui filtre les périphériques d'entrée), identification par appui sur A.
- Dossier personnel, préfixe Proton et, si le jeu écrit à côté de son exécutable, sauvegardes et dossier de jeu propres à chaque profil, sans toucher à l'original.
- Certains handlers traduisent la manette en clavier/souris dans la seule fenêtre du joueur.

**Réseau et jeux**

- Serveur LAN démarré avec la session quand le jeu le permet ; jonction préparée entre les instances (adresse, code, invitation selon le jeu).
- Client Steam partagé ou émulé pour les handlers compatibles ; le client hors ligne n'est pas embarqué, son installation séparée vérifie une version épinglée et son empreinte.
- Jeux Windows par Proton, jeux Linux natifs, lancement Java (JAR, mémoire et dossier par joueur).
- **Jouer à deux avec un autre jeu** (réglage automatique) : un jeu Windows de GameDeck sans handler est analysé (API Steam, correctif réseau, EOS, Photon, moteur), puis lancé avec la variante la plus probable. S'il échoue, la variante suivante est proposée. Quand les joueurs confirment avoir joué ensemble, le réglage est gardé comme handler. [Réglage automatique](docs/HANDLERS.md#réglage-automatique).
- **Composants Windows par joueur** : DirectPlay et D3DX9 de Microsoft (redistribuable DirectX vérifié par empreinte) et valeurs de registre de l'installeur, posés dans le préfixe de chaque joueur pour les anciens jeux qui en ont besoin. [Référence des handlers](docs/HANDLERS.md#splitdeck_prefix_components).
- **Lignes de console tapées pour chaque joueur** : pour un jeu qui n'héberge, ne rejoint ou ne choisit son équipe que depuis sa console, SplitDeck tape les commandes de l'hôte puis celles des invités dans la fenêtre de chacun (xdotool). [Référence des handlers](docs/HANDLERS.md#splitdeck_console).
- **Presse-papiers partagé** : un code d’invitation copié dans le jeu d’un joueur se colle (Ctrl+V) dans le jeu des autres ; texte court seulement, rien n’est tapé dans les fenêtres (xclip). [Référence des handlers](docs/HANDLERS.md#splitdeck_share_clipboard).
- **Saisie de texte à la manette** : un code de salon, une adresse ou un nom se tape dans le jeu sans clavier (maintenir Select et appuyer sur Y, puis la croix ; Start valide), dans la seule fenêtre du joueur. [Référence des handlers](docs/HANDLERS.md#splitdeck_text_entry).
- **Services en ligne remplacés localement** : serveur Photon local, EOS Reimagined (version SplitDeck, corrigée pour la jonction aux salons, qui fait aussi rejoindre automatiquement le salon de l'hôte [jonction EOS](docs/HANDLERS.md#splitdeck_eosr_auto_join)), PlayFab local pour la connexion PlayFab et UniverseLAN pour le multijoueur GOG Galaxy des éditions GOG (sans compte GOG ni client Galaxy), chacun dans le réseau des joueurs ; aucun service de l'éditeur n'est contacté. [PlayFab local](docs/HANDLERS.md#splitdeck_playfab), [GOG Galaxy](docs/HANDLERS.md#splitdeck_galaxy_lan).
- Handlers personnels dans `~/.local/share/splitdeck/handlers/<jeu>/` et lecture des handlers au format PartyDeck. [Écrire un handler](docs/HANDLERS.md).

**Intégration à la console**

- Raccourci Steam **Jeu à deux** (« Two-player game » quand Steam est en anglais) avec couverture, fond et logo générés localement ; bouton **Jouer à deux** sur les fiches Steam compatibles.
- Détection des installations Steam et GameDeck qui correspondent aux profils fournis. Une installation peut aussi être choisie manuellement. [Choisir l'installation](docs/INSTALLATIONS.md).
- Présence et jonction avec DeckLink : un ami à distance peut rejoindre la partie des joueurs locaux.
- Mises à jour depuis un dépôt public GitHub ou Gitea, archive vérifiée par SHA-256 ; adresse saisissable depuis le téléphone par QR (voir [Réglages](#réglages)).

## Captures

<p align="center"><img src="docs/screenshots/a-deux.gif" width="80%" alt="Choisir les joueurs et les manettes, puis jouer à deux sur le même écran"></p>

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/preparer.jpg" alt="Page SplitDeck : jeu, joueurs, disposition, manettes"><br><sub><b>Préparer la partie</b> — jeu, joueurs, disposition, manettes</sub></td>
    <td width="50%"><img src="docs/screenshots/ddnet-two-players.jpg" alt="DDNet à deux sur le même écran"><br><sub><b>DDNet</b> — deux joueurs, chacun son écran et sa manette</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/valheim-public-network.jpg" alt="Valheim à deux en écran partagé"><br><sub><b>Valheim</b> — deux joueurs dans le même monde</sub></td>
    <td><img src="docs/screenshots/slay-the-spire-2-fight.png" alt="Slay the Spire 2 à deux"><br><sub><b>Slay the Spire 2</b> — même combat, une main chacun</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/openra-cnc-network.jpg" alt="OpenRA Tiberian Dawn, deux bases"><br><sub><b>OpenRA</b> — deux bases, ordres indépendants</sub></td>
    <td><img src="docs/screenshots/ddnet-three-players.jpg" alt="DDNet à trois sur le même écran"><br><sub><b>DDNet</b> — trois joueurs sur le même écran</sub></td>
  </tr>
</table>

<p align="center"><sub>Captures prises en mode Jeu, avec des profils de joueurs fictifs. Celles de l'interface datent de décembre 2026.</sub></p>

## Installation

1. Installez [Decky Loader](https://decky.xyz) (SteamOS ou Linux en mode Jeu).
2. Téléchargez `SplitDeck-vVERSION-decky.zip` depuis les [releases](https://github.com/GaetRekt/SplitDeck/releases).
3. Dans Decky : **Paramètres › Développeur › Installer un plugin depuis un ZIP**.
4. Ouvrez SplitDeck dans le panneau d'accès rapide. La page signale les outils système manquants.

Les jeux et leurs dépendances s'installent séparément : aucun jeu n'est inclus dans le plugin.

## Utilisation

1. Ouvrez SplitDeck dans le panneau d'accès rapide, puis **Ouvrir Jeu à deux**. Choisissez un jeu détecté, ou **Choisir un jeu installé** pour désigner une copie précise de GameDeck.
2. Choisissez le nombre de joueurs, la disposition et, si besoin, l'image.
3. Affectez une manette à chaque joueur avec les flèches ou par **Identifier : appuyer sur A** ; **Faire vibrer** montre laquelle est laquelle.
4. Lisez **Détails techniques**, puis appuyez sur **Lancer**. Repassez par cette page à chaque partie, plutôt que par le raccourci Steam ([pourquoi](#compatibilité-et-limites)).
5. Certains jeux demandent de créer la partie ou de saisir une adresse dans leurs propres menus. Pour taper un code ou une adresse à la manette, maintenez Select et appuyez sur Y (croix haut/bas pour le caractère, A pour le garder, B pour effacer, Start pour valider).
6. Quittez chaque jeu normalement pour sauvegarder. **Arrêter la session** ferme les jeux et le serveur ; ce bouton ne remplace pas une sauvegarde manuelle exigée par le jeu.

## Réglages

Tout se règle à la manette, dans la page SplitDeck :

- **Jeu et installation** : un jeu détecté dans Steam ou GameDeck est choisi directement ; **Choisir un jeu installé** désigne une copie précise quand il y en a plusieurs. [Choisir l'installation](docs/INSTALLATIONS.md).
- **Joueurs et disposition** : deux à quatre joueurs selon le handler ; haut/bas, gauche/droite ou quadrants. Les manettes s'affectent avec les flèches ou par **Identifier : appuyer sur A**.
- **Image** : un réglage général, un réglage par jeu et, si besoin, un réglage par fenêtre : résolution du jeu (taille de la case, 540 p, 720 p, 900 p ou 1080 p minimum) et affichage dans la case (proportions gardées, étiré, rempli et rogné). Une résolution plus basse soulage les consoles modestes.
- **Jouer à deux avec un autre jeu** : pour un jeu GameDeck sans handler, SplitDeck propose une variante de lancement, puis demande après la partie si les joueurs se sont retrouvés ; la variante qui marche est gardée comme handler personnel.
- **Mises à jour** : version installée, vérification et installation d'une version plus récente. **Avancé** accepte l'adresse HTTPS d'un autre dépôt public GitHub ou Gitea (`https://hôte/compte/dépôt`) ; **Saisir depuis le téléphone · QR** ouvre une page temporaire sur le réseau local (lien à usage unique, valable cinq minutes) pour taper cette adresse sur un téléphone.
- **Détails techniques** : les notes du handler (édition essayée, qui héberge, qui rejoint, limites) et la version de l'émulateur Steam. Pour comprendre un échec, ouvrez **Journal de session** dans le panneau d'accès rapide.

Les handlers personnels (`~/.local/share/splitdeck/handlers/<jeu>/handler.json`) ajoutent ou remplacent un jeu ; leur format est décrit dans la [référence des handlers](docs/HANDLERS.md).

## Compatibilité et limites

- **Decky Loader** 3.x et 4.0 ; sous Decky 4, le plugin s'arrête en moins d'une seconde quand Decky le recharge ou le met à jour, et une partie en cours continue.
- **Client Steam** : interface construite avec `@decky/ui` 5, compatible avec le client Steam de décembre 2026 (nouveau mode Jeu) ; les classes de style de Steam sont lues avec un repli.
- **Le raccourci Steam « Jeu à deux » rejoue la dernière préparation.** Avant de lancer, il retrouve chaque manette par son numéro de série, son port ou son modèle, même quand Linux l'a renumérotée après un redémarrage ou un rebranchement. Une manette absente arrête la partie avant tout lancement, avec un message qui le dit. Deux manettes identiques sans numéro de série, rebranchées sur d'autres ports, sont reprises dans l'ordre où Linux les numérote et peuvent s'échanger. Pour chaque partie, passez de préférence par **Ouvrir Jeu à deux**, puis **Lancer**.
- **Outils toujours nécessaires** (la page nomme ceux qui manquent) : gamescope, KWin/Plasma 6 (`kwin_wayland`), bubblewrap, `dbus-run-session`, `dbus-send` et Python 3.
- **Proton, pour les jeux Windows** : la plupart des handlers exigent une version exacte, celle avec laquelle ils ont été essayés : **GE-Proton11-12-x86_64** (381 handlers), UMU-Proton-10.0-4 (15) ou GE-Proton11-19-x86_64 (9). Placez-la dans `~/.local/share/Steam/compatibilitytools.d/` ; sans elle, le jeu ne se lance pas. Les autres handlers acceptent GE-Proton, UMU-Proton ou Proton Experimental.
- **Selon le jeu** (la page ne prévient pas toujours à l'avance) : `7z` pour l'émulateur Steam, demandé par 385 handlers, et pour les composants DirectX ; `xdotool` pour la saisie de texte à la manette et les lignes de console ; `xclip` ou `xsel` pour le presse-papiers partagé ; `fuse-overlayfs`, ou un bubblewrap récent, pour la copie du jeu par joueur ; `xmessage` pour certains lanceurs ; `openssl` pour PlayFab local ; un Java compatible pour les handlers JAR.
- **Les sauvegardes appartiennent à la place, pas à la personne** : le joueur 1 retrouve le profil « Joueur 1 ». Gardez les mêmes places d'une partie à l'autre. Changer la langue de Steam ne change rien : « Joueur 1 » et « Player 1 » sont la même place. Si les deux dossiers (`Joueur_1` et `Player_1`, dans `profiles/`) existent déjà, SplitDeck utilise celui de la langue actuelle et laisse l'autre intact ; pour garder toujours le même, renommez celui dont vous ne voulez pas.
- **Le bac à sable sépare les manettes et les profils ; il ne protège pas la console.** Un handler peut lancer des programmes : n'ajoutez que ceux dont vous connaissez l'auteur.
- Essais menés sous Ubuntu et sous CachyOS en mode Jeu ; les autres systèmes restent à qualifier.
- Chaque instance augmente la charge processeur, graphique et mémoire ; un préfixe Proton occupe environ 350 Mo par joueur. Les jeux lourds à deux demandent 16 Go de mémoire ou plus, parfois un échange (swap) temporaire. Les sons partagent la même sortie.
- Certains menus et champs de texte demandent encore clavier ou pointeur.
- Les comptes, DRM et anti-triches restent propres à chaque jeu ; SplitDeck ne les contourne pas.
- La jonction d'un ami entre deux accès Internet distincts reste à vérifier ; les jonctions DeckLink réussies (DDNet, Teeworlds) ont eu lieu sur un même réseau.

## Confidentialité

SplitDeck ne contient ni compte, ni statistiques d'usage, ni envoi de journaux.

**Stocké sur la console**, dans le dossier de données que Decky donne au plugin (`~/homebrew/data/SplitDeck/`, ou `~/.local/share/splitdeck/` hors de Decky) :

- les profils des joueurs (`profiles/`) : dossier personnel, préfixe Proton, sauvegardes et réglages de chaque jeu ;
- la dernière session et ses journaux (`session.json`, `session-plan.json`, `session.log`, journaux par joueur, du serveur et du réseau) ;
- les choix de l'utilisateur : réglages d'image (`image-settings.json`), installations choisies (`installations.json`), adresse du dépôt de mise à jour (`update-source.json`), essai en cours du réglage automatique ;
- les catégories de la fiche Steam déjà lues par le réglage automatique, avec leur date (`steam-categories.json`) ;
- dans `~/.local/share/splitdeck/` : les handlers personnels, dont ceux gardés par le réglage automatique (`handlers/auto-<jeu>/`), et les composants téléchargés à la demande (client Steam émulé, serveur Photon local, UniverseLAN, slirp4netns, composants DirectX), chacun dans son dossier, avec sa version ;
- `eos-games.json` et `qualified.json`, dans le même dossier : la liste des jeux jouables à deux, lue par GameDeck ;
- dans Steam : le raccourci **Jeu à deux** et ses illustrations, générées localement.

**Ce qui sort sur le réseau** :

- la vérification des mises à jour interroge l'API publique des releases du dépôt choisi (Gitea ou GitHub), puis télécharge l'archive et son `.sha256` si vous confirmez l'installation ;
- un composant n'est téléchargé que lorsqu'un jeu choisi en a besoin : client Steam émulé (gbe_fork, GitHub, sur demande), Luxon Server, UniverseLAN et slirp4netns (GitHub), redistribuable DirectX de Microsoft (site de Microsoft, ou sa copie sur web.archive.org) ; chaque fichier est vérifié par son empreinte SHA-256 ;
- le réglage automatique demande une fois à la boutique Steam (`store.steampowered.com`, API publique) les catégories d'un jeu dont l'App ID est connu, pour signaler un écran partagé natif : seul l'App ID est envoyé, avec un User-Agent générique ; la réponse est gardée sur la console et la question n'est pas reposée. Pour ne jamais l'envoyer, mettre `{"enabled": false}` dans `steam-categories.json` (dossier de données du plugin) ou `SPLITDECK_STEAM_CATEGORIES=0` dans l'environnement de Decky ;
- la saisie depuis le téléphone ouvre un petit serveur HTTP sur l'adresse locale de la console, le temps du lien (cinq minutes au plus) ;
- pendant une partie, SplitDeck annonce la session au plugin DeckLink s'il est installé sur la même console (nom du jeu, nombre de joueurs, adresse locale et port du serveur de jeu) ; c'est DeckLink qui la partage, ou non, avec vos amis ;
- les jeux eux-mêmes communiquent comme d'habitude. Les services remplacés localement (Photon, EOS, PlayFab, GOG Galaxy) ne contactent pas l'éditeur ; pendant la partie, les serveurs Photon et GOG Galaxy peuvent aussi écouter sur le réseau local de la console.

## Dépannage

- **Un outil manque** : la page SplitDeck le nomme ; installez-le avec le gestionnaire de paquets du système, puis rouvrez la page.
- **Une manette n'est pas reconnue** : choisissez **Identifier : appuyer sur A** et appuyez sur A sur la manette voulue ; débranchez les manettes inutiles.
- **Le jeu ne démarre pas, ou une seule fenêtre apparaît** : repassez par **Ouvrir Jeu à deux** si vous êtes parti du raccourci Steam, relisez **Détails techniques**, puis `session.log` et les journaux `player1…`, `player2…` du dossier de données (`~/homebrew/data/SplitDeck/`). Le premier lancement crée un préfixe Proton par joueur et peut prendre plusieurs minutes.
- **Mémoire insuffisante** (une instance se ferme seule) : baissez la résolution dans les réglages d'image, choisissez la qualité graphique la plus basse dans chaque jeu, fermez les autres applications.
- **Les joueurs ne se retrouvent pas** : suivez les notes du handler (qui héberge, qui rejoint et par quel menu). Avec le réglage automatique, répondez « séparés » : la variante suivante sera proposée.
- **« Une session est déjà en cours »** : arrêtez la session depuis la page SplitDeck ou quittez le raccourci **Jeu à deux**.
- **Un composant se télécharge** (DirectPlay, D3DX9) : attendez la fin du téléchargement, puis relancez la préparation.
- Pour signaler un problème, joignez la version de SplitDeck, le handler, l'édition du jeu et `session.log`.

## Plugins associés

SplitDeck fonctionne seul avec les jeux de Steam et vos handlers.

| Plugin | Ce qui passe entre eux | S'il est absent |
|---|---|---|
| [GameDeck](https://github.com/GaetRekt/GameDeck) | Installe les jeux PC. SplitDeck lit sa bibliothèque pour choisir une copie, et refuse de lancer une partie pendant une installation ; GameDeck lit la liste des jeux jouables à deux. | Seuls les jeux de Steam sont détectés ; **Choisir un jeu installé** et **Jouer à deux avec un autre jeu** affichent une erreur. |
| [DeckLink](https://github.com/GaetRekt/DeckLink) | SplitDeck lui annonce la session et son serveur : un ami à distance voit la partie et la rejoint. | Pas de jonction à distance ; le jeu à deux sur la console ne change pas. |
| [ROMDeck](https://github.com/GaetRekt/ROMDeck) | Plugin frère pour les jeux rétro ; SplitDeck reprend son système de mise à jour et sa saisie depuis le téléphone, mais n'échange rien avec lui. | Rien ne change. |
| [ConsoleDeck](https://github.com/GaetRekt/ConsoleDeck) | Reçoit les notifications de SplitDeck dans sa file. | Notifications ordinaires de Steam. |
| [NovaHome](https://github.com/GaetRekt/NovaHome) | Prévient qu'une partie à deux est en cours avant de mettre en veille ou d'éteindre. | Rien ne change dans SplitDeck. |

La page « Jeu à deux » prend les couleurs du thème de la console s'il est installé, sinon les siennes.

## Construction depuis les sources

Prérequis : Node.js 22 ou plus récent et pnpm 9. Les commandes `check`, `check:contract` et `test:*` de `package.json` ont besoin de fichiers qui ne sont pas publiés.

```bash
pnpm install --frozen-lockfile
pnpm build        # produit dist/index.js
```

Le plugin se compose de `plugin.json`, `package.json`, `main.py`, `py_modules/`, `dist/` et `res/`, à placer dans `~/homebrew/plugins/SplitDeck/` ; Decky Loader le charge au redémarrage. Les handlers fournis sont dans `py_modules/splitdeck/handlers/`.

[Journal des versions](CHANGELOG.md) · [Référence des handlers](docs/HANDLERS.md) · [Choisir l'installation](docs/INSTALLATIONS.md)

## Licence

Code sous licence [MIT](LICENSE), sauf deux bibliothèques modifiées livrées avec leur propre licence : EOS Reimagined (GPL-3.0) et vorbisfile (BSD-3-Clause). Les jeux, leurs comptes et leurs marques restent la propriété de leurs éditeurs.

## Crédits

Détail et textes des licences : [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

| Projet | Usage | Licence |
|---|---|---|
| [PartyDeck](https://github.com/partydeck/partydeck) | format `handler.json` lu pour réutiliser ses handlers (aucun code repris) | MIT |
| [gbe_fork](https://github.com/Detanup01/gbe_fork) | client Steam émulé, téléchargé à la demande du joueur (version épinglée, SHA-256 vérifié), non embarqué | LGPL-3.0 |
| [EOS Reimagined](https://github.com/anishgoyal1108/EOS-Reimagined) | jeux Epic Online Services à plusieurs ; version SplitDeck embarquée (`py_modules/splitdeck/vendor/eos-reimagined/` : licence, correctif complet, étapes de construction) | GPL-3.0 |
| [Luxon Server](https://github.com/niansa/LuxonServer) | serveur Photon local pour les jeux Photon (PUN 2, Realtime), téléchargé à la demande, non embarqué | BSD-3-Clause |
| [UniverseLAN](https://github.com/grasmanek94/UniverseLAN) | multijoueur GOG Galaxy sans compte GOG pour les éditions GOG (bibliothèque et serveur local), téléchargé à la demande, non embarqué | MIT |
| [slirp4netns](https://github.com/rootless-containers/slirp4netns) | réseau séparé par joueur pour les jeux à port fixe, téléchargé à la demande, non embarqué | GPL-2.0-or-later |
| [`@decky/api`, `@decky/ui`](https://github.com/SteamDeckHomebrew) | lien avec Decky Loader et interface | LGPL-2.1 |
| [react-icons](https://github.com/react-icons/react-icons), [qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator) | icônes, QR de saisie depuis le téléphone | MIT |
| gamescope, KWin, bubblewrap, D-Bus, Proton | programmes de la console utilisés à l'exécution, non fournis | leurs licences respectives |
