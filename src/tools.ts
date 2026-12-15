import {
  defineTool,
  type ToolDefinition,
  type ValueSchemaSpec,
} from '@deepseek-ai/dsh-tools'
import type { BrokkrResult } from './evidence.js'
import type { BrokkrService } from './service.js'

export interface BrokkrToolDeps {
  service: BrokkrService
}

const BROKKR_RESULT_SCHEMA = {
  type: 'object',
  additionalProperties: false,
  properties: {
    passed: { type: 'boolean', required: true },
    tool: { type: 'string', required: true },
    library_version: { type: 'string', required: true },
    evidence: {
      type: 'array',
      required: true,
      items: {
        type: 'object',
        additionalProperties: false,
        properties: {
          kind: { type: 'string', required: true },
          detail: { type: 'string', required: true },
        },
      },
    },
    errors: {
      type: 'array',
      required: true,
      items: {
        type: 'object',
        additionalProperties: false,
        properties: {
          code: { type: 'string', required: true },
          message: { type: 'string', required: true },
        },
      },
    },
    details: { type: 'object', required: true, additionalProperties: true },
  },
} as const satisfies ValueSchemaSpec

function renderBrokkrResult(
  _args: unknown,
  value: BrokkrResult,
): { type: 'text'; text: string }[] {
  const codes = value.errors.map((error) => error.code).join(', ')
  if (value.passed) {
    return [
      {
        type: 'text',
        text: `PASS ${value.tool}: ${value.evidence.length} evidence item(s); library_version=${value.library_version}.`,
      },
    ]
  }
  return [
    {
      type: 'text',
      text: `FAIL ${value.tool}: ${value.errors.length} error(s)${codes ? ` [${codes}]` : ''}; library_version=${value.library_version}.`,
    },
  ]
}

export function createPlatformIoProbeTool(deps: BrokkrToolDeps): ToolDefinition {
  return defineTool({
    name: 'brokkr_platformio_probe',
    description:
      'Probe the local PlatformIO Core install and return structured evidence. A missing PlatformIO install is reported as PIO_MISSING, never a crash.',
    parameters: {
      pioPath: {
        type: 'string',
        description:
          'Explicit PlatformIO executable. When set it must exist; defaults to plugin config, PLATFORMIO_PATH, then platform install paths.',
      },
    },
    output: {
      schema: BROKKR_RESULT_SCHEMA,
      render: renderBrokkrResult,
    },
    async execute(args, exec) {
      return await deps.service.probe(
        args.pioPath === undefined ? {} : { pioPath: args.pioPath },
        exec.signal,
      )
    },
  })
}

