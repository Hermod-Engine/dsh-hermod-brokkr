"""Platform-aware discovery of PlatformIO Core.

Resolution order:

  * explicit path (plugin config `platformIoPath`, tool argument)
  * ``PLATFORMIO_PATH`` environment variable
  * this repository's ``.venv`` (local development)
  * ``~/.platformio/penv`` (installed by the PlatformIO installer)
  * PATH and common POSIX install locations

An explicit path is authoritative: if it does not exist the script reports
``PIO_MISSING`` instead of silently using a different PlatformIO install.
No network access is involved.
"""

import os
import shutil
import subprocess
import sys


def _repo_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _candidates():
    root = _repo_root()
    home = os.path.expanduser("~")
    if sys.platform == "win32":
        yield os.path.join(root, ".venv", "Scripts", "pio.exe")
        yield os.path.join(home, ".platformio", "penv", "Scripts", "pio.exe")
        for name in ("pio.exe", "pio.cmd", "pio"):
            found = shutil.which(name)
            if found:
                yield found
    else:
        yield os.path.join(root, ".venv", "bin", "pio")
        yield os.path.join(home, ".platformio", "penv", "bin", "pio")
        yield os.path.join(home, ".local", "bin", "pio")
        yield "/usr/local/bin/pio"
        yield "/opt/homebrew/bin/pio"
        found = shutil.which("pio")
        if found:
            yield found


def _looks_executable(path):
    return (
        isinstance(path, str)
        and path.strip() != ""
        and os.path.isfile(path)
        and os.access(path, os.X_OK)
    )


def find_pio(explicit=None):
    """Return an absolute PlatformIO path, or None when it cannot be found."""
    if isinstance(explicit, str) and explicit.strip():
        if _looks_executable(explicit):
            return os.path.abspath(explicit)
        resolved = shutil.which(explicit)
        return os.path.abspath(resolved) if resolved else None

    env_path = os.environ.get("PLATFORMIO_PATH")
    if isinstance(env_path, str) and env_path.strip():
        if _looks_executable(env_path):
            return os.path.abspath(env_path)
        resolved = shutil.which(env_path)
        return os.path.abspath(resolved) if resolved else None

    seen = set()
    for candidate in _candidates():
        if not _looks_executable(candidate):
            continue
        resolved = os.path.abspath(candidate)
        key = os.path.normcase(resolved)
        if key in seen:
            continue
        seen.add(key)
        return resolved
    return None


def pio_version(pio_path):
    """Return the PlatformIO version string, or None when it cannot be read."""
    if not _looks_executable(pio_path):
        return None
    try:
        completed = subprocess.run(
            [pio_path, "--version"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    output = (completed.stdout or completed.stderr or "").strip()
    if not output:
        return None
    line = output.splitlines()[0].strip()
    marker = "version"
    if marker in line:
        tail = line.split(marker, 1)[1].lstrip(" ,").strip()
        if tail:
            return tail
    return line
