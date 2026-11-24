"""Made-up profiles, sources and an index of them, for the Generate tests."""

import math
import uuid
from collections.abc import Mapping, Sequence
from datetime import date

from rag.generate.models import Profile, RetrievedSource
from rag.generate.retrieve import InterestRetriever
from rag.models import INDEXED, Source, Status, VectorRecord
from rag.stores import InMemorySourceRecordStore, InMemoryVectorStore

AS_OF = date(2025, 5, 6)
WINDOW_START = date(2025, 4, 6)

PROFILE = Profile(
    position="Analyst", interests=("Telemedicine", "Drug pricing"), location="USA"
)


def id_of(name: str) -> str:
    """The same id for the same name, so tests can call things `a`."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, name))


class InterestEmbedder:
    """One direction per interest, so a test decides how similar each chunk is to it."""

    def __init__(self, interests: Sequence[str]) -> None:
        self.model = "made-up"
        # The last direction is for what no interest is about.
        self.dimensions = len(interests) + 1
        self._interests = list(interests)

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [list(self.vector({text: 1.0})) for text in texts]

    def vector(self, about: Mapping[str, float]) -> tuple[float, ...]:
        """A unit vector with this similarity to each interest named."""
        scores = [about.get(interest, 0.0) for interest in self._interests]
        rest = max(0.0, 1.0 - sum(score * score for score in scores))
        return (*scores, math.sqrt(rest))


class Index:
    """The two in-memory stores, filled one source at a time."""

    def __init__(self, embedder: InterestEmbedder) -> None:
        self.embedder = embedder
        self.records = InMemorySourceRecordStore()
        self.vectors = InMemoryVectorStore()

    def retriever(self) -> InterestRetriever:
        return InterestRetriever(
            embedder=self.embedder,
            records=self.records,
            vectors=self.vectors,
            min_score=0.3,
        )

    def add(
        self,
        name: str,
        *chunks: Mapping[str, float],
        published_at: date | None = AS_OF,
        record_published_at: date | None = None,
        story: str | None = None,
        is_primary: bool = True,
        flagged: bool = False,
        status: Status | None = INDEXED,
        saved: bool = True,
    ) -> str:
        """Add a source with one chunk per mapping of interest to similarity."""
        source_id = id_of(name)
        if saved:
            self.records.upsert(
                Source(
                    id=source_id,
                    url=f"https://example.com/{name}",
                    title=f"Title {name}",
                    description="",
                    raw_text="",
                    first_seen_at=AS_OF,
                    published_at=record_published_at or published_at,
                    summary=f"Summary {name}",
                    status=status,
                )
            )
        self.vectors.replace_source(
            source_id,
            [
                VectorRecord(
                    id=id_of(f"{name}:{number}"),
                    source_id=source_id,
                    kind="chunk",
                    text=f"{name} chunk {number}",
                    vector=self.embedder.vector(about),
                    embedding_model=self.embedder.model,
                    published_at=published_at,
                    regions=(),
                    language="en",
                    cluster_id=id_of(story or name),
                    is_primary=is_primary,
                    flagged=flagged,
                )
                for number, about in enumerate(chunks, start=1)
            ],
        )
        return source_id


def retrieved(name: str, **changed: str) -> RetrievedSource:
    return RetrievedSource(
        id=id_of(name),
        url=changed.get("url", f"https://example.com/{name}"),
        title=changed.get("title", f"Title {name}"),
        published_at=AS_OF,
        summary=f"Summary {name}",
        interests=("Telemedicine",),
        chunks=(f"{name} chunk 1",),
    )
