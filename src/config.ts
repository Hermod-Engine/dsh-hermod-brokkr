import { fileURLToPath } from 'node:url'
import Schema from '@deepseek-ai/schemastery'

export interface Config {
  /** Python interpreter used for every executor script. */
  pythonPath: string
  /** Directory containing the Python scripts. Defaults to this package's `scripts/`. */
  scriptsDir: string
  /** Hard deadline for one script invocation. Builds are slower than checks. */
  timeoutMs: number
  /** Maximum captured stdout bytes before the child is killed. */
  maxOutputBytes: number
  /** PlatformIO executable; empty means the script auto-detects it. */
  platformIoPath: string
}

const DEFAULT_SCRIPTS_DIR = fileURLToPath(new URL('../scripts', import.meta.url))

/**
 * Windows installs expose `python` (or the launcher), while macOS/Linux
 * convention is `python3`. `HERMOD_PYTHON` always wins so a venv can be
 * pinned without editing plugin config.
 */
export const defaultPythonPath = (): string =>
  process.env.HERMOD_PYTHON ?? (process.platform === 'win32' ? 'python' : 'python3')

/** `PLATFORMIO_PATH` seeds the default so installs can pin a pio binary. */
export const defaultPlatformIoPath = (): string => process.env.PLATFORMIO_PATH ?? ''

export const Config: Schema<Config> = Schema.object({
  pythonPath: Schema.string().default(defaultPythonPath()),
  scriptsDir: Schema.string().default(DEFAULT_SCRIPTS_DIR),
  timeoutMs: Schema.number().default(600_000),
  maxOutputBytes: Schema.number().default(4_194_304),
  platformIoPath: Schema.string().default(defaultPlatformIoPath()),
})
