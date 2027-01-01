<div align="center">

<img src="images/logo_icon.png" width="120" alt="Logo de Mouser" />

# Mouser

**Faites faire ce que vous voulez à chaque bouton de votre souris Logitech.**

Une alternative libre et gratuite à Logitech Options+, qui fonctionne entièrement sur votre ordinateur.<br />
Sans compte. Sans cloud. Sans télémétrie.

[![Latest release](https://img.shields.io/github/v/release/TomBadash/Mouser?style=flat-square&color=00d4aa&label=release)](https://github.com/TomBadash/Mouser/releases/latest)
[![Total downloads](https://img.shields.io/github/downloads/TomBadash/Mouser/total?style=flat-square&color=00d4aa&label=downloads)](https://github.com/TomBadash/Mouser/releases)
[![GitHub stars](https://img.shields.io/github/stars/TomBadash/Mouser?style=flat-square&color=00d4aa&label=stars)](https://github.com/TomBadash/Mouser/stargazers)
[![Contributors](https://img.shields.io/github/contributors/TomBadash/Mouser?style=flat-square&color=00d4aa)](https://github.com/TomBadash/Mouser/graphs/contributors)
[![MIT license](https://img.shields.io/github/license/TomBadash/Mouser?style=flat-square&color=00d4aa)](LICENSE)
<br />
[![Tests](https://img.shields.io/github/actions/workflow/status/TomBadash/Mouser/ci.yml?branch=master&style=flat-square&label=tests)](https://github.com/TomBadash/Mouser/actions/workflows/ci.yml)
[![CodeQL](https://img.shields.io/github/actions/workflow/status/TomBadash/Mouser/codeql.yml?branch=master&style=flat-square&label=CodeQL)](https://github.com/TomBadash/Mouser/actions/workflows/codeql.yml)
![Windows, macOS and Linux](https://img.shields.io/badge/works%20on-Windows%20%7C%20macOS%20%7C%20Linux-475569?style=flat-square)
![Bluetooth, Logi Bolt and Unifying](https://img.shields.io/badge/connects%20by-Bluetooth%20%7C%20Bolt%20%7C%20Unifying-475569?style=flat-square)
[![Sponsor](https://img.shields.io/badge/sponsor-%E2%9D%A4-ea4aaa?style=flat-square)](https://github.com/sponsors/TomBadash)

[English](README.md) · **Français** · [简体中文](README_CN.md)

[Télécharger](#télécharger) · [Premiers pas](#premiers-pas) · [Fonctionnalités](#fonctionnalités) · [Souris compatibles](#souris-compatibles) · [Aide](#aide) · [Contribuer](#contribuer)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/mouse-dark.webp" />
  <img src="docs/images/mouse-light.webp" width="860" alt="Fenêtre principale de Mouser : une MX Master 3S avec l’action de chaque bouton, et les profils d’application à gauche" />
</picture>

</div>

## Télécharger

Choisissez votre système. Le téléchargement démarre aussitôt.

<div align="center">

[![Download for Windows](https://img.shields.io/badge/Download-Windows-00a88a?style=for-the-badge)](https://github.com/TomBadash/Mouser/releases/latest/download/Mouser-Windows.zip)<br />
![Downloads of this version](https://img.shields.io/github/downloads/TomBadash/Mouser/latest/Mouser-Windows.zip?style=flat-square&color=00a88a&label=this%20version&displayAssetName=false)
![Downloads of all versions](https://img.shields.io/github/downloads/TomBadash/Mouser/Mouser-Windows.zip?style=flat-square&color=00a88a&label=all%20versions&displayAssetName=false)

[![Download for Mac with Apple Silicon](https://img.shields.io/badge/Download-Mac%20(Apple%20Silicon)-00a88a?style=for-the-badge&logo=apple&logoColor=white)](https://github.com/TomBadash/Mouser/releases/latest/download/Mouser-macOS.zip)<br />
![Downloads of this version](https://img.shields.io/github/downloads/TomBadash/Mouser/latest/Mouser-macOS.zip?style=flat-square&color=00a88a&label=this%20version&displayAssetName=false)
![Downloads of all versions](https://img.shields.io/github/downloads/TomBadash/Mouser/Mouser-macOS.zip?style=flat-square&color=00a88a&label=all%20versions&displayAssetName=false)

[![Download for Mac with Intel](https://img.shields.io/badge/Download-Mac%20(Intel)-00a88a?style=for-the-badge&logo=apple&logoColor=white)](https://github.com/TomBadash/Mouser/releases/latest/download/Mouser-macOS-intel.zip)<br />
![Downloads of this version](https://img.shields.io/github/downloads/TomBadash/Mouser/latest/Mouser-macOS-intel.zip?style=flat-square&color=00a88a&label=this%20version&displayAssetName=false)
![Downloads of all versions](https://img.shields.io/github/downloads/TomBadash/Mouser/Mouser-macOS-intel.zip?style=flat-square&color=00a88a&label=all%20versions&displayAssetName=false)

[![Download for Linux](https://img.shields.io/badge/Download-Linux-00a88a?style=for-the-badge&logo=linux&logoColor=white)](https://github.com/TomBadash/Mouser/releases/latest/download/Mouser-Linux.zip)<br />
![Downloads of this version](https://img.shields.io/github/downloads/TomBadash/Mouser/latest/Mouser-Linux.zip?style=flat-square&color=00a88a&label=this%20version&displayAssetName=false)
![Downloads of all versions](https://img.shields.io/github/downloads/TomBadash/Mouser/Mouser-Linux.zip?style=flat-square&color=00a88a&label=all%20versions&displayAssetName=false)

</div>

Il n’y a pas de programme d’installation : décompressez le fichier et ouvrez Mouser.

> [!TIP]
> **Quel Mac ai-je ?** Ouvrez le menu Pomme → **À propos de ce Mac**. Si vous voyez *Puce : Apple M…*, choisissez Apple Silicon. Si vous voyez *Processeur : Intel*, choisissez Intel.

| | Configuration requise |
|---|---|
| **Windows** | Windows 10 ou 11 |
| **Mac** | macOS 14 (Sonoma) ou version ultérieure |
| **Linux** | Une distribution récente avec glibc 2.43 ou version ultérieure, comme Ubuntu 26.04. Sur une distribution plus ancienne, [lancez Mouser depuis le code source](#lancer-depuis-le-code-source). |

Les notes de version et les anciennes versions se trouvent sur la [page des versions](https://github.com/TomBadash/Mouser/releases). Signature des versions : [politique de signature du code (en anglais)](CODE_SIGNING.md).

## Premiers pas

**1. Quittez Logitech Options+.** Les deux applications se disputent le contrôle de la souris : une seule peut fonctionner à la fois.

**2. Ouvrez Mouser.** Votre système peut demander une confirmation la première fois :

<details>
<summary><b>Windows</b> : « Windows a protégé votre ordinateur »</summary>

<br />

1. Faites un clic droit sur le fichier zip, choisissez **Extraire tout**, puis ouvrez le dossier extrait.
2. Double-cliquez sur `Mouser.exe`.
3. Si la fenêtre bleue SmartScreen apparaît, cliquez sur **Informations complémentaires**, puis sur **Exécuter quand même**. Elle apparaît parce que Mouser ne possède pas de signature de code.

</details>

<details>
<summary><b>Mac</b> : ouverture de Mouser bloquée et autorisation d’accessibilité</summary>

<br />

1. Décompressez le fichier et déplacez `Mouser.app` dans votre dossier **Applications**.
2. Ouvrez l’application. Si macOS la bloque, allez dans **Réglages Système → Confidentialité et sécurité**, faites défiler vers le bas et cliquez sur **Ouvrir quand même**. Elle est bloquée parce que Mouser n’est pas notarisé par Apple.
3. Autorisez Mouser dans **Réglages Système → Confidentialité et sécurité → Accessibilité**. Sans cela, macOS n’autorise pas Mouser à modifier l’action des boutons.

   **Sous macOS 27.3 ou version ultérieure**, allez dans **Réglages Système → Confidentialité et sécurité → Ignorer les protections du système et des apps**. Cliquez sur **+**, choisissez Mouser, puis **Ignorer les protections du système**. macOS affiche des avertissements importants, car cette autorisation permet à une app de contrôler tout le Mac.

Si les boutons ne fonctionnent plus après une mise à jour de Mouser, retirez Mouser de cette liste, puis ajoutez-le de nouveau. Le [guide pour Mac (en anglais)](readme_mac_osx.md) donne plus de détails.

</details>

<details>
<summary><b>Linux</b> : une commande pour autoriser l’accès à la souris</summary>

<br />

Exécutez cette commande une seule fois, dans le dossier extrait :

```bash
./install-linux-permissions.sh
```

Reconnectez la souris, puis lancez Mouser avec `./Mouser`. Il n’est pas nécessaire de l’exécuter en tant que root.

</details>

**3. Trouvez l’icône de Mouser.** Mouser démarre discrètement en arrière-plan, sans ouvrir de fenêtre. Cliquez sur son icône près de l’horloge (sous Windows, elle peut se trouver derrière la flèche **^**) ou dans la barre des menus du Mac, puis choisissez **Ouvrir les réglages** si un menu apparaît. Vous pouvez aussi ouvrir Mouser une deuxième fois pour afficher la fenêtre.

**4. Cliquez sur un point de l’image de la souris et choisissez une action.** Elle est active immédiatement ; il n’y a rien à enregistrer.

> [!NOTE]
> Mouser reste actif quand vous fermez la fenêtre, et vos boutons continuent de fonctionner. Pour l’arrêter complètement, faites un clic droit sur l’icône et choisissez **Quitter Mouser**. Pour qu’il démarre avec votre ordinateur, activez **Général → Démarrage → Lancer à l’ouverture de session**.

Pour afficher Mouser en français, ouvrez la page des réglages généraux (**General**) et choisissez **Français** sous **Language**.

## Fonctionnalités

| | |
|---|---|
| 🖱️ **Tous les boutons** | Donnez une nouvelle fonction aux boutons central, précédent, suivant, de gestes et de mode de défilement, ainsi qu’à la molette latérale. |
| 🪟 **Des boutons différents selon l’application** | Le bouton Précédent peut fermer un onglet dans Chrome et copier dans VS Code. Mouser change de profil quand vous changez d’application. |
| 👆 **Gestes** | Maintenez un bouton et déplacez la souris vers le haut, le bas, la gauche ou la droite pour quatre actions de plus. Fonctionne avec presque tous les boutons. |
| ⌨️ **Vos propres raccourcis** | Appuyez une fois sur une combinaison de touches pour l’enregistrer, puis attribuez-la à un bouton. |
| 🎯 **Vitesse du pointeur** | Réglez les DPI avec un curseur, ou parcourez vos préréglages avec un bouton. |
| 🌀 **Défilement** | Passez du défilement cranté à la roue libre, laissez SmartShift choisir pour vous ou inversez le sens. |
| 📸 **Captures d’écran** | Capturez une zone ou tout l’écran, vers le presse-papiers ou un fichier. |
| 🔋 **Batterie** | Consultez le niveau de la batterie et recevez une alerte à 20 % et à 5 %. |
| 🌗 **Votre style, votre langue** | Thèmes clair et sombre. Anglais, français, chinois simplifié et chinois traditionnel. |

<details>
<summary><b>Toutes les actions que vous pouvez attribuer à un bouton</b></summary>

<br />

| Groupe | Actions |
|---|---|
| **Fenêtres et bureaux** | Changer de fenêtre, afficher le bureau, bureau précédent ou suivant, Vue des tâches (Windows), Activités (Linux), Mission Control, App Exposé, Launchpad et parcourir les bureaux (Mac), recherche (Windows et Mac), verrouiller l’écran |
| **Navigateur** | Page précédente, page suivante, nouvel onglet, fermer l’onglet, rouvrir l’onglet fermé, actualiser, onglet suivant ou précédent (Windows et Mac) |
| **Édition** | Copier, coller, couper, annuler, rétablir, tout sélectionner, enregistrer, rechercher, sélecteur d’emojis, historique du presse-papiers et saisie vocale (Windows) |
| **Multimédia** | Augmenter ou baisser le volume, couper le son, lecture / pause, piste suivante ou précédente |
| **Navigation** | Page précédente, page suivante, début, fin, zoom avant, zoom arrière |
| **Souris** | Clic gauche, droit, central, retour ou avance |
| **Défilement et pointeur** | Changer de mode de défilement, activer ou désactiver SmartShift, parcourir les préréglages DPI |
| **Captures d’écran** | Une zone ou tout l’écran, vers le presse-papiers ou un fichier |
| **Autres** | Votre propre raccourci clavier, geste avec appui, menu radial, ou action par défaut |

</details>

<details>
<summary><b>Ce que font les boutons avant toute modification</b></summary>

<br />

| Bouton | Action d’origine |
|---|---|
| Précédent / Suivant | Précédent / Suivant, comme d’habitude |
| Clic central | Clic central, comme d’habitude |
| Molette latérale | Défilement horizontal, comme d’habitude |
| Bouton de gestes | Vue des tâches (Windows), Activités (Linux), App Exposé (Mac) |
| Bouton derrière la molette | Alterne entre le défilement cranté et la roue libre |
| Panneau Actions Ring (MX Master 4) | Ouvre le menu radial |
| Bouton DPI (MX Vertical, Lift, M750), bouton de précision (MX Ergo) | Inchangé |

</details>

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/general-dark.webp" />
  <img src="docs/images/general-light.webp" width="405" alt="Réglages généraux : vitesse du pointeur, SmartShift, résistance des crans et apparence" />
</picture>
<img src="docs/images/actions-ring.webp" width="405" alt="Le menu radial : un menu rond avec Vue des tâches, Lecture / Pause, Afficher le bureau et Capture d’écran" />

**Les réglages généraux et le menu radial, un menu rapide autour du pointeur**

</div>

## Souris compatibles

| Souris | Prise en charge |
|---|---|
| **MX Master 4** | ✅ Complète, avec le menu radial (Actions Ring) et le retour haptique (expérimental) |
| **MX Master 3S, 3, 2S et l’originale** | ✅ Complète |
| **MX Anywhere 3S, 3, 2S et 2** | ✅ Complète |
| **MX Vertical** | ✅ Complète, y compris le bouton DPI |
| **M720 Triathlon** | ✅ Complète (ses DPI sont fixés à 1000) |
| **M585 / M590** | ✅ Complète, y compris l’inclinaison de la molette |
| **Lift et Signature Plus M750** | ✅ Complète : boutons central, précédent, suivant et DPI, et réglage des DPI |
| **ERGO M575 / M575S** | ✅ Complète : boutons central, précédent et suivant, et réglage des DPI |
| **MX Ergo** | ✅ Complète : boutons central, précédent, suivant et de précision, et inclinaison de la molette |
| **Signature M650** | ✅ Complète : boutons central, précédent et suivant |
| **Famille G502** | ✅ Complète : boutons central, précédent et suivant, inclinaison de la molette et réglage des DPI |
| **Autres souris de la série G** (G203, G304, G603, G703 et similaires) | 🔎 Boutons central, précédent et suivant, et réglage des DPI. Pas encore essayé sur de vraies souris. |
| **Autres souris Logitech** | 🔎 Souvent détectées, avec les boutons de base |
| **Tecknet TK-MS029** | 🟡 Clic de la molette, les deux boutons latéraux et le défilement horizontal de la molette latérale, sur une illustration de la souris. Pas de bouton de geste, de réglage des DPI ni de niveau de batterie — voir ci-dessous. |

« Complète » signifie que Mouser affiche une image de votre souris et que vous pouvez régler chaque bouton pris en charge en cliquant dessus.

**Les souris qui ne sont pas des Logitech** sont lues comme des périphériques HID ordinaires : Mouser ne peut donc remapper que les boutons que la souris envoie réellement. Elles n’ont ni bouton de geste ni remontée de batterie, et leurs DPI se règlent sur la souris — Mouser enregistre votre préférence de DPI mais ne peut pas l’appliquer (le réglage logiciel des DPI nécessite HID++). Une Tecknet TK-MS029 (vendor 0x25A7 avec le produit 0xFAA0, ou un nom de produit contenant `tk-ms029`, et — sous macOS et Windows — derrière son récepteur 2,4 GHz sur le produit 0xFA61 uniquement lorsque le descripteur de rapport HID expose les mêmes boutons et la molette horizontale) est reconnue automatiquement et affichée sur une illustration de la souris : le clic de la molette, les deux boutons latéraux et le défilement horizontal de la molette latérale peuvent chacun être configurés — le même ensemble de contrôles que l’MX Master 3S, sans son bouton de geste. Ses DPI ne se règlent que sur la souris. Tout bouton remappable d’une souris prise en charge peut exécuter n’importe quelle action prise en charge par Mouser. Sur une souris déjà connectée, vous pouvez aussi choisir manuellement la disposition **Generic 5-button mouse**.

**Votre souris est absente ou mal prise en charge ?** Vous pouvez aider sans écrire de code : dans Mouser, cliquez sur **Copier les infos** sous la souris et collez le résultat dans une [demande de prise en charge](https://github.com/TomBadash/Mouser/issues/new?template=device_request.yml).

## Votre vie privée

Mouser lit les données de votre souris et conserve ses réglages dans un seul fichier sur votre ordinateur. Il n’a ni compte, ni outil d’analyse, ni publicité. Il ne se connecte à Internet que pour demander à GitHub s’il existe une version plus récente, et vous pouvez désactiver cette vérification dans **Général → Rechercher les mises à jour**. Il n’installe jamais de mise à jour de lui-même. La [politique de confidentialité complète (en anglais)](CODE_SIGNING.md#privacy-policy) fait partie de la politique de signature du code.

## Aide

<details>
<summary><b>J’ai ouvert Mouser et rien ne s’est passé</b></summary>

<br />

Il est probablement déjà actif. Cherchez son icône près de l’horloge ou dans la barre des menus du Mac, ou ouvrez Mouser de nouveau pour afficher la fenêtre. Si vous préférez que la fenêtre s’ouvre à chaque fois, désactivez **Général → Démarrage → Démarrer en mode réduit**.

Sous Linux, lancez-le depuis un terminal pour voir les erreurs éventuelles. `GLIBC_2.43 not found` signifie que votre distribution est trop ancienne pour la version téléchargée ; [lancez-le plutôt depuis le code source](#lancer-depuis-le-code-source).

</details>

<details>
<summary><b>Ma souris est indiquée comme « Déconnectée »</b></summary>

<br />

1. Vérifiez que Logitech Options+ est complètement fermé, y compris son processus en arrière-plan.
2. Éteignez la souris, puis rallumez-la.
3. Sous Linux, vérifiez que vous avez exécuté `install-linux-permissions.sh` et reconnecté la souris.

Mouser ne peut pas associer une nouvelle souris à un récepteur Logi Bolt. Associez-la d’abord avec [Logi Web Connect](https://logiwebconnect.com/), puis ouvrez Mouser.

</details>

<details>
<summary><b>La souris est connectée, mais les boutons ne font rien de nouveau</b></summary>

<br />

- **Mac :** vérifiez l’autorisation d’accessibilité dans [Premiers pas](#premiers-pas).
- **Windows :** un programme exécuté en tant qu’administrateur ignore Mouser, sauf si Mouser est lui aussi exécuté en tant qu’administrateur. Certains jeux l’ignorent également.
- Faites un clic droit sur l’icône de Mouser. Si le menu affiche **Activer les affectations**, cliquez dessus.

</details>

<details>
<summary><b>Les profils d’application ne changent pas sous Linux</b></summary>

<br />

Installez `xdotool` sous X11 ou `kdotool` sous KDE Wayland. Sous GNOME 45 ou version ultérieure avec Wayland, ouvrez la page des réglages de Mouser, installez-y l’extension GNOME, fermez puis rouvrez votre session, et cliquez sur **Activer l’extension**. Les autres bureaux Wayland ne sont pas encore pris en charge et utilisent donc toujours le profil par défaut.

</details>

<details>
<summary><b>Mon antivirus affiche une alerte à propos de Mouser</b></summary>

<br />

Ce problème a déjà été [signalé](https://github.com/TomBadash/Mouser/issues/296). Mouser n’est pas signé et écoute les boutons de la souris, une combinaison que certains outils de sécurité signalent. Téléchargez-le uniquement depuis cette page et, en cas de doute, lisez le code ou compilez-le vous-même. Sur un ordinateur professionnel, demandez d’abord à votre service informatique.

</details>

<details>
<summary><b>Où se trouvent mes réglages et mes journaux ?</b></summary>

<br />

**Windows**
- Réglages : `%APPDATA%\Mouser\config.json`
- Journaux : `%APPDATA%\Mouser\logs`

**Mac**
- Réglages : `~/Library/Application Support/Mouser/config.json`
- Journaux : `~/Library/Logs/Mouser`

**Linux**
- Réglages : `~/.config/Mouser/config.json`
- Journaux : `~/.local/state/Mouser/logs`

Pour transférer votre configuration sur un autre ordinateur, copiez `config.json`.

</details>

<a id="uninstall"></a>
<details>
<summary><b>Comment désinstaller Mouser ?</b></summary>

<br />

1. Désactivez **Général → Démarrage → Lancer à l’ouverture de session**.
2. Faites un clic droit sur l’icône de Mouser et choisissez **Quitter Mouser**.
3. Supprimez le dossier Mouser, ou `Mouser.app` sur un Mac.
4. Pour supprimer aussi vos réglages et vos journaux, supprimez les dossiers indiqués ci-dessus dans « Où se trouvent mes réglages et mes journaux ? ».

Sur un Mac, retirez également Mouser de **Réglages Système → Confidentialité et sécurité → Accessibilité** (**Ignorer les protections du système et des apps** à partir de macOS 27.3).

Sous Linux, supprimez également la règle d’autorisation et l’entrée du menu des applications :

```bash
sudo rm /etc/udev/rules.d/69-mouser-logitech.rules
rm -f ~/.local/share/applications/io.github.tombadash.mouser.desktop
```

</details>

<details>
<summary><b>Ce qui ne fonctionne pas encore</b></summary>

<br />

- Si vous utilisez plusieurs souris Logitech sur un même ordinateur, elles partagent les mêmes réglages de boutons.
- Le défilement inversé peut mal fonctionner dans certains jeux sous Windows.
- Prévu pour plus tard : des images pour d’autres souris, des réglages séparés par souris, l’exportation et l’importation des réglages, une meilleure prise en charge de Wayland et des extensions.

</details>

Toujours bloqué ? [Signalez un bug](https://github.com/TomBadash/Mouser/issues/new?template=bug_report.yml), [proposez une fonctionnalité](https://github.com/TomBadash/Mouser/issues/new?template=feature_request.yml) ou posez votre question dans les [Discussions](https://github.com/TomBadash/Mouser/discussions). Vous avez trouvé un problème de sécurité ? Suivez la [politique de sécurité (en anglais)](.github/SECURITY.md).

## Contribuer

Chaque geste compte, avec ou sans code :

- ⭐ **Ajoutez une étoile au projet** pour aider d’autres personnes à le trouver.
- 🖱️ **Testez votre souris** et [envoyez ses informations](CONTRIBUTING_DEVICES.md).
- 🌍 **Améliorez une traduction**, ou signalez un texte maladroit.
- 🛠️ **Envoyez une pull request.** Le [guide de développement (en anglais)](DEVELOPMENT.md) explique le fonctionnement de Mouser et comment lancer les tests.
- ❤️ **[Soutenez Mouser](https://github.com/sponsors/TomBadash)** s’il vous fait gagner du temps.

### Lancer depuis le code source

Il vous faut Python 3.10 ou version ultérieure et `git`.

```bash
git clone https://github.com/TomBadash/Mouser.git
cd Mouser
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main_qml.py
```

Sous Windows, utilisez `.\.venv\Scripts\activate` à la place de la ligne `source`. Sous Linux, exécutez aussi une fois `./packaging/linux/install-linux-permissions.sh`, puis reconnectez la souris.

<details>
<summary><b>Compiler l’application</b></summary>

<br />

- **Windows :** exécutez `build.bat`. L’application est créée dans `dist\Mouser\`.
- **Mac :** exécutez `./build_macos_app.sh`. Le script crée `dist/Mouser.app`.
- **Linux :** installez `libhidapi-dev`, puis exécutez `pyinstaller Mouser-linux.spec --noconfirm`. L’application est créée dans `dist/Mouser/`.

La signature, l’architecture cible et les options de ligne de commande sont décrites dans le [guide de développement (en anglais)](DEVELOPMENT.md#build-internals).

</details>

## Remerciements

Mouser est l’œuvre de ses [contributeurs](https://github.com/TomBadash/Mouser/graphs/contributors). Merci à eux. Le détail des contributions se trouve dans la [liste en anglais](README.md#thanks).

## Licence

[MIT](LICENSE). Mouser est un projet indépendant, sans affiliation avec Logitech ni approbation de sa part. « Logitech », « MX Master » et « Options+ » sont des marques de Logitech International S.A.
