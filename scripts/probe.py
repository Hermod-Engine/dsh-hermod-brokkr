#!/usr/bin/env python3
"""Probe the local PlatformIO toolchain.

Input (stdin JSON, optional): ``{"pioPath": "/path/to/pio"}``
Output: one JSON evidence envelope on stdout. A missing PlatformIO install is
reported as structured ``PIO_MISSING``, never a crash.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from platformio_toolchain import find_pio, pio_version  # noqa: E402

SCHEMA_VERSION = "brokkr.evidence.v1"
TOOL = "brokkr_platformio_probe"
LIBRARY_VERSION = "hermod-brokkr-platformio@0.1.0"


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


def main():
    raw = sys.stdin.read().strip() or "{}"
    try:
        request = json.loads(raw)
    except json.JSONDecodeError as exc:
        emit(
            False,
            [{"kind": "input", "detail": "stdin was not valid JSON."}],
            [{"code": "INVALID_PROBE_INPUT", "message": str(exc)}],
            {},
        )
        return 2

    if not isinstance(request, dict):
        emit(
            False,
            [{"kind": "input", "detail": "request must be a JSON object."}],
            [{"code": "INVALID_PROBE_INPUT", "message": "request must be a JSON object."}],
            {},
        )
        return 2

    explicit = request.get("pioPath")
    if explicit is not None and not isinstance(explicit, str):
        emit(
            False,
            [{"kind": "input", "detail": "pioPath must be a string."}],
            [{"code": "INVALID_PROBE_INPUT", "message": "pioPath must be a string."}],
            {},
        )
        return 0

    pio = find_pio(explicit)
    version = pio_version(pio) if pio else None
    details = {
        "pioPath": pio,
        "pioVersion": version,
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "executable": sys.executable,
    }

    if pio is None:
        emit(
            False,
            [{"kind": "probe", "detail": f"Python {sys.version.split()[0]} on {sys.platform}."}],
            [
                {
                    "code": "PIO_MISSING",
                    "message": (
                        "PlatformIO Core (pio) was not found. Install it with "
                        "`python -m pip install platformio` or set platformIoPath/PLATFORMIO_PATH."
                    ),
                }
            ],
            details,
        )
        return 0

    emit(
        True,
        [
            {"kind": "platformio", "detail": f"{pio} ({version or 'version unknown'})"},
            {"kind": "python", "detail": f"{sys.version.split()[0]} on {sys.platform}"},
        ],
        [],
        details,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
