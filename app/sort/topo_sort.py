from collections.abc import Mapping

import networkx as nx
from loguru import logger
from toposort import CircularDependencyError, toposort

from app.models.metadata.metadata_structure import AboutXmlMod, ListedMod

# CircularDependencyError is re-exported for callers of do_topo_sort.
__all__ = ["CircularDependencyError", "do_topo_sort", "find_circular_dependencies"]


def do_topo_sort(
    dependency_graph: dict[str, set[str]],
    active_mod_paths: set[str],
    mods_metadata: Mapping[str, ListedMod],
) -> list[str]:
    """Sort mods using the topological sort algorithm.

    For each topological level, sort the mods alphabetically by name
    for consistency.

    :param dependency_graph: package_id -> set of dependency package_ids
    :param active_mod_paths: Set of mod paths (identifiers) to sort
    :param mods_metadata: path -> ListedMod mapping for name lookups
    :return: Sorted list of mod paths
    :raises CircularDependencyError: If the graph contains a cycle. Use
        :func:`find_circular_dependencies` to list the loops.
    """
    logger.info(f"Initializing toposort for {len(dependency_graph)} mods")

    sorted_dependencies = list(toposort(dependency_graph))

    packageid_to_path: dict[str, str] = {}
    path_to_name: dict[str, str] = {}

    for path in active_mod_paths:
        mod = mods_metadata.get(path)
        if not isinstance(mod, AboutXmlMod):
            logger.warning(f"Missing or non-AboutXmlMod for path {path}, skipping")
            continue
        pid = str(mod.package_id)
        packageid_to_path[pid] = path
        name = mod.name if isinstance(mod.name, str) else "name error in mod about.xml"
        path_to_name[path] = name

    def safe_name(name: object) -> str:
        if isinstance(name, str):
            return name.lower()
        return "name error in mod about.xml"

    reordered: list[str] = []
    for level in sorted_dependencies:
        temp_mod_list = [
            packageid_to_path[package_id]
            for package_id in level
            if package_id in packageid_to_path
        ]
        sorted_temp = sorted(
            temp_mod_list,
            key=lambda p: safe_name(path_to_name.get(p)),
            reverse=False,
        )
        reordered.extend(sorted_temp)

    logger.info(f"Finished Toposort sort with {len(reordered)} mods")
    return reordered


def find_circular_dependencies(
    dependency_graph: dict[str, set[str]],
) -> list[list[str]]:
    """List the dependency loops in a graph that failed to sort.

    Each loop is a list of package IDs where every entry must load after the
    next one, and the last must load after the first.

    :param dependency_graph: package_id -> set of dependency package_ids
    :return: The elementary cycles of the graph, empty if there are none
    """
    graph = nx.DiGraph(dependency_graph)  # type: ignore
    cycles: list[list[str]] = [list(cycle) for cycle in nx.simple_cycles(graph)]

    if cycles:
        logger.info("Circular dependencies detected:")
        for cycle in cycles:
            logger.info(" -> ".join(cycle))
    else:
        logger.info("No circular dependencies found.")
    return cycles
