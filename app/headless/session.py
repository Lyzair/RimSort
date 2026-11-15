"""Load every installed mod's metadata once, without Qt, and answer lookups."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any

from loguru import logger

from app.headless.config import HeadlessConfig
from app.models.metadata.metadata_mediator import MetadataMediator
from app.models.metadata.metadata_structure import (
    AboutXmlMod,
    CaseInsensitiveStr,
    ExternalRulesSchema,
    ListedMod,
    ModsConfig,
    SteamDbSchema,
)
from app.models.mod_list import ModList
from app.services.game_layout_service import resolve_game_layout
from app.services.mod_list_parser import ModListFormatError, parse_mod_list_file


class SessionError(Exception):
    """Raised when the configured locations cannot be used to load metadata."""


@dataclass
class ResolvedModList:
    """A list of package IDs matched against the installed mods.

    :param mod_list: The installed mods, in the order they were listed. Entries
        keep the ``_steam`` suffix RimWorld uses to pick a Workshop copy.
    :param missing: Listed package IDs with no installed mod, in list order.
    :param repeated: Package IDs listed more than once (only the first counts).
    :param duplicates: Listed package IDs installed in more than one folder,
        mapped to every folder; ``mod_list`` holds the copy RimWorld would load.
    """

    mod_list: ModList
    missing: list[str] = field(default_factory=list)
    repeated: list[str] = field(default_factory=list)
    duplicates: dict[str, list[str]] = field(default_factory=dict)


class HeadlessSession:
    """Parsed metadata for one game install, mod folders and rule databases.

    Satisfies :class:`app.models.mod_list.ModMetadataSource`, so mod lists are
    resolved exactly the way the GUI resolves them.
    """

    def __init__(self, config: HeadlessConfig, mediator: MetadataMediator) -> None:
        self.config = config
        self._mediator = mediator
        self._packageid_to_paths: dict[str, set[str]] | None = None

    @classmethod
    def load(cls, config: HeadlessConfig) -> HeadlessSession:
        """Scan the game, local and Workshop mod folders and read the databases.

        :param config: Where everything lives
        :return: A session with metadata loaded
        :raises SessionError: If the game folder is missing or not a RimWorld
            install, or a configured mod folder does not exist
        """
        if config.game_folder is None:
            raise SessionError(
                "No game folder configured. Pass --game-folder or configure an "
                "instance in RimSort."
            )
        layout = resolve_game_layout(config.game_folder)
        if layout is None:
            raise SessionError(
                f"Not a RimWorld installation (no Data folder and Version.txt): "
                f"{config.game_folder}"
            )
        local_mods = config.local_mods_folder or layout.local_mods_path
        for label, folder in (
            ("Local mods", local_mods),
            ("Workshop mods", config.workshop_mods_folder),
        ):
            if folder is not None and not folder.is_dir():
                raise SessionError(f"{label} folder does not exist: {folder}")

        mediator = MetadataMediator(
            user_rules_path=config.user_rules_file,
            community_rules_path=config.community_rules_file,
            steam_db_path=config.steam_db_file,
            workshop_mods_path=config.workshop_mods_folder,
            local_mods_path=local_mods,
            game_path=config.game_folder,
            no_version_warning_path=config.no_version_warning_file,
            use_this_instead_path=config.use_this_instead_file,
        )
        mediator.refresh_metadata(
            prefer_versioned=config.options.prefer_versioned_about_tags,
            case_insensitive_about_xml=config.options.case_insensitive_about_xml_lookup,
        )
        logger.info(
            f"Loaded {len(mediator.mods_metadata)} mods for game version "
            f"{mediator.game_version}"
        )
        return cls(config, mediator)

    # ---- Loaded data ----

    @property
    def mods_metadata(self) -> dict[str, ListedMod]:
        """Every parsed mod folder, keyed by its path."""
        return self._mediator.mods_metadata

    @property
    def game_version(self) -> str:
        """The game's Version.txt contents, or "Unknown"."""
        return self._mediator.game_version

    @property
    def community_rules(self) -> ExternalRulesSchema | None:
        return self._mediator.community_rules

    @property
    def user_rules(self) -> ExternalRulesSchema | None:
        return self._mediator.user_rules

    @property
    def steam_db(self) -> SteamDbSchema | None:
        return self._mediator.steam_db

    @property
    def no_version_warning(self) -> list[str] | None:
        """Package IDs the No Version Warning database exempts, lowercased."""
        return self._mediator.no_version_warning

    @property
    def use_this_instead(self) -> dict[str, Any] | None:
        """Use This Instead replacement rules, keyed by old Workshop ID."""
        return self._mediator.use_this_instead

    @property
    def local_mods_folder(self) -> Path | None:
        return self._mediator.local_mods_path

    @property
    def packageid_to_paths(self) -> dict[str, set[str]]:
        """Every installed folder of each package ID (lowercase keys)."""
        # A plain property rather than cached_property, so the session
        # satisfies the ModMetadataSource protocol for type checkers.
        if self._packageid_to_paths is None:
            result: dict[str, set[str]] = {}
            for path, mod in self.mods_metadata.items():
                if isinstance(mod, AboutXmlMod):
                    result.setdefault(str(mod.package_id), set()).add(path)
            self._packageid_to_paths = result
        return self._packageid_to_paths

    @cached_property
    def steamdb_packageid_to_name(self) -> dict[str, str]:
        """Workshop names of known mods from the Steam DB (lowercase keys)."""
        if self.steam_db is None:
            return {}
        return {
            entry.packageId.lower(): entry.steamName or entry.name
            for entry in self.steam_db.database.values()
            if entry.packageId and (entry.steamName or entry.name)
        }

    def about_mods(self) -> Iterator[tuple[str, AboutXmlMod]]:
        """Installed mods that have an About.xml, as (path, mod) pairs."""
        for path, mod in self.mods_metadata.items():
            if isinstance(mod, AboutXmlMod):
                yield path, mod

    def mod_name(self, package_id: str) -> str:
        """A display name for a package ID, installed or not.

        Prefers the installed mod's name, then the Steam DB, then the ID itself.
        """
        key = package_id.lower()
        for path in sorted(self.packageid_to_paths.get(key, ())):
            mod = self.mods_metadata.get(path)
            if mod is not None and mod.name:
                return mod.name
        return self.steamdb_packageid_to_name.get(key, package_id)

    # ---- Mod lists ----

    def read_mods_config(self) -> ModsConfig:
        """Read the configured instance's ModsConfig.xml.

        Tolerates a missing ``knownExpansions`` element, which RimWorld allows.

        :raises SessionError: If no config folder is configured or the file is
            missing or unreadable
        """
        path = self.config.mods_config_file
        if path is None:
            raise SessionError(
                "No config folder configured. Pass --config-folder or configure "
                "an instance in RimSort."
            )
        try:
            parsed = parse_mod_list_file(path)
        except ModListFormatError as exc:
            raise SessionError(f"Could not read {path}: {exc}") from exc
        return ModsConfig(
            version=parsed.game_version or self.game_version,
            activeMods=[CaseInsensitiveStr(pid) for pid in parsed.package_ids],
            knownExpansions=[
                CaseInsensitiveStr(pid) for pid in parsed.known_expansions
            ],
        )

    def resolve(self, package_ids: Sequence[str]) -> ResolvedModList:
        """Match package IDs to installed mods the way RimWorld and the GUI do.

        A ``_steam`` suffix selects the Workshop copy of a mod that is installed
        more than once; a bare ID prefers local copies.

        :param package_ids: Package IDs in load order, as in ModsConfig.xml
        :return: The installed mods in that order, plus what could not be matched
        """
        unique: list[str] = []
        repeated: list[str] = []
        seen: set[str] = set()
        for package_id in package_ids:
            key = package_id.strip().lower()
            if not key:
                continue
            if key in seen:
                repeated.append(package_id.strip())
                continue
            seen.add(key)
            unique.append(key)

        config = ModsConfig(
            version=self.game_version,
            activeMods=[CaseInsensitiveStr(package_id) for package_id in unique],
            knownExpansions=[],
        )
        mod_list, missing = ModList.from_mods_config(config, self)
        duplicates: dict[str, list[str]] = {}
        for entry in mod_list:
            copies = self.packageid_to_paths.get(str(entry.package_id), set())
            if len(copies) > 1:
                duplicates[str(entry.package_id)] = sorted(copies)
        return ResolvedModList(
            mod_list=mod_list,
            missing=missing,
            repeated=repeated,
            duplicates=duplicates,
        )

    def installed_duplicates(self) -> Mapping[str, list[str]]:
        """Package IDs installed in more than one folder, active or not."""
        return {
            package_id: sorted(paths)
            for package_id, paths in self.packageid_to_paths.items()
            if len(paths) > 1
        }
