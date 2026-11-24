"""The Generate pipeline: retrieve, write, render, for one user at a time.

It returns the Briefing and saves nothing: `brief` does that (ADR 0006).
"""

from collections.abc import Collection
from datetime import date

from rag.generate.models import Briefing, Draft, Profile
from rag.generate.render import Renderer
from rag.generate.retrieve import Retriever
from rag.generate.write import Writer


class GeneratePipeline:
    def __init__(
        self, *, retriever: Retriever, writer: Writer, renderer: Renderer
    ) -> None:
        self.retriever = retriever
        self.writer = writer
        self.renderer = renderer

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
        sources = self.retriever.retrieve(
            profile, window_start=window_start, as_of=as_of, exclude=exclude
        )
        # With nothing to write about, the paid call is skipped.
        draft = (
            self.writer.write(profile, sources, as_of=as_of) if sources else Draft(())
        )
        markdown, citations = self.renderer.render(
            draft, sources, profile=profile, as_of=as_of
        )
        return Briefing(
            as_of=as_of, profile=profile, markdown=markdown, citations=citations
        )
