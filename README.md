<p align="center"><img src="https://raw.githubusercontent.com/Hermod-Engine/.github/main/docs/portal/assets/hermod.jpeg" alt="Hermod logo" width="96" height="96"></p>

# dsh-hermod-brokkr — Hermod firmware executor

[English](README.md) · [中文](README.zh.md) · [Français](README.fr.md) · [Docs portal](https://hermod-engine.github.io/.github/)

> Pre-release: `dsh-hermod@0.1.0` is published on npm as part of the Hermod bundle.

Brokkr turns your design specification into a ready-to-build PlatformIO firmware project, checks its pin contract against the real schematic, and runs `pio run` to produce build evidence — all without flashing or touching connected hardware.

## What it does for you

- **Generates a complete firmware project.** From the design specification Brokkr writes `platformio.ini`, an entry source file, `hermod.firmware.json`, `include/hermod_board.h` and a README in a deterministic folder under `$DSH_HOME/hermod-designs/<canvas>/firmware`.
- **Matches the target.** Native, ESP32, ESP32-S3 and Arduino targets are supported with appropriate platform/board/framework settings; C vs C++ preferences are adjusted automatically and reported. Templates print the pin map and tick loop for `native`, use `app_main` + FreeRTOS delays for ESP-IDF, and print over Serial plus `Wire.begin()` when I²C pins exist for Arduino.
- **Keeps firmware and hardware in sync.** The generated header exposes `HERMOD_TARGET`, `HERMOD_PIN_COUNT`, `HERMOD_HAS_I2C`, `HERMOD_HAS_USB`, the USB descriptor skeleton (`HERMOD_USB_CLASS`, `HERMOD_USB_PRODUCT`, `HERMOD_USB`), the I²C device table (`HERMOD_I2C_DEVICE_COUNT`, `HERMOD_I2C_DEVICES`) and the `HERMOD_PINS` table. Native, ESP-IDF and Arduino templates emit one `HERMOD_FRAME v1 seq=<n> usb=<cdc|hid|none> product="<name>" samples=<kind>=<value>;...` line per tick under the stable `HERMOD_FRAME_PROTOCOL` (`hermod-frame@1`); display devices are omitted from samples. USB descriptor headers (`include/hermod_usb_descriptor.h`) provide CDC ACM 115200 8N1 line coding (`HERMOD_USB_CDC`) or a vendor-defined 64-byte HID report descriptor (`HERMOD_HID_REPORT_DESCRIPTOR`), and native/Arduino templates print the descriptor summary. The manifest declares `mcuRef` and `pins[]`, which Heimdall checks against the schematic netlist (`pinCheck`: matched / mismatched / missing / unused).
- **Runs real builds.** `brokkr_firmware_build` validates the project, `[env:*]` configuration and timeout, runs `pio run` as an argument list (never a shell string), disables progress bars and telemetry, kills the process group on timeout, and returns exit code, duration, error lines, output tail and artifacts from `.pio/build/<env>`.
- **Reports structured outcomes.** Every build emits a `hermod/executor-result` event for local trace capture, and errors use clear codes such as `PIO_MISSING`, `ENVIRONMENT_NOT_FOUND`, `FIRMWARE_BUILD_FAILED` and `BUILD_TIMEOUT`.

## Architecture at a glance

[![Brokkr firmware pipeline](https://raw.githubusercontent.com/Hermod-Engine/dsh-hermod-brokkr/main/docs/diagrams/firmware-pipeline.en.svg)](https://raw.githubusercontent.com/Hermod-Engine/dsh-hermod-brokkr/main/docs/diagrams/firmware-pipeline.en.svg)

*From specification to PlatformIO project, pin header, manifest checks, `pio run` evidence and trace reflux.*

## Use it from the canvas

In the Hermod canvas:

- The product design tab's "Generate firmware" writes the project, runs the manifest/pin check against your schematic, and records the project path and build environment.
- The firmware panel lets you choose the environment, enable a clean build, run the build and see BUILD PASS/FAIL along with artifact name and size.
- The debug checkpoint can run a real firmware build as part of its evidence when `firmwareBuild` is configured.

## Tools

| Tool | What it returns |
| --- | --- |
| `brokkr_platformio_probe` | PlatformIO availability, version and resolved path |
| `brokkr_generate_firmware` | Generated project path, environment, target, template, header, files and pin count |
| `brokkr_firmware_build` | Exit code, duration, error lines, output tail and build artifacts |

## Configuration

| Field | Default | Description |
| --- | --- | --- |
| `pythonPath` | `HERMOD_PYTHON`, else Windows `python` / macOS-Linux `python3` | Python interpreter |
| `scriptsDir` | Package `scripts/` | Python script directory |
| `timeoutMs` | `600000` | Hard deadline per script (builds are slower than checks) |
| `maxOutputBytes` | `4194304` | stdout capture limit |
| `platformIoPath` | `PLATFORMIO_PATH` or empty | Explicit `pio` executable; empty auto-detects |

PlatformIO lookup order: explicit tool parameter → plugin `platformIoPath` → `PLATFORMIO_PATH` → repository `.venv` → `~/.platformio/penv` → `PATH`. An explicit path that does not exist returns `PIO_MISSING` without falling back.

## Limits

- Flashing and on-device debugging require real hardware and explicit authorization and are intentionally not exposed by default.
- Requires PlatformIO Core 6.x for real builds; project generation and manifest checks still work without it.
- The generated firmware is a starter template for the supported targets, not a finished application.
- The `native` environment builds and runs on the host only; embedded cross-compilation toolchains must be installed through PlatformIO.

## Development

```sh
cd dsh-hermod-brokkr
pnpm install
pnpm typecheck
pnpm test
pnpm build
```

See [Status and limits](https://github.com/Hermod-Engine/.github/blob/main/docs/status.md) and the [documentation portal](https://hermod-engine.github.io/.github/).
