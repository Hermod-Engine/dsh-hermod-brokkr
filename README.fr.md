<p align="center"><img src="https://raw.githubusercontent.com/Hermod-Engine/.github/main/docs/portal/assets/hermod.jpeg" alt="Hermod logo" width="96" height="96"></p>

# dsh-hermod-brokkr — exécuteur micrologiciel Hermod

[English](README.md) · [中文](README.zh.md) · [Français](README.fr.md) · [Portail documentaire](https://hermod-engine.github.io/.github/)

> Préversion : `dsh-hermod@0.1.0` est publié sur npm au sein du bundle Hermod.

Brokkr transforme votre spécification en projet PlatformIO prêt à compiler, vérifie son contrat de broches face au vrai schéma et lance `pio run` pour produire des preuves de compilation — sans jamais flasher ni toucher de matériel connecté.

## Ce qu'il fait pour vous

- **Génère un projet micrologiciel complet.** Depuis la spécification, Brokkr écrit `platformio.ini`, un fichier source d'entrée, `hermod.firmware.json`, `include/hermod_board.h` et un README dans `$DSH_HOME/hermod-designs/<canvas>/firmware`.
- **S'aligne sur la cible.** Les cibles native, ESP32, ESP32-S3 et Arduino sont prises en charge avec les réglages platform/board/framework adaptés ; la préférence C/C++ est ajustée et signalée. Les modèles affichent table de broches et boucle de ticks pour `native`, utilisent `app_main` + délais FreeRTOS pour ESP-IDF, et Serial avec `Wire.begin()` quand des broches I²C existent pour Arduino.
- **Garde micrologiciel et matériel synchrones.** L'en-tête généré expose `HERMOD_TARGET`, `HERMOD_PIN_COUNT`, `HERMOD_HAS_I2C`, `HERMOD_HAS_USB`, le squelette de descripteur USB (`HERMOD_USB_CLASS`, `HERMOD_USB_PRODUCT`, `HERMOD_USB`), la table de périphériques I²C (`HERMOD_I2C_DEVICE_COUNT`, `HERMOD_I2C_DEVICES`) et la table `HERMOD_PINS`. Les modèles natifs, ESP-IDF et Arduino émettent une ligne `HERMOD_FRAME v1 seq=<n> usb=<cdc|hid|none> product="<name>" samples=<kind>=<value>;...` par tick selon `HERMOD_FRAME_PROTOCOL` (`hermod-frame@1`) ; les écrans sont exclus des échantillons. Les en-têtes de descripteur USB (`include/hermod_usb_descriptor.h`) fournissent le line coding CDC ACM 115200 8N1 (`HERMOD_USB_CDC`) ou un descripteur de rapport HID vendor-defined de 64 octets (`HERMOD_HID_REPORT_DESCRIPTOR`) ; les modèles natifs/Arduino impriment le résumé du descripteur. Le manifeste déclare `mcuRef` et `pins[]`, vérifiés par Heimdall contre la netlist du schéma (`pinCheck` : matched / mismatched / missing / unused).
- **Lance de vraies compilations.** `brokkr_firmware_build` valide le projet, la configuration `[env:*]` et le délai, exécute `pio run` en liste d'arguments (jamais via un shell), désactive barres de progression et télémétrie, tue le groupe de processus en cas de délai, et renvoie code de sortie, durée, lignes d'erreur, fin de sortie et artefacts de `.pio/build/<env>`.
- **Résultats structurés.** Chaque compilation émet un événement `hermod/executor-result` pour la trace locale, avec des codes clairs : `PIO_MISSING`, `ENVIRONMENT_NOT_FOUND`, `FIRMWARE_BUILD_FAILED`, `BUILD_TIMEOUT`.

## Architecture en un coup d'œil

[![Pipeline micrologiciel Brokkr](https://raw.githubusercontent.com/Hermod-Engine/dsh-hermod-brokkr/main/docs/diagrams/firmware-pipeline.fr.svg)](https://raw.githubusercontent.com/Hermod-Engine/dsh-hermod-brokkr/main/docs/diagrams/firmware-pipeline.fr.svg)

*De la spécification au projet PlatformIO, en-tête de broches, contrôles de manifeste, preuves `pio run` et reflux des traces.*

## L'utiliser depuis le canevas

Dans le canevas Hermod :

- L'onglet de conception produit « Générer le micrologiciel » écrit le projet, lance le contrôle manifeste/broches face au schéma et enregistre chemin et environnement de compilation.
- Le panneau micrologiciel permet de choisir l'environnement, activer une compilation propre, compiler et voir BUILD PASS/FAIL avec nom et taille de l'artefact.
- Le point de contrôle débogage peut lancer une vraie compilation quand `firmwareBuild` est configuré.

## Outils

| Outil | Résultat |
| --- | --- |
| `brokkr_platformio_probe` | Disponibilité, version et chemin résolu de PlatformIO |
| `brokkr_generate_firmware` | Chemin du projet, environnement, cible, modèle, en-tête, fichiers, nombre de broches |
| `brokkr_firmware_build` | Code de sortie, durée, lignes d'erreur, fin de sortie et artefacts |

## Configuration

| Champ | Défaut | Description |
| --- | --- | --- |
| `pythonPath` | `HERMOD_PYTHON`, sinon Windows `python` / macOS-Linux `python3` | Interpréteur Python |
| `scriptsDir` | `scripts/` du paquet | Répertoire des scripts Python |
| `timeoutMs` | `600000` | Délai maximal par script (les compilations sont plus lentes) |
| `maxOutputBytes` | `4194304` | Limite de capture stdout |
| `platformIoPath` | `PLATFORMIO_PATH` ou vide | Exécutable `pio` explicite ; vide = détection auto |

Recherche de PlatformIO : paramètre explicite → `platformIoPath` du plugin → `PLATFORMIO_PATH` → `.venv` du dépôt → `~/.platformio/penv` → `PATH`. Un chemin explicite inexistant renvoie `PIO_MISSING` sans repli.

## Limites

- Le flashage et le débogage embarqué exigent du matériel réel et une autorisation explicite ; ils ne sont pas exposés par défaut.
- Les vraies compilations nécessitent PlatformIO Core 6.x ; la génération et les contrôles de manifeste fonctionnent sans lui.
- Le micrologiciel généré est un modèle de départ pour les cibles prises en charge, pas une application finie.
- L'environnement `native` compile et s'exécute sur l'hôte ; les chaînes croisées embarquées s'installent via PlatformIO.

## Développement

```sh
cd dsh-hermod-brokkr
pnpm install
pnpm typecheck
pnpm test
pnpm build
```

Voir [État et limites](https://github.com/Hermod-Engine/.github/blob/main/docs/status.fr.md) et le [portail documentaire](https://hermod-engine.github.io/.github/).
