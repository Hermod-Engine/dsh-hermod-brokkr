#!/usr/bin/env python3
"""Build one PlatformIO project and return structured firmware evidence.

Input (stdin JSON):
{
  "projectDir": "/path/to/project",     // required, must contain platformio.ini
  "environment": "esp32dev",            // optional, must exist in platformio.ini
  "clean": false,                       // optional, run `pio run -t clean` first
  "timeoutSeconds": 600,                // optional, per PlatformIO invocation
  "pioPath": "/path/to/pio"             // optional, authoritative when set
}

The script builds an argv list from validated fields (never a shell string),
runs PlatformIO with telemetry/progress disabled, and inspects `.pio/build/<env>`
for firmware artifacts. All failures are returned as structured error codes.
"""

import json
import os
import re
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from platformio_toolchain import find_pio, pio_version  # noqa: E402

SCHEMA_VERSION = "brokkr.evidence.v1"
TOOL = "brokkr_firmware_build"
LIBRARY_VERSION = "hermod-brokkr-platformio@0.1.0"
DEFAULT_TIMEOUT_SECONDS = 600
MAX_TIMEOUT_SECONDS = 1800
MAX_OUTPUT_LINES = 60
MAX_ERROR_LINES = 5
ENV_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")
ARTIFACT_NAMES = (
    "firmware.bin",
    "firmware.elf",
    "firmware.hex",
    "program",
    "program.elf",
)


def emit(passed, evidence, errors, details):
    print(
        json.dumps(
            {
                "schema_version": SCHEMA_VERSION,
                "passed": passed,
                "tool": TOOL,
                "library_version": LIBRARY_VERSION,
                "evidence": evidence,
                "errors": errors,
                "details": details,
            },
            ensure_ascii=False,
        )
    )


def fail(code, message, details=None):
    emit(
        False,
        [{"kind": "input", "detail": message}],
        [{"code": code, "message": message}],
        details or {},
    )


def parse_environments(text):
    """Extract `[env:name]` section names deterministically (no pio run needed)."""
    environments = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("[env:"):
            continue
        name = stripped[len("[env:") :].rstrip("]").strip()
        if ENV_NAME.match(name):
            environments.append(name)
    return environments


def kill_tree(process):
    """Kill PlatformIO and its compiler children on timeout."""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                capture_output=True,
                check=False,
            )
        else:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    except (OSError, ProcessLookupError):
        try:
            process.kill()
        except OSError:
            pass


