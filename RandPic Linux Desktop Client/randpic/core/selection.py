"""What is ticked in the playlist editor, apart from how it is shown."""

from __future__ import annotations

from collections.abc import Iterable

from randpic.core.models import Media, Source, parents_of, tree_order


class Selection:
    """Sources by folder and kind. A whole folder covers the same kind in all folders inside it.

    What is covered stays remembered, so unticking the outer folder brings it back.
    """

    def __init__(self, sources: Iterable[Source] = ()) -> None:
        self._sources = {(source.scope, source.media): source for source in sources}

    def get(self, scope: str, media: Media) -> Source | None:
        return self._sources.get((scope, media))

    def put(self, source: Source) -> None:
        self._sources[source.scope, source.media] = source

    def remove(self, scope: str, media: Media) -> None:
        self._sources.pop((scope, media), None)

    def covered_by(self, scope: str, media: Media) -> str | None:
        """The folder around ``scope`` that already includes all of it, if there is one."""
        for parent in parents_of(scope):
            source = self.get(parent, media)
            if source and source.whole:
                return parent
        return None

    def chosen_inside(self, scope: str) -> int:
        """How many ticks folders inside ``scope`` have, not counting covered ones."""
        return sum(source.scope.startswith(scope + "/") for source in self.sources())

    def sources(self) -> tuple[Source, ...]:
        """What the playlist needs to name, in the order of the folder tree."""
        kinds = list(Media)
        needed = (s for s in self._sources.values() if not self.covered_by(s.scope, s.media))
        return tuple(sorted(needed, key=lambda s: (tree_order(s.scope), kinds.index(s.media))))
