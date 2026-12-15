/**
 * Structurally shared firmware-executor service.
 *
 * Tools and (later) Heimdall both call this service, so every invocation
 * publishes `hermod/executor-result` for Kvasir.
 */

import { parseBrokkrResult, runnerFailureResult, type BrokkrResult } from './evidence.js'
import type { PythonRunner } from './python-runner.js'

/** Service key Heimdall resolves with `ctx.get('hermodFirmware')`. */
export const BROKKR_SERVICE = 'hermodFirmware'

export interface PlatformIoProbeRequest {
  pioPath?: string
}

export interface FirmwareBuildRequest {
  projectDir: string
  environment?: string
  clean?: boolean
  timeoutSeconds?: number
  pioPath?: string
}

/** Generate a deterministic PlatformIO project from a design spec. */
export interface FirmwareGenerateRequest {
  outputDir: string
  firmware: {
    language: string
    target: string
    entry: string
    mcuRef?: string
    pins?: { pin: string; net: string; function?: string }[]
    usb?: { class: string; productName?: string }
    i2cDevices?: { blockId: string; kind: string; address: number }[]
  }
  environment?: string
}

export interface BrokkrServiceOptions {
  /** Plugin-config default; empty string means auto-detect in the script. */
  platformIoPath?: string
  onResult?: (result: BrokkrResult) => void
}

function present(value: string | undefined): string | undefined {
  if (value === undefined) return undefined
  const trimmed = value.trim()
  return trimmed.length === 0 ? undefined : trimmed
}

export class BrokkrService {
  readonly #runner: PythonRunner
  readonly #platformIoPath: string | undefined
  readonly #onResult: ((result: BrokkrResult) => void) | undefined

  constructor(runner: PythonRunner, options: BrokkrServiceOptions = {}) {
    this.#runner = runner
    this.#platformIoPath = present(options.platformIoPath)
    this.#onResult = options.onResult
  }

  #resolvePio(requested: string | undefined): string | undefined {
    return present(requested) ?? this.#platformIoPath
  }

  async #run(
    tool: string,
    script: string,
    input: unknown,
    signal: AbortSignal,
  ): Promise<BrokkrResult> {
    const result = await this.#runner.run(script, input, signal)
    if (!result.ok) {
      if (result.code === 'ABORTED') signal.throwIfAborted()
      const failure = runnerFailureResult(
        tool,
        result.code,
        result.message,
        result.stderr.length > 0 ? result.stderr : undefined,
      )
      this.#onResult?.(failure)
      return failure
    }
    const parsed = parseBrokkrResult(result.value)
    this.#onResult?.(parsed)
    return parsed
  }

  async probe(
    request: PlatformIoProbeRequest,
    signal: AbortSignal,
  ): Promise<BrokkrResult> {
    const pioPath = this.#resolvePio(request.pioPath)
    return await this.#run(
      'brokkr_platformio_probe',
      'probe.py',
      pioPath === undefined ? {} : { pioPath },
      signal,
    )
  }

  async generateFirmware(
    request: FirmwareGenerateRequest,
    signal: AbortSignal,
  ): Promise<BrokkrResult> {
    return await this.#run(
      'brokkr_generate_firmware',
      'generate_firmware.py',
      {
        outputDir: request.outputDir,
        firmware: request.firmware,
        ...(request.environment === undefined
          ? {}
          : { environment: request.environment }),
      },
      signal,
    )
  }

  async buildFirmware(
    request: FirmwareBuildRequest,
    signal: AbortSignal,
  ): Promise<BrokkrResult> {
    const pioPath = this.#resolvePio(request.pioPath)
    return await this.#run(
      'brokkr_firmware_build',
      'build_firmware.py',
      {
        projectDir: request.projectDir,
        ...(request.environment === undefined
          ? {}
          : { environment: request.environment }),
        ...(request.clean === undefined ? {} : { clean: request.clean }),
        ...(request.timeoutSeconds === undefined
          ? {}
          : { timeoutSeconds: request.timeoutSeconds }),
        ...(pioPath === undefined ? {} : { pioPath }),
      },
      signal,
    )
  }
}
