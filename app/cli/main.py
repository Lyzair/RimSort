"""
Main CLI entry point for RimSort.

This module defines the Click command group and registers all subcommands.
"""

import importlib
from typing import Any

import click

from app.cli import COMMANDS
from app.utils.app_info import AppInfo


class LazyGroup(click.Group):
    """A command group that imports a subcommand's module only to run it.

    The headless subcommands never import Qt; ``build-db`` does, through the
    Steam helpers it shares with the GUI. Loading lazily keeps each command's
    imports to what it needs.
    """

    def __init__(self, *args: Any, lazy_commands: dict[str, str], **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.lazy_commands = lazy_commands

    def list_commands(self, ctx: click.Context) -> list[str]:
        return sorted([*super().list_commands(ctx), *self.lazy_commands])

    def get_command(self, ctx: click.Context, cmd_name: str) -> click.Command | None:
        target = self.lazy_commands.get(cmd_name)
        if target is None:
            return super().get_command(ctx, cmd_name)
        module_name, attribute = target.split(":")
        command = getattr(importlib.import_module(module_name), attribute)
        if not isinstance(command, click.Command):
            raise TypeError(f"{target} is not a click command")
        return command


# Passed as help= rather than a docstring: release builds strip docstrings.
CLI_HELP = """\
RimSort - RimWorld mod manager CLI

Headless tools for managing RimWorld mods: sort and check the active mod
list, inspect installed mods, import and export mod lists, and build
databases. No window is opened and no display is needed.

By default, every command uses the RimWorld instance configured in the
RimSort app (settings.json). Pass --game-folder, --config-folder and the
other location options (or --no-settings) to work without it. Run "info"
first to see what the commands will use.

Commands that read data accept --json for one machine-readable JSON
document on stdout. Messages and logs go to stderr.

\b
Global flags (processed before CLI):
  --disable-updater    Disable automatic update checks (same as RIMSORT_DISABLE_UPDATER env var)
"""


@click.group(cls=LazyGroup, lazy_commands=COMMANDS, help=CLI_HELP)
@click.version_option(version=AppInfo().app_version, prog_name="RimSort")
def cli() -> None:
    pass


if __name__ == "__main__":
    cli()
