"""info subcommand: what the headless commands see, for a quick sanity check."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import click

from app.cli.common import echo_json, json_option, load_session, location_options
from app.headless.config import HeadlessConfig
from app.headless.session import HeadlessSession


def _database(path: Path | None, entries: int | None) -> dict[str, Any]:
    return {
        "path": path,
        "configured": path is not None,
        "loaded": entries is not None,
        "entries": entries,
    }


def _info(config: HeadlessConfig, session: HeadlessSession) -> dict[str, Any]:
    sources = Counter(mod.mod_type.value for mod in session.mods_metadata.values())
    return {
        "instance": config.instance_name,
        "game_version": session.game_version,
        "folders": {
            "game": config.game_folder,
            "config": config.config_folder,
            "local_mods": session.local_mods_folder,
            "workshop_mods": config.workshop_mods_folder,
        },
        "databases": {
            "community_rules": _database(
                config.community_rules_file,
                (
                    len(session.community_rules.rules)
                    if session.community_rules is not None
                    else None
                ),
            ),
            "user_rules": _database(
                config.user_rules_file,
                (
                    len(session.user_rules.rules)
                    if session.user_rules is not None
                    else None
                ),
            ),
            "steam_db": _database(
                config.steam_db_file,
                (
                    len(session.steam_db.database)
                    if session.steam_db is not None
                    else None
                ),
            ),
            "no_version_warning": _database(
                config.no_version_warning_file,
                (
                    len(session.no_version_warning)
                    if session.no_version_warning is not None
                    else None
                ),
            ),
            "use_this_instead": _database(
                config.use_this_instead_file,
                (
                    len(session.use_this_instead)
                    if session.use_this_instead is not None
                    else None
                ),
            ),
        },
        "mods": {
            "installed": len(session.mods_metadata),
            "by_source": dict(sorted(sources.items())),
            "invalid": sum(not mod.valid for mod in session.mods_metadata.values()),
            "installed_more_than_once": len(session.installed_duplicates()),
        },
        "options": {
            "sorting_algorithm": config.options.sorting_algorithm.value,
            "use_moddependencies_as_loadTheseBefore": (
                config.options.use_moddependencies_as_loadTheseBefore
            ),
            "use_alternative_package_ids_as_satisfying_dependencies": (
                config.options.use_alternative_package_ids_as_satisfying_dependencies
            ),
            "prefer_versioned_about_tags": config.options.prefer_versioned_about_tags,
            "case_insensitive_about_xml_lookup": (
                config.options.case_insensitive_about_xml_lookup
            ),
        },
    }


def _print_info(info: dict[str, Any]) -> None:
    click.echo(f"instance: {info['instance']}")
    click.echo(f"game version: {info['game_version']}")
    for name, folder in info["folders"].items():
        click.echo(f"{name.replace('_', ' ')} folder: {folder or '-'}")
    for name, database in info["databases"].items():
        if not database["configured"]:
            state = "off"
        elif database["loaded"]:
            state = f"{database['entries']} entries ({database['path']})"
        else:
            state = f"NOT FOUND ({database['path']})"
        click.echo(f"{name.replace('_', ' ')}: {state}")
    mods = info["mods"]
    by_source = ", ".join(
        f"{count} {name}" for name, count in mods["by_source"].items()
    )
    click.echo(f"mods: {mods['installed']} installed ({by_source})")
    click.echo(f"invalid mod folders: {mods['invalid']}")
    click.echo(f"installed more than once: {mods['installed_more_than_once']}")


INFO_HELP = """\
Show the folders, databases and options the commands will use.

Run this first to confirm the game is found and the rule databases load:
a database that is configured but NOT FOUND is silently skipped by sort
and check.

\b
Example:
  rimsort info --json
"""


@click.command("info", help=INFO_HELP)
@location_options
@json_option
def info_command(config: HeadlessConfig, as_json: bool) -> None:
    session = load_session(config)
    info = _info(config, session)
    if as_json:
        echo_json(info)
    else:
        _print_info(info)
