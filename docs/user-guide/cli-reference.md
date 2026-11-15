---
title: CLI Reference
nav_order: 8
layout: default
parent: User Guide
permalink: user-guide/cli-reference
---
# CLI Reference

{: .no_toc}

RimSort provides a command-line interface for headless operation of key features. This enables automation workflows, CI/CD integration, and scripting without requiring the graphical interface.

## Table of Contents

{: .no_toc .text-delta }

1. TOC
{:toc}

## Overview

The RimSort CLI is designed for users who need to automate RimSort functionality in headless environments. Unlike the graphical interface, the CLI:

- **Requires no display server** - Perfect for Docker containers, remote servers, and CI/CD pipelines
- **Provides structured exit codes** - Enables reliable error handling in scripts and automation
- **Supports environment variables** - Securely configure credentials without exposing them in command history
- **Does not launch the GUI** - Operates headlessly without opening any windows. The mod list commands do not load Qt at all; `build-db` imports PySide6 but creates no window
- **Prints machine-readable output** - Every command that reads data accepts `--json` and prints exactly one JSON document to stdout, while messages and logs go to stderr

Currently available commands:

- `info` - Show the folders, databases and options the other commands use
- `sort` - Sort the active mod list, like the Sort button
- `check` - List the errors and warnings the active mod list shows in the GUI
- `mods list` / `mods show` - Inspect installed mods, their metadata and load order rules
- `modlist show` / `modlist import` / `modlist export` - Read, import and export mod lists
- `build-db` - Build Steam Workshop metadata databases

## Running the CLI

If you have RimSort installed from a release build:

```bash
./RimSort build-db --help
```

or on windows:

```bash
RimSort.exe build-db --help
```

If you're running from source:

```bash
python -m app build-db --help

# Or with uv:
uv run python -m app build-db --help
```

From source, `python -m app.cli` runs the same commands without importing the GUI at all:

```bash
uv run python -m app.cli sort --help
```

## Choosing the RimWorld instance

The `info`, `sort`, `check`, `mods` and `modlist` commands read the same locations the GUI uses. By default they take them from the active instance in RimSort's `settings.json`, so if RimSort is set up, no options are needed. Every location can be overridden on the command line or with an environment variable:

| Option | Environment variable | Description |
|--------|----------------------|-------------|
| `--instance NAME` | `RIMSORT_INSTANCE` | Use another instance from `settings.json`. |
| `--settings-file PATH` | `RIMSORT_SETTINGS_FILE` | Read a different `settings.json`. |
| `--no-settings` | | Ignore `settings.json`; only the options below are used. |
| `--game-folder PATH` | `RIMSORT_GAME_FOLDER` | RimWorld installation (the folder containing `Data`). |
| `--config-folder PATH` | `RIMSORT_CONFIG_FOLDER` | RimWorld `Config` folder (the folder containing `ModsConfig.xml`). |
| `--local-mods-folder PATH` | `RIMSORT_LOCAL_MODS_FOLDER` | Local mods. Default: the game's `Mods` folder. |
| `--workshop-mods-folder PATH` | `RIMSORT_WORKSHOP_MODS_FOLDER` | Steam Workshop mods (`.../workshop/content/294100`). |
| `--community-rules FILE` | `RIMSORT_COMMUNITY_RULES` | Community Rules database (`communityRules.json`). |
| `--steam-db FILE` | `RIMSORT_STEAM_DB` | Steam Workshop database (`steamDB.json`). |
| `--user-rules FILE` | `RIMSORT_USER_RULES` | User rules (`userRules.json`). |
| `--no-version-warning-db FILE` | `RIMSORT_NO_VERSION_WARNING_DB` | No Version Warning database (`ModIdsToFix.xml`). |
| `--use-this-instead-db FILE` | `RIMSORT_USE_THIS_INSTEAD_DB` | Use This Instead database (`replacements.json.gz`). |

Pass `none` instead of a file to switch a database off. Add `-v` (up to `-vvv`) to log more to stderr.

{: .note}
> A database that is configured but missing is skipped without an error, as in the GUI. Run `info` to see which databases were loaded.

