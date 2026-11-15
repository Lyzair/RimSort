"""CLI package for RimSort headless operations.

``COMMANDS`` names every subcommand and where it lives. ``app.cli.main`` loads a
subcommand's module only when it runs, and ``app.__main__`` uses the names to
route a command line to the CLI instead of the GUI, so this module must stay
free of imports.
"""

# Subcommand name -> "module:attribute" of its click command.
COMMANDS: dict[str, str] = {
    "build-db": "app.cli.build_db:build_db",
    "check": "app.cli.check:check_command",
    "info": "app.cli.info:info_command",
    "modlist": "app.cli.modlist:modlist_group",
    "mods": "app.cli.mods:mods_group",
    "sort": "app.cli.sort:sort_command",
}
