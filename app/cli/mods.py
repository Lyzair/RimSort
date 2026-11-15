"""mods subcommands: list installed mods and show one mod's metadata and rules."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path
from typing import Any

import click

from app.cli.common import (
    CliError,
    echo_json,
    json_option,
    load_session,
    location_options,
    mod_list_option,
    read_mod_list,
)
from app.headless.config import HeadlessConfig
from app.headless.diagnostics import (
    find_replacement,
    is_soft_version_mismatch,
    is_version_mismatch,
)
from app.headless.session import HeadlessSession
from app.models.metadata.metadata_structure import (
    AboutXmlMod,
    BaseRules,
    ListedMod,
    Rules,
)


def _ids(package_ids: Iterable[object]) -> list[str]:
    return sorted(str(package_id) for package_id in package_ids)


def _mod_summary(
    session: HeadlessSession, path: str, mod: ListedMod, position: int | None
) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "package_id": str(mod.package_id) if isinstance(mod, AboutXmlMod) else None,
        "name": mod.name,
        "path": path,
        "source": mod.mod_type.value,
        "valid": mod.valid,
        "active": position is not None,
        "position": position,
        "supported_versions": sorted(mod.supported_versions),
        "published_file_id": mod.published_file_id,
    }
    if isinstance(mod, AboutXmlMod):
        summary |= {
            "authors": [str(author) for author in mod.authors],
            "version": mod.mod_version or None,
            "url": mod.url or None,
            "version_mismatch": is_version_mismatch(
                mod, session.game_version, session.no_version_warning
            ),
        }
    return summary


def _active_positions(
    session: HeadlessSession, config: HeadlessConfig, mod_list: Path | None
) -> dict[str, int] | None:
    """Active mods' positions by path, or None when there is no mod list."""
    if mod_list is None and (
        config.mods_config_file is None or not config.mods_config_file.is_file()
    ):
        return None
    _source, parsed = read_mod_list(config, mod_list)
    resolved = session.resolve(parsed.package_ids)
    return {entry.path: index for index, entry in enumerate(resolved.mod_list)}


MODS_HELP = """\
Inspect installed mods: their metadata, rules and active state.
"""


@click.group("mods", help=MODS_HELP)
def mods_group() -> None:
    pass


LIST_HELP = """\
List installed mods (local, Workshop, SteamCMD and the game's own).

Text output is one mod per line: package ID, a tab, the name. Active mods
come first in load order, then the rest by name.

\b
Examples:
  rimsort mods list --active
  rimsort mods list --search harmony --json
"""


@mods_group.command("list", help=LIST_HELP)
@location_options
@mod_list_option
@click.option(
    "--active",
    "state",
    flag_value="active",
    help="Only active mods, in load order.",
)
@click.option("--inactive", "state", flag_value="inactive", help="Only inactive mods.")
@click.option(
    "--search",
    help="Only mods whose name, package ID or author contains this text.",
)
@json_option
def list_command(
    config: HeadlessConfig,
    mod_list: Path | None,
    state: str | None,
    search: str | None,
    as_json: bool,
) -> None:
    session = load_session(config)
    positions = _active_positions(session, config, mod_list)
    if positions is None and state is not None:
        raise CliError("--active/--inactive need a mod list (--config-folder)")
    positions = positions or {}

    needle = search.lower() if search else None
    rows: list[dict[str, Any]] = []
    for path, mod in session.mods_metadata.items():
        position = positions.get(path)
        if state == "active" and position is None:
            continue
        if state == "inactive" and position is not None:
            continue
        summary = _mod_summary(session, path, mod, position)
        haystack = " ".join(
            [mod.name, summary["package_id"] or "", *summary.get("authors", [])]
        ).lower()
        if needle and needle not in haystack:
            continue
        rows.append(summary)
    rows.sort(
        key=lambda row: (
            row["position"] is None,
            row["position"] or 0,
            row["name"].lower(),
        )
    )

    if as_json:
        echo_json({"game_version": session.game_version, "mods": rows})
        return
    for row in rows:
        click.echo(f"{row['package_id'] or '-'}\t{row['name']}")