export function createFirmwareGenerateTool(deps: BrokkrToolDeps): ToolDefinition {
  return defineTool({
    name: 'brokkr_generate_firmware',
    description:
      'Generate a deterministic PlatformIO project from a design-spec firmware target: platformio.ini, a C/C++ template entry, a generated include/hermod_board.h pin/feature/USB-descriptor/I2C-device header, hermod.firmware.json and a README. Supports native, ESP32/ESP32-S3 (ESP-IDF for C, Arduino for C++), and Arduino targets for STM32/RP2040/nRF52/ATmega. Does not run PlatformIO; FIRMWARE_TARGET_UNSUPPORTED / FIRMWARE_LANGUAGE_UNSUPPORTED are structured results.',
    parameters: {
      outputDir: {
        type: 'string',
        required: true,
        description: 'Absolute project directory to write; existing generated files are replaced.',
      },
      firmware: {
        type: 'object',
        required: true,
        description: 'Design-spec firmware block.',
        additionalProperties: false,
        properties: {
          language: {
            type: 'string',
            required: true,
            description: 'c or cpp (esp32 also accepts c for ESP-IDF).',
          },
          target: {
            type: 'string',
            required: true,
            description: 'native, esp32, esp32s3, stm32, rp2040, nrf52 or atmega.',
          },
          entry: {
            type: 'string',
            required: true,
            description: 'Entry source path, e.g. src/main.c.',
          },
          mcuRef: {
            type: 'string',
            description: 'Optional MCU reference designator written to the manifest.',
          },
          pins: {
            type: 'array',
            description: 'Optional pin contract written to the manifest.',
            items: {
              type: 'object',
              additionalProperties: false,
              properties: {
                pin: { type: 'string', required: true },
                net: { type: 'string', required: true },
                function: { type: 'string' },
              },
            },
          },
          usb: {
            type: 'object',
            description: 'Optional USB device descriptor skeleton (class cdc|hid and productName).',
            additionalProperties: false,
            properties: {
              class: { type: 'string', required: true, enum: ['cdc', 'hid'] },
              productName: { type: 'string' },
            },
          },
          i2cDevices: {
            type: 'array',
            description:
              'Optional I2C device table written to the manifest and header (address 0x08-0x77, unique).',
            items: {
              type: 'object',
              additionalProperties: false,
              properties: {
                blockId: { type: 'string', required: true },
                kind: { type: 'string', required: true },
                address: { type: 'integer', required: true },
              },
            },
          },
        },
      },
      environment: {
        type: 'string',
        description: 'Optional PlatformIO environment name; defaults to the target name.',
      },
    },
    output: {
      schema: BROKKR_RESULT_SCHEMA,
      render: renderBrokkrResult,
    },
    async execute(args, exec) {
      return await deps.service.generateFirmware(
        {
          outputDir: args.outputDir,
          firmware: {
            language: args.firmware.language,
            target: args.firmware.target,
            entry: args.firmware.entry,
            ...(args.firmware.mcuRef === undefined
              ? {}
              : { mcuRef: args.firmware.mcuRef }),
            ...(args.firmware.pins === undefined ? {} : { pins: args.firmware.pins }),
            ...(args.firmware.usb === undefined ? {} : { usb: args.firmware.usb }),
            ...(args.firmware.i2cDevices === undefined
              ? {}
              : { i2cDevices: args.firmware.i2cDevices }),
          },
          ...(args.environment === undefined ? {} : { environment: args.environment }),
        },
        exec.signal,
      )
    },
  })
}

export function createFirmwareBuildTool(deps: BrokkrToolDeps): ToolDefinition {
  return defineTool({
    name: 'brokkr_firmware_build',
    description:
      'Build one PlatformIO project (`pio run`) and return structured evidence: exit code, duration, error lines, and firmware artifacts under .pio/build/<env>. Telemetry and progress bars are disabled; no network access is initiated beyond what PlatformIO itself downloads.',
    parameters: {
      projectDir: {
        type: 'string',
        required: true,
        description: 'Absolute project directory containing platformio.ini.',
      },
      environment: {
        type: 'string',
        description: 'PlatformIO environment name; must be declared in platformio.ini.',
      },
      clean: {
        type: 'boolean',
        description: 'Run `pio run -t clean` before building.',
      },
      timeoutSeconds: {
        type: 'integer',
        description: 'Per-invocation timeout; default 600, maximum 1800.',
      },
      pioPath: {
        type: 'string',
        description: 'Explicit PlatformIO executable; overrides plugin config.',
      },
    },
    output: {
      schema: BROKKR_RESULT_SCHEMA,
      render: renderBrokkrResult,
    },
    async execute(args, exec) {
      return await deps.service.buildFirmware(
        {
          projectDir: args.projectDir,
          ...(args.environment === undefined ? {} : { environment: args.environment }),
          ...(args.clean === undefined ? {} : { clean: args.clean }),
          ...(args.timeoutSeconds === undefined
            ? {}
            : { timeoutSeconds: args.timeoutSeconds }),
          ...(args.pioPath === undefined ? {} : { pioPath: args.pioPath }),
        },
        exec.signal,
      )
    },
  })
}