Commands that work on the active mod list read the instance's `ModsConfig.xml`. Pass `--mod-list FILE` to use another list instead: a `ModsConfig.xml`, a `.rws` save game, a `.rml` mod list or a RimSort JSON list.

## Exit codes

| Code | Meaning |
|------|---------|
| 0 | Success |
| 1 | Configuration or file error (message on stderr) |
| 2 | Invalid command line |
| 3 | A check failed: `sort --check` found an unsorted list, or `check` found errors (or warnings with `--strict`) |
| 4 | `sort` found a dependency loop and could not sort |

## Using the CLI from scripts and agents

- Pass `--json` and parse stdout; never parse the text output, which is meant for people.
- Check the exit code before reading the result. On exit code 1 stdout is empty and the reason is on stderr.
- Use `sort --check` or `check` to decide, then `sort --write` to act. Writes replace the file in one step and keep a timestamped `.bak` copy.
- Pass the locations explicitly (`--no-settings --game-folder ... --config-folder ...`) when the script must not depend on how RimSort is set up.

## Commands

### `info`

Shows the instance, game version, folders, databases (with how many entries each loaded) and sorting options the other commands use. Run it first when setting up a script.

```bash
RimSort info
RimSort info --json
```

### `sort`

Sorts the active mod list with the same algorithm, rules and options as the Sort button: `About.xml` rules, the Community Rules database and your user rules, applied in RimSort's tiers (see [Sorting Algorithms](sorting-algorithms)). The algorithm and the dependency switches default to your RimSort settings.

By default `sort` writes nothing and prints the sorted package IDs, one per line.

```bash
# Print the sorted order
RimSort sort

# Fail (exit code 3) if the list is not sorted, e.g. in CI
RimSort sort --check

# Sort the instance's ModsConfig.xml in place (a backup is written next to it first)
RimSort sort --write

# Sort the mods of a save game into a new file
RimSort sort --mod-list "Saves/My Colony.rws" --output sorted.xml
```

| Option | Description |
|--------|-------------|
| `--method [Alphabetical\|Topological]` | Sorting algorithm. Default: your setting. |
| `--check` | Write nothing; exit with code 3 if sorting would change the order. |
| `--write` | Write the result back to the list that was read. Not possible for save games and `.rml` lists. |
| `--output FILE` | Write the result to `FILE` instead. |
| `--format [xml\|json]` | Format for `--output`. Default: `json` for a `.json` file, otherwise `xml`. |
| `--drop-missing` | Leave mods that are not installed out of the result, as the GUI does. By default each stays right after the mod it followed. |
| `--no-backup` | Do not back up the file that is replaced. |
| `--dependencies-as-load-after / --no-dependencies-as-load-after` | Treat `modDependencies` as load order rules. |
| `--alternative-package-ids / --no-alternative-package-ids` | Accept a dependency's `alternativePackageIds`. |
| `--json` | Print a report with the new order, each mod's previous position, mods that are not installed and any dependency loops. |

When mods depend on each other in a loop, nothing is written and the command exits with code 4, listing each loop.

### `check`

Lists the problems the active mod list shows in the GUI:

- **Errors**: missing dependencies, incompatible mods, and mods that are not installed
- **Warnings**: `loadBefore`/`loadAfter` rules the current order violates, mods that do not list the game version, Use This Instead replacements, and mods listed twice

```bash
RimSort check
RimSort check --json --strict
```

The command exits with code 3 when there are errors, or with `--strict` when there are warnings.

### `mods`

