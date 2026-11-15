"""Where the game, the mods and the metadata databases live.

The GUI keeps these locations in ``settings.json`` and reads them through the
Qt-based ``Settings`` object. :func:`load_config_from_settings` reads the same
file as plain JSON, so headless callers can reuse a configured RimSort install
or pass every location explicitly.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import msgspec

from app.models.instance import Instance
from app.utils.app_info import AppInfo
from app.utils.constants import DEFAULT_INSTANCE_NAME, SortMethod

MODS_CONFIG_FILE_NAME = "ModsConfig.xml"


class ConfigError(Exception):
    """Raised when the settings file or a requested instance cannot be used."""


@dataclass(frozen=True)
class MetadataOptions:
    """Parsing and sorting switches, mirroring the GUI's settings of the same name."""

    sorting_algorithm: SortMethod = SortMethod.TOPOLOGICAL
    use_moddependencies_as_loadTheseBefore: bool = False
    use_alternative_package_ids_as_satisfying_dependencies: bool = True
    prefer_versioned_about_tags: bool = True
    case_insensitive_about_xml_lookup: bool = sys.platform == "linux"


@dataclass(frozen=True)
class HeadlessConfig:
    """Locations of everything a headless session reads.

    A path left as None is not used: no Workshop folder, no community rules, and
    so on. Only ``game_folder`` is required to load metadata; ``config_folder``
    is required to read or write the active mod list.
    """

    game_folder: Path | None = None
    config_folder: Path | None = None
    local_mods_folder: Path | None = None
    workshop_mods_folder: Path | None = None
    community_rules_file: Path | None = None
    steam_db_file: Path | None = None
    user_rules_file: Path | None = None
    no_version_warning_file: Path | None = None
    use_this_instead_file: Path | None = None
    instance_name: str | None = None
    options: MetadataOptions = field(default_factory=MetadataOptions)

    @property
    def mods_config_file(self) -> Path | None:
        """The instance's ``ModsConfig.xml``, when a config folder is known."""
        if self.config_folder is None:
            return None
        return self.config_folder / MODS_CONFIG_FILE_NAME

    def with_overrides(self, **overrides: Any) -> HeadlessConfig:
        """Return a copy where every override that is not None replaces a field."""
        return replace(
            self,
            **{key: value for key, value in overrides.items() if value is not None},
        )


def resolve_external_db_path(
    source: str, file_path: str, repo_url: str, file_name: str
) -> Path | None:
    """Resolve the on-disk path of an external metadata database.

    When the source is a URL or git repo, the download lands in
    ``AppInfo().databases_folder / <repo-name> / <file_name>``, not at the
    configured file path.

    :param source: The settings value naming the source, e.g. "Configured URL"
    :param file_path: The configured file path, used for "Configured file path"
    :param repo_url: The configured repository URL
    :param file_name: The database file name inside the repository
    :return: The database path, or None when the database is disabled
    """
    if source in {"None", "Disabled"}:
        return None
    if source == "Configured file path":
        return Path(file_path) if file_path else None
    repo_name = Path(repo_url).name
    return AppInfo().databases_folder / repo_name / file_name


@dataclass(frozen=True)
class _ExternalDatabase:
    """The settings keys of one external database, with the GUI's defaults."""

    source_key: str
    file_path_key: str
    repo_key: str
    default_repo: str
    file_name: str


# Keyed by HeadlessConfig field. The defaults match the GUI's Settings defaults,
# which apply when settings.json predates a key.
_EXTERNAL_DATABASES: dict[str, _ExternalDatabase] = {
    "community_rules_file": _ExternalDatabase(
        "external_community_rules_metadata_source",
        "external_community_rules_file_path",
        "external_community_rules_repo",
        "https://github.com/RimSort/Community-Rules-Database",
        "communityRules.json",
    ),
    "steam_db_file": _ExternalDatabase(
        "external_steam_metadata_source",
        "external_steam_metadata_file_path",
        "external_steam_metadata_repo",
        "https://github.com/RimSort/Steam-Workshop-Database",
        "steamDB.json",
    ),
    "no_version_warning_file": _ExternalDatabase(
        "external_no_version_warning_metadata_source",
        "external_no_version_warning_file_path",
        "external_no_version_warning_repo_path",
        "https://github.com/emipa606/NoVersionWarning",
        "ModIdsToFix.xml",
    ),
    "use_this_instead_file": _ExternalDatabase(
        "external_use_this_instead_metadata_source",
        "external_use_this_instead_file_path",
        "external_use_this_instead_repo_path",
        "https://github.com/emipa606/UseThisInstead",
        "replacements.json.gz",
    ),
}


