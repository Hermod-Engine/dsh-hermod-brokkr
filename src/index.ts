/**
 * Hermod Brokkr: the firmware executor.
 *
 * Node owns plugin lifecycle, argument validation, subprocess I/O, and the
 * evidence envelope. PlatformIO itself runs inside `scripts/*.py` as an
 * isolated child process, and every build result is published for Kvasir.
 */

import type { Context } from '@deepseek-ai/cordis'
import './events.js'
import { Config } from './config.js'
import { PythonRunner } from './python-runner.js'
import { BROKKR_SERVICE, BrokkrService } from './service.js'
import {
  createFirmwareBuildTool,
  createFirmwareGenerateTool,
  createPlatformIoProbeTool,
} from './tools.js'
import type { BrokkrResult } from './evidence.js'

export const name = 'hermod-brokkr'
export const inject = ['tools']

export { Config }

export { PythonRunner } from './python-runner.js'
export { BROKKR_SERVICE, BrokkrService } from './service.js'
export type {
  BrokkrServiceOptions,
  FirmwareBuildRequest,
  FirmwareGenerateRequest,
  PlatformIoProbeRequest,
} from './service.js'
export type {
  PythonRunnerConfig,
  RunnerFailure,
  RunnerFailureCode,
  RunnerResult,
  RunnerSuccess,
} from './python-runner.js'

export {
  BrokkrContractError,
  isJsonValue,
  parseBrokkrResult,
  runnerFailureResult,
} from './evidence.js'
export type {
  BrokkrError,
  BrokkrEvidenceItem,
  BrokkrResult,
  JsonValue,
} from './evidence.js'

export {
  createFirmwareBuildTool,
  createFirmwareGenerateTool,
  createPlatformIoProbeTool,
} from './tools.js'
export type { BrokkrToolDeps } from './tools.js'
export type { ExecutorResultEvent } from './events.js'

export function apply(ctx: Context, config: Config): void {
  const runner = new PythonRunner(config)
  // Every child spawned by this plugin is killed when the plugin unloads.
  ctx.effect(() => () => runner.dispose())

  const onResult = (result: BrokkrResult): void => {
    ctx.emit('hermod/executor-result', {
      at: new Date().toISOString(),
      executor: 'brokkr',
      tool: result.tool,
      passed: result.passed,
      library_version: result.library_version,
      errors: result.errors,
      evidence: result.evidence,
      details: result.details,
    })
  }

  const service = new BrokkrService(runner, {
    platformIoPath: config.platformIoPath,
    onResult,
  })
  ctx.provide(BROKKR_SERVICE, service)
  const deps = { service }
  ctx.tools.register(createPlatformIoProbeTool(deps))
  ctx.tools.register(createFirmwareGenerateTool(deps))
  ctx.tools.register(createFirmwareBuildTool(deps))

  ctx.logger(name).info(
    'registered 3 Brokkr tools (python=%s, scripts=%s, platformio=%s)',
    config.pythonPath,
    config.scriptsDir,
    config.platformIoPath || 'auto',
  )
}
