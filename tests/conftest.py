"""Pytest wiring for the project test parts: shared progress bar hooks."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common.testlib.pytest_helpers import conftest_hooks

globals().update(conftest_hooks(bar_env="PROGRESS_BAR"))