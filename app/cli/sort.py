"""sort subcommand: sort the active mod list with RimSort's sorter."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import click

from app.cli.common import (
    CliError,
    ExitCode,
    apply_sort_options,
    echo_info,
    echo_json,
    json_option,
    load_session,
    location_options,
    mod_list_option,
    read_mod_list,
    sort_options,
)
from app.headless.config import HeadlessConfig
from app.headless.mod_list_io import ModListFormat, ModListIOError, write_mod_list
from app.headless.session import HeadlessSession
from app.headless.sorting import SortOutcome, sort_mod_list
from app.services.mod_list_parser import ParsedModList
from app.utils.constants import RIMWORLD_PACKAGE_IDS, SortMethod

# Formats that can be written back in place; save games and .rml lists cannot.
_WRITABLE_FORMATS = {
    "mods_config_xml": ModListFormat.XML,
    "rimsort_json": ModListFormat.JSON,
}


@dataclass
class _ResultEntry:
    config_id: str
    package_id: str
    name: str
    path: str | None
    previous_position: int | None


def _result_entries(
    session: HeadlessSession,
    parsed: ParsedModList,
    outcome: SortOutcome,
    missing: list[str],
    drop_missing: bool,
) -> list[_ResultEntry]:
    """The sorted mods, with mods that are not installed placed back in.

    A mod that is not installed has no rules to sort by, so it stays right
    after the installed mod it followed before sorting.
    """
    missing_ids = set(missing)
    # Installed package ID (None: start of list) -> (listed ID, package ID).
    followers: dict[str | None, list[tuple[str, str]]] = {}
    previous: str | None = None
    seen: set[str] = set()
    for raw in parsed.package_ids:
        listed = raw.strip()
        key = listed.lower()
        if not key or key in seen:
            continue
        seen.add(key)
        package_id = key.removesuffix("_steam")
        if package_id in missing_ids:
            if not drop_missing:
                followers.setdefault(previous, []).append((listed, package_id))
        else:
            previous = package_id

    original_positions = {
        entry.path: index for index, entry in enumerate(outcome.original)
    }

    def missing_entries(after: str | None) -> list[_ResultEntry]:
        return [
            _ResultEntry(
                config_id=listed,
                package_id=package_id,
                name=session.mod_name(package_id),
                path=None,
                previous_position=None,
            )
            for listed, package_id in followers.get(after, [])
        ]

    result = missing_entries(None)
    for entry in outcome.mod_list:
        mod = session.mods_metadata.get(entry.path)
        result.append(
            _ResultEntry(
                config_id=entry.config_id,
                package_id=str(entry.package_id),
                name=mod.name if mod is not None else str(entry.package_id),
                path=entry.path,
                previous_position=original_positions.get(entry.path),
            )
        )
        result.extend(missing_entries(str(entry.package_id)))
    return result


def _version_and_expansions(
    session: HeadlessSession, parsed: ParsedModList
) -> tuple[str, list[str]]:
    """The version and knownExpansions values to write with the list."""
    if parsed.source_format in _WRITABLE_FORMATS:
        return parsed.game_version or session.game_version, parsed.known_expansions
    installed_expansions = [
        package_id
        for package_id in RIMWORLD_PACKAGE_IDS[1:]
        if package_id in session.packageid_to_paths
    ]
    return session.game_version, installed_expansions


def _target(
    write: bool,
    output: Path | None,
    file_format: str | None,
    source: Path,
    parsed: ParsedModList,
) -> tuple[Path, ModListFormat] | None:
    if output is not None:
        if file_format is not None:
            return output, ModListFormat(file_format)
        suffix_format = ModListFormat.JSON if output.suffix == ".json" else None
        return output, suffix_format or ModListFormat.XML
    if write:
        writable = _WRITABLE_FORMATS.get(parsed.source_format)
        if writable is None:
            raise CliError(
                f"Cannot write back to {source} ({parsed.source_format}); "
                "use --output to write the sorted list to a new file."
            )
        return source, writable
    return None


def _rule_counts(session: HeadlessSession) -> dict[str, int | None]:
    return {
        "community_rules": (
            len(session.community_rules.rules)
            if session.community_rules is not None
            else None
        ),
        "user_rules": (
            len(session.user_rules.rules) if session.user_rules is not None else None
        ),
    }


SORT_HELP = """\
Sort the active mod list the way RimSort's Sort button does.

