"""The problems the GUI's active mod list flags, computed without Qt.

Errors are what stops a mod list from loading as intended: missing
dependencies, incompatible mods and mods that are not installed. Warnings are
load order rule violations, mods that do not declare the game version, and mods
the Use This Instead database recommends replacing.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Any

from app.headless.session import HeadlessSession, ResolvedModList
from app.models.metadata.metadata_structure import (
    AboutXmlMod,
    ListedMod,
    ReplacementInfo,
)
from app.services.game_layout_service import parse_major_minor
from app.utils.constants import KNOWN_MOD_REPLACEMENTS


def is_version_mismatch(
    mod: ListedMod | None,
    game_version: str,
    no_version_warning: Collection[str] | None,
) -> bool:
    """Whether a mod does not list the game's major.minor version as supported.

    Mods without ``supportedVersions`` and mods on the No Version Warning list
    never mismatch.

    :param mod: The mod, or None when unknown
    :param game_version: The game's version string, e.g. "1.6.4871 rev598"
    :param no_version_warning: Lowercase package IDs exempt from the check
    """
    if not isinstance(mod, AboutXmlMod):
        return False
    if no_version_warning and str(mod.package_id).lower() in no_version_warning:
        return False
    if not mod.supported_versions:
        return False
    game_major_minor = ".".join(game_version.split(".")[:2])
    return game_major_minor not in mod.supported_versions


def is_soft_version_mismatch(
    mod: ListedMod | None,
    game_version: str,
    no_version_warning: Collection[str] | None,
) -> bool:
    """Whether a version mismatch only deserves a soft warning.

    On Waylith (1.7+) a mod that supports 1.6 or later still loads through
    the game's compatibility stubs.
    """
    game = parse_major_minor(game_version)
    if game is None or game < (1, 7) or not isinstance(mod, AboutXmlMod):
        return False
    if not is_version_mismatch(mod, game_version, no_version_warning):
        return False
    return any(
        parsed is not None and parsed >= (1, 6)
        for parsed in map(parse_major_minor, mod.supported_versions)
    )


def find_replacement(
    mod: ListedMod | None, use_this_instead: Mapping[str, Any] | None
) -> ReplacementInfo | None:
    """The replacement the Use This Instead database recommends for a mod.

    Matched by the mod's Steam Workshop ID against ``oldWorkshopId``.
    """
    if not isinstance(mod, AboutXmlMod) or use_this_instead is None:
        return None
    published_file_id = mod.published_file_id
    if published_file_id is None:
        return None
    entry = use_this_instead.get(str(published_file_id))
    if entry is None:
        return None
    return ReplacementInfo(
        name=entry.get("newName", ""),
        author=entry.get("newAuthor", ""),
        packageid=entry.get("newPackageId", ""),
        pfid=entry.get("newWorkshopId", ""),
        supportedversions=entry.get("newVersions", []),
        source="database",
    )


@dataclass
class ModIssues:
    """Everything wrong with one active mod. Package IDs are lowercase."""

    package_id: str
    name: str
    path: str
    position: int
    missing_dependencies: list[str] = field(default_factory=list)
    alternative_dependencies: list[str] = field(default_factory=list)
    incompatible_with: list[str] = field(default_factory=list)
    incompatible_per_other_mods: list[str] = field(default_factory=list)
    should_load_before: list[str] = field(default_factory=list)
    should_load_after: list[str] = field(default_factory=list)
    version_mismatch: bool = False
    version_mismatch_soft: bool = False
    replacement: ReplacementInfo | None = None

    @property
    def has_errors(self) -> bool:
        return bool(
            self.missing_dependencies
            or self.incompatible_with
            or self.incompatible_per_other_mods
        )

    @property
    def has_warnings(self) -> bool:
        return bool(
            self.should_load_before
            or self.should_load_after
            or self.version_mismatch
            or self.replacement is not None
        )


@dataclass
class ModListReport:
    """The checks for a whole active mod list."""

    game_version: str
    mods: list[ModIssues]
    not_installed: list[str]
    listed_twice: list[str]
    duplicate_installs: dict[str, list[str]]

    @property
    def mods_with_issues(self) -> list[ModIssues]:
        return [mod for mod in self.mods if mod.has_errors or mod.has_warnings]

    @property
    def error_count(self) -> int:
        """Mods with errors, plus every listed mod that is not installed."""
        return sum(mod.has_errors for mod in self.mods) + len(self.not_installed)

    @property
    def warning_count(self) -> int:
        return sum(mod.has_warnings for mod in self.mods) + len(self.listed_twice)


def _missing_dependencies(
    mod: AboutXmlMod, active: Collection[str], consider_alternatives: bool
) -> tuple[list[str], list[str]]:
    """Dependencies with no active mod satisfying them, and their alternatives."""
    missing: list[str] = []
    alternatives: set[str] = set()
    for dependency_id, dependency in mod.overall_rules.dependencies.items():
        alternative_ids = {str(alt) for alt in dependency.alternative_package_ids}
        if str(dependency_id) in active:
            continue
        if consider_alternatives and alternative_ids & set(active):
            continue
        # Some frameworks bundle another one (e.g. Prepatcher contains Harmony).
        if KNOWN_MOD_REPLACEMENTS.get(str(dependency_id), set()) & set(active):
            continue
        missing.append(str(dependency_id))
        if consider_alternatives:
            alternatives |= alternative_ids
    return sorted(missing), sorted(alternatives)


def _load_order_violations(
    mod: AboutXmlMod, position: int, positions: Mapping[str, int]
) -> tuple[list[str], list[str]]:
    """Active mods this mod's loadBefore / loadAfter rules disagree with."""
    rules = mod.overall_rules
    before = [
        str(other)
        for other in rules.load_before
        if str(other) in positions and position >= positions[str(other)]
    ]
    after = [
        str(other)
        for other in rules.load_after
        if str(other) in positions and position <= positions[str(other)]
    ]
    return sorted(before), sorted(after)


