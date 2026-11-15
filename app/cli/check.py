"""check subcommand: the errors and warnings the GUI shows for the active list."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any

import click

from app.cli.common import (
    ExitCode,
    echo_info,
    echo_json,
    json_option,
    load_session,
    location_options,
    mod_list_option,
    read_mod_list,
)
from app.headless.config import HeadlessConfig
from app.headless.diagnostics import ModIssues, ModListReport, check_mod_list
from app.headless.session import HeadlessSession


def _issue_json(issues: ModIssues) -> dict[str, Any]:
    data = asdict(issues)
    data["errors"] = issues.has_errors
    data["warnings"] = issues.has_warnings
    return data


def _report_json(report: ModListReport, source: Path) -> dict[str, Any]:
    return {
        "source": source,
        "game_version": report.game_version,
        "error_count": report.error_count,
        "warning_count": report.warning_count,
        "not_installed": report.not_installed,
        "listed_twice": report.listed_twice,
        "duplicate_installs": report.duplicate_installs,
        "mods": [_issue_json(issues) for issues in report.mods_with_issues],
    }


def _print_report(session: HeadlessSession, report: ModListReport) -> None:
    def names(package_ids: list[str]) -> str:
        return ", ".join(f"{session.mod_name(pid)} [{pid}]" for pid in package_ids)

    for package_id in report.not_installed:
        click.echo(
            f"ERROR   not installed: {session.mod_name(package_id)} [{package_id}]"
        )
    for package_id in report.listed_twice:
        click.echo(f"WARNING listed more than once: {package_id}")
    for issues in report.mods_with_issues:
        click.echo(f"{issues.name} [{issues.package_id}] (#{issues.position + 1})")
        lines = [
            ("ERROR  ", "missing dependencies", issues.missing_dependencies),
            ("       ", "alternatives", issues.alternative_dependencies),
            ("ERROR  ", "incompatible with", issues.incompatible_with),
            (
                "ERROR  ",
                "incompatible (per other mod's rules)",
                issues.incompatible_per_other_mods,
            ),
            ("WARNING", "should load before", issues.should_load_before),
            ("WARNING", "should load after", issues.should_load_after),
        ]
        for level, label, package_ids in lines:
            if package_ids and (label != "alternatives" or issues.missing_dependencies):
                click.echo(f"  {level} {label}: {names(package_ids)}")
        if issues.version_mismatch:
            soft = " (Waylith provides compatibility stubs for 1.6)"
            click.echo(
                "  WARNING does not list game version "
                f"{report.game_version}{soft if issues.version_mismatch_soft else ''}"
            )
        if issues.replacement is not None:
            click.echo(
                "  WARNING Use This Instead recommends: "
                f"{issues.replacement.name} [{issues.replacement.packageid}]"
            )
    echo_info(
        f"{report.error_count} errors, {report.warning_count} warnings "
        f"in {len(report.mods)} mods."
    )


CHECK_HELP = """\
Check the active mod list for the problems the GUI flags.

\b
Errors:   missing dependencies, incompatible mods, mods not installed.
Warnings: loadBefore/loadAfter rules the order violates, mods that do not
          list the game version, Use This Instead replacements, mods
          listed twice.

Package IDs are lowercase. With --json, the "mods" array holds only mods
that have an error or warning.

\b
Exit codes:
  0  no errors (warnings allowed unless --strict)
  1  configuration or file error
  3  errors found (or warnings, with --strict)

\b
Examples:
  rimsort check
  rimsort check --json --strict --mod-list Colony.rws
"""


@click.command("check", help=CHECK_HELP)
@location_options
@mod_list_option
@click.option(
    "--strict",
    is_flag=True,
    help="Also exit with code 3 when there are only warnings.",
)
@json_option
def check_command(
    config: HeadlessConfig,
    mod_list: Path | None,
    strict: bool,
    as_json: bool,
) -> None:
    source, parsed = read_mod_list(config, mod_list)
    session = load_session(config)
    report = check_mod_list(session, session.resolve(parsed.package_ids))

    if as_json:
        echo_json(_report_json(report, source))
    else:
        _print_report(session, report)

    if report.error_count or (strict and report.warning_count):
        raise SystemExit(ExitCode.CHECK_FAILED)