Reads the active mods (the instance's ModsConfig.xml, or --mod-list),
applies About.xml, community and user rules in RimSort's tiers, and prints
the sorted package IDs, one per line. Nothing is written unless --write or
--output is given; a replaced file is backed up next to itself first.

\b
Exit codes:
  0  sorted (or already in order)
  1  configuration or file error
  3  --check: the list is not in sorted order
  4  a dependency loop makes sorting impossible

\b
Examples:
  rimsort sort                         # print the sorted order
  rimsort sort --check                 # exit 3 if not sorted
  rimsort sort --write                 # sort ModsConfig.xml in place
  rimsort sort --json --mod-list Colony.rws --output sorted.xml
"""


@click.command("sort", help=SORT_HELP)
@location_options
@mod_list_option
@sort_options
@click.option(
    "--method",
    type=click.Choice([method.value for method in SortMethod], case_sensitive=False),
    help="Sorting algorithm. Default: the RimSort setting (Topological).",
)
@click.option(
    "--check",
    is_flag=True,
    help="Write nothing; exit with code 3 if sorting would change the order.",
)
@click.option(
    "--write",
    is_flag=True,
    help="Write the sorted order back to the mod list that was read.",
)
@click.option(
    "--output",
    type=click.Path(dir_okay=False, path_type=Path),
    help="Write the sorted list to this file instead of the one that was read.",
)
@click.option(
    "--format",
    "file_format",
    type=click.Choice([fmt.value for fmt in ModListFormat]),
    help="Format for --output. Default: json for a .json file, otherwise xml.",
)
@click.option(
    "--drop-missing",
    is_flag=True,
    help=(
        "Leave mods that are not installed out of the result, as the GUI "
        "does. Default: keep each one after the mod it followed."
    ),
)
@click.option(
    "--no-backup",
    is_flag=True,
    help="Do not back up the file that --write or --output replaces.",
)
@json_option
def sort_command(
    config: HeadlessConfig,
    mod_list: Path | None,
    dependencies_as_load_after: bool | None,
    alternative_package_ids: bool | None,
    method: str | None,
    check: bool,
    write: bool,
    output: Path | None,
    file_format: str | None,
    drop_missing: bool,
    no_backup: bool,
    as_json: bool,
) -> None:
    if check and (write or output is not None):
        raise click.UsageError("--check cannot be combined with --write/--output")
    if file_format is not None and output is None:
        raise click.UsageError("--format only applies to --output")

    config = apply_sort_options(
        config, dependencies_as_load_after, alternative_package_ids
    )
    source, parsed = read_mod_list(config, mod_list)
    target = _target(write, output, file_format, source, parsed)
    session = load_session(config)
    resolved = session.resolve(parsed.package_ids)
    sort_method = SortMethod(method) if method else None
    outcome = sort_mod_list(session, resolved, sort_method)
    entries = _result_entries(session, parsed, outcome, resolved.missing, drop_missing)
    changed = outcome.changed or (drop_missing and bool(resolved.missing))

    written: Path | None = None
    backup: Path | None = None
    # --write leaves an already sorted file alone; --output always writes.
    if outcome.success and target is not None and (changed or output is not None):
        version, expansions = _version_and_expansions(session, parsed)
        try:
            backup = write_mod_list(
                target[0],
                [entry.config_id for entry in entries],
                version,
                expansions,
                file_format=target[1],
                backup=not no_backup,
            )
        except ModListIOError as exc:
            raise CliError(str(exc)) from exc
        written = target[0]

    if as_json:
        echo_json(
            _json_report(session, source, outcome, entries, resolved.missing, changed)
            | {
                "method": (sort_method or config.options.sorting_algorithm).value,
                "written": written,
                "backup": backup,
            }
        )
    else:
        _print_text(outcome, entries, resolved.missing, changed, check, written)

    if not outcome.success:
        raise SystemExit(ExitCode.DEPENDENCY_LOOP)
    if check and changed:
        raise SystemExit(ExitCode.CHECK_FAILED)


def _json_report(
    session: HeadlessSession,
    source: Path,
    outcome: SortOutcome,
    entries: list[_ResultEntry],
    missing: list[str],
    changed: bool,
) -> dict[str, Any]:
    return {
        "success": outcome.success,
        "changed": changed,
        "source": source,
        "game_version": session.game_version,
        "rules": _rule_counts(session),
        "moved": len(outcome.moves()),
        "not_installed": missing,
        "cycles": outcome.cycles,
        "order": [
            {
                "position": position,
                "previous_position": entry.previous_position,
                "package_id": entry.package_id,
                "config_id": entry.config_id,
                "name": entry.name,
                "installed": entry.path is not None,
                "path": entry.path,
            }
            for position, entry in enumerate(entries)
        ],
    }


def _print_text(
    outcome: SortOutcome,
    entries: list[_ResultEntry],
    missing: list[str],
    changed: bool,
    check: bool,
    written: Path | None,
) -> None:
    if not outcome.success:
        echo_info("Cannot sort: these mods depend on each other in a loop:")
        for cycle in outcome.cycles:
            echo_info("  " + " -> ".join([*cycle, cycle[0]]))
        return
    if missing:
        echo_info(f"{len(missing)} listed mods are not installed: {', '.join(missing)}")
    if not changed:
        echo_info(f"Already sorted ({len(entries)} mods).")
    else:
        echo_info(f"{len(outcome.moves())} of {len(entries)} mods change position.")
    if written is not None:
        echo_info(f"Wrote {written}")
    elif not check:
        for entry in entries:
            click.echo(entry.config_id)
