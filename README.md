<p align="center"><img src="https://raw.githubusercontent.com/Hermod-Engine/.github/main/docs/portal/assets/hermod.jpeg" alt="Hermod logo" width="96" height="96"></p>

# dsh-hermod-brokkr

[English](README.md) · [中文](README.zh.md) · [Français](README.fr.md)

> Pre-release: Hermod 0.1.0 is not yet published to npm; the beta installs from local tarballs.

Hermod firmware executor. Node.js only handles DSH plugin lifecycle, parameter validation and subprocess I/O; PlatformIO invocation and build evidence parsing are both done in `scripts/*.py`, which receive JSON via stdin and return a single JSON evidence object via stdout.

Brokkr is the dwarf smith in Norse mythology who, together with Eitri, forged Thor's hammer, corresponding to the firmware build step that "actually makes the electronic design run".

## Architecture

[![Brokkr firmware build pipeline](https://raw.githubusercontent.com/Hermod-Engine/dsh-hermod-brokkr/main/docs/diagrams/firmware-pipeline.en.svg)](https://raw.githubusercontent.com/Hermod-Engine/dsh-hermod-brokkr/main/docs/diagrams/firmware-pipeline.en.svg)

*PlatformIO is located in a fixed probe order, invoked with argv, and every build returns artifacts and structured errors.*

## Current status (M22-A: PlatformIO executor)

| Tool | Purpose | Dependency |
|---|---|---|
| `brokkr_platformio_probe` | Probes PlatformIO Core (path/version/Python/platform); returns structured `PIO_MISSING` when missing | None |
| `brokkr_firmware_build` | Runs `pio run` on a PlatformIO project (optionally clean), returning exit code, duration, error lines and `.pio/build/<env>` firmware artifacts | PlatformIO (optional) |

On this machine, PlatformIO Core 6.2.0 (Python 3.14.7) has been installed in the repository's `.venv`, and verified on a minimal `native` project: `pio run -e native` passed in 13.0 s, artifact `program` 33,432 B.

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
pnpm test      # 15 tests: fake pio covers success/failure/clean paths; real probe verified when a real pio exists
pnpm build
```

Tests use `BROKKR_TEST_PIO` to specify a real pio; when not provided, the repository's `.venv/bin/pio` is used automatically (if present). Real `pio run` builds are only verified explicitly in local runs; CI uses a fake pio to stay deterministic.

## Next steps

- Heimdall's `firmware.build` and `debug`-stage firmware evidence are wired to Brokkr (the `hermodFirmware` service): after the manifest/pin checks pass, `pio run` is executed, the result is written to `contract.firmwareBuildResult` and participates in the gate.
- Flashing/debugging (`pio run -t upload`, `pio device monitor`) requires explicit authorization and a real device, and is not exposed as a model tool for now.
