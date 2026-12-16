"""Project test entry point: the shared master runner (`common/tests/test_all.py`) with the
`selftest` part expanded into one part per skill, so its bar counts services (`all [...] 0/4`)
instead of showing a single `0/1` cell. Usage mirrors the shared runner:
`python tests/run_all.py [service ...]`."""

import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).absolute().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import common.tests.test_all as runner

SELFTST = [sys.executable, "tests/selftest.py"]
LIST_TIMEOUT_SECONDS = 120

_ORIGINAL_DISCOVER_PARTS = runner.discover_parts  # captured before the patch below


def _services():
    """Skill names from `tests/selftest.py --list`; [] when the part cannot list them."""
    try:
        proc = subprocess.run([*SELFTST, "--list"], cwd=str(_ROOT),
                              capture_output=True, text=True, timeout=LIST_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return []
    if proc.returncode != 0:
        return []
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def discover_parts():
    """The shared runner's parts, with `selftest` expanded into one part per service."""
    base = _ORIGINAL_DISCOVER_PARTS()
    parts = [part for part in base if part[0] != "selftest"]
    if any(name == "selftest" for name, _ in base):
        services = _services()
        if services:
            parts.extend((service, [*SELFTST, service]) for service in services)
        else:
            parts.append(("selftest", SELFTST))
    return parts


runner.discover_parts = discover_parts

if __name__ == "__main__":
    sys.exit(runner.main(sys.argv[1:]))