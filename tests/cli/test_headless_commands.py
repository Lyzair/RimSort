import json
from pathlib import Path
from typing import Any

import click
import pytest
from click.testing import CliRunner, Result

from app.cli import COMMANDS
from app.cli.main import cli
from app.services.mod_list_parser import parse_mod_list_file
from tests.headless_fixtures import (
    Install,
    make_install,
    write_community_rules,
    write_mod,
    write_mods_config,
)

UNSORTED = ["test.alpha", "ludeon.rimworld", "test.beta", "test.gamma"]
SORTED = ["ludeon.rimworld", "test.beta", "test.gamma", "test.alpha"]


@pytest.fixture
def install(tmp_path: Path) -> Install:
    install = make_install(tmp_path)
    write_mod(install.mods / "Alpha", "test.alpha", "Alpha", load_after=("test.beta",))
    write_mod(install.mods / "Beta", "test.beta", "Beta")
    write_mod(install.mods / "Gamma", "test.gamma", "Gamma")
    write_mods_config(install.config, UNSORTED)
    return install


def _invoke(install: Install, *args: str) -> Result:
    locations = [
        "--no-settings",
        "--game-folder",
        str(install.game),
        "--config-folder",
        str(install.config),
    ]
    return CliRunner().invoke(cli, [*args, *locations])


def _json(result: Result) -> Any:
    return json.loads(result.stdout)


def _active(install: Install) -> list[str]:
    return parse_mod_list_file(install.config / "ModsConfig.xml").package_ids


class TestRegistration:
    def test_every_command_loads_with_help(self) -> None:
        ctx = click.Context(cli)
        assert cli.list_commands(ctx) == sorted(COMMANDS)
        for name in COMMANDS:
            command = cli.get_command(ctx, name)
            assert command is not None
            assert command.help, f"{name} has no help text"

    def test_help_lists_commands(self) -> None:
        result = CliRunner().invoke(cli, ["--help"])
        assert result.exit_code == 0
        for name in COMMANDS:
            assert name in result.stdout


class TestSort:
    def test_dry_run_prints_order_and_writes_nothing(self, install: Install) -> None:
        result = _invoke(install, "sort")
        assert result.exit_code == 0, result.output
        assert result.stdout.split() == SORTED
        assert _active(install) == UNSORTED

    def test_check_fails_on_unsorted_list(self, install: Install) -> None:
        result = _invoke(install, "sort", "--check")
        assert result.exit_code == 3
        assert result.stdout == ""

    def test_write_sorts_in_place_with_backup(self, install: Install) -> None:
        result = _invoke(install, "sort", "--write", "--json")
        assert result.exit_code == 0, result.output
        report = _json(result)
        assert report["changed"]
        assert Path(report["written"]) == install.config / "ModsConfig.xml"
        assert Path(report["backup"]).is_file()
        assert _active(install) == SORTED
        assert _invoke(install, "sort", "--check").exit_code == 0

    def test_json_report(self, install: Install) -> None:
        report = _json(_invoke(install, "sort", "--json"))
        assert report["success"]
        assert report["method"] == "Topological"
        assert report["rules"] == {"community_rules": None, "user_rules": None}
        first = report["order"][0]
        assert first["package_id"] == "ludeon.rimworld"
        assert first["previous_position"] == 1
        assert first["installed"]

    def test_community_rules_option(self, install: Install, tmp_path: Path) -> None:
        rules = write_community_rules(
            tmp_path / "communityRules.json",
            {"test.gamma": {"loadBefore": {"test.beta": {"name": ["Beta"]}}}},
        )
        result = _invoke(install, "sort", "--community-rules", str(rules))
        order = result.stdout.split()
        assert order.index("test.gamma") < order.index("test.beta")

    def test_missing_mods_stay_after_their_predecessor(self, install: Install) -> None:
        write_mods_config(install.config, [*SORTED[:2], "gone.mod", *SORTED[2:]])
        kept = _invoke(install, "sort").stdout.split()
        dropped = _invoke(install, "sort", "--drop-missing").stdout.split()
        assert kept == [*SORTED[:2], "gone.mod", *SORTED[2:]]
        assert dropped == SORTED

    def test_dependency_loop_exits_4(self, install: Install) -> None:
        write_mod(install.mods / "X", "test.x", load_after=("test.y",))
        write_mod(install.mods / "Y", "test.y", load_after=("test.x",))
        write_mods_config(install.config, ["ludeon.rimworld", "test.x", "test.y"])
        result = _invoke(install, "sort", "--write", "--json")
        assert result.exit_code == 4
        report = _json(result)
        assert not report["success"]
        assert [sorted(cycle) for cycle in report["cycles"]] == [["test.x", "test.y"]]
        assert report["written"] is None

    def test_cannot_write_back_to_a_save(
        self, install: Install, tmp_path: Path
    ) -> None:
        save = tmp_path / "Colony.rws"
        save.write_text(
            "<savegame><meta><modIds><li>ludeon.rimworld</li></modIds></meta>"
            "</savegame>",
            encoding="utf-8",
        )
        result = _invoke(install, "sort", "--mod-list", str(save), "--write")
        assert result.exit_code == 1
        assert "--output" in result.stderr

    def test_output_to_json_file(self, install: Install, tmp_path: Path) -> None:
        output = tmp_path / "sorted.json"
        result = _invoke(install, "sort", "--output", str(output))
        assert result.exit_code == 0, result.output
        assert json.loads(output.read_text(encoding="utf-8"))["activeMods"] == SORTED
        assert _active(install) == UNSORTED

    def test_check_with_write_is_a_usage_error(self, install: Install) -> None:
        assert _invoke(install, "sort", "--check", "--write").exit_code == 2


