import json
from pathlib import Path

import pytest

from app.headless.mod_list_io import (
    ModListFormat,
    ModListIOError,
    backup_file,
    write_mod_list,
)
from app.services.mod_list_parser import parse_mod_list_file


def test_xml_round_trip(tmp_path: Path) -> None:
    target = tmp_path / "ModsConfig.xml"
    backup = write_mod_list(
        target,
        ["ludeon.rimworld", "test.mod_steam"],
        "1.6.4871 rev598",
        ["ludeon.rimworld.royalty"],
    )
    assert backup is None
    parsed = parse_mod_list_file(target)
    assert parsed.source_format == "mods_config_xml"
    assert parsed.package_ids == ["ludeon.rimworld", "test.mod_steam"]
    assert parsed.game_version == "1.6.4871 rev598"
    assert parsed.known_expansions == ["ludeon.rimworld.royalty"]
    assert list(tmp_path.iterdir()) == [target]


def test_json_round_trip(tmp_path: Path) -> None:
    target = tmp_path / "list.json"
    write_mod_list(target, ["a.b"], "1.6", [], file_format=ModListFormat.JSON)
    assert json.loads(target.read_text(encoding="utf-8")) == {
        "version": "1.6",
        "activeMods": ["a.b"],
        "knownExpansions": [],
    }
    assert parse_mod_list_file(target).package_ids == ["a.b"]


def test_replacing_backs_up_the_original(tmp_path: Path) -> None:
    target = tmp_path / "ModsConfig.xml"
    write_mod_list(target, ["first.mod"], "1.6", [])
    original = target.read_bytes()

    backup = write_mod_list(target, ["second.mod"], "1.6", [])

    assert backup is not None
    assert backup.read_bytes() == original
    assert parse_mod_list_file(target).package_ids == ["second.mod"]


def test_backups_in_the_same_second_get_distinct_names(tmp_path: Path) -> None:
    target = tmp_path / "ModsConfig.xml"
    target.write_text("one", encoding="utf-8")
    first = backup_file(target)
    target.write_text("two", encoding="utf-8")
    second = backup_file(target)
    assert first != second
    assert first.read_text(encoding="utf-8") == "one"
    assert second.read_text(encoding="utf-8") == "two"


def test_no_backup_when_disabled(tmp_path: Path) -> None:
    target = tmp_path / "ModsConfig.xml"
    write_mod_list(target, ["a.b"], "1.6", [])
    assert write_mod_list(target, ["c.d"], "1.6", [], backup=False) is None
    assert len(list(tmp_path.iterdir())) == 1


def test_missing_folder_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ModListIOError, match="Folder does not exist"):
        write_mod_list(tmp_path / "nope" / "ModsConfig.xml", [], "1.6", [])
