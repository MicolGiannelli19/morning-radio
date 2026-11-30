"""The Generate pipeline: retrieve, write, render, for one user at a time.

It returns the Briefing and saves nothing: `brief` does that (ADR 0006).
"""

import logging
import time
from collections.abc import Collection
from datetime import date

from rag.generate.models import Briefing, Draft, Profile
from rag.generate.render import Renderer
from rag.generate.retrieve import Retriever
from rag.generate.write import Writer

log = logging.getLogger(__name__)
"""Logs say counts and times only: a profile and what was written for it are private."""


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
        started = time.perf_counter()
        sources = self.retriever.retrieve(
            profile, window_start=window_start, as_of=as_of, exclude=exclude
        )
        log.info(
            "Generate step retrieve: %d interests in, %d sources out, %.2fs",
            len(profile.interests),
            len(sources),
            time.perf_counter() - started,
        )
        # With nothing to write about, the paid call is skipped.
        started = time.perf_counter()
        draft = (
            self.writer.write(profile, sources, as_of=as_of) if sources else Draft(())
        )
        drafted = sum(len(section.items) for section in draft.sections)
        log.info(
            "Generate step write: %d sources in, %d items out, %.2fs",
            len(sources),
            drafted,
            time.perf_counter() - started,
        )
        started = time.perf_counter()
        markdown, citations = self.renderer.render(
            draft, sources, profile=profile, as_of=as_of
        )
        log.info(
            "Generate step render: %d items in, %d sources cited, %.2fs",
            drafted,
            len(citations),
            time.perf_counter() - started,
        )
        return Briefing(
            as_of=as_of, profile=profile, markdown=markdown, citations=citations
        )
