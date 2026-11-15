from pathlib import Path

import pytest

from app.headless.config import HeadlessConfig
from app.headless.session import HeadlessSession, SessionError
from app.headless.sorting import sort_mod_list
from app.utils.constants import SortMethod
from tests.headless_fixtures import (
    make_install,
    write_community_rules,
    write_mod,
    write_mods_config,
)


def _session(tmp_path: Path, **overrides: object) -> HeadlessSession:
    install = make_install(tmp_path)
    write_mod(install.mods / "Alpha", "test.alpha", "Alpha", load_after=("test.beta",))
    write_mod(install.mods / "Beta", "test.beta", "Beta")
    write_mod(install.mods / "Gamma", "test.gamma", "Gamma")
    config = HeadlessConfig(
        game_folder=install.game, config_folder=install.config
    ).with_overrides(**overrides)
    return HeadlessSession.load(config)


class TestLoad:
    def test_loads_game_and_local_mods(self, tmp_path: Path) -> None:
        session = _session(tmp_path)
        assert session.game_version.startswith("1.7")
        assert {"ludeon.rimworld", "test.alpha", "test.beta"} <= set(
            session.packageid_to_paths
        )
        assert session.mod_name("TEST.ALPHA") == "Alpha"
        assert session.mod_name("not.installed") == "not.installed"

    def test_missing_game_folder_is_an_error(self) -> None:
        with pytest.raises(SessionError, match="No game folder"):
            HeadlessSession.load(HeadlessConfig())

    def test_folder_that_is_not_a_game_is_an_error(self, tmp_path: Path) -> None:
        with pytest.raises(SessionError, match="Not a RimWorld installation"):
            HeadlessSession.load(HeadlessConfig(game_folder=tmp_path))

    def test_missing_workshop_folder_is_an_error(self, tmp_path: Path) -> None:
        install = make_install(tmp_path)
        config = HeadlessConfig(
            game_folder=install.game, workshop_mods_folder=tmp_path / "nope"
        )
        with pytest.raises(SessionError, match="Workshop mods folder"):
            HeadlessSession.load(config)


class TestResolve:
    def test_keeps_order_and_reports_missing_and_repeated(self, tmp_path: Path) -> None:
        session = _session(tmp_path)
        resolved = session.resolve(
            ["Ludeon.RimWorld", "test.gamma", "not.installed", "TEST.GAMMA"]
        )
        assert [str(e.package_id) for e in resolved.mod_list] == [
            "ludeon.rimworld",
            "test.gamma",
        ]
        assert resolved.missing == ["not.installed"]
        assert resolved.repeated == ["TEST.GAMMA"]

    def test_steam_suffix_selects_workshop_copy(self, tmp_path: Path) -> None:
        install = make_install(tmp_path)
        workshop = tmp_path / "workshop"
        write_mod(install.mods / "Copy", "test.copy", "Local copy")
        write_mod(workshop / "123456", "test.copy", "Workshop copy")
        session = HeadlessSession.load(
            HeadlessConfig(game_folder=install.game, workshop_mods_folder=workshop)
        )

        workshop_pick = session.resolve(["test.copy_steam"])
        local_pick = session.resolve(["test.copy"])

        (workshop_entry,) = workshop_pick.mod_list
        (local_entry,) = local_pick.mod_list
        assert workshop_entry.path == str(workshop / "123456")
        assert workshop_entry.config_id == "test.copy_steam"
        assert local_entry.path == str(install.mods / "Copy")
        assert local_entry.config_id == "test.copy"
        assert workshop_pick.duplicates == {
            "test.copy": sorted([str(install.mods / "Copy"), str(workshop / "123456")])
        }

    def test_read_mods_config(self, tmp_path: Path) -> None:
        session = _session(tmp_path)
        write_mods_config(session.config.config_folder or tmp_path, ["a.b", "c.d"])
        mods_config = session.read_mods_config()
        assert [str(pid) for pid in mods_config.activeMods] == ["a.b", "c.d"]

    def test_read_mods_config_without_config_folder(self, tmp_path: Path) -> None:
        install = make_install(tmp_path)
        session = HeadlessSession.load(HeadlessConfig(game_folder=install.game))
        with pytest.raises(SessionError, match="No config folder"):
            session.read_mods_config()


class TestSort:
    def test_sorts_by_load_after_and_keeps_core_first(self, tmp_path: Path) -> None:
        session = _session(tmp_path)
        resolved = session.resolve(
            ["test.alpha", "test.gamma", "test.beta", "ludeon.rimworld"]
        )
        outcome = sort_mod_list(session, resolved)
        assert outcome.success
        assert outcome.changed
        # Topological levels, each by name: Beta and Gamma, then Alpha.
        assert [str(e.package_id) for e in outcome.mod_list] == [
            "ludeon.rimworld",
            "test.beta",
            "test.gamma",
            "test.alpha",
        ]
        moved = {str(entry.package_id) for entry, _old, _new in outcome.moves()}
        assert "ludeon.rimworld" in moved

    def test_sorted_list_is_unchanged(self, tmp_path: Path) -> None:
        session = _session(tmp_path)
        resolved = session.resolve(
            ["ludeon.rimworld", "test.beta", "test.gamma", "test.alpha"]
        )
        outcome = sort_mod_list(session, resolved)
        assert outcome.success
        assert not outcome.changed
        assert outcome.moves() == []

    def test_community_rules_are_applied(self, tmp_path: Path) -> None:
        rules = write_community_rules(
            tmp_path / "communityRules.json",
            {"test.gamma": {"loadBefore": {"test.beta": {"name": ["Beta"]}}}},
        )
        session = _session(tmp_path, community_rules_file=rules)
        resolved = session.resolve(
            ["ludeon.rimworld", "test.beta", "test.alpha", "test.gamma"]
        )
        order = [str(e.package_id) for e in sort_mod_list(session, resolved).mod_list]
        assert order.index("test.gamma") < order.index("test.beta")

    def test_alphabetical_method(self, tmp_path: Path) -> None:
        session = _session(tmp_path)
        resolved = session.resolve(["ludeon.rimworld", "test.gamma", "test.beta"])
        outcome = sort_mod_list(session, resolved, SortMethod.ALPHABETICAL)
        assert [str(e.package_id) for e in outcome.mod_list] == [
            "ludeon.rimworld",
            "test.beta",
            "test.gamma",
        ]

    def test_dependency_loop_fails_with_cycles(self, tmp_path: Path) -> None:
        install = make_install(tmp_path)
        write_mod(install.mods / "X", "test.x", load_after=("test.y",))
        write_mod(install.mods / "Y", "test.y", load_after=("test.x",))
        session = HeadlessSession.load(HeadlessConfig(game_folder=install.game))
        resolved = session.resolve(["ludeon.rimworld", "test.x", "test.y"])

        outcome = sort_mod_list(session, resolved)

        assert not outcome.success
        assert not outcome.changed
        assert [sorted(cycle) for cycle in outcome.cycles] == [["test.x", "test.y"]]
        assert outcome.mod_list.paths() == resolved.mod_list.paths()
