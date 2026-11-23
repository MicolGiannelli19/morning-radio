"""The two Index stores (ADR 0001): source records and vectors.

Index writes them and Generate searches them. Postgres holds the records and is
the source of truth; Qdrant holds the vectors. Both sit behind these
interfaces, and every implementation must pass the contract tests in
`tests/test_stores.py`.
"""

from collections.abc import Sequence
from dataclasses import replace
from typing import Protocol

from rag.models import Source, VectorRecord


class SourceRecordStore(Protocol):
    def get(self, source_id: str) -> Source | None: ...

    def get_by_url(self, url: str) -> Source | None:
        """The source with this normalised URL, if one has been saved."""
        ...

    def upsert(self, source: Source) -> None:
        """Save the source, replacing any saved source with the same id."""
        ...

    def clear_dead_failures(self) -> int:
        """Forget the failed attempts of every dead source, and say how many there were.

        Those sources are then processed again by the next run, as if they had
        never failed, which is what `brief index --retry-dead` is for. Sources
        still waiting for their next attempt are left alone. This is one
        statement however many sources there are.
        """
        ...


class VectorStore(Protocol):
    def replace_source(self, source_id: str, vectors: Sequence[VectorRecord]) -> None:
        """Make `vectors` the source's only vectors. Safe to repeat.

        New vectors are upserted by id first and stale ones removed after, so a
        failure part-way never leaves the source with fewer vectors than before.
        """
        ...

    def vectors_for(self, source_id: str) -> list[VectorRecord]:
        """One source's vectors, in the order they were first saved."""
        ...


class InMemorySourceRecordStore:
    """Offline fake. Its contents live only as long as the process."""

    def __init__(self) -> None:
        self._by_id: dict[str, Source] = {}
        self._id_by_url: dict[str, str] = {}

    def get(self, source_id: str) -> Source | None:
        return self._by_id.get(source_id)

    def get_by_url(self, url: str) -> Source | None:
        source_id = self._id_by_url.get(url)
        return None if source_id is None else self._by_id[source_id]

    def upsert(self, source: Source) -> None:
        self._by_id[source.id] = source
        self._id_by_url[source.url] = source.id

    def clear_dead_failures(self) -> int:
        dead = [
            source
            for source in self._by_id.values()
            if source.failure is not None and source.failure.is_dead
        ]
        for source in dead:
            self._by_id[source.id] = replace(source, failure=None)
        return len(dead)


class InMemoryVectorStore:
    """Offline fake, grouped by source so per-source reads and deletes are cheap."""

    def __init__(self) -> None:
        self._by_source: dict[str, dict[str, VectorRecord]] = {}

    def replace_source(self, source_id: str, vectors: Sequence[VectorRecord]) -> None:
        saved = self._by_source.setdefault(source_id, {})
        for vector in vectors:
            saved[vector.id] = vector
        keep = {vector.id for vector in vectors}
        for stale in [id for id in saved if id not in keep]:
            del saved[stale]

    def vectors_for(self, source_id: str) -> list[VectorRecord]:
        return list(self._by_source.get(source_id, {}).values())
