import json
from pathlib import Path

import pytest

from app.headless.config import (
    ConfigError,
    HeadlessConfig,
    load_config_from_settings,
    resolve_external_db_path,
)
from app.utils.app_info import AppInfo
from app.utils.constants import SortMethod


def _settings(path: Path, **data: object) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_reads_current_instance(tmp_path: Path) -> None:
    settings = _settings(
        tmp_path / "settings.json",
        current_instance="Second",
        instances={
            "Default": {"name": "Default", "game_folder": "/games/default"},
            "Second": {
                "name": "Second",
                "game_folder": "/games/second",
                "config_folder": "/config/second",
                "local_folder": "",
                "workshop_folder": "/workshop",
            },
        },
        sorting_algorithm="Alphabetical",
        use_moddependencies_as_loadTheseBefore=True,
    )

    config = load_config_from_settings(settings)

    assert config.instance_name == "Second"
    assert config.game_folder == Path("/games/second")
    assert config.config_folder == Path("/config/second")
    assert config.local_mods_folder is None
    assert config.workshop_mods_folder == Path("/workshop")
    assert config.mods_config_file == Path("/config/second/ModsConfig.xml")
    assert config.options.sorting_algorithm == SortMethod.ALPHABETICAL
    assert config.options.use_moddependencies_as_loadTheseBefore


def test_named_instance_wins(tmp_path: Path) -> None:
    settings = _settings(
        tmp_path / "settings.json",
        current_instance="Default",
        instances={"Default": {}, "Other": {"game_folder": "/games/other"}},
    )
    config = load_config_from_settings(settings, instance="Other")
    assert config.game_folder == Path("/games/other")


def test_unknown_instance_is_an_error(tmp_path: Path) -> None:
    settings = _settings(tmp_path / "settings.json", instances={"Default": {}})
    with pytest.raises(ConfigError, match="'Missing' is not configured"):
        load_config_from_settings(settings, instance="Missing")


def test_unreadable_settings_file_is_an_error(tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    settings.write_text("{not json", encoding="utf-8")
    with pytest.raises(ConfigError, match="Could not read"):
        load_config_from_settings(settings)


def test_explicit_missing_settings_file_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_config_from_settings(tmp_path / "missing.json")


def test_database_locations(tmp_path: Path) -> None:
    settings = _settings(
        tmp_path / "settings.json",
        external_community_rules_metadata_source="Configured file path",
        external_community_rules_file_path="/dbs/communityRules.json",
        external_steam_metadata_source="None",
    )

    config = load_config_from_settings(settings)

    assert config.community_rules_file == Path("/dbs/communityRules.json")
    assert config.steam_db_file is None
    # Not configured: the GUI's default download location.
    assert config.use_this_instead_file == (
        AppInfo().databases_folder / "UseThisInstead" / "replacements.json.gz"
    )
    assert config.user_rules_file == AppInfo().user_rules_file


@pytest.mark.parametrize("source", ["None", "Disabled"])
def test_disabled_database(source: str) -> None:
    assert resolve_external_db_path(source, "/x.json", "https://x/y", "x.json") is None


def test_with_overrides_skips_none() -> None:
    config = HeadlessConfig(game_folder=Path("/a"), config_folder=Path("/b"))
    updated = config.with_overrides(game_folder=Path("/c"), config_folder=None)
    assert updated.game_folder == Path("/c")
    assert updated.config_folder == Path("/b")
