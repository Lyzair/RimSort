"""The headless layer must work where Qt cannot be loaded.

The test suite's conftest imports PySide6, so each check runs in a fresh
interpreter and inspects ``sys.modules`` there.
"""

import json
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

_MODULES = [
    "app.headless.config",
    "app.headless.diagnostics",
    "app.headless.mod_list_io",
    "app.headless.session",
    "app.headless.sorting",
]


def _run(code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def test_importing_headless_modules_does_not_load_qt() -> None:
    code = (
        "import importlib, json, sys\n"
        f"for name in {_MODULES!r}:\n"
        "    importlib.import_module(name)\n"
        "print(json.dumps(sorted(m for m in sys.modules if m.startswith('PySide6'))))\n"
    )
    result = _run(code)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout.splitlines()[-1]) == []