`mods list` lists installed mods (local, Steam Workshop, SteamCMD and the game's own content). Active mods come first, in load order. `--active`, `--inactive` and `--search TEXT` filter the list.

`mods show PACKAGE_ID...` shows a mod's metadata and its load order rules, per source (`About.xml`, community rules, user rules) and merged the way the sorter sees them.

```bash
RimSort mods list --active
RimSort mods show brrainz.harmony --json
```

### `modlist`

These commands only read and write package IDs, so they do not need the game folder.

| Command | Description |
|---------|-------------|
| `modlist show` | Print the package IDs of the active list, or of `--mod-list FILE`. |
| `modlist import FILE` | Make `FILE`'s list (a `ModsConfig.xml`, `.rws` save, `.rml` list or RimSort JSON list) the active one. The current `ModsConfig.xml` is backed up and its game version and known expansions are kept. |
| `modlist export FILE` | Save the active list to `FILE`, as `ModsConfig.xml` XML or, for a `.json` name or `--format json`, RimSort JSON. |

```bash
RimSort modlist import "Saves/My Colony.rws"
RimSort modlist export my-list.json
```

### `build-db`

Build a Steam Workshop metadata database by querying the Steam WebAPI. The resulting database contains mod names, URLs, dependencies, and optional DLC requirements in a JSON format compatible with RimSort and RimPy.

#### Prerequisites

**Steam WebAPI Key**
{: .d-inline-block}
Required
{: .label .label-red }

{: .important }
For detailed instructions on obtaining your Steam WebAPI key, see the [DB Builder guide](db-builder#how-to-obtain-your-steam-webapi-key-for-use-with-the-db-builder).

{: .warning}
You need to own RimWorld on Steam for this to work. You may also need to have spent at least $5 USD on your Steam account to have general access to the Steam WebAPI to utilize Steamworks API (for DLC dependency data).

You need a Steam WebAPI key (32 characters) to use this command. The DB Builder has some "soft requirements" inherited from Steam's API access policies:

#### Basic Usage

```bash
# Using environment variable (recommended for security)
export RIMSORT_STEAM_API_KEY=your_32_character_key_here
RimSort build-db --output steamDB.json

# Quick build without DLC data (faster)
RimSort build-db --output steamDB.json --no-dlc-data --quiet

# Update existing database instead of overwriting
RimSort build-db --output steamDB.json --update
```

#### Options Reference

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `--api-key TEXT` | String | (see below) | Steam WebAPI key (32 characters). Can also be set via `RIMSORT_STEAM_API_KEY` environment variable. |
| `--output PATH` | Path | **required** | Output JSON file path for the database. |
| `--dlc-data/--no-dlc-data` | Boolean | dlc-data | Include DLC dependency data via Steamworks API. Requires Steam client running and RimWorld ownership. Significantly slower due to additional API calls. |
| `--update/--overwrite` | Boolean | overwrite | Update existing database (merge new data) or overwrite completely. |
| `--quiet` | Flag | false | Suppress progress output. Errors are still written to stderr. |

#### Environment Variables & Configuration

The Steam API key can be provided in three ways, with the following priority order:

1. **`--api-key` command line argument** - Highest priority, but may expose the key in shell history
2. **`RIMSORT_STEAM_API_KEY` environment variable** - Recommended for security
3. **Fallback to `settings.json`** - If you've configured RimSort GUI, the CLI will use that API key

#### Exit Codes

The `build-db` command uses standard exit codes for automation:

- **0** - Success: Database built/updated successfully
- **1** - Error: Validation failed, build failed, or exception occurred
- **2** - Interrupted: User cancelled with Ctrl+C

### Troubleshooting

##### **`Error: Steam API key is required`**

The command cannot find a valid API key. Provide it via:

- `--api-key` command line option
- `RIMSORT_STEAM_API_KEY` environment variable
- Configure in RimSort GUI (saved to `settings.json`)

##### **`Error: Invalid Steam WebAPI key! Key must be 32 characters`**

Your API key is not the correct length (the error message also shows the length that was received, e.g. `(got 20)`). Check your key at [https://steamcommunity.com/dev/apikey](https://steamcommunity.com/dev/apikey). Common issue: extra spaces or newlines when copying the key.

##### **`Error: Cannot update non-existent database`**

You used `--update` mode but the target database file doesn't exist. For the first build, use `--overwrite` (the default):

```bash
# First build
RimSort build-db --output steamDB.json --overwrite

# Subsequent updates
RimSort build-db --output steamDB.json --update
```

##### **`DLC data collection fails silently`**

DLC dependency data requires the Steamworks API, which needs:

- Steam client running and authenticated
- RimWorld owned on your Steam account

If unavailable, use `--no-dlc-data` for headless environments:

```bash
RimSort build-db --output steamDB.json --no-dlc-data
```
