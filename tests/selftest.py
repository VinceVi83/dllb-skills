"""Ask-router selftest: routes every TEST_CASES entry of skills/*/service.py through the LLM
router live — replaces `python mcp_dynamic_server.py test`. Standalone in the progress_bar_example
style: one bar cell per case, `[i/N] PASS/FAIL` detail lines (parsed into the master runner's
fractional bar), then a synthesis. Skill filter: `python tests/selftest.py weather`. `--list`
prints one skill name per line; `tests/run_all.py` uses it to expand this part into one part
per service, so the master bar counts services (`0/n`) instead of a single `0/1` cell."""

import logging
import os
import sys
from pathlib import Path

_ROOT = Path(__file__).absolute().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
os.chdir(_ROOT)  # the server registers skills from the cwd, like `python mcp_dynamic_server.py`

logging.disable(logging.INFO)  # mute startup logs (config check, skill scan); warnings stay visible
from common.conf_manager import cfg
from common.testlib.progress_bar import ProgressBar
from mcp_dynamic_server import discover_test_cases, run_one_test
logging.disable(logging.NOTSET)

BAR_OPTIONS = {"title": "router", "cell_width": 2}
CELL_NAME_WIDTH = 40


def _quiet_console_logs():
    """Mute INFO logs on the console during the run (debug.log keeps them). Returns (handler, level)."""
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
    """Print one skill name per line (for `tests/run_all.py`); every log muted, stdout stays pure."""
    logging.disable(logging.CRITICAL)
    try:
        cases = discover_test_cases()
    finally:
        logging.disable(logging.NOTSET)
    for skill in sorted({case[0] for case in cases}):
        print(skill)
    return 0


def main(argv):
    if argv and argv[0] == "--list":
        return _list_services()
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
    bar = ProgressBar(total, options=BAR_OPTIONS, env="FAKELLM_BAR")
    bar.start()
    console, level = _quiet_console_logs()
    cfg.debug = True
    failed = []
    try:
        for i, (skill, request, expected, validator) in enumerate(cases):
            bar.begin(i, f"{skill}: {request}"[:CELL_NAME_WIDTH])
            _skill, _request, _exp, executed, passed, result = run_one_test(
                skill, request, expected, validator)
            bar.record("ok" if passed else "fail")
            line = f"[{i + 1}/{total}] {'PASS' if passed else 'FAIL'}  [{skill}] {request!r}"
            if not passed:
                line += f"  expected={_exp} executed={executed}"
            bar.say(line)
            if not passed:
                failed.append((skill, request, _exp, executed, str(result)[:200]))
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


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))