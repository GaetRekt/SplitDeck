# Choisir l'installation d'un jeu

**Français** · [English](INSTALLATIONS.en.md)

Un handler décrit un exécutable déjà installé ; il ne télécharge pas le jeu. SplitDeck utilise en priorité l’installation choisie dans ses réglages. Sans préférence, il détecte le jeu de trois façons :

1. le dossier `path_gameroot` du handler, s'il existe ;
2. la bibliothèque Steam qui contient son `steam_appid` ;
3. une installation GameDeck qui correspond à un profil fourni, selon l’AppID de la boutique Steam et le chemin relatif exact de l’exécutable.

Si GameDeck indique une seule installation correspondante, le jeu apparaît directement dans SplitDeck. En cas d’ambiguïté, choisir la copie voulue dans le sélecteur. SplitDeck relit `GameDeck.get_library` au lancement d’un jeu détecté de cette façon et vérifie que l’exécutable existe toujours dans le dossier déclaré.

Le format des handlers est décrit dans [HANDLERS.md](HANDLERS.md).

## Choisir dans GameDeck (depuis 0.3.8)

Dans SplitDeck, ouvrir **Choisir un jeu installé**. Les jeux dont l'exécutable correspond à un handler sont proposés avec leur titre et leur chemin. Choisir explicitement la copie souhaitée, puis sélectionner le jeu dans le catalogue SplitDeck. Les doublons d'un même exécutable sont regroupés. La bibliothèque est lue une fois à la demande par `GameDeck.get_library`, contrat observé en rc734 ; aucun accès à sa base privée. Un titre ou un AppID de raccourci ne suffit pas à associer un jeu.

Depuis 0.3.9, les installations au format YSI observé dans GameDeck sont également reconnues lorsque la bibliothèque désigne `<installation>/start` : SplitDeck vérifie l'exécutable attendu dans `game/prefix/drive_c/game/`. Il ne lance ni ne lit le script et ne parcourt pas récursivement le disque. Le chemin doit rester dans l'installation. Une entrée reconnue doit toujours être choisie explicitement ; cela ne certifie pas la coopération du jeu. Les autres dispositions de lanceurs restent non reconnues.

Le choix est conservé dans le répertoire de données SplitDeck (`installations.json`, schéma 1), écrit de façon atomique et sauvegardé en `.json.bak` avant modification. Le bouton **Détection automatique** retire seulement cette préférence : les handlers, jeux et sauvegardes restent intacts. Le choix survit au rechargement du plugin. Une copie choisie devenue absente reste indisponible, sans basculement silencieux vers une autre. Pendant une partie, changer la copie est refusé. En cas de fichier de réglages illisible, restaurer sa sauvegarde `.bak` après arrêt de la session.

Si GameDeck est absent ou ne fournit pas d'exécutable utilisable, la détection Steam et les handlers personnels restent disponibles. Un handler correspondant reste nécessaire ; cette fonction ne certifie pas un jeu supplémentaire.

![Choix réel des installations GameDeck dans SplitDeck](screenshots/gamedeck-installations.png)

Les chemins locaux de développement et les comptes rendus ne sont pas des contrats GameDeck : SplitDeck ne lit pas sa base privée et n'invente pas d'API fournisseur.

![Sélecteur avec une installation GameDeck à lanceur](screenshots/gamedeck-wrapper.png)

## Choisir une installation personnelle par fichier

1. Copier le dossier du handler fourni depuis `py_modules/splitdeck/handlers/` vers `~/.local/share/splitdeck/handlers/` sur la console.
2. Conserver le nom du jeu et renseigner `path_gameroot` avec le dossier réel installé par GameDeck. `exec` reste relatif à ce dossier.
3. Rouvrir SplitDeck. Depuis 0.3.4, le handler personnel remplace celui fourni de même nom ou identifiant. Les handlers fournis passent ensuite, puis ceux de PartyDeck.
4. Vérifier le lancement d'un jeu, puis deux instances, la connexion au même serveur et l'indépendance des manettes. Une détection réussie ne prouve pas la compatibilité multijoueur.

Aucune copie du jeu, de ses sauvegardes ou de ses identifiants n'est incluse dans un handler. Garder une sauvegarde de son handler avant de le modifier. Pour revenir au handler fourni, déplacer le dossier personnel hors de `handlers/`.

> [!WARNING]
> Quelques handlers fournis lancent leur serveur par un script du plugin, cité par `$SPLITDECKDIR/<script>.py` dans `splitdeck_server` (`broke-protocol-network`, `freeciv`, `openttd`, `tesseract`, `tinkertown-network`, `warfork`, `warsow-network`). Ce chemin reste valable une fois le dossier copié dans `~/.local/share/splitdeck/handlers/`.

## Éditions Microsoft Store (GDK, UWP)

Une source GameDeck peut livrer l'édition du Microsoft Store d'un jeu, même annoncée comme une édition avec correctif réseau : fichiers `MicrosoftGame.config` (GDK) ou `AppxManifest.xml` (UWP), souvent `GDK_Helper.bat` ou `UWP_Helper.bat`. Son jeu en ligne passe par Xbox Live, avec un vrai compte Microsoft par joueur, ce que Proton ne fournit pas.

- Pour jouer en ligne à deux, préférer l'édition Steam du même jeu quand GameDeck en propose une.
- Le réglage automatique ne refuse plus d'office ces éditions. Il propose `store-lan` (le mode LAN ou IP directe du jeu, chaque joueur dans son propre réseau), et `store-steam` quand le `.ini` du correctif réseau nomme des App ID Steam. Une édition GDK qui appelle `xgameruntime.dll` reste refusée : ce runtime Xbox manque sous Proton, et le jeu ne démarre pas.
- GameDeck rc853 indique aussi l'édition installée (`delivered_edition`). SplitDeck s'en sert comme indice, après les fichiers du jeu.

Détails dans [HANDLERS.md](HANDLERS.md#réglage-automatique).
