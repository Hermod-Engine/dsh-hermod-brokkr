<p align="center"><img src="https://raw.githubusercontent.com/Hermod-Engine/.github/main/docs/portal/assets/hermod.jpeg" alt="Hermod logo" width="96" height="96"></p>

# dsh-hermod-brokkr

[English](README.md) · [中文](README.zh.md) · [Français](README.fr.md)

> Préversion : Hermod 0.1.0 n'est pas encore publié sur npm ; la bêta s'installe à partir d'archives locales.

Exécuteur de micrologiciel Hermod. Node.js ne gère que le cycle de vie du plugin DSH, la validation des paramètres et l'I/O des sous-processus ; l'appel à PlatformIO et l'analyse des preuves de compilation sont effectués dans `scripts/*.py`, qui reçoivent du JSON via stdin et renvoient un unique objet de preuve JSON via stdout.

Brokkr est le forgeron nain de la mythologie nordique qui, avec Eitri, a forgé le marteau de Thor ; il correspond à l'étape de compilation du micrologiciel qui « fait réellement tourner la conception électronique ».

## Architecture

[![Pipeline de compilation micrologiciel Brokkr](https://raw.githubusercontent.com/Hermod-Engine/dsh-hermod-brokkr/main/docs/diagrams/firmware-pipeline.fr.svg)](https://raw.githubusercontent.com/Hermod-Engine/dsh-hermod-brokkr/main/docs/diagrams/firmware-pipeline.fr.svg)

*PlatformIO est localisé dans un ordre fixe, invoqué via argv, et chaque compilation renvoie artefacts et erreurs structurées.*

## État actuel (M22-A : exécuteur PlatformIO)

| Outil | Rôle | Dépendance |
|---|---|---|
| `brokkr_platformio_probe` | Détecte PlatformIO Core (chemin/version/Python/plateforme) ; renvoie `PIO_MISSING` structuré s'il est absent | Aucune |
| `brokkr_firmware_build` | Exécute `pio run` sur un projet PlatformIO (clean optionnel), renvoie le code de sortie, la durée, les lignes d'erreur et les artefacts de micrologiciel `.pio/build/<env>` | PlatformIO (optionnel) |

Sur cette machine, PlatformIO Core 6.2.0 (Python 3.14.7) est installé dans le `.venv` du dépôt et a été vérifié sur un projet `native` minimal : `pio run -e native` a réussi en 13,0 s, artefact `program` de 33,432 B.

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
pnpm test      # 15 tests : un pio factice couvre les chemins succès/échec/clean ; la sonde réelle est vérifiée si un pio réel existe
pnpm build
```

Les tests utilisent `BROKKR_TEST_PIO` pour désigner un pio réel ; à défaut, le `.venv/bin/pio` du dépôt est utilisé automatiquement (s'il existe). Les compilations `pio run` réelles ne sont vérifiées qu'explicitement en local ; la CI utilise un pio factice pour rester déterministe.

## Suite

- `firmware.build` de Heimdall et les preuves de micrologiciel de l'étape `debug` sont connectés à Brokkr (service `hermodFirmware`) : après validation du manifeste et des broches, `pio run` est exécuté, le résultat est écrit dans `contract.firmwareBuildResult` et participe à la porte de validation.
- Le flashage/débogage (`pio run -t upload`, `pio device monitor`) nécessite une autorisation explicite et un appareil réel ; ils ne sont pas exposés comme outils du modèle pour l'instant.
