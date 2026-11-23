"""The two Index stores (ADR 0001): source records and vectors.

Index writes them and Generate searches them. Postgres holds the records and is
the source of truth; Qdrant holds the vectors. Both sit behind these
interfaces, and every implementation must pass the contract tests in
`tests/test_stores.py`.

Ids are UUIDs, written as strings. Text comes from untrusted sources, so a store
replaces a character it can't hold rather than refusing the source.
"""

import re
from collections.abc import Collection, Sequence
from dataclasses import replace
from datetime import date
from typing import Protocol

from rag.models import SearchHit, Source, VectorKind, VectorRecord


class SourceRecordStore(Protocol):
    def get(self, source_id: str) -> Source | None: ...

    def get_by_url(self, url: str) -> Source | None:
        """The source with this normalised URL, if one has been saved."""
        ...

    def upsert(self, source: Source) -> None:
        """Save the source, replacing any saved source with the same id.

        The earliest `first_seen_at` is kept, so a newer copy of a page doesn't
        restart its month. A source that has none is refused with `ValueError`.
        """
        ...


class VectorStore(Protocol):
    def replace_source(self, source_id: str, vectors: Sequence[VectorRecord]) -> None:
        """Make `vectors` the source's only vectors. Safe to repeat.

        New vectors are upserted by id first and stale ones removed after, so a
        failure part-way never leaves the source with fewer vectors than before.
        Vectors have unit length, and may be kept as 32-bit floats.
        """
        ...

    def vectors_for(self, source_id: str) -> list[VectorRecord]:
        """One source's vectors, in the order they were last saved."""
        ...

    def search(
        self,
        query: Sequence[float],
        *,
        embedding_model: str,
        kind: VectorKind,
        window_start: date,
        as_of: date,
        regions: Collection[str] = (),
        limit: int,
    ) -> list[SearchHit]:
        """The vectors most similar to `query`, best first.

        Only vectors made by `embedding_model`, published from `window_start` to
        `as_of` (both included), and about at least one of `regions`, if any are
        given. Undated and flagged vectors are never found.
        """
        ...


# A NUL, or half of a UTF-16 pair. JSON can hold both, and most stores can't.
_UNSTORABLE = re.compile("[\x00\ud800-\udfff]")


def storable(text: str) -> str:
    """The text without the characters a store may refuse."""
    return _UNSTORABLE.sub("\ufffd", text)


def require_first_seen_at(source: Source) -> date:
    if source.first_seen_at is None:
        raise ValueError(f"source {source.id} does not say when it was first seen")
    return source.first_seen_at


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
        first_seen_at = require_first_seen_at(source)
        if (saved := self._by_id.get(source.id)) is not None:
            first_seen_at = min(first_seen_at, require_first_seen_at(saved))
        self._by_id[source.id] = replace(source, first_seen_at=first_seen_at)
        self._id_by_url[source.url] = source.id


class InMemoryVectorStore:
    """Offline fake, grouped by source so per-source reads and deletes are cheap."""

    def __init__(self) -> None:
        self._by_source: dict[str, dict[str, VectorRecord]] = {}

    def replace_source(self, source_id: str, vectors: Sequence[VectorRecord]) -> None:
        self._by_source[source_id] = {vector.id: vector for vector in vectors}

    def vectors_for(self, source_id: str) -> list[VectorRecord]:
        return list(self._by_source.get(source_id, {}).values())

    def search(
        self,
        query: Sequence[float],
        *,
        embedding_model: str,
        kind: VectorKind,
        window_start: date,
        as_of: date,
        regions: Collection[str] = (),
        limit: int,
    ) -> list[SearchHit]:
        hits = [
            SearchHit(
                vector_id=v.id,
                source_id=v.source_id,
                text=v.text,
                score=sum(a * b for a, b in zip(query, v.vector, strict=True)),
                published_at=v.published_at,
                regions=v.regions,
                language=v.language,
                cluster_id=v.cluster_id,
                is_primary=v.is_primary,
            )
            for saved in self._by_source.values()
            for v in saved.values()
            if v.embedding_model == embedding_model
            and v.kind == kind
            and v.published_at is not None
            and window_start <= v.published_at <= as_of
            and (not regions or not set(regions).isdisjoint(v.regions))
            and not v.flagged
        ]
        return sorted(hits, key=lambda hit: -hit.score)[:limit]