def _rules_json(rules: BaseRules) -> dict[str, Any]:
    data: dict[str, Any] = {
        "load_after": _ids(rules.load_after),
        "load_before": _ids(rules.load_before),
        "incompatible_with": _ids(rules.incompatible_with),
        "dependencies": [
            {
                "package_id": str(package_id),
                "name": dependency.name,
                "alternative_package_ids": _ids(dependency.alternative_package_ids),
            }
            for package_id, dependency in sorted(rules.dependencies.items())
        ],
    }
    if isinstance(rules, Rules):
        data |= {"load_top": rules.load_first, "load_bottom": rules.load_last}
    return data


def _mod_details(
    session: HeadlessSession, path: str, mod: AboutXmlMod
) -> dict[str, Any]:
    replacement = find_replacement(mod, session.use_this_instead)
    return _mod_summary(session, path, mod, None) | {
        "description": mod.description,
        "version_mismatch_soft": is_soft_version_mismatch(
            mod, session.game_version, session.no_version_warning
        ),
        "replacement": asdict(replacement) if replacement is not None else None,
        "rules": {
            "about_xml": _rules_json(mod.about_rules),
            "community": _rules_json(mod.community_rules),
            "user": _rules_json(mod.user_rules),
            "merged": _rules_json(mod.overall_rules),
        },
    }


SHOW_HELP = """\
Show metadata and load order rules of installed mods.

Rules are listed per source (About.xml, community rules, user rules) and
merged, the way the sorter sees them. A package ID installed in several
folders shows every copy. Exits with code 1 if any ID is not installed.

\b
Example:
  rimsort mods show brrainz.harmony ludeon.rimworld --json
"""


@mods_group.command("show", help=SHOW_HELP)
@location_options
@click.argument("package_ids", nargs=-1, required=True)
@json_option
def show_command(
    config: HeadlessConfig, package_ids: tuple[str, ...], as_json: bool
) -> None:
    session = load_session(config)
    found: list[dict[str, Any]] = []
    unknown: list[str] = []
    for package_id in package_ids:
        paths = sorted(session.packageid_to_paths.get(package_id.lower(), ()))
        if not paths:
            unknown.append(package_id)
        for path in paths:
            mod = session.mods_metadata[path]
            if isinstance(mod, AboutXmlMod):
                found.append(_mod_details(session, path, mod))

    if as_json:
        echo_json(
            {"game_version": session.game_version, "mods": found, "unknown": unknown}
        )
    else:
        for details in found:
            _print_details(details)
    if unknown:
        raise CliError(f"Not installed: {', '.join(unknown)}")


def _print_details(details: dict[str, Any]) -> None:
    click.echo(f"{details['name']} [{details['package_id']}]")
    for key in ("path", "source", "version", "authors", "supported_versions"):
        value = details.get(key)
        if isinstance(value, list):
            value = ", ".join(value)
        if value:
            click.echo(f"  {key.replace('_', ' ')}: {value}")
    merged = details["rules"]["merged"]
    for key in ("load_after", "load_before", "incompatible_with"):
        if merged[key]:
            click.echo(f"  {key.replace('_', ' ')}: {', '.join(merged[key])}")
    if merged["dependencies"]:
        dependencies = ", ".join(dep["package_id"] for dep in merged["dependencies"])
        click.echo(f"  dependencies: {dependencies}")
    for key in ("load_top", "load_bottom"):
        if merged[key]:
            click.echo(f"  {key.replace('_', ' ')}: yes")
    if details["replacement"]:
        replacement = details["replacement"]
        click.echo(
            f"  use this instead: {replacement['name']} [{replacement['packageid']}]"
        )
    click.echo()
