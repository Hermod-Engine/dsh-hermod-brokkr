<p align="center"><img src="https://raw.githubusercontent.com/Hermod-Engine/.github/main/docs/portal/assets/hermod.jpeg" alt="Hermod logo" width="96" height="96"></p>

# dsh-hermod-brokkr —— Hermod 固件执行器

[English](README.md) · [中文](README.zh.md) · [Français](README.fr.md) · [文档门户](https://hermod-engine.github.io/.github/)

> 预发布：`dsh-hermod@0.1.0` 已作为 Hermod Bundle 的一部分发布到 npm。

Brokkr 把你的设计规格变成可直接构建的 PlatformIO 固件工程，对照真实原理图检查引脚契约，并运行 `pio run` 产出构建证据——不烧录、不接触连接的硬件。

## 它能为你做什么

- **生成完整固件工程。** Brokkr 按设计规格在 `$DSH_HOME/hermod-designs/<canvas>/firmware` 下写出 `platformio.ini`、入口源文件、`hermod.firmware.json`、`include/hermod_board.h` 与 README。
- **匹配目标平台。** 支持 native、ESP32、ESP32-S3 与 Arduino 目标及相应的 platform/board/framework 配置；C/C++ 偏好会自动调整并报告。`native` 模板打印引脚表与 tick 循环，ESP-IDF 使用 `app_main` + FreeRTOS 延时，Arduino 在存在 I²C 引脚时打印 Serial 并调用 `Wire.begin()`。
- **让固件与硬件保持一致。** 生成的头文件暴露 `HERMOD_TARGET`、`HERMOD_PIN_COUNT`、`HERMOD_HAS_I2C`、`HERMOD_HAS_USB`、USB 描述符骨架（`HERMOD_USB_CLASS`、`HERMOD_USB_PRODUCT`、`HERMOD_USB`）、I²C 设备表（`HERMOD_I2C_DEVICE_COUNT`、`HERMOD_I2C_DEVICES`）与 `HERMOD_PINS` 表。native、ESP-IDF 与 Arduino 模板在每个 tick 输出一行 `HERMOD_FRAME v1 seq=<n> usb=<cdc|hid|none> product="<name>" samples=<kind>=<value>;...`，遵循稳定的 `HERMOD_FRAME_PROTOCOL`（`hermod-frame@1`）；显示设备不包含在采样中。USB 描述符头文件（`include/hermod_usb_descriptor.h`）提供 CDC ACM 115200 8N1 line coding（`HERMOD_USB_CDC`）或 64 字节 vendor-defined HID 报告描述符（`HERMOD_HID_REPORT_DESCRIPTOR`），native/Arduino 模板输出描述符摘要。清单声明 `mcuRef` 与 `pins[]`，Heimdall 会对照原理图网表校验（`pinCheck`：matched / mismatched / missing / unused）。
- **运行真实构建。** `brokkr_firmware_build` 校验工程、`[env:*]` 配置与超时后，以参数列表（从不拼接 shell）执行 `pio run`，禁用进度条与遥测，超时结束整个进程组，并返回退出码、耗时、错误行、输出尾部与 `.pio/build/<env>` 产物。
- **返回结构化结果。** 每次构建都会发出 `hermod/executor-result` 事件用于本地留痕，错误码清晰明确，如 `PIO_MISSING`、`ENVIRONMENT_NOT_FOUND`、`FIRMWARE_BUILD_FAILED` 与 `BUILD_TIMEOUT`。

## 架构一览

[![Brokkr 固件流水线](https://raw.githubusercontent.com/Hermod-Engine/dsh-hermod-brokkr/main/docs/diagrams/firmware-pipeline.zh.svg)](https://raw.githubusercontent.com/Hermod-Engine/dsh-hermod-brokkr/main/docs/diagrams/firmware-pipeline.zh.svg)

*从设计规格到 PlatformIO 工程、引脚头文件、清单校验、`pio run` 证据与留痕回流。*

## 通过画布使用

在 Hermod 画布中：

- 产品「设计生成」标签的「生成固件」会写出工程、对照原理图运行清单/引脚检查，并记录工程路径与构建环境。
- 固件面板可选择构建环境、启用 clean 构建、运行构建并查看 BUILD PASS/FAIL 与产物名称和大小。
- 配置了 `firmwareBuild` 时，调试检查点可以把真实固件构建作为证据之一。

## 工具

| 工具 | 返回内容 |
| --- | --- |
| `brokkr_platformio_probe` | PlatformIO 可用性、版本与解析出的路径 |
| `brokkr_generate_firmware` | 生成的工程路径、环境、目标、模板、头文件、文件列表与引脚数 |
| `brokkr_firmware_build` | 退出码、耗时、错误行、输出尾部与构建产物 |

## 配置

| 字段 | 默认值 | 说明 |
| --- | --- | --- |
| `pythonPath` | `HERMOD_PYTHON`，否则 Windows `python` / macOS-Linux `python3` | Python 解释器 |
| `scriptsDir` | 包内 `scripts/` | Python 脚本目录 |
| `timeoutMs` | `600000` | 每个脚本的硬超时（构建比检查慢） |
| `maxOutputBytes` | `4194304` | stdout 捕获上限 |
| `platformIoPath` | `PLATFORMIO_PATH` 或空 | 显式 `pio` 可执行文件；为空时自动探测 |

PlatformIO 查找顺序：显式工具参数 → 插件 `platformIoPath` → `PLATFORMIO_PATH` → 仓库 `.venv` → `~/.platformio/penv` → `PATH`。显式路径不存在时返回 `PIO_MISSING`，不回退。

## 边界

- 烧录与板载调试需要真实设备与显式授权，默认不暴露。
- 真实构建需要 PlatformIO Core 6.x；没有它仍可生成工程与检查清单。
- 生成的固件是受支持目标的起步模板，不是完整应用。
- `native` 环境仅在本机构建与运行；嵌入式交叉编译工具链需由 PlatformIO 安装。

## 开发

```sh
cd dsh-hermod-brokkr
pnpm install
pnpm typecheck
pnpm test
pnpm build
```

另见[状态与边界](https://github.com/Hermod-Engine/.github/blob/main/docs/status.zh.md)与[文档门户](https://hermod-engine.github.io/.github/)。
