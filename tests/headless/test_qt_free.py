"""The headless layer and CLI must work where Qt cannot be loaded.

The test suite's conftest imports PySide6, so each check runs in a fresh
interpreter and inspects ``sys.modules`` there.
"""

import json
import subprocess
import sys
from pathlib import Path

from tests.headless_fixtures import make_install, write_mod, write_mods_config

PROJECT_ROOT = Path(__file__).resolve().parents[2]

_MODULES = [
    "app.headless.config",
    "app.headless.diagnostics",
    "app.headless.mod_list_io",
    "app.headless.session",
    "app.headless.sorting",
    "app.cli.main",
    "app.cli.check",
    "app.cli.info",
    "app.cli.modlist",
    "app.cli.mods",
    "app.cli.sort",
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


def test_sort_command_runs_without_qt(tmp_path: Path) -> None:
    install = make_install(tmp_path)
    write_mod(install.mods / "A", "test.a", load_after=("test.b",))
    write_mod(install.mods / "B", "test.b")
    write_mods_config(install.config, ["test.a", "ludeon.rimworld", "test.b"])
    args = [
        "sort",
        "--no-settings",
        "--game-folder",
        str(install.game),
        "--config-folder",
        str(install.config),
        "--json",
    ]
    code = (
        "import json, sys\n"
        "from app.cli.main import cli\n"
        f"cli.main({args!r}, standalone_mode=False)\n"
        "qt = sorted(m for m in sys.modules if m.startswith('PySide6'))\n"
        "print(json.dumps(qt))\n"
    )
    result = _run(code)
    assert result.returncode == 0, result.stderr
    *document, qt_modules = result.stdout.splitlines()
    assert json.loads(qt_modules) == []
    order = [entry["package_id"] for entry in json.loads("\n".join(document))["order"]]
    assert order == ["ludeon.rimworld", "test.b", "test.a"]
