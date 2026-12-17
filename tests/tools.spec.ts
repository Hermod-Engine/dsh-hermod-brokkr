import { chmodSync, existsSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import type { Context } from '@deepseek-ai/cordis'
import type { ToolDefinition, ToolRunContext } from '@deepseek-ai/dsh-tools'
import { apply } from '../src/index.js'
import type { Config } from '../src/config.js'
import type { BrokkrResult } from '../src/evidence.js'

const SCRIPTS_DIR = fileURLToPath(new URL('../scripts', import.meta.url))
const VENV_PIO = fileURLToPath(
  new URL(
    process.platform === 'win32' ? '../.venv/Scripts/pio.exe' : '../.venv/bin/pio',
    import.meta.url,
  ),
)
const PIO = process.env.BROKKR_TEST_PIO ?? (existsSync(VENV_PIO) ? VENV_PIO : undefined)
const itPosix = process.platform === 'win32' ? it.skip : it

const DEFAULT_PYTHON =
  process.env.BROKKR_TEST_PYTHON ?? (process.platform === 'win32' ? 'python' : 'python3')

function makeConfig(overrides: Partial<Config> = {}): Config {
  return {
    pythonPath: DEFAULT_PYTHON,
    scriptsDir: SCRIPTS_DIR,
    timeoutMs: 30_000,
    maxOutputBytes: 4_194_304,
    platformIoPath: '',
    ...overrides,
  }
}

interface ExecutorEvent {
  executor: string
  tool: string
  passed: boolean
  errors: { code: string }[]
}

function setup(overrides: Partial<Config> = {}): {
  tools: ToolDefinition[]
  events: ExecutorEvent[]
} {
  const tools: ToolDefinition[] = []
  const events: ExecutorEvent[] = []
  const ctx = {
    tools: {
      register(definition: ToolDefinition) {
        tools.push(definition)
        return () => {
          tools.splice(tools.indexOf(definition), 1)
        }
      },
    },
    effect(setupEffect: () => () => void) {
      return setupEffect()
    },
    provide() {
      return () => {}
    },
    logger: () => ({
      error() {},
      warn() {},
      info() {},
      debug() {},
    }),
    emit(eventName: string, event: ExecutorEvent) {
      if (eventName === 'hermod/executor-result') events.push(event)
    },
  } as unknown as Context

  apply(ctx, makeConfig(overrides))
  return { tools, events }
}

function exec(): ToolRunContext {
  return { signal: new AbortController().signal } as unknown as ToolRunContext
}

function tool(tools: ToolDefinition[], name: string): ToolDefinition {
  const found = tools.find((entry) => entry.name === name)
  if (found === undefined) throw new Error(`tool ${name} not registered`)
  return found
}

function projectDir(ini: string): string {
  const dir = mkdtempSync(join(tmpdir(), 'brokkr-project-'))
  writeFileSync(join(dir, 'platformio.ini'), ini, 'utf8')
  return dir
}

function fakePio(body: string): string {
  const dir = mkdtempSync(join(tmpdir(), 'brokkr-pio-'))
  const path = join(dir, 'pio')
  writeFileSync(path, `#!/bin/sh\n${body}\n`, 'utf8')
  chmodSync(path, 0o755)
  return path
}

const SUCCESS_PIO = `
dir="."
prev=""
for arg in "$@"; do
  if [ "$prev" = "-d" ]; then dir="$arg"; fi
  prev="$arg"
done
mkdir -p "$dir/.pio/build/fake"
printf 'fake-firmware' > "$dir/.pio/build/fake/firmware.bin"
exit 0
`

const FAILURE_PIO = `
echo "error: unknown board 'fake'" >&2
exit 1
`

describe('Brokkr tools', () => {
  it('registers the probe and build tools and emits executor results', async () => {
    const { tools, events } = setup()
    expect(tools.map((entry) => entry.name).sort()).toEqual([
      'brokkr_firmware_build',
      'brokkr_generate_firmware',
      'brokkr_platformio_probe',
    ])
    expect(tools.every((entry) => entry.description.length > 0)).toBe(true)

    const probe = tool(tools, 'brokkr_platformio_probe')
    const result = (await probe.execute({}, exec())) as BrokkrResult
    expect(typeof result.passed).toBe('boolean')
    expect(events).toHaveLength(1)
    expect(events[0]).toMatchObject({
      executor: 'brokkr',
      tool: 'brokkr_platformio_probe',
      passed: result.passed,
    })
  })

  it('reports a missing explicit PlatformIO path as PIO_MISSING', async () => {
    const { tools } = setup()
    const probe = tool(tools, 'brokkr_platformio_probe')
    const missing = (await probe.execute(
      { pioPath: join(tmpdir(), 'definitely-not-pio') },
      exec(),
    )) as BrokkrResult
    expect(missing.passed).toBe(false)
    expect(missing.errors[0]?.code).toBe('PIO_MISSING')

    const build = tool(tools, 'brokkr_firmware_build')
    const project = projectDir('[env:fake]\nplatform = native\n')
    const result = (await build.execute(
      { projectDir: project, pioPath: join(tmpdir(), 'definitely-not-pio') },
      exec(),
    )) as BrokkrResult
    expect(result.passed).toBe(false)
    expect(result.errors[0]?.code).toBe('PIO_MISSING')
  })

  it('accepts the real PlatformIO install when present', async () => {
    const { tools } = setup(PIO === undefined ? {} : { platformIoPath: PIO })
    const probe = tool(tools, 'brokkr_platformio_probe')
    const result = (await probe.execute({}, exec())) as BrokkrResult
    if (PIO === undefined) {
      expect(result.passed).toBe(false)
      expect(result.errors[0]?.code).toBe('PIO_MISSING')
      return
    }
    expect(result.passed).toBe(true)
    expect(String(result.details.pioPath)).toBe(PIO)
    expect(String(result.details.pioVersion)).toMatch(/^\d+\.\d+/)
  })

  it('generates a native PlatformIO project and builds it when pio exists', async () => {
    const { tools, events } = setup(PIO === undefined ? {} : { platformIoPath: PIO })
    const generate = tool(tools, 'brokkr_generate_firmware')
    const outputDir = join(mkdtempSync(join(tmpdir(), 'brokkr-fw-gen-')), 'firmware')

    const result = (await generate.execute(
      {
        outputDir,
        firmware: {
          language: 'c',
          target: 'native',
          entry: 'src/main.c',
          mcuRef: 'U1',
          pins: [{ pin: '4', net: 'SDA', function: 'i2c.sda' }],
        },
      },
      exec(),
    )) as BrokkrResult

    expect(result.passed).toBe(true)
    expect(result.tool).toBe('brokkr_generate_firmware')
    expect(result.details).toMatchObject({
      environment: 'native',
      platform: 'native',
      language: 'c',
      languageAdjusted: false,
      entry: 'src/main.c',
      template: 'native-main',
      header: 'include/hermod_board.h',
      pinCount: 1,
      mcuRef: 'U1',
      features: { i2c: true },
    })
    expect(result.details.files).toHaveLength(5)
    expect(existsSync(join(outputDir, 'platformio.ini'))).toBe(true)
    expect(readFileSync(join(outputDir, 'platformio.ini'), 'utf8')).toContain('[env:native]')
    expect(readFileSync(join(outputDir, 'src/main.c'), 'utf8')).toContain('int main')
    expect(readFileSync(join(outputDir, 'src/main.c'), 'utf8')).toContain(
      '#include "hermod_board.h"',
    )
    const header = readFileSync(join(outputDir, 'include/hermod_board.h'), 'utf8')
    expect(header).toContain('#define HERMOD_TARGET "native"')
    expect(header).toContain('#define HERMOD_PIN_COUNT 1')
    expect(header).toContain('#define HERMOD_HAS_I2C 1')
    expect(header).toContain('{"4", "SDA", "i2c.sda"}')
    expect(result.evidence).toEqual(
      expect.arrayContaining([
        { kind: 'template', detail: 'native-main, header include/hermod_board.h' },
        { kind: 'pins', detail: '1 pin(s) for U1' },
      ]),
    )
    expect(JSON.parse(readFileSync(join(outputDir, 'hermod.firmware.json'), 'utf8'))).toMatchObject({
      language: 'c',
      target: 'native',
      entry: 'src/main.c',
      mcuRef: 'U1',
      pins: [{ pin: '4', net: 'SDA', function: 'i2c.sda' }],
    })
    expect(events.at(-1)).toMatchObject({ tool: 'brokkr_generate_firmware', passed: true })

    if (PIO === undefined) return
    const build = tool(tools, 'brokkr_firmware_build')
    const built = (await build.execute(
      { projectDir: outputDir, environment: 'native', pioPath: PIO, timeoutSeconds: 300 },
      exec(),
    )) as BrokkrResult
    expect(built.passed).toBe(true)
    expect(built.details.exitCode).toBe(0)
  }, 300_000)

  it('renders target-specific firmware templates and headers', async () => {
    const { tools } = setup()
    const generate = tool(tools, 'brokkr_generate_firmware')
    const root = mkdtempSync(join(tmpdir(), 'brokkr-fw-tpl-'))
    const pins = [
      { pin: '1', net: '+3V3', function: 'power.vdd' },
      { pin: '2', net: 'GND', function: 'power.gnd' },
      { pin: '3', net: 'SDA', function: 'i2c.sda' },
    ]

    const espidf = (await generate.execute(
      {
        outputDir: join(root, 'esp'),
        firmware: { language: 'c', target: 'esp32s3', entry: 'src/main.c', mcuRef: 'U2', pins },
      },
      exec(),
    )) as BrokkrResult
    expect(espidf.passed).toBe(true)
    expect(espidf.details).toMatchObject({ template: 'espidf-main', framework: 'espidf' })
    const espSource = readFileSync(join(root, 'esp/src/main.c'), 'utf8')
    expect(espSource).toContain('void app_main(void)')
    expect(espSource).toContain('#include "freertos/task.h"')
    expect(espSource).toContain('#include "hermod_board.h"')
    expect(espSource).toContain('vTaskDelay')

    const arduino = (await generate.execute(
      {
        outputDir: join(root, 'pico'),
        firmware: { language: 'c', target: 'rp2040', entry: 'src/main.c', mcuRef: 'U2', pins },
      },
      exec(),
    )) as BrokkrResult
    expect(arduino.passed).toBe(true)
    expect(arduino.details).toMatchObject({
      template: 'arduino-main',
      language: 'cpp',
      languageAdjusted: true,
      entry: 'src/main.cpp',
    })
    const picoSource = readFileSync(join(root, 'pico/src/main.cpp'), 'utf8')
    expect(picoSource).toContain('#include <Arduino.h>')
    expect(picoSource).toContain('#if HERMOD_HAS_I2C')
    expect(picoSource).toContain('Wire.begin();')
    expect(picoSource).toContain('hermod_print_pins')
    const picoHeader = readFileSync(join(root, 'pico/include/hermod_board.h'), 'utf8')
    expect(picoHeader).toContain('#define HERMOD_TARGET "rp2040"')
    expect(picoHeader).toContain('#define HERMOD_PIN_COUNT 3')
    expect(picoHeader).toContain('#define HERMOD_HAS_I2C 1')

    const bare = (await generate.execute(
      {
        outputDir: join(root, 'bare'),
        firmware: {
          language: 'c',
          target: 'rp2040',
          entry: 'src/main.cpp',
          pins: [{ pin: '1', net: '+3V3', function: 'power.vdd' }],
        },
      },
      exec(),
    )) as BrokkrResult
    expect(bare.passed).toBe(true)
    expect(bare.details).toMatchObject({ features: { i2c: false }, pinCount: 1 })
    const bareHeader = readFileSync(join(root, 'bare/include/hermod_board.h'), 'utf8')
    expect(bareHeader).toContain('#define HERMOD_HAS_I2C 0')

    const pinless = (await generate.execute(
      {
        outputDir: join(root, 'native'),
        firmware: { language: 'c', target: 'native', entry: 'src/main.c' },
      },
      exec(),
    )) as BrokkrResult
    expect(pinless.passed).toBe(true)
    expect(pinless.details).toMatchObject({
      pinCount: 0,
      features: { i2c: false },
      mcuRef: null,
    })
    const pinlessHeader = readFileSync(join(root, 'native/include/hermod_board.h'), 'utf8')
    expect(pinlessHeader).toContain('#define HERMOD_PIN_COUNT 0')
    expect(pinlessHeader).toContain('No pin contract declared')
  })

  it('exposes USB feature flags and pins in generated headers and templates', async () => {
    const { tools } = setup()
    const generate = tool(tools, 'brokkr_generate_firmware')
    const root = mkdtempSync(join(tmpdir(), 'brokkr-fw-usb-'))
    const result = (await generate.execute(
      {
        outputDir: join(root, 'usb'),
        firmware: {
          language: 'c',
          target: 'native',
          entry: 'src/main.c',
          mcuRef: 'U2',
          pins: [
            { pin: '1', net: '+3V3', function: 'power.vdd' },
            { pin: '5', net: 'USB_DM', function: 'usb.dm' },
            { pin: '6', net: 'USB_DP', function: 'usb.dp' },
          ],
          usb: { class: 'cdc', productName: 'USB Temperature Sensor' },
        },
      },
      exec(),
    )) as BrokkrResult
    expect(result.passed).toBe(true)
    expect(result.details).toMatchObject({
      features: { i2c: false, usb: true, usbClass: 'cdc' },
      pinCount: 3,
      files: expect.arrayContaining([
        expect.objectContaining({ name: 'include/hermod_usb_descriptor.h' }),
      ]),
      descriptorHeader: 'include/hermod_usb_descriptor.h',
      usbDescriptor: { kind: 'cdc', baud: 115200, dataBits: 8, parity: 'N', stopBits: 1 },
      usb: { class: 'cdc', productName: 'USB Temperature Sensor' },
    })
    const header = readFileSync(join(root, 'usb/include/hermod_board.h'), 'utf8')
    expect(header).toContain('#define HERMOD_HAS_USB 1')
    expect(header).toContain('#define HERMOD_HAS_I2C 0')
    expect(header).toContain('#define HERMOD_USB_CLASS "cdc"')
    expect(header).toContain('#define HERMOD_USB_PRODUCT "USB Temperature Sensor"')
    expect(header).toContain('#define HERMOD_FRAME_PROTOCOL "hermod-frame@1"')
    expect(header).toContain('} hermod_usb_config_t;')
    expect(header).toContain('HERMOD_USB_CLASS,')
    expect(header).toContain('{"5", "USB_DM", "usb.dm"}')
    const source = readFileSync(join(root, 'usb/src/main.c'), 'utf8')
    expect(source).toContain('usb=%d')
    expect(source).toContain('HERMOD_HAS_USB')
    expect(source).toContain('usb_class=%s product=%s')
    const manifest = JSON.parse(readFileSync(join(root, 'usb/hermod.firmware.json'), 'utf8'))
    expect(manifest.usb).toEqual({ class: 'cdc', productName: 'USB Temperature Sensor' })
    expect(result.evidence.some((item) => item.kind === 'usb')).toBe(true)
    expect(result.evidence).toEqual(
      expect.arrayContaining([
        {
          kind: 'usb_descriptor',
          detail: 'cdc 115200 8N1 (include/hermod_usb_descriptor.h)',
        },
      ]),
    )
    const descriptor = readFileSync(join(root, 'usb/include/hermod_usb_descriptor.h'), 'utf8')
    expect(descriptor).toContain('#define HERMOD_USB_DESCRIPTOR_KIND "cdc"')
    expect(descriptor).toContain('#define HERMOD_USB_CDC_BAUD 115200u')
    expect(descriptor).toContain('HERMOD_USB_CDC = {')
    expect(readFileSync(join(root, 'usb/src/main.c'), 'utf8')).toContain(
      'usb_descriptor kind=%s baud=%u',
    )
  })

  it('generates a vendor-defined HID report descriptor for HID devices', async () => {
    const { tools } = setup()
    const generate = tool(tools, 'brokkr_generate_firmware')
    const root = mkdtempSync(join(tmpdir(), 'brokkr-fw-hid-'))
    const result = (await generate.execute(
      {
        outputDir: join(root, 'hid'),
        firmware: {
          language: 'c',
          target: 'native',
          entry: 'src/main.c',
          pins: [
            { pin: '5', net: 'USB_DM', function: 'usb.dm' },
            { pin: '6', net: 'USB_DP', function: 'usb.dp' },
          ],
          usb: { class: 'hid', productName: 'USB HID Sensor' },
        },
      },
      exec(),
    )) as BrokkrResult
    expect(result.passed).toBe(true)
    expect(result.details).toMatchObject({
      usbDescriptor: { kind: 'hid', reportBytes: 64, descriptorLength: 33 },
      features: { usbClass: 'hid' },
    })
    const descriptor = readFileSync(join(root, 'hid/include/hermod_usb_descriptor.h'), 'utf8')
    expect(descriptor).toContain('#define HERMOD_USB_DESCRIPTOR_KIND "hid"')
    expect(descriptor).toContain('#define HERMOD_HID_REPORT_BYTES 64u')
    expect(descriptor).toContain('#define HERMOD_HID_REPORT_DESCRIPTOR_LENGTH 33u')
    expect(descriptor).toContain('0x06, 0x00, 0xFF, 0x09,')
    expect(descriptor).toContain('0x95, 0x40,')
    expect(descriptor).toContain('0xC0,')
    const source = readFileSync(join(root, 'hid/src/main.c'), 'utf8')
    expect(source).toContain('#include "hermod_usb_descriptor.h"')
    expect(source).toContain('usb_descriptor kind=%s report_bytes=%u descriptor_length=%u')
    expect(result.evidence).toEqual(
      expect.arrayContaining([
        {
          kind: 'usb_descriptor',
          detail: 'hid 64 B report (include/hermod_usb_descriptor.h)',
        },
      ]),
    )
  })

  it('rejects an invalid USB descriptor class', async () => {
    const { tools } = setup()
    const generate = tool(tools, 'brokkr_generate_firmware')
    const root = mkdtempSync(join(tmpdir(), 'brokkr-fw-usb-bad-'))
    await expect(
      generate.execute(
        {
          outputDir: join(root, 'bad'),
          firmware: {
            language: 'c',
            target: 'native',
            entry: 'src/main.c',
            usb: { class: 'audio' },
          },
        },
        exec(),
      ),
    ).rejects.toThrow(/must be one of \["cdc","hid"\]/)
  })

  it('writes the I2C device table and deterministic sensor scaffold', async () => {
    const { tools } = setup()
    const generate = tool(tools, 'brokkr_generate_firmware')
    const root = mkdtempSync(join(tmpdir(), 'brokkr-fw-i2c-'))
    const result = (await generate.execute(
      {
        outputDir: join(root, 'i2c'),
        firmware: {
          language: 'c',
          target: 'native',
          entry: 'src/main.c',
          pins: [
            { pin: '3', net: 'SDA', function: 'i2c.sda' },
            { pin: '4', net: 'SCL', function: 'i2c.scl' },
          ],
          i2cDevices: [
            { blockId: 'sensor-temperature', kind: 'temperature', address: 0x48 },
            { blockId: 'sensor-humidity', kind: 'humidity', address: 0x40 },
          ],
        },
      },
      exec(),
    )) as BrokkrResult
    expect(result.passed).toBe(true)
    expect(result.details).toMatchObject({
      features: { i2c: true, i2cDeviceCount: 2 },
      frameProtocol: 'hermod-frame@1',
      i2cDevices: [
        { blockId: 'sensor-temperature', kind: 'temperature', address: 0x48 },
        { blockId: 'sensor-humidity', kind: 'humidity', address: 0x40 },
      ],
    })
    const header = readFileSync(join(root, 'i2c/include/hermod_board.h'), 'utf8')
    expect(header).toContain('#define HERMOD_I2C_DEVICE_COUNT 2')
    expect(header).toContain('{"sensor-temperature", "temperature", 0x48u}')
    expect(header).toContain('hermod_i2c_device_t;')
    const source = readFileSync(join(root, 'i2c/src/main.c'), 'utf8')
    expect(source).toContain('i2c device %s kind=%s addr=0x%02X')
    expect(source).toContain('HERMOD_FRAME v1 seq=%u usb=%s product=')
    expect(source).toContain('hermod_print_frame')
    expect(source).toContain('hermod_demo_value')
    const manifest = JSON.parse(readFileSync(join(root, 'i2c/hermod.firmware.json'), 'utf8'))
    expect(manifest.i2cDevices).toHaveLength(2)
    expect(result.evidence.some((item) => item.kind === 'i2c')).toBe(true)

    const bad = (await generate.execute(
      {
        outputDir: join(root, 'bad'),
        firmware: {
          language: 'c',
          target: 'native',
          entry: 'src/main.c',
          i2cDevices: [
            { blockId: 'a', kind: 'temperature', address: 0x48 },
            { blockId: 'b', kind: 'humidity', address: 0x48 },
          ],
        },
      },
      exec(),
    )) as BrokkrResult
    expect(bad.passed).toBe(false)
    expect(bad.errors[0]?.code).toBe('INVALID_FIRMWARE_SPEC')
  })

  it('reports unsupported firmware targets and languages', async () => {
    const { tools } = setup()
    const generate = tool(tools, 'brokkr_generate_firmware')
    const outputDir = join(mkdtempSync(join(tmpdir(), 'brokkr-fw-bad-')), 'firmware')

    const target = (await generate.execute(
      { outputDir, firmware: { language: 'c', target: 'quantum', entry: 'src/main.c' } },
      exec(),
    )) as BrokkrResult
    expect(target.errors[0]?.code).toBe('FIRMWARE_TARGET_UNSUPPORTED')

    const language = (await generate.execute(
      { outputDir, firmware: { language: 'rust', target: 'native', entry: 'src/main.rs' } },
      exec(),
    )) as BrokkrResult
    expect(language.errors[0]?.code).toBe('FIRMWARE_LANGUAGE_UNSUPPORTED')

    const relative = (await generate.execute(
      { outputDir: 'relative/firmware', firmware: { language: 'c', target: 'native', entry: 'src/main.c' } },
      exec(),
    )) as BrokkrResult
    expect(relative.errors[0]?.code).toBe('INVALID_FIRMWARE_SPEC')
  })

  it('validates build input before touching PlatformIO', async () => {
    const { tools } = setup()
    const build = tool(tools, 'brokkr_firmware_build')

    const empty = (await build.execute({ projectDir: '' }, exec())) as BrokkrResult
    expect(empty.errors[0]?.code).toBe('INVALID_BUILD_INPUT')

    const missing = (await build.execute(
      { projectDir: join(tmpdir(), 'brokkr-no-such-project') },
      exec(),
    )) as BrokkrResult
    expect(missing.errors[0]?.code).toBe('PROJECT_NOT_FOUND')

    const noConfig = mkdtempSync(join(tmpdir(), 'brokkr-empty-'))
    const config = (await build.execute({ projectDir: noConfig }, exec())) as BrokkrResult
    expect(config.errors[0]?.code).toBe('CONFIG_MISSING')

    const project = projectDir('[env:fake]\nplatform = native\n')
    const unknownEnv = (await build.execute(
      { projectDir: project, environment: 'other' },
      exec(),
    )) as BrokkrResult
    expect(unknownEnv.errors[0]?.code).toBe('ENVIRONMENT_NOT_FOUND')

    const invalidEnv = (await build.execute(
      { projectDir: project, environment: '../escape' },
      exec(),
    )) as BrokkrResult
    expect(invalidEnv.errors[0]?.code).toBe('INVALID_BUILD_INPUT')

    const invalidTimeout = (await build.execute(
      { projectDir: project, timeoutSeconds: 0 },
      exec(),
    )) as BrokkrResult
    expect(invalidTimeout.errors[0]?.code).toBe('INVALID_BUILD_INPUT')
  })

  itPosix('builds through pio and reports artifact bytes', async () => {
    const { tools, events } = setup()
    const project = projectDir('[env:fake]\nplatform = native\n')
    const build = tool(tools, 'brokkr_firmware_build')

    const result = (await build.execute(
      { projectDir: project, environment: 'fake', clean: false, pioPath: fakePio(SUCCESS_PIO) },
      exec(),
    )) as BrokkrResult

    expect(result.passed).toBe(true)
    expect(result.details.exitCode).toBe(0)
    const artifacts = result.details.artifacts as { name: string; bytes: number }[]
    expect(artifacts).toEqual([
      expect.objectContaining({ environment: 'fake', name: 'firmware.bin', bytes: 13 }),
    ])
    expect(events.at(-1)).toMatchObject({
      executor: 'brokkr',
      tool: 'brokkr_firmware_build',
      passed: true,
    })
  })

  itPosix('surfaces PlatformIO error lines as FIRMWARE_BUILD_FAILED', async () => {
    const { tools } = setup()
    const project = projectDir('[env:fake]\nplatform = native\n')
    const build = tool(tools, 'brokkr_firmware_build')

    const result = (await build.execute(
      { projectDir: project, environment: 'fake', pioPath: fakePio(FAILURE_PIO) },
      exec(),
    )) as BrokkrResult

    expect(result.passed).toBe(false)
    expect(result.details.exitCode).toBe(1)
    expect(result.errors[0]).toMatchObject({
      code: 'FIRMWARE_BUILD_FAILED',
      message: "error: unknown board 'fake'",
    })
  })

  itPosix('runs clean before the build when requested', async () => {
    const { tools } = setup()
    const project = projectDir('[env:fake]\nplatform = native\n')
    const log = join(mkdtempSync(join(tmpdir(), 'brokkr-log-')), 'args.txt')
    const pio = fakePio(`
echo "$@" >> "${log}"
${SUCCESS_PIO}
`)
    const build = tool(tools, 'brokkr_firmware_build')

    const result = (await build.execute(
      { projectDir: project, environment: 'fake', clean: true, pioPath: pio },
      exec(),
    )) as BrokkrResult

    expect(result.passed).toBe(true)
    expect(result.details.cleanResult).toMatchObject({ exitCode: 0 })
    const calls = readFileSync(log, 'utf8')
      .trim()
      .split('\n')
      .filter((line) => line.includes('run'))
    expect(calls).toHaveLength(2)
    expect(calls[0]).toContain('-t clean')
    expect(calls[1]).not.toContain('-t clean')
  })
})

describe('Brokkr config', () => {
  it('defaults to a build-sized timeout and byte cap', async () => {
    const { Config } = await import('../src/config.js')
    const resolved = Config({} as never) as Config
    expect(resolved.timeoutMs).toBe(600_000)
    expect(resolved.maxOutputBytes).toBe(4_194_304)
    expect(resolved.platformIoPath).toBe(process.env.PLATFORMIO_PATH ?? '')
  })
})