class TestCheck:
    def test_reports_errors_and_exits_3(self, install: Install) -> None:
        write_mod(install.mods / "Needy", "test.needy", dependencies=("test.gone",))
        write_mods_config(install.config, [*SORTED, "test.needy"])
        result = _invoke(install, "check", "--json")
        assert result.exit_code == 3
        report = _json(result)
        assert report["error_count"] == 1
        (mod,) = report["mods"]
        assert mod["package_id"] == "test.needy"
        assert mod["missing_dependencies"] == ["test.gone"]
        assert mod["errors"]

    def test_warnings_only_pass_unless_strict(self, install: Install) -> None:
        result = _invoke(install, "check")
        assert result.exit_code == 0, result.output
        assert "should load after" in result.stdout
        assert _invoke(install, "check", "--strict").exit_code == 3


class TestMods:
    def test_list_active_in_load_order(self, install: Install) -> None:
        report = _json(_invoke(install, "mods", "list", "--active", "--json"))
        assert [mod["package_id"] for mod in report["mods"]] == [
            pid.lower() for pid in UNSORTED
        ]
        assert all(mod["active"] for mod in report["mods"])

    def test_list_search(self, install: Install) -> None:
        result = _invoke(install, "mods", "list", "--search", "gam")
        assert result.stdout.splitlines() == ["test.gamma\tGamma"]

    def test_show_rules(self, install: Install) -> None:
        report = _json(_invoke(install, "mods", "show", "TEST.ALPHA", "--json"))
        (mod,) = report["mods"]
        assert mod["rules"]["about_xml"]["load_after"] == ["test.beta"]
        assert mod["rules"]["merged"]["load_after"] == ["test.beta"]

    def test_show_unknown_mod_exits_1(self, install: Install) -> None:
        result = _invoke(install, "mods", "show", "not.installed")
        assert result.exit_code == 1


class TestModList:
    def test_show(self, install: Install) -> None:
        result = _invoke(install, "modlist", "show")
        assert result.stdout.split() == UNSORTED

    def test_import_save_keeps_instance_version(
        self, install: Install, tmp_path: Path
    ) -> None:
        save = tmp_path / "Colony.rws"
        save.write_text(
            "<savegame><meta><gameVersion>1.5.4409 rev1118</gameVersion>"
            "<modIds><li>ludeon.rimworld</li><li>test.beta</li></modIds>"
            "</meta></savegame>",
            encoding="utf-8",
        )
        before = parse_mod_list_file(install.config / "ModsConfig.xml")
        result = _invoke(install, "modlist", "import", str(save))
        assert result.exit_code == 0, result.output
        after = parse_mod_list_file(install.config / "ModsConfig.xml")
        assert after.package_ids == ["ludeon.rimworld", "test.beta"]
        assert after.game_version == before.game_version
        assert len(list(install.config.glob("ModsConfig.xml.*.bak"))) == 1

    def test_export_json(self, install: Install, tmp_path: Path) -> None:
        target = tmp_path / "list.json"
        result = _invoke(install, "modlist", "export", str(target))
        assert result.exit_code == 0, result.output
        assert json.loads(target.read_text(encoding="utf-8"))["activeMods"] == (
            UNSORTED
        )


class TestInfo:
    def test_json(self, install: Install) -> None:
        report = _json(_invoke(install, "info", "--json"))
        assert report["game_version"].startswith("1.7")
        assert report["mods"]["installed"] == 4
        assert report["databases"]["community_rules"]["configured"] is False


def test_missing_game_folder_exits_1(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        cli, ["info", "--no-settings", "--game-folder", str(tmp_path)]
    )
    assert result.exit_code == 1
    assert "Not a RimWorld installation" in result.stderr
