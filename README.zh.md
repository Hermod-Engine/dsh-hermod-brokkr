<p align="center"><img src="https://raw.githubusercontent.com/Hermod-Engine/.github/main/docs/portal/assets/hermod.jpeg" alt="Hermod logo" width="96" height="96"></p>

# dsh-hermod-brokkr

[English](README.md) · [中文](README.zh.md) · [Français](README.fr.md) · [Docs portal](https://hermod-engine.github.io/.github/)

> 预发布：Hermod 0.1.0 已发布到 npm（`dsh-hermod@0.1.0` 及七个插件包）；内测仍可通过本地 tarball 安装。

Hermod 固件执行器。Node.js 只负责 DSH 插件生命周期、参数校验与子进程 I/O；PlatformIO 调用与构建证据解析都在 `scripts/*.py` 中完成，通过 stdin 接收 JSON、stdout 返回唯一 JSON 证据对象。

Brokkr 是北欧神话中与 Eitri 一起铸造雷神之锤的矮人匠师，对应“让电子设计真正跑起来”的固件构建环节。

## 架构

[![Brokkr 固件构建流水线](https://raw.githubusercontent.com/Hermod-Engine/dsh-hermod-brokkr/main/docs/diagrams/firmware-pipeline.zh.svg)](https://raw.githubusercontent.com/Hermod-Engine/dsh-hermod-brokkr/main/docs/diagrams/firmware-pipeline.zh.svg)

*按固定顺序探测 PlatformIO，以 argv 调用，每次构建返回产物与结构化错误。*

## 当前状态（M25-G：固件工程生成）

| 工具 | 作用 | 依赖 |
|---|---|---|
| `brokkr_platformio_probe` | 探测 PlatformIO Core（路径/版本/Python/平台）；缺失返回结构化 `PIO_MISSING` | 无 |
| `brokkr_generate_firmware` | 从设计规格固件目标生成确定性 PlatformIO 工程：`platformio.ini`、模板入口源文件、`include/hermod_board.h`、`hermod.firmware.json` 与 README | 无 |
| `brokkr_firmware_build` | 对 PlatformIO 工程执行 `pio run`（可选 clean），返回退出码、耗时、错误行与 `.pio/build/<env>` 固件产物 | PlatformIO（可选） |

本机已在仓库内 `.venv` 安装 PlatformIO Core 6.2.0（Python 3.14.7），并用最小 `native` 工程实机验证：`pio run -e native` 13.0 s 通过，产物 `program` 33,432 B。

## 固件工程生成（M25-G）

`brokkr_generate_firmware`（`scripts/generate_firmware.py`）把设计规格固件块映射为真实 PlatformIO 工程，写入：

- `platformio.ini`：`[env:<target>]`（或显式 `environment`）、platform、board 与 framework；
- 模板入口源文件（`src/main.c` / `src/main.cpp`），打印目标、引脚表并运行 tick 循环；
- `include/hermod_board.h`，按引脚契约声明 `HERMOD_TARGET`、`HERMOD_PIN_COUNT`、`HERMOD_HAS_I2C` 与 `HERMOD_PINS` 表；
- `hermod.firmware.json`，供 Heimdall `firmware.check` 校验；
- 简短 `README.md`。

目标映射：

| 目标 | Platform | Board | C | C++ |
|---|---|---|---|---|
| `native` | `native` | — | `main()` | `main()` |
| `esp32s3` | `espressif32` | `esp32-s3-devkitc-1` | ESP-IDF `app_main` | Arduino `setup/loop` |
| `esp32` | `espressif32` | `esp32dev` | ESP-IDF `app_main` | Arduino `setup/loop` |
| `stm32` | `ststm32` | `nucleo_f103rb` | 调整为 C++ | Arduino `setup/loop` |
| `rp2040` | `raspberrypi` | `pico` | 调整为 C++ | Arduino `setup/loop` |
| `nrf52` | `nordicnrf52` | `nrf52840_dk` | 调整为 C++ | Arduino `setup/loop` |
| `atmega` | `atmelavr` | `uno` | 调整为 C++ | Arduino `setup/loop` |

脚本不运行 PlatformIO；重复生成会替换这五个文件；拒绝相对 `outputDir`；错误码 `FIRMWARE_TARGET_UNSUPPORTED`/`FIRMWARE_LANGUAGE_UNSUPPORTED`/`INVALID_FIRMWARE_SPEC`/`FIRMWARE_OUTPUT_FAILED`。`details` 包含 `environment`、`platform`、`board`、`framework`、`language`、`languageAdjusted`、`entry`、`template`（`native-main` / `espidf-main` / `arduino-main`）、`header`、`mcuRef`、`features{i2c}`、绝对 `outputDir`、`files[]`、总 `bytes` 与 `pinCount`。引脚契约含任意 `i2c.*` 功能时 Arduino 模板包含并初始化 `Wire`；ESP-IDF 使用 `app_main` 与 FreeRTOS 延时；native 打印引脚表并在 3 个 tick 后退出。

安装态验证：含 4 个引脚的 native 规格生成 2,086 B 工程（5 个文件），`include/hermod_board.h` 列出引脚契约，清单检查与原理图 4/4 引脚匹配，真实 Brokkr 构建 497 ms 产出 `.pio/build/native/program` 33,496 B，运行二进制打印目标、全部 4 个引脚与 tick 0–2。

## 安装 PlatformIO

```bash
cd dsh-hermod-brokkr
python3 -m venv .venv
.venv/bin/pip install platformio     # Windows: .venv\Scripts\pip install platformio
.venv/bin/pio --version              # PlatformIO Core, version 6.2.0
```

脚本的探测顺序：

1. 工具参数 `pioPath` / 插件配置 `platformIoPath`（显式路径，缺失即报错，不回退）
2. 环境变量 `PLATFORMIO_PATH`
3. 本仓库 `.venv`（本地开发）
4. `~/.platformio/penv`（PlatformIO 安装器）
5. `PATH`、`/usr/local/bin`、`/opt/homebrew/bin`

`HERMOD_PYTHON` 可覆盖插件使用的 Python 解释器；没有 PlatformIO 时探针返回 `PIO_MISSING`，构建不会崩溃。

## 构建输入 / 输出

输入：

```json
{
  "projectDir": "/path/to/project",
  "environment": "esp32dev",
  "clean": false,
  "timeoutSeconds": 600,
  "pioPath": "/path/to/pio"
}
```

约束：`projectDir` 必须存在且包含 `platformio.ini`；`environment` 必须是 `[env:name]` 中声明过的名称；未指定时使用第一个声明环境。脚本只构造 argv 列表，不拼接 shell 字符串；`PLATFORMIO_DISABLE_PROGRESSBAR=1`、`PLATFORMIO_SETTING_ENABLE_TELEMETRY=false`，超时会结束整个进程组。

成功输出（节选）：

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

产物识别：`.pio/build/<env>/` 下的 `firmware.bin`、`firmware.elf`、`firmware.hex`、`program`、`program.elf`。构建成功但没有已知产物时返回提示性 evidence，不视为失败（自定义 target 可能不产出固件）。

## 错误码

| 错误码 | 含义 |
|---|---|
| `PIO_MISSING` | 未找到 PlatformIO Core（含显式路径不存在） |
| `PROJECT_NOT_FOUND` | `projectDir` 不是目录 |
| `CONFIG_MISSING` | 缺少 `platformio.ini` 或没有 `[env:*]` |
| `ENVIRONMENT_NOT_FOUND` | 环境未在 `platformio.ini` 声明 |
| `INVALID_BUILD_INPUT` | 参数非法（空路径、非法环境名、超时越界等） |
| `FIRMWARE_BUILD_FAILED` | `pio run` 非零退出；错误行进入 `errors[].message` |
| `BUILD_TIMEOUT` | 超过 `timeoutSeconds`（默认 600，上限 1800） |

每次调用都会发出 `hermod/executor-result`（`executor: "brokkr"`），Kvasir 会为 `PIO_MISSING`、`FIRMWARE_BUILD_FAILED`、`BUILD_TIMEOUT` 等生成 B 级“症状→根因→对策”留痕。

## 开发

```bash
cd dsh-hermod-brokkr
pnpm install
pnpm typecheck
pnpm test      # 18 个测试：假 pio 覆盖成功/失败/clean，生成覆盖 native/ESP32 映射、模板/头文件与非法输入；真实 pio 存在时生成并构建 native 工程
pnpm build
```

测试通过 `BROKKR_TEST_PIO` 指定真实 pio；未提供时自动使用仓库 `.venv/bin/pio`（存在即用）。真实 `pio run` 构建只在本地显式验证，CI 使用假 pio 保持确定性。

## 后续

- Heimdall 的 `firmware.build` 与 `debug` 阶段固件证据已接入 Brokkr（`hermodFirmware` 服务）：清单/引脚检查通过后执行 `pio run`，结果写入 `contract.firmwareBuildResult` 并参与门禁。
- 烧录/调试（`pio run -t upload`、`pio device monitor`）需要显式授权与真实设备，暂不暴露为模型工具。