def _external_db_paths(settings: dict[str, Any]) -> dict[str, Path | None]:
    return {
        field_name: resolve_external_db_path(
            str(settings.get(db.source_key, "Configured URL")),
            str(settings.get(db.file_path_key, "")),
            str(settings.get(db.repo_key, db.default_repo)),
            db.file_name,
        )
        for field_name, db in _EXTERNAL_DATABASES.items()
    }


def _optional_path(value: str) -> Path | None:
    return Path(value) if value else None


def _options_from_settings(settings: dict[str, Any]) -> MetadataOptions:
    defaults = MetadataOptions()
    algorithm = settings.get("sorting_algorithm", defaults.sorting_algorithm)
    try:
        sorting_algorithm = SortMethod(algorithm)
    except ValueError:
        sorting_algorithm = defaults.sorting_algorithm
    return MetadataOptions(
        sorting_algorithm=sorting_algorithm,
        use_moddependencies_as_loadTheseBefore=bool(
            settings.get(
                "use_moddependencies_as_loadTheseBefore",
                defaults.use_moddependencies_as_loadTheseBefore,
            )
        ),
        use_alternative_package_ids_as_satisfying_dependencies=bool(
            settings.get(
                "use_alternative_package_ids_as_satisfying_dependencies",
                defaults.use_alternative_package_ids_as_satisfying_dependencies,
            )
        ),
        prefer_versioned_about_tags=bool(
            settings.get(
                "prefer_versioned_about_tags", defaults.prefer_versioned_about_tags
            )
        ),
        case_insensitive_about_xml_lookup=bool(
            settings.get(
                "case_insensitive_about_xml_lookup",
                defaults.case_insensitive_about_xml_lookup,
            )
        ),
    )


def load_config_from_settings(
    settings_file: Path | None = None, instance: str | None = None
) -> HeadlessConfig:
    """Build a config from RimSort's ``settings.json``.

    A missing settings file is not an error: the result then only carries
    defaults (the user rules file and the default database locations), and the
    caller has to supply the game and config folders.

    :param settings_file: The settings file, default: RimSort's own
    :param instance: The instance to use, default: the settings' current one
    :return: The configured locations and options
    :raises ConfigError: If the file is unreadable or the instance is unknown
    """
    path = settings_file if settings_file is not None else AppInfo().app_settings_file
    settings: dict[str, Any] = {}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ConfigError(f"Could not read settings file {path}: {exc}") from exc
        if not isinstance(loaded, dict):
            raise ConfigError(f"Settings file {path} does not contain an object")
        settings = loaded
    elif settings_file is not None:
        raise ConfigError(f"Settings file not found: {path}")

    instances = settings.get("instances") or {}
    name = instance or settings.get("current_instance") or DEFAULT_INSTANCE_NAME
    if name in instances:
        try:
            selected = msgspec.convert(instances[name], Instance)
        except msgspec.ValidationError as exc:
            raise ConfigError(f"Instance {name!r} is malformed: {exc}") from exc
    elif instance is not None:
        available = ", ".join(sorted(instances)) or "none"
        raise ConfigError(
            f"Instance {instance!r} is not configured (available: {available})"
        )
    else:
        selected = Instance()

    return HeadlessConfig(
        game_folder=_optional_path(selected.game_folder),
        config_folder=_optional_path(selected.config_folder),
        local_mods_folder=_optional_path(selected.local_folder),
        workshop_mods_folder=_optional_path(selected.workshop_folder),
        user_rules_file=AppInfo().user_rules_file,
        instance_name=name,
        options=_options_from_settings(settings),
        **_external_db_paths(settings),
    )
