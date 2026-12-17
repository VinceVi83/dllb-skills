"""Ask-router selftest: routes every TEST_CASES entry of skills/*/service.py through the LLM router live.

Usage: `python tests/selftest.py [service ...]` — launcher mode: one bar cell per service (`0/n`).
`--part [service ...]` runs the cases directly (one cell per case); `--list` prints services, one per line."""

import logging
import os
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
os.chdir(_ROOT)  # the server registers skills from the cwd, like `python mcp_dynamic_server.py`

logging.disable(logging.INFO)  # mute startup logs (config check, skill scan); warnings stay visible
from common.conf_manager import cfg
from common.testlib.progress_bar import ProgressBar
from mcp_dynamic_server import discover_test_cases, run_one_test
logging.disable(logging.NOTSET)

BAR_OPTIONS = {"title": "router", "cell_width": 2}
CFG_CELL_NAME_WIDTH = 40
CFG_FAIL_DETAIL_CHARS = 200
CFG_SELFTST = [sys.executable, "tests/selftest.py"]
CFG_LIST_TIMEOUT_SECONDS = 120


def _quiet_console_logs():
    # the bar lines must not be buried under the run's INFO logs; debug.log keeps them
    root = logging.getLogger()
    console = next((h for h in root.handlers
                    if isinstance(h, logging.StreamHandler)
                    and not isinstance(h, logging.FileHandler)), None)
    if console is None:
        return None, None
    level = console.level
    console.setLevel(logging.WARNING)
    return console, level


def _restore_console(handler, level):
    if handler is not None:
        handler.setLevel(level)


def _list_services():
    # stdout stays pure (one skill name per line) for the launcher: every log muted
    logging.disable(logging.CRITICAL)
    try:
        cases = discover_test_cases()
    finally:
        logging.disable(logging.NOTSET)
    for skill in sorted({case[0] for case in cases}):
        print(skill)
    return 0


def _services() -> list[str]:
    # [] on any failure: the launcher then falls back to a single `selftest` part
    try:
        proc = subprocess.run([*CFG_SELFTST, "--list"], cwd=str(_ROOT),
                              capture_output=True, text=True, timeout=CFG_LIST_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return []
    if proc.returncode != 0:
        return []
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def _launch(argv: list[str]) -> int:
    # the shared runner counts parts (one bar cell each): expand `selftest` into one part per service
    import common.tests.test_all as runner
    original = runner.discover_parts  # captured before the patch below

    def discover_parts():
        base = original()
        parts = [part for part in base if part[0] != "selftest"]
        if any(name == "selftest" for name, _ in base):
            services = _services()
            if services:
                parts.extend((s, [*CFG_SELFTST, "--part", s]) for s in services)
            else:
                # `--part` with no service runs every case — and keeps the child out of launcher mode
                parts.append(("selftest", [*CFG_SELFTST, "--part"]))
        return parts

    runner.discover_parts = discover_parts
    return runner.main(argv)


def _run_cases(argv: list[str]) -> int:
    all_cases = discover_test_cases()
    cases = all_cases
    if argv:
        cases = [c for c in all_cases if any(arg.lower() in c[0].lower() for arg in argv)]
        if not cases:
            known = ", ".join(sorted({c[0] for c in all_cases})) or "(none)"
            print(f"no case matches {argv}; known skills: {known}")
            return 1
    if not cases:
        print(f"no TEST_CASES found in {_ROOT / 'skills'}/*/service.py")
        return 1

    total = len(cases)
    bar = ProgressBar(total, options=BAR_OPTIONS, env="PROGRESS_BAR")
    bar.start()
    console, level = _quiet_console_logs()
    cfg.debug = True
    failed = []
    try:
        for i, (skill, request, expected, validator) in enumerate(cases):
            bar.begin(i, f"{skill}: {request}"[:CFG_CELL_NAME_WIDTH])
            _skill, _request, _exp, executed, passed, result = run_one_test(
                skill, request, expected, validator)
            bar.record("ok" if passed else "fail")
            line = f"[{i + 1}/{total}] {'PASS' if passed else 'FAIL'}  [{skill}] {request!r}"
            if not passed:
                line += f"  expected={_exp} executed={executed}"
            bar.say(line)
            if not passed:
                failed.append((skill, request, _exp, executed, str(result)[:CFG_FAIL_DETAIL_CHARS]))
    finally:
        cfg.debug = False
        _restore_console(console, level)
        bar.stop()
        bar.redraw(end="\n")

    print(f"\n{total - len(failed)}/{total} passed"
          + (f" - failed: {', '.join(skill for skill, *_ in failed)}" if failed else ""))
    for skill, request, expected, executed, detail in failed:
        print(f"  FAIL  [{skill}] {request!r}")
        print(f"        expected: {expected} --> executed: {executed}")
        print(f"        result: {detail}")
    return 1 if failed else 0


def main(argv: list[str]) -> int:
    if argv and argv[0] == "--list":
        return _list_services()
    if argv and argv[0] == "--part":
        return _run_cases(argv[1:])
    return _launch(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))