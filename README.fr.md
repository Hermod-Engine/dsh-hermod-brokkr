<p align="center"><img src="https://raw.githubusercontent.com/Hermod-Engine/.github/main/docs/portal/assets/hermod.jpeg" alt="Hermod logo" width="96" height="96"></p>

# dsh-hermod-brokkr

[English](README.md) · [中文](README.zh.md) · [Français](README.fr.md) · [Docs portal](https://hermod-engine.github.io/.github/)

> Préversion : Hermod 0.1.0 est publié sur npm (`dsh-hermod@0.1.0` et sept paquets de plugins) ; la bêta peut toujours s'installer à partir d'archives locales.

Exécuteur de micrologiciel Hermod. Node.js ne gère que le cycle de vie du plugin DSH, la validation des paramètres et l'I/O des sous-processus ; l'appel à PlatformIO et l'analyse des preuves de compilation sont effectués dans `scripts/*.py`, qui reçoivent du JSON via stdin et renvoient un unique objet de preuve JSON via stdout.

Brokkr est le forgeron nain de la mythologie nordique qui, avec Eitri, a forgé le marteau de Thor ; il correspond à l'étape de compilation du micrologiciel qui « fait réellement tourner la conception électronique ».

## Architecture

[![Pipeline de compilation micrologiciel Brokkr](https://raw.githubusercontent.com/Hermod-Engine/dsh-hermod-brokkr/main/docs/diagrams/firmware-pipeline.fr.svg)](https://raw.githubusercontent.com/Hermod-Engine/dsh-hermod-brokkr/main/docs/diagrams/firmware-pipeline.fr.svg)

*PlatformIO est localisé dans un ordre fixe, invoqué via argv, et chaque compilation renvoie artefacts et erreurs structurées.*

## État actuel (Jalon 25-G : génération de projet micrologiciel)

| Outil | Rôle | Dépendance |
|---|---|---|
| `brokkr_platformio_probe` | Détecte PlatformIO Core (chemin/version/Python/plateforme) ; renvoie `PIO_MISSING` structuré s'il est absent | Aucune |
| `brokkr_generate_firmware` | Génère un projet PlatformIO déterministe depuis une cible de micrologiciel de spécification : `platformio.ini`, source d'entrée modèle, `include/hermod_board.h`, `hermod.firmware.json` et README | Aucune |
| `brokkr_firmware_build` | Exécute `pio run` sur un projet PlatformIO (clean optionnel), renvoie le code de sortie, la durée, les lignes d'erreur et les artefacts de micrologiciel `.pio/build/<env>` | PlatformIO (optionnel) |

Sur cette machine, PlatformIO Core 6.2.0 (Python 3.14.7) est installé dans le `.venv` du dépôt et a été vérifié sur un projet `native` minimal : `pio run -e native` a réussi en 13,0 s, artefact `program` de 33,432 B.

## Génération de projet micrologiciel (M25-G)

`brokkr_generate_firmware` (`scripts/generate_firmware.py`) transforme le bloc micrologiciel de la spécification en projet PlatformIO réel :

- `platformio.ini` avec `[env:<target>]` (ou `environment` explicite), platform, board et framework ;
- une source d'entrée modèle (`src/main.c` / `src/main.cpp`) qui imprime la cible, la table des broches et une boucle de ticks ;
- `include/hermod_board.h` déclarant `HERMOD_TARGET`, `HERMOD_PIN_COUNT`, `HERMOD_HAS_I2C` et la table `HERMOD_PINS` issue du contrat de broches ;
- `hermod.firmware.json` consommé par `firmware.check` de Heimdall ;
- un court `README.md`.

Correspondance des cibles :

| Cible | Platform | Board | C | C++ |
|---|---|---|---|---|
| `native` | `native` | — | `main()` | `main()` |
| `esp32s3` | `espressif32` | `esp32-s3-devkitc-1` | ESP-IDF `app_main` | Arduino `setup/loop` |
| `esp32` | `espressif32` | `esp32dev` | ESP-IDF `app_main` | Arduino `setup/loop` |
| `stm32` | `ststm32` | `nucleo_f103rb` | ajusté en C++ | Arduino `setup/loop` |
| `rp2040` | `raspberrypi` | `pico` | ajusté en C++ | Arduino `setup/loop` |
| `nrf52` | `nordicnrf52` | `nrf52840_dk` | ajusté en C++ | Arduino `setup/loop` |
| `atmega` | `atmelavr` | `uno` | ajusté en C++ | Arduino `setup/loop` |

Le script n'exécute pas PlatformIO ; une régénération remplace ses cinq fichiers ; un `outputDir` relatif est refusé ; codes `FIRMWARE_TARGET_UNSUPPORTED` / `FIRMWARE_LANGUAGE_UNSUPPORTED` / `INVALID_FIRMWARE_SPEC` / `FIRMWARE_OUTPUT_FAILED`. Les `details` contiennent `environment`, `platform`, `board`, `framework`, `language`, `languageAdjusted`, `entry`, `template` (`native-main` / `espidf-main` / `arduino-main`), `header`, `mcuRef`, `features{i2c}`, `outputDir` absolu, `files[]`, `bytes` et `pinCount`. Lorsque le contrat de broches déclare une fonction `i2c.*`, le modèle Arduino inclut et initialise `Wire` ; ESP-IDF utilise `app_main` avec des délais FreeRTOS ; native imprime la table des broches puis sort après trois ticks.

Vérification en état installé : une spécification native à quatre broches a généré un projet de 2 086 B (5 fichiers) dont `include/hermod_board.h` liste le contrat de broches, la vérification du manifeste a apparié 4/4 broches avec le schéma, un vrai build Brokkr a produit `.pio/build/native/program` 33 496 B en 497 ms, et l'exécution du binaire a imprimé la cible, les quatre broches et les ticks 0–2.

## Installation de PlatformIO

```bash
cd dsh-hermod-brokkr
python3 -m venv .venv
.venv/bin/pip install platformio     # Windows: .venv\Scripts\pip install platformio
.venv/bin/pio --version              # PlatformIO Core, version 6.2.0
```

Ordre de détection du script :

1. Paramètre d'outil `pioPath` / configuration du plugin `platformIoPath` (chemin explicite ; son absence est une erreur, sans repli)
2. Variable d'environnement `PLATFORMIO_PATH`
3. Le `.venv` de ce dépôt (développement local)
4. `~/.platformio/penv` (installateur PlatformIO)
5. `PATH`, `/usr/local/bin`, `/opt/homebrew/bin`

`HERMOD_PYTHON` peut remplacer l'interpréteur Python utilisé par le plugin ; sans PlatformIO, la sonde renvoie `PIO_MISSING` et la compilation ne plante pas.

## Entrée / sortie de compilation

Entrée :

```json
{
  "projectDir": "/path/to/project",
  "environment": "esp32dev",
  "clean": false,
  "timeoutSeconds": 600,
  "pioPath": "/path/to/pio"
}
```

Contraintes : `projectDir` doit exister et contenir `platformio.ini` ; `environment` doit être un nom déclaré dans `[env:name]` ; s'il n'est pas fourni, le premier environnement déclaré est utilisé. Le script ne construit qu'une liste argv, sans concaténer de chaîne shell ; `PLATFORMIO_DISABLE_PROGRESSBAR=1`, `PLATFORMIO_SETTING_ENABLE_TELEMETRY=false`, et le dépassement du délai termine tout le groupe de processus.

Sortie en cas de succès (extrait) :

```json
{
  "passed": true,
  "tool": "brokkr_firmware_build",
  "library_version": "hermod-brokkr-platformio@0.1.0",
  "evidence": [
    { "kind": "platformio", "detail": ".venv/bin/pio (6.2.0)" },
    { "kind": "build", "detail": "`pio run -e native` exited 0 in 13025 ms." },
    { "kind": "artifact", "detail": "program (33432 bytes) at .../.pio/build/native/program" }
  ],
  "errors": [],
  "details": {
    "configuredEnvironments": ["native"],
    "environment": "native",
    "exitCode": 0,
    "durationMs": 13025,
    "artifacts": [{ "environment": "native", "name": "program", "bytes": 33432 }],
    "outputTail": ["..."]
  }
}
```

Détection des artefacts : `firmware.bin`, `firmware.elf`, `firmware.hex`, `program`, `program.elf` sous `.pio/build/<env>/`. Si la compilation réussit sans artefact connu, une preuve informative est renvoyée sans être considérée comme un échec (une cible personnalisée peut ne pas produire de micrologiciel).

## Codes d'erreur

| Code d'erreur | Signification |
|---|---|
| `PIO_MISSING` | PlatformIO Core introuvable (y compris un chemin explicite inexistant) |
| `PROJECT_NOT_FOUND` | `projectDir` n'est pas un répertoire |
| `CONFIG_MISSING` | `platformio.ini` manquant ou aucun `[env:*]` |
| `ENVIRONMENT_NOT_FOUND` | Environnement non déclaré dans `platformio.ini` |
| `INVALID_BUILD_INPUT` | Paramètres invalides (chemin vide, nom d'environnement invalide, délai hors limites, etc.) |
| `FIRMWARE_BUILD_FAILED` | `pio run` sort avec un code non nul ; les lignes d'erreur vont dans `errors[].message` |
| `BUILD_TIMEOUT` | Dépassement de `timeoutSeconds` (600 par défaut, 1800 maximum) |

Chaque appel émet `hermod/executor-result` (`executor: "brokkr"`), et Kvasir génère des traces de niveau B « symptôme → cause racine → contre-mesure » pour `PIO_MISSING`, `FIRMWARE_BUILD_FAILED`, `BUILD_TIMEOUT`, etc.

## Développement

```bash
cd dsh-hermod-brokkr
pnpm install
pnpm typecheck
pnpm test      # 18 tests : un pio factice couvre succès/échec/clean, la génération couvre native/ESP32, les modèles/en-têtes et les entrées invalides ; un vrai projet native est généré et construit si pio existe
pnpm build
```

Les tests utilisent `BROKKR_TEST_PIO` pour désigner un pio réel ; à défaut, le `.venv/bin/pio` du dépôt est utilisé automatiquement (s'il existe). Les compilations `pio run` réelles ne sont vérifiées qu'explicitement en local ; la CI utilise un pio factice pour rester déterministe.

## Suite

- `firmware.build` de Heimdall et les preuves de micrologiciel de l'étape `debug` sont connectés à Brokkr (service `hermodFirmware`) : après validation du manifeste et des broches, `pio run` est exécuté, le résultat est écrit dans `contract.firmwareBuildResult` et participe à la porte de validation.
- Le flashage/débogage (`pio run -t upload`, `pio device monitor`) nécessite une autorisation explicite et un appareil réel ; ils ne sont pas exposés comme outils du modèle pour l'instant.
