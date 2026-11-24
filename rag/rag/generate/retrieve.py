"""Retrieve (G1-G3, G13): the short list of sources one user's briefing is written from.

One search per interest inside the window, then the results become one list.
The steps are in `docs/rag/retrieval.md`. Reranking, the location boost and
keyword search aren't built.
"""

from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from rag.embed import Embedder
from rag.generate.models import Profile, RetrievedSource
from rag.models import SearchHit
from rag.stores import SourceRecordStore, VectorStore

HITS_PER_INTEREST = 30
"""How many chunks each search returns."""

MAX_SOURCES = 12
"""About one page (Gen 13). Only a profile with more interests than this goes over it."""

CHUNKS_PER_SOURCE = 2
"""How many of a source's chunks the writer is shown."""

RRF_K = 60
"""The usual constant for Reciprocal Rank Fusion: it stops first place counting for too much."""


class Retriever(Protocol):
    def retrieve(
        self,
        profile: Profile,
        *,
        window_start: date,
        as_of: date,
        exclude: Collection[str],
    ) -> list[RetrievedSource]:
        """The sources chosen for this profile, best first.

        Every one was published in the window and is indexed, and none is in
        `exclude`, which holds the ids of sources and stories.
        """
        ...


class InterestRetriever:
    """One search per interest. It runs offline over the in-memory stores."""

    def __init__(
        self,
        *,
        embedder: Embedder,
        records: SourceRecordStore,
        vectors: VectorStore,
        min_score: float,
    ) -> None:
        self.embedder = embedder
        self.records = records
        self.vectors = vectors
        self.min_score = min_score
        """How similar a chunk must be to an interest. It depends on the embedding model.

        An interest with no chunk this similar finds nothing, rather than its least bad match.
        """

    def retrieve(
        self,
        profile: Profile,
        *,
        window_start: date,
        as_of: date,
        exclude: Collection[str],
    ) -> list[RetrievedSource]:
        if not profile.interests:
            return []
        excluded = set(exclude)
        queries = self.embedder.embed(profile.interests)
        hits: dict[str, list[SearchHit]] = {}
        for interest, query in zip(profile.interests, queries, strict=True):
            found = self.vectors.search(
                query,
                embedding_model=self.embedder.model,
                kind="chunk",
                window_start=window_start,
                as_of=as_of,
                limit=HITS_PER_INTEREST,
            )
            hits[interest] = [
                hit
                for hit in found
                if hit.score >= self.min_score
                and excluded.isdisjoint((hit.source_id, hit.cluster_id))
            ]
        chosen = (_from_record(story, self.records) for story in _merge(hits))
        return [
            source
            for source in chosen
            if source is not None and window_start <= source.published_at <= as_of
        ]


@dataclass(frozen=True, slots=True)
class _Story:
    source_id: str
    interests: tuple[str, ...]
    chunks: tuple[str, ...]


def _merge(hits: dict[str, list[SearchHit]]) -> list[_Story]:
    """One list for the user: the best story of each interest, then the best of the rest."""
    by_story: defaultdict[str, list[SearchHit]] = defaultdict(list)
    interests: defaultdict[str, list[str]] = defaultdict(list)
    scores: defaultdict[str, float] = defaultdict(float)
    firsts: list[str] = []
    for interest, found in hits.items():
        # A story ranks where its best chunk does.
        ranking = list(dict.fromkeys(hit.cluster_id for hit in found))
        for rank, story in enumerate(ranking, start=1):
            scores[story] += 1 / (RRF_K + rank)
            interests[story].append(interest)
        firsts += ranking[:1]
        for hit in found:
            by_story[hit.cluster_id].append(hit)

    ranked = sorted(scores, key=lambda story: -scores[story])
    kept = list(dict.fromkeys([*firsts, *ranked]))[: max(MAX_SOURCES, len(set(firsts)))]
    return [
        _story_from(by_story[story], interests[story])
        for story in sorted(kept, key=lambda story: -scores[story])
    ]


def _story_from(hits: Sequence[SearchHit], interests: Sequence[str]) -> _Story:
    best_first = sorted(hits, key=lambda hit: -hit.score)
    cited = next((hit for hit in best_first if hit.is_primary), best_first[0])
    texts = [hit.text for hit in best_first if hit.source_id == cited.source_id]
    return _Story(
        source_id=cited.source_id,
        interests=tuple(interests),
        chunks=tuple(dict.fromkeys(texts))[:CHUNKS_PER_SOURCE],
    )


def _from_record(story: _Story, records: SourceRecordStore) -> RetrievedSource | None:
    """The story's source, or None if it isn't indexed: the record is the source of truth."""
    source = records.get(story.source_id)
    if source is None or source.published_at is None:
        return None
    if source.status is None or source.status.kind != "indexed":
        return None
    return RetrievedSource(
        id=source.id,
        url=source.url,
        title=source.title,
        published_at=source.published_at,
        summary=source.summary,
        interests=story.interests,
        chunks=story.chunks,
    )
