"""Write mod lists the way RimWorld and RimSort read them, safely.

Writes go to a temporary file in the target folder that then replaces the
target, so an interrupted write never leaves a truncated ModsConfig.xml. An
existing file is backed up first under a name that is never reused.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Sequence
from datetime import datetime
from enum import Enum
from pathlib import Path

from app.utils.json_utils import atomic_json_dump
from app.utils.xml import json_to_xml_write


class ModListFormat(str, Enum):
    """File formats a mod list can be written in."""

    # RimWorld's Config/ModsConfig.xml; also what the GUI's "Export list" writes.
    XML = "xml"
    # RimSort's JSON mod list, as written by the troubleshooting export.
    JSON = "json"


class ModListIOError(Exception):
    """Raised when a mod list cannot be written."""


def backup_file(path: Path) -> Path:
    """Copy a file next to itself as ``<name>.<timestamp>[_<n>].bak``.

    The backup name is reserved with an exclusive create, so two backups taken
    in the same second never overwrite each other.

    :param path: The file to back up
    :return: The backup's path
    :raises ModListIOError: If the file cannot be copied
    """
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
    for attempt in range(1000):
        suffix = f"{stamp}.bak" if attempt == 0 else f"{stamp}_{attempt}.bak"
        backup = path.with_name(f"{path.name}.{suffix}")
        try:
            with open(backup, "xb") as target, open(path, "rb") as source:
                shutil.copyfileobj(source, target)
        except FileExistsError:
            continue
        except OSError as exc:
            raise ModListIOError(f"Could not back up {path}: {exc}") from exc
        return backup
    raise ModListIOError(f"Could not find a free backup name for {path}")


def write_mod_list(
    path: Path,
    package_ids: Sequence[str],
    game_version: str,
    known_expansions: Sequence[str],
    file_format: ModListFormat = ModListFormat.XML,
    backup: bool = True,
) -> Path | None:
    """Write a mod list, replacing the target in one step.

    :param path: Destination, e.g. the instance's ``Config/ModsConfig.xml``
    :param package_ids: Active mods in load order, as RimWorld spells them
        (including any ``_steam`` suffix)
    :param game_version: Value for the ``version`` element
    :param known_expansions: Value for the ``knownExpansions`` element
    :param file_format: XML (ModsConfig.xml) or RimSort JSON
    :param backup: Back up an existing file first
    :return: The backup's path, or None when nothing was backed up
    :raises ModListIOError: If the folder does not exist or the write fails
    """
    if not path.parent.is_dir():
        raise ModListIOError(f"Folder does not exist: {path.parent}")
    backup_path = backup_file(path) if backup and path.exists() else None

    try:
        if file_format == ModListFormat.JSON:
            atomic_json_dump(
                {
                    "version": game_version,
                    "activeMods": list(package_ids),
                    "knownExpansions": list(known_expansions),
                },
                str(path),
                indent=2,
            )
        else:
            _write_mods_config_xml(path, package_ids, game_version, known_expansions)
    except Exception as exc:
        raise ModListIOError(f"Could not write {path}: {exc}") from exc
    return backup_path


def _write_mods_config_xml(
    path: Path,
    package_ids: Sequence[str],
    game_version: str,
    known_expansions: Sequence[str],
) -> None:
    handle, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    os.close(handle)
    temp_path = Path(temp_name)
    try:
        json_to_xml_write(
            {
                "ModsConfigData": {
                    "version": game_version,
                    "activeMods": {"li": list(package_ids)},
                    "knownExpansions": {"li": list(known_expansions)},
                }
            },
            temp_name,
            raise_errs=True,
        )
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)
