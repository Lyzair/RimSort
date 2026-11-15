"""modlist subcommands: read, import and export mod list files.

These work on package IDs only, so they need neither the game nor the mods.
"""

from __future__ import annotations

from pathlib import Path

import click

from app.cli.common import (
    CliError,
    echo_info,
    echo_json,
    json_option,
    location_options,
    mod_list_option,
    read_mod_list,
)
from app.headless.config import HeadlessConfig
from app.headless.mod_list_io import ModListFormat, ModListIOError, write_mod_list
from app.services.mod_list_parser import (
    ModListFormatError,
    ParsedModList,
    parse_mod_list_file,
)

_FORMAT_OPTION = click.option(
    "--format",
    "file_format",
    type=click.Choice([fmt.value for fmt in ModListFormat]),
    help="File format to write. Default: json for a .json file, otherwise xml.",
)
_NO_BACKUP_OPTION = click.option(
    "--no-backup", is_flag=True, help="Do not back up a file that is replaced."
)


def _format_for(path: Path, file_format: str | None) -> ModListFormat:
    if file_format is not None:
        return ModListFormat(file_format)
    return ModListFormat.JSON if path.suffix.lower() == ".json" else ModListFormat.XML


def _write(
    destination: Path,
    parsed: ParsedModList,
    version: str,
    known_expansions: list[str],
    file_format: str | None,
    no_backup: bool,
) -> Path | None:
    try:
        return write_mod_list(
            destination,
            parsed.package_ids,
            version,
            known_expansions,
            file_format=_format_for(destination, file_format),
            backup=not no_backup,
        )
    except ModListIOError as exc:
        raise CliError(str(exc)) from exc


MODLIST_HELP = """\
Read, import and export mod lists (ModsConfig.xml, saves, RimSort JSON).
"""


@click.group("modlist", help=MODLIST_HELP)
def modlist_group() -> None:
    pass


SHOW_HELP = """\
Print the package IDs of a mod list, one per line, in load order.

Reads the instance's ModsConfig.xml, or --mod-list: a ModsConfig.xml, a
.rws save game, a .rml mod list or a RimSort JSON list.

\b
Examples:
  rimsort modlist show
  rimsort modlist show --mod-list "Saves/My Colony.rws" --json
"""


@modlist_group.command("show", help=SHOW_HELP)
@location_options
@mod_list_option
@json_option
def show_command(config: HeadlessConfig, mod_list: Path | None, as_json: bool) -> None:
    source, parsed = read_mod_list(config, mod_list)
    if as_json:
        echo_json(
            {
                "source": source,
                "format": parsed.source_format,
                "game_version": parsed.game_version,
                "known_expansions": parsed.known_expansions,
                "active_mods": parsed.package_ids,
            }
        )
        return
    for package_id in parsed.package_ids:
        click.echo(package_id)


IMPORT_HELP = """\
Make SOURCE's mod list the active one.

SOURCE may be a ModsConfig.xml, a .rws save game, a .rml mod list or a
RimSort JSON list. The instance's ModsConfig.xml is backed up, then
replaced; its game version and known expansions are kept. Mods that are
not installed are imported as listed; use "rimsort check" to find them.

\b
Example:
  rimsort modlist import "Saves/My Colony.rws"
"""


@modlist_group.command("import", help=IMPORT_HELP)
@location_options
@click.argument("source", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option(
    "--output",
    type=click.Path(dir_okay=False, path_type=Path),
    help="Write here instead of the instance's ModsConfig.xml.",
)
@_FORMAT_OPTION
@_NO_BACKUP_OPTION
@json_option
def import_command(
    config: HeadlessConfig,
    source: Path,
    output: Path | None,
    file_format: str | None,
    no_backup: bool,
    as_json: bool,
) -> None:
    try:
        parsed = parse_mod_list_file(source)
    except ModListFormatError as exc:
        raise CliError(f"Could not read {source}: {exc}") from exc
    destination = output or config.mods_config_file
    if destination is None:
        raise CliError("No ModsConfig.xml to import into. Pass --config-folder.")

    version = parsed.game_version or "Unknown"
    known_expansions = parsed.known_expansions
    if destination.is_file():
        try:
            current = parse_mod_list_file(destination)
        except ModListFormatError:
            current = None
        if current is not None:
            version = current.game_version or version
            known_expansions = current.known_expansions or known_expansions

    backup = _write(
        destination, parsed, version, known_expansions, file_format, no_backup
    )
    if as_json:
        echo_json(
            {
                "source": source,
                "written": destination,
                "backup": backup,
                "active_mods": parsed.package_ids,
            }
        )
    else:
        echo_info(f"Wrote {len(parsed.package_ids)} mods to {destination}")


EXPORT_HELP = """\
Save the active mod list to DESTINATION.

Writes RimWorld's ModsConfig.xml format (what the GUI's "Export list"
writes) or, with --format json or a .json name, RimSort's JSON list.

\b
Example:
  rimsort modlist export backup.xml
"""


@modlist_group.command("export", help=EXPORT_HELP)
@location_options
@mod_list_option
@click.argument("destination", type=click.Path(dir_okay=False, path_type=Path))
@_FORMAT_OPTION
@_NO_BACKUP_OPTION
@json_option
def export_command(
    config: HeadlessConfig,
    mod_list: Path | None,
    destination: Path,
    file_format: str | None,
    no_backup: bool,
    as_json: bool,
) -> None:
    source, parsed = read_mod_list(config, mod_list)
    backup = _write(
        destination,
        parsed,
        parsed.game_version or "Unknown",
        parsed.known_expansions,
        file_format,
        no_backup,
    )
    if as_json:
        echo_json({"source": source, "written": destination, "backup": backup})
    else:
        echo_info(f"Wrote {len(parsed.package_ids)} mods to {destination}")
