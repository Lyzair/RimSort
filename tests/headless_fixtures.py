"""Small on-disk RimWorld installs for the headless layer and CLI tests."""

import json
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

from tests.game_layout_fixtures import make_game_install

GAME_VERSION = "1.7.4976 rev1043"


def write_mod(
    folder: Path,
    package_id: str,
    name: str | None = None,
    load_after: tuple[str, ...] = (),
    load_before: tuple[str, ...] = (),
    dependencies: tuple[str, ...] = (),
    incompatible_with: tuple[str, ...] = (),
    supported_versions: tuple[str, ...] = ("1.7",),
) -> Path:
    """Write a mod folder with an About/About.xml declaring the given rules."""
    about = folder / "About"
    about.mkdir(parents=True, exist_ok=True)
    root = ElementTree.Element("ModMetaData")
    ElementTree.SubElement(root, "packageId").text = package_id
    ElementTree.SubElement(root, "name").text = name or package_id
    ElementTree.SubElement(root, "author").text = "Tester"
    versions = ElementTree.SubElement(root, "supportedVersions")
    for version in supported_versions:
        ElementTree.SubElement(versions, "li").text = version
    for tag, values in (
        ("loadAfter", load_after),
        ("loadBefore", load_before),
        ("incompatibleWith", incompatible_with),
    ):
        if values:
            element = ElementTree.SubElement(root, tag)
            for value in values:
                ElementTree.SubElement(element, "li").text = value
    if dependencies:
        element = ElementTree.SubElement(root, "modDependencies")
        for dependency in dependencies:
            entry = ElementTree.SubElement(element, "li")
            ElementTree.SubElement(entry, "packageId").text = dependency
            ElementTree.SubElement(entry, "displayName").text = dependency
    ElementTree.ElementTree(root).write(about / "About.xml", encoding="utf-8")
    return folder


def write_mods_config(
    config_folder: Path,
    package_ids: list[str],
    known_expansions: tuple[str, ...] = (),
) -> Path:
    """Write a ModsConfig.xml the way RimWorld does."""
    config_folder.mkdir(parents=True, exist_ok=True)
    root = ElementTree.Element("ModsConfigData")
    ElementTree.SubElement(root, "version").text = GAME_VERSION
    active = ElementTree.SubElement(root, "activeMods")
    for package_id in package_ids:
        ElementTree.SubElement(active, "li").text = package_id
    expansions = ElementTree.SubElement(root, "knownExpansions")
    for package_id in known_expansions:
        ElementTree.SubElement(expansions, "li").text = package_id
    path = config_folder / "ModsConfig.xml"
    ElementTree.ElementTree(root).write(path, encoding="utf-8")
    return path


def write_community_rules(path: Path, rules: dict[str, dict[str, object]]) -> Path:
    """Write a communityRules.json in the Community Rules database format."""
    path.write_text(json.dumps({"timestamp": 1, "rules": rules}), encoding="utf-8")
    return path


@dataclass(frozen=True)
class Install:
    game: Path
    mods: Path
    config: Path


def make_install(root: Path) -> Install:
    """A game (Core only), an empty local Mods folder and a Config folder.

    Core comes from ``Data/Core``; add mods with :func:`write_mod` under
    ``install.mods`` and the active list with :func:`write_mods_config`.
    """
    game = make_game_install(root / "game", "linux", version=GAME_VERSION)
    config = root / "config"
    config.mkdir()
    return Install(game=game.launch_location, mods=game.mods_path, config=config)
