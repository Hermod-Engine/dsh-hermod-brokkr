<p align="center"><img src="https://raw.githubusercontent.com/Hermod-Engine/.github/main/docs/portal/assets/hermod.jpeg" alt="Hermod logo" width="96" height="96"></p>

# dsh-hermod-brokkr

[English](README.md) · [中文](README.zh.md) · [Français](README.fr.md) · [Docs portal](https://hermod-engine.github.io/.github/)

> Pre-release: Hermod 0.1.0 is published on npm (`dsh-hermod@0.1.0` plus seven plugin packages); the beta can still install from local tarballs.

Hermod firmware executor. Node.js only handles DSH plugin lifecycle, parameter validation and subprocess I/O; PlatformIO invocation and build evidence parsing are both done in `scripts/*.py`, which receive JSON via stdin and return a single JSON evidence object via stdout.

Brokkr is the dwarf smith in Norse mythology who, together with Eitri, forged Thor's hammer, corresponding to the firmware build step that "actually makes the electronic design run".

## Architecture

[![Brokkr firmware build pipeline](https://raw.githubusercontent.com/Hermod-Engine/dsh-hermod-brokkr/main/docs/diagrams/firmware-pipeline.en.svg)](https://raw.githubusercontent.com/Hermod-Engine/dsh-hermod-brokkr/main/docs/diagrams/firmware-pipeline.en.svg)

*PlatformIO is located in a fixed probe order, invoked with argv, and every build returns artifacts and structured errors.*

## Current status (M25-G: firmware project generation)

| Tool | Purpose | Dependency |
|---|---|---|
| `brokkr_platformio_probe` | Probes PlatformIO Core (path/version/Python/platform); returns structured `PIO_MISSING` when missing | None |
| `brokkr_generate_firmware` | Generates a deterministic PlatformIO project from a design-spec firmware target: `platformio.ini`, template entry source, `include/hermod_board.h`, `hermod.firmware.json` and README | None |
| `brokkr_firmware_build` | Runs `pio run` on a PlatformIO project (optionally clean), returning exit code, duration, error lines and `.pio/build/<env>` firmware artifacts | PlatformIO (optional) |

On this machine, PlatformIO Core 6.2.0 (Python 3.14.7) has been installed in the repository's `.venv`, and verified on a minimal `native` project: `pio run -e native` passed in 13.0 s, artifact `program` 33,432 B.

## Firmware project generation (M25-G)

`brokkr_generate_firmware` (`scripts/generate_firmware.py`) maps a design-spec firmware block to a real PlatformIO project. It writes:

- `platformio.ini` with `[env:<target>]` (or an explicit `environment`), platform, board and framework;
- a template entry source (`src/main.c` / `src/main.cpp`) that prints the target, pin table and tick loop;
- `include/hermod_board.h` declaring `HERMOD_TARGET`, `HERMOD_PIN_COUNT`, `HERMOD_HAS_I2C` and the `HERMOD_PINS` table from the pin contract;
- `hermod.firmware.json` consumed by Heimdall's `firmware.check`;
- a short `README.md`.

Target mapping:

| Target | Platform | Board | C | C++ |
|---|---|---|---|---|
| `native` | `native` | — | `main()` | `main()` |
| `esp32s3` | `espressif32` | `esp32-s3-devkitc-1` | ESP-IDF `app_main` | Arduino `setup/loop` |
| `esp32` | `espressif32` | `esp32dev` | ESP-IDF `app_main` | Arduino `setup/loop` |
| `stm32` | `ststm32` | `nucleo_f103rb` | adjusted to C++ | Arduino `setup/loop` |
| `rp2040` | `raspberrypi` | `pico` | adjusted to C++ | Arduino `setup/loop` |
| `nrf52` | `nordicnrf52` | `nrf52840_dk` | adjusted to C++ | Arduino `setup/loop` |
| `atmega` | `atmelavr` | `uno` | adjusted to C++ | Arduino `setup/loop` |

The script does not run PlatformIO. It is idempotent (regenerating replaces its five files), rejects relative `outputDir`, and returns `FIRMWARE_TARGET_UNSUPPORTED` / `FIRMWARE_LANGUAGE_UNSUPPORTED` / `INVALID_FIRMWARE_SPEC` / `FIRMWARE_OUTPUT_FAILED`. Details include the resolved `environment`, `platform`, `board`, `framework`, `language`, `languageAdjusted`, `entry`, `template` (`native-main` / `espidf-main` / `arduino-main`), `header`, `mcuRef`, `features{i2c}`, absolute `outputDir`, `files[]`, total `bytes` and `pinCount`. When the pin contract declares any `i2c.*` function, the Arduino template includes and initializes `Wire`; ESP-IDF uses `app_main` with FreeRTOS delays; native prints the pin map and exits after three ticks.

Installed-state verification: a native spec with four pins generated a 2,086 B project (5 files) whose `include/hermod_board.h` lists the pin contract, the manifest check matched 4/4 pins against the schematic, a real Brokkr build produced `.pio/build/native/program` 33,496 B in 497 ms, and running the binary printed the target, all four pins and ticks 0–2.

## Installing PlatformIO

```bash
cd dsh-hermod-brokkr
python3 -m venv .venv
.venv/bin/pip install platformio     # Windows: .venv\Scripts\pip install platformio
.venv/bin/pio --version              # PlatformIO Core, version 6.2.0
```

The script's probe order:

1. Tool parameter `pioPath` / plugin config `platformIoPath` (explicit path; missing is an error, no fallback)
2. Environment variable `PLATFORMIO_PATH`
3. This repository's `.venv` (local development)
4. `~/.platformio/penv` (PlatformIO installer)
5. `PATH`, `/usr/local/bin`, `/opt/homebrew/bin`

`HERMOD_PYTHON` can override the Python interpreter used by the plugin; without PlatformIO the probe returns `PIO_MISSING` and builds do not crash.

## Build input / output

Input:

```json
{
  "projectDir": "/path/to/project",
  "environment": "esp32dev",
  "clean": false,
  "timeoutSeconds": 600,
  "pioPath": "/path/to/pio"
}
```

Constraints: `projectDir` must exist and contain `platformio.ini`; `environment` must be a name declared in `[env:name]`; when omitted, the first declared environment is used. The script only constructs an argv list and never concatenates shell strings; `PLATFORMIO_DISABLE_PROGRESSBAR=1`, `PLATFORMIO_SETTING_ENABLE_TELEMETRY=false`, and a timeout terminates the whole process group.

Successful output (excerpt):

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

Artifact detection: `firmware.bin`, `firmware.elf`, `firmware.hex`, `program`, `program.elf` under `.pio/build/<env>/`. If the build succeeds but no known artifact exists, an informational evidence entry is returned and it is not treated as a failure (a custom target may not produce firmware).

## Error codes

| Error code | Meaning |
|---|---|
| `PIO_MISSING` | PlatformIO Core not found (including a nonexistent explicit path) |
| `PROJECT_NOT_FOUND` | `projectDir` is not a directory |
| `CONFIG_MISSING` | Missing `platformio.ini` or no `[env:*]` |
| `ENVIRONMENT_NOT_FOUND` | Environment not declared in `platformio.ini` |
| `INVALID_BUILD_INPUT` | Invalid arguments (empty path, invalid environment name, timeout out of range, etc.) |
| `FIRMWARE_BUILD_FAILED` | `pio run` exited non-zero; error lines go into `errors[].message` |
| `BUILD_TIMEOUT` | Exceeded `timeoutSeconds` (default 600, max 1800) |

Every invocation emits `hermod/executor-result` (`executor: "brokkr"`), and Kvasir generates B-tier "symptom → root cause → countermeasure" traces for `PIO_MISSING`, `FIRMWARE_BUILD_FAILED`, `BUILD_TIMEOUT` and others.

## Development

```bash
cd dsh-hermod-brokkr
pnpm install
pnpm typecheck
pnpm test      # 18 tests: fake pio covers success/failure/clean paths, generation covers native/ESP32 mappings, templates/headers and unsupported input; a real native project is generated and built when pio exists
pnpm build
```

Tests use `BROKKR_TEST_PIO` to specify a real pio; when not provided, the repository's `.venv/bin/pio` is used automatically (if present). Real `pio run` builds are only verified explicitly in local runs; CI uses a fake pio to stay deterministic.

## Next steps

- Heimdall's `firmware.build` and `debug`-stage firmware evidence are wired to Brokkr (the `hermodFirmware` service): after the manifest/pin checks pass, `pio run` is executed, the result is written to `contract.firmwareBuildResult` and participates in the gate.
- Flashing/debugging (`pio run -t upload`, `pio device monitor`) requires explicit authorization and a real device, and is not exposed as a model tool for now.
