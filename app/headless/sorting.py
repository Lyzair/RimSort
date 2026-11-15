"""Sort a mod list with RimSort's own sorter, without the GUI."""

from __future__ import annotations

from dataclasses import dataclass, field

from loguru import logger

from app.controllers.sort_controller import Sorter
from app.headless.session import HeadlessSession, ResolvedModList
from app.models.metadata.metadata_structure import CompiledDependencyData
from app.models.mod_list import ModEntry, ModList
from app.utils.constants import SortMethod


@dataclass
class SortOutcome:
    """The result of sorting a resolved mod list.

    :param success: False when a dependency loop made sorting impossible
    :param mod_list: The sorted mods, or the original order when sorting failed
    :param original: The order before sorting
    :param cycles: Each dependency loop found, as package IDs where every entry
        loads after the next (empty unless sorting failed)
    """

    success: bool
    mod_list: ModList
    original: ModList
    cycles: list[list[str]] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return self.success and self.mod_list.paths() != self.original.paths()

    def moves(self) -> list[tuple[ModEntry, int, int]]:
        """Mods whose position changed, as (entry, old index, new index)."""
        old_positions = {entry.path: index for index, entry in enumerate(self.original)}
        return [
            (entry, old_positions[entry.path], index)
            for index, entry in enumerate(self.mod_list)
            if old_positions[entry.path] != index
        ]


def sort_mod_list(
    session: HeadlessSession,
    resolved: ResolvedModList,
    method: SortMethod | None = None,
) -> SortOutcome:
    """Sort installed mods the way the GUI's Sort button does.

    Rules come from each mod's About.xml, the community rules database and the
    user rules file, applied in RimSort's tiers (core and frameworks first,
    loadTop mods next, loadBottom mods last).

    :param session: Loaded metadata, with the sorting options to use
    :param resolved: The mods to sort, from :meth:`HeadlessSession.resolve`
    :param method: Overrides the configured sorting algorithm
    :return: The new order; the input order when a dependency loop prevented
        sorting
    """
    options = session.config.options
    compiled = CompiledDependencyData.build(
        session.mods_metadata,
        options.use_moddependencies_as_loadTheseBefore,
        options.use_alternative_package_ids_as_satisfying_dependencies,
    )
    sorter = Sorter(
        method or options.sorting_algorithm,
        compiled_data=compiled,
        mods_metadata=session.mods_metadata,
        active_mod_paths=set(resolved.mod_list.paths()),
    )
    success, sorted_paths = sorter.sort()
    if not success:
        return SortOutcome(
            success=False,
            mod_list=resolved.mod_list,
            original=resolved.mod_list,
            cycles=sorter.cycles,
        )

    sorted_list = ModList.from_sorted_paths(sorted_paths, resolved.mod_list)
    # The sorter only places mods it has rules for; never drop the rest.
    placed = set(sorted_list.paths())
    leftovers = [entry for entry in resolved.mod_list if entry.path not in placed]
    if leftovers:
        logger.warning(
            f"Sorter did not place {len(leftovers)} mods; keeping them at the end"
        )
        sorted_list = ModList([*sorted_list, *leftovers])
    return SortOutcome(success=True, mod_list=sorted_list, original=resolved.mod_list)
