"""Options, output and exit codes shared by the headless subcommands.

Every subcommand that reads mods takes the same location options. Each one
falls back to the RimSort instance configured in ``settings.json``, so a
configured RimSort needs no options at all, while scripts can pass everything
explicitly with ``--no-settings``.
"""

from __future__ import annotations

import functools
import json
import sys
from collections.abc import Callable
from dataclasses import replace
from enum import IntEnum
from pathlib import Path
from typing import Any

import click
from loguru import logger

from app.headless.config import (
    ConfigError,
    HeadlessConfig,
    MetadataOptions,
    load_config_from_settings,
)
from app.headless.session import HeadlessSession, SessionError
from app.services.mod_list_parser import (
    ModListFormatError,
    ParsedModList,
    parse_mod_list_file,
)


class ExitCode(IntEnum):
    """Process exit codes of the headless subcommands."""

    OK = 0
    # Bad configuration, unreadable or unwritable files.
    ERROR = 1
    # Invalid command line (click's own code).
    USAGE = 2
    # A check failed: sort --check found an unsorted list, or check found
    # errors (or warnings with --strict).
    CHECK_FAILED = 3
    # Sorting is impossible because of a dependency loop.
    DEPENDENCY_LOOP = 4


class CliError(click.ClickException):
    """A user-facing failure that exits with :attr:`ExitCode.ERROR`."""

    exit_code = ExitCode.ERROR


DISABLED = "none"


class _OptionalFile(click.ParamType[Path | str]):
    """A file path, or the word "none" to switch a database off."""

    name = "FILE|none"

    def convert(
        self, value: Any, param: click.Parameter | None, ctx: click.Context | None
    ) -> Path | str:
        if isinstance(value, Path) or value == DISABLED:
            return value
        if str(value).lower() == DISABLED:
            return DISABLED
        path = Path(value).expanduser()
        if not path.is_file():
            self.fail(f"File does not exist: {path}", param, ctx)
        return path


def _folder(envvar: str) -> dict[str, Any]:
    return {
        "type": click.Path(file_okay=False, path_type=Path),
        "envvar": envvar,
        "default": None,
    }


_LOCATION_OPTIONS: list[Callable[[Callable[..., Any]], Callable[..., Any]]] = [
    click.option(
        "--settings-file",
        type=click.Path(dir_okay=False, path_type=Path),
        envvar="RIMSORT_SETTINGS_FILE",
        help="RimSort settings.json to take defaults from. Default: RimSort's own.",
    ),
    click.option(
        "--instance",
        envvar="RIMSORT_INSTANCE",
        help="RimSort instance to use. Default: the active instance.",
    ),
    click.option(
        "--no-settings",
        is_flag=True,
        help="Ignore settings.json; use only the locations given as options.",
    ),
    click.option(
        "--game-folder",
        help="RimWorld installation folder (the one containing Data/).",
        **_folder("RIMSORT_GAME_FOLDER"),
    ),
    click.option(
        "--config-folder",
        help="RimWorld Config folder (the one containing ModsConfig.xml).",
        **_folder("RIMSORT_CONFIG_FOLDER"),
    ),
    click.option(
        "--local-mods-folder",
        help="Local mods folder. Default: the game folder's Mods/.",
        **_folder("RIMSORT_LOCAL_MODS_FOLDER"),
    ),
    click.option(
        "--workshop-mods-folder",
        help="Steam Workshop mods folder (.../workshop/content/294100).",
        **_folder("RIMSORT_WORKSHOP_MODS_FOLDER"),
    ),
    click.option(
        "--community-rules",
        type=_OptionalFile(),
        envvar="RIMSORT_COMMUNITY_RULES",
        help="Community Rules database (communityRules.json), or 'none'.",
    ),
    click.option(
        "--steam-db",
        type=_OptionalFile(),
        envvar="RIMSORT_STEAM_DB",
        help="Steam Workshop database (steamDB.json), or 'none'.",
    ),
    click.option(
        "--user-rules",
        type=_OptionalFile(),
        envvar="RIMSORT_USER_RULES",
        help="User rules file (userRules.json), or 'none'.",
    ),
    click.option(
        "--no-version-warning-db",
        type=_OptionalFile(),
        envvar="RIMSORT_NO_VERSION_WARNING_DB",
        help="No Version Warning database (ModIdsToFix.xml), or 'none'.",
    ),
    click.option(
        "--use-this-instead-db",
        type=_OptionalFile(),
        envvar="RIMSORT_USE_THIS_INSTEAD_DB",
        help="Use This Instead database (replacements.json.gz), or 'none'.",
    ),
    click.option(
        "-v",
        "--verbose",
        count=True,
        help="Log more to stderr: -v warnings, -vv info, -vvv debug.",
    ),
]

# CLI option name -> HeadlessConfig field.
_LOCATION_FIELDS = {
    "game_folder": "game_folder",
    "config_folder": "config_folder",
    "local_mods_folder": "local_mods_folder",
    "workshop_mods_folder": "workshop_mods_folder",
    "community_rules": "community_rules_file",
    "steam_db": "steam_db_file",
    "user_rules": "user_rules_file",
    "no_version_warning_db": "no_version_warning_file",
    "use_this_instead_db": "use_this_instead_file",
}


