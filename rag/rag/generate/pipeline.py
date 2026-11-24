"""The Generate pipeline: retrieve, write, render, for one user at a time.

It returns the Briefing and saves nothing: `brief` does that (ADR 0006).
"""

from collections.abc import Collection
from datetime import date

from rag.embed import Embedder
from rag.generate.models import Briefing, Draft, Profile
from rag.generate.render import render
from rag.generate.retrieve import retrieve
from rag.generate.write import Writer
from rag.stores import SourceRecordStore, VectorStore


class GeneratePipeline:
    def __init__(
        self,
        *,
        embedder: Embedder,
        records: SourceRecordStore,
        vectors: VectorStore,
        writer: Writer,
        min_score: float,
    ) -> None:
        self.embedder = embedder
        self.records = records
        self.vectors = vectors
        self.writer = writer
        self.min_score = min_score
        """How similar a chunk must be to an interest. It depends on the embedding model."""

    def run(
        self,
        profile: Profile,
        *,
        window_start: date,
        as_of: date,
        exclude: Collection[str] = (),
    ) -> Briefing:
        """One briefing, from sources published from `window_start` to `as_of`.

        `exclude` holds the ids of sources and stories the user was already sent.
        """
        sources = retrieve(
            profile,
            window_start=window_start,
            as_of=as_of,
            exclude=exclude,
            min_score=self.min_score,
            embedder=self.embedder,
            records=self.records,
            vectors=self.vectors,
        )
        # With nothing to write about, the paid call is skipped.
        draft = (
            self.writer.write(profile, sources, as_of=as_of) if sources else Draft(())
        )
        markdown, citations = render(draft, sources, profile=profile, as_of=as_of)
        return Briefing(
            as_of=as_of, profile=profile, markdown=markdown, citations=citations
        )
