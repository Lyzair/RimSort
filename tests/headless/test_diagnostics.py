from pathlib import Path

import pytest

from app.headless.config import HeadlessConfig
from app.headless.diagnostics import (
    check_mod_list,
    find_replacement,
    is_soft_version_mismatch,
    is_version_mismatch,
)
from app.headless.session import HeadlessSession
from tests.headless_fixtures import make_install, write_mod
from tests.sort.conftest import make_listed_mod


@pytest.fixture
def session(tmp_path: Path) -> HeadlessSession:
    install = make_install(tmp_path)
    write_mod(
        install.mods / "Needy", "test.needy", "Needy", dependencies=("test.gone",)
    )
    write_mod(
        install.mods / "Picky", "test.picky", "Picky", incompatible_with=("test.calm",)
    )
    write_mod(install.mods / "Calm", "test.calm", "Calm")
    write_mod(install.mods / "Early", "test.early", "Early", load_before=("test.late",))
    write_mod(install.mods / "Late", "test.late", "Late")
    write_mod(install.mods / "Old", "test.old", "Old", supported_versions=("1.5",))
    return HeadlessSession.load(HeadlessConfig(game_folder=install.game))


def test_report_flags_each_problem(session: HeadlessSession) -> None:
    resolved = session.resolve(
        [
            "ludeon.rimworld",
            "test.needy",
            "test.picky",
            "test.calm",
            "test.late",
            "test.early",
            "test.old",
            "not.installed",
            "test.calm",
        ]
    )
    report = check_mod_list(session, resolved)
    issues = {mod.package_id: mod for mod in report.mods_with_issues}

    assert issues["test.needy"].missing_dependencies == ["test.gone"]
    assert issues["test.picky"].incompatible_with == ["test.calm"]
    assert issues["test.calm"].incompatible_per_other_mods == ["test.picky"]
    assert issues["test.early"].should_load_before == ["test.late"]
    assert issues["test.old"].version_mismatch
    assert not issues["test.old"].version_mismatch_soft
    assert "test.late" not in issues
    assert report.not_installed == ["not.installed"]
    assert report.listed_twice == ["test.calm"]
    # needy, picky and calm have errors; plus one mod that is not installed.
    assert report.error_count == 4
    # early (order) and old (version) warn; calm is listed twice.
    assert report.warning_count == 3


def test_clean_list_has_no_issues(session: HeadlessSession) -> None:
    report = check_mod_list(
        session, session.resolve(["ludeon.rimworld", "test.early", "test.late"])
    )
    assert report.mods_with_issues == []
    assert report.error_count == 0
    assert report.warning_count == 0


@pytest.mark.parametrize(
    ("game_version", "supported", "exempt", "mismatch", "soft"),
    [
        ("1.6.4871 rev598", {"1.6"}, False, False, False),
        ("1.6.4871 rev598", {"1.5"}, False, True, False),
        ("1.6.4871 rev598", {"1.5"}, True, False, False),
        ("1.7.4976 rev1043", {"1.6"}, False, True, True),
        ("1.7.4976 rev1043", {"1.5"}, False, True, False),
        ("1.7.4976 rev1043", set(), False, False, False),
    ],
)
def test_version_mismatch(
    game_version: str,
    supported: set[str],
    exempt: bool,
    mismatch: bool,
    soft: bool,
) -> None:
    mod = make_listed_mod("/mods/a", package_id="test.a")
    mod.supported_versions = supported
    no_version_warning = ["test.a"] if exempt else None
    assert is_version_mismatch(mod, game_version, no_version_warning) is mismatch
    assert is_soft_version_mismatch(mod, game_version, no_version_warning) is soft


def test_version_mismatch_ignores_unknown_mods() -> None:
    assert not is_version_mismatch(None, "1.6", None)
    assert not is_soft_version_mismatch(None, "1.7", None)


def test_find_replacement_by_workshop_id(tmp_path: Path) -> None:
    folder = write_mod(tmp_path / "2009463077", "test.old")
    mod = make_listed_mod(str(folder), package_id="test.old")
    database = {
        "2009463077": {
            "newName": "New",
            "newAuthor": "Someone",
            "newPackageId": "test.new",
            "newWorkshopId": "3000000000",
            "newVersions": ["1.6"],
        }
    }

    replacement = find_replacement(mod, database)

    assert replacement is not None
    assert replacement.packageid == "test.new"
    assert replacement.pfid == "3000000000"
    assert find_replacement(mod, None) is None
    assert find_replacement(mod, {}) is None