def configure_logging(verbose: int) -> None:
    """Send log records to stderr only, so stdout stays machine-readable."""
    level = {0: "ERROR", 1: "WARNING", 2: "INFO"}.get(verbose, "DEBUG")
    logger.remove()
    logger.add(sys.stderr, level=level, format="{level}: {message}")


def build_config(
    settings_file: Path | None,
    instance: str | None,
    no_settings: bool,
    locations: dict[str, Any],
) -> HeadlessConfig:
    """Combine settings.json defaults with the location options.

    :raises CliError: If the settings file or instance cannot be used
    """
    if no_settings:
        config = HeadlessConfig(options=MetadataOptions())
    else:
        try:
            config = load_config_from_settings(settings_file, instance)
        except ConfigError as exc:
            raise CliError(str(exc)) from exc
    overrides: dict[str, Any] = {}
    for option, field_name in _LOCATION_FIELDS.items():
        value = locations.get(option)
        if value is None:
            continue
        overrides[field_name] = None if value == DISABLED else value
    return replace(config, **overrides)


def location_options(func: Callable[..., Any]) -> Callable[..., Any]:
    """Add the shared location options; the command receives ``config``."""

    @functools.wraps(func)
    def wrapper(
        *args: Any,
        settings_file: Path | None,
        instance: str | None,
        no_settings: bool,
        verbose: int,
        **kwargs: Any,
    ) -> Any:
        configure_logging(verbose)
        locations = {option: kwargs.pop(option) for option in _LOCATION_FIELDS}
        config = build_config(settings_file, instance, no_settings, locations)
        return func(*args, config=config, **kwargs)

    decorated: Callable[..., Any] = wrapper
    for option in reversed(_LOCATION_OPTIONS):
        decorated = option(decorated)
    return decorated


def mod_list_option(func: Callable[..., Any]) -> Callable[..., Any]:
    """Add ``--mod-list``: read the active mods from a file instead."""
    return click.option(
        "--mod-list",
        type=click.Path(exists=True, dir_okay=False, path_type=Path),
        help=(
            "Mod list to use instead of the instance's ModsConfig.xml: a "
            "ModsConfig.xml, .rws save, .rml mod list or RimSort JSON list."
        ),
    )(func)


def sort_options(func: Callable[..., Any]) -> Callable[..., Any]:
    """Add the switches that change how dependencies feed the sort."""
    func = click.option(
        "--dependencies-as-load-after/--no-dependencies-as-load-after",
        "dependencies_as_load_after",
        default=None,
        help=(
            "Treat modDependencies as loadAfter rules. Default: the RimSort "
            "setting (off unless enabled in RimSort)."
        ),
    )(func)
    return click.option(
        "--alternative-package-ids/--no-alternative-package-ids",
        "alternative_package_ids",
        default=None,
        help=(
            "Accept a dependency's alternativePackageIds as satisfying it. "
            "Default: the RimSort setting (on)."
        ),
    )(func)


def apply_sort_options(
    config: HeadlessConfig,
    dependencies_as_load_after: bool | None,
    alternative_package_ids: bool | None,
) -> HeadlessConfig:
    """Return a config with the sort switches from the command line applied."""
    options = config.options
    if dependencies_as_load_after is not None:
        options = replace(
            options,
            use_moddependencies_as_loadTheseBefore=dependencies_as_load_after,
        )
    if alternative_package_ids is not None:
        options = replace(
            options,
            use_alternative_package_ids_as_satisfying_dependencies=(
                alternative_package_ids
            ),
        )
    return replace(config, options=options)


def json_option(func: Callable[..., Any]) -> Callable[..., Any]:
    return click.option(
        "--json",
        "as_json",
        is_flag=True,
        help="Print one JSON document to stdout instead of text.",
    )(func)


def load_session(config: HeadlessConfig) -> HeadlessSession:
    """Load mod metadata, turning configuration problems into CLI errors."""
    try:
        return HeadlessSession.load(config)
    except SessionError as exc:
        raise CliError(str(exc)) from exc


def read_mod_list(
    config: HeadlessConfig, mod_list: Path | None
) -> tuple[Path, ParsedModList]:
    """Read ``--mod-list``, or the instance's ModsConfig.xml without it.

    :return: The file that was read, and its contents
    :raises CliError: If no list is configured or the file is unreadable
    """
    path = mod_list or config.mods_config_file
    if path is None:
        raise CliError(
            "No mod list to read. Pass --mod-list, --config-folder, or "
            "configure an instance in RimSort."
        )
    try:
        return path, parse_mod_list_file(path)
    except ModListFormatError as exc:
        raise CliError(f"Could not read {path}: {exc}") from exc


def echo_json(data: Any) -> None:
    """Print a JSON document to stdout."""
    click.echo(json.dumps(data, indent=2, ensure_ascii=False, default=str))


def echo_info(message: str) -> None:
    """Print a human-oriented note to stderr, keeping stdout for results."""
    click.echo(message, err=True)