def check_mod_list(
    session: HeadlessSession, resolved: ResolvedModList
) -> ModListReport:
    """Run the GUI's active-list checks over a resolved mod list.

    :param session: Loaded metadata
    :param resolved: The mod list to check, in load order
    :return: Per-mod issues, in load order, and list-wide problems
    """
    options = session.config.options
    entries = list(resolved.mod_list)
    positions = {str(entry.package_id): index for index, entry in enumerate(entries)}
    declared: dict[str, set[str]] = {}
    for entry in entries:
        mod = session.mods_metadata.get(entry.path)
        if isinstance(mod, AboutXmlMod):
            declared[str(entry.package_id)] = {
                str(other) for other in mod.overall_rules.incompatible_with
            } & positions.keys()

    mods: list[ModIssues] = []
    for index, entry in enumerate(entries):
        mod = session.mods_metadata.get(entry.path)
        if not isinstance(mod, AboutXmlMod):
            continue
        package_id = str(entry.package_id)
        issues = ModIssues(
            package_id=package_id,
            name=mod.name,
            path=entry.path,
            position=index,
        )
        issues.missing_dependencies, issues.alternative_dependencies = (
            _missing_dependencies(
                mod,
                positions.keys(),
                options.use_alternative_package_ids_as_satisfying_dependencies,
            )
        )
        issues.incompatible_with = sorted(declared.get(package_id, set()))
        issues.incompatible_per_other_mods = sorted(
            other
            for other, targets in declared.items()
            if package_id in targets and other not in issues.incompatible_with
        )
        issues.should_load_before, issues.should_load_after = _load_order_violations(
            mod, index, positions
        )
        issues.version_mismatch = is_version_mismatch(
            mod, session.game_version, session.no_version_warning
        )
        issues.replacement = find_replacement(mod, session.use_this_instead)
        # Like the GUI, only soften a mismatch that is the mod's sole warning.
        issues.version_mismatch_soft = (
            not issues.should_load_before
            and not issues.should_load_after
            and issues.replacement is None
            and is_soft_version_mismatch(
                mod, session.game_version, session.no_version_warning
            )
        )
        mods.append(issues)

    return ModListReport(
        game_version=session.game_version,
        mods=mods,
        not_installed=list(resolved.missing),
        listed_twice=list(resolved.repeated),
        duplicate_installs=dict(resolved.duplicates),
    )