def run_pio(pio, args, timeout_seconds, environment):
    started = time.monotonic()
    popen_kwargs = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "env": environment,
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    else:
        popen_kwargs["start_new_session"] = True

    try:
        process = subprocess.Popen([pio] + args, **popen_kwargs)
    except OSError as exc:
        return None, "", str(exc), False, 0

    timed_out = False
    try:
        stdout, stderr = process.communicate(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        timed_out = True
        kill_tree(process)
        stdout, stderr = process.communicate()
    duration_ms = int((time.monotonic() - started) * 1000)
    return process.returncode, stdout or "", stderr or "", timed_out, duration_ms


def output_tail(stdout, stderr):
    lines = []
    for block in (stdout, stderr):
        lines.extend(block.splitlines())
    cleaned = [line.rstrip() for line in lines if line.strip()]
    return cleaned[-MAX_OUTPUT_LINES:]


def error_lines(stdout, stderr):
    found = []
    for block in (stdout, stderr):
        for line in block.splitlines():
            if "error:" in line.lower():
                found.append(line.strip())
                if len(found) >= MAX_ERROR_LINES:
                    return found
    return found


def scan_artifacts(project_dir, environments):
    artifacts = []
    for env_name in environments:
        build_dir = os.path.join(project_dir, ".pio", "build", env_name)
        for name in ARTIFACT_NAMES:
            path = os.path.join(build_dir, name)
            if os.path.isfile(path):
                artifacts.append(
                    {
                        "environment": env_name,
                        "name": name,
                        "path": os.path.abspath(path),
                        "bytes": os.path.getsize(path),
                    }
                )
    return artifacts


def main():
    raw = sys.stdin.read().strip() or "{}"
    try:
        request = json.loads(raw)
    except json.JSONDecodeError as exc:
        fail("INVALID_BUILD_INPUT", f"stdin was not valid JSON: {exc}")
        return 2

    if not isinstance(request, dict):
        fail("INVALID_BUILD_INPUT", "request must be a JSON object.")
        return 2

    project_dir = request.get("projectDir")
    if not isinstance(project_dir, str) or not project_dir.strip():
        fail("INVALID_BUILD_INPUT", "projectDir must be a non-empty string.")
        return 0
    project_dir = os.path.abspath(os.path.expanduser(project_dir))

    if not os.path.isdir(project_dir):
        fail("PROJECT_NOT_FOUND", f"Project directory does not exist: {project_dir}")
        return 0

    config_path = os.path.join(project_dir, "platformio.ini")
    if not os.path.isfile(config_path):
        fail(
            "CONFIG_MISSING",
            f"platformio.ini was not found in {project_dir}.",
        )
        return 0

    try:
        with open(config_path, "r", encoding="utf-8", errors="replace") as handle:
            config_text = handle.read()
    except OSError as exc:
        fail("CONFIG_MISSING", f"platformio.ini could not be read: {exc}")
        return 0

    configured = parse_environments(config_text)
    environment = request.get("environment")
    if environment is not None and not isinstance(environment, str):
        fail("INVALID_BUILD_INPUT", "environment must be a string.")
        return 0
    if isinstance(environment, str) and not ENV_NAME.match(environment):
        fail("INVALID_BUILD_INPUT", f"environment is not a valid env name: {environment!r}")
        return 0
    if isinstance(environment, str) and environment not in configured:
        fail(
            "ENVIRONMENT_NOT_FOUND",
            f"Environment {environment} is not declared in platformio.ini "
            f"(declared: {', '.join(configured) or 'none'}).",
        )
        return 0
    if environment is None and not configured:
        # PlatformIO can still build a single implicit env, but we cannot infer it.
        fail(
            "CONFIG_MISSING",
            "platformio.ini declares no [env:*] sections; add one or pass environment.",
        )
        return 0

    clean = request.get("clean", False)
    if not isinstance(clean, bool):
        fail("INVALID_BUILD_INPUT", "clean must be a boolean.")
        return 0

    timeout_seconds = request.get("timeoutSeconds", DEFAULT_TIMEOUT_SECONDS)
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)):
        fail("INVALID_BUILD_INPUT", "timeoutSeconds must be a number.")
        return 0
    timeout_seconds = float(timeout_seconds)
    if timeout_seconds <= 0 or timeout_seconds > MAX_TIMEOUT_SECONDS:
        fail(
            "INVALID_BUILD_INPUT",
            f"timeoutSeconds must be in (0, {MAX_TIMEOUT_SECONDS}].",
        )
        return 0

    pio_explicit = request.get("pioPath")
    if pio_explicit is not None and not isinstance(pio_explicit, str):
        fail("INVALID_BUILD_INPUT", "pioPath must be a string.")
        return 0

    pio = find_pio(pio_explicit)
    if pio is None:
        fail(
            "PIO_MISSING",
            "PlatformIO Core (pio) was not found. Install it with "
            "`python -m pip install platformio` or set platformIoPath/PLATFORMIO_PATH.",
            {"projectDir": project_dir},
        )
        return 0

    version = pio_version(pio)
    selected = [environment] if isinstance(environment, str) else configured
    base_args = ["run", "-d", project_dir, "-e", selected[0]]
    child_env = {
        **os.environ,
        "PLATFORMIO_DISABLE_PROGRESSBAR": "1",
        "PLATFORMIO_SETTING_ENABLE_TELEMETRY": "false",
    }

    details = {
        "projectDir": project_dir,
        "configPath": config_path,
        "configuredEnvironments": configured,
        "environment": selected[0],
        "clean": clean,
        "pioPath": pio,
        "pioVersion": version,
        "timeoutSeconds": timeout_seconds,
        "artifacts": [],
        "outputTail": [],
    }
    evidence = [
        {
            "kind": "platformio",
            "detail": f"{pio} ({version or 'version unknown'})",
        }
    ]
    errors = []

    if clean:
        code, stdout, stderr, timed_out, duration_ms = run_pio(
            pio,
            base_args + ["-t", "clean"],
            timeout_seconds,
            child_env,
        )
        details["cleanResult"] = {
            "exitCode": code,
            "timedOut": timed_out,
            "durationMs": duration_ms,
        }
        evidence.append(
            {
                "kind": "clean",
                "detail": f"`pio run -t clean` exited {code} in {duration_ms} ms.",
            }
        )
        if timed_out:
            errors.append(
                {
                    "code": "BUILD_TIMEOUT",
                    "message": f"PlatformIO clean exceeded {timeout_seconds:g} s.",
                }
            )
        elif code != 0:
            first = error_lines(stdout, stderr)
            errors.append(
                {
                    "code": "FIRMWARE_BUILD_FAILED",
                    "message": first[0]
                    if first
                    else f"PlatformIO clean exited with code {code}.",
                }
            )
        details["outputTail"] = output_tail(stdout, stderr)
        if errors:
            emit(False, evidence, errors, details)
            return 0

    code, stdout, stderr, timed_out, duration_ms = run_pio(
        pio,
        base_args,
        timeout_seconds,
        child_env,
    )
    details["exitCode"] = code
    details["timedOut"] = timed_out
    details["durationMs"] = duration_ms
    details["outputTail"] = output_tail(stdout, stderr)

    if timed_out:
        errors.append(
            {
                "code": "BUILD_TIMEOUT",
                "message": f"`pio run` exceeded {timeout_seconds:g} s and was killed.",
            }
        )
    elif code != 0:
        first = error_lines(stdout, stderr)
        errors.append(
            {
                "code": "FIRMWARE_BUILD_FAILED",
                "message": first[0]
                if first
                else f"`pio run` exited with code {code}; see details.outputTail.",
            }
        )
        for line in first[1:]:
            errors.append({"code": "FIRMWARE_BUILD_FAILED", "message": line})

    artifacts = scan_artifacts(project_dir, selected)
    details["artifacts"] = artifacts

    if not errors:
        evidence.append(
            {
                "kind": "build",
                "detail": (
                    f"`pio run -e {selected[0]}` exited 0 in {duration_ms} ms."
                ),
            }
        )
        if artifacts:
            for artifact in artifacts:
                evidence.append(
                    {
                        "kind": "artifact",
                        "detail": (
                            f"{artifact['name']} ({artifact['bytes']} bytes) at "
                            f"{artifact['path']}"
                        ),
                    }
                )
        else:
            evidence.append(
                {
                    "kind": "artifact",
                    "detail": (
                        "Build succeeded but no known firmware artifact was found "
                        "under .pio/build/<env> (custom targets may not produce one)."
                    ),
                }
            )

    emit(not errors, evidence, errors, details)
    return 0


if __name__ == "__main__":
    sys.exit(main())
