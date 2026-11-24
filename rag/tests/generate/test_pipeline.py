"""One briefing, from a profile and an index: retrieve, write, render."""

from collections.abc import Sequence
from datetime import date

import pytest

from rag.embed import FakeEmbedder
from rag.generate import GeneratePipeline
from rag.generate.models import Draft, DraftItem, DraftSection, Profile, RetrievedSource
from rag.generate.write import FakeWriter, Writer
from rag.stores import InMemorySourceRecordStore, InMemoryVectorStore
from tests.generate.made_up import (
    AS_OF,
    PROFILE,
    WINDOW_START,
    Index,
    InterestEmbedder,
    id_of,
)

TELEMEDICINE, PRICING = PROFILE.interests


class RecordingWriter(FakeWriter):
    def __init__(self) -> None:
        self.given: list[list[RetrievedSource]] = []

    def write(
        self, profile: Profile, sources: Sequence[RetrievedSource], *, as_of: date
    ) -> Draft:
        self.given.append(list(sources))
        return super().write(profile, sources, as_of=as_of)


@pytest.fixture
def index() -> Index:
    return Index(InterestEmbedder(PROFILE.interests))


def pipeline(index: Index, writer: Writer) -> GeneratePipeline:
    return GeneratePipeline(
        embedder=index.embedder,
        records=index.records,
        vectors=index.vectors,
        writer=writer,
        min_score=0.3,
    )


def test_a_briefing_is_written_from_the_retrieved_sources_and_cites_them(
    index: Index,
) -> None:
    index.add("a", {TELEMEDICINE: 0.9})
    writer = RecordingWriter()

    briefing = pipeline(index, writer).run(
        PROFILE, window_start=WINDOW_START, as_of=AS_OF
    )

    [[given]] = writer.given
    assert given.id == id_of("a")
    assert briefing.as_of == AS_OF
    assert briefing.profile == PROFILE
    assert [citation.source_id for citation in briefing.citations] == [id_of("a")]
    assert "- Summary a [[1]](https://example.com/a)" in briefing.markdown


def test_what_the_user_was_already_sent_is_left_out(index: Index) -> None:
    index.add("sent", {TELEMEDICINE: 0.9})
    index.add("new", {TELEMEDICINE: 0.8})

    briefing = pipeline(index, FakeWriter()).run(
        PROFILE, window_start=WINDOW_START, as_of=AS_OF, exclude=[id_of("sent")]
    )

    assert "Summary new" in briefing.markdown
    assert "sent" not in briefing.markdown


def test_with_no_sources_the_writer_is_not_asked_and_the_briefing_says_so(
    index: Index,
) -> None:
    writer = RecordingWriter()

    briefing = pipeline(index, writer).run(
        PROFILE, window_start=WINDOW_START, as_of=AS_OF
    )

    assert writer.given == []
    assert briefing.citations == ()
    assert "No news for: Telemedicine, Drug pricing." in briefing.markdown


def test_a_source_the_writer_was_not_given_is_never_cited(index: Index) -> None:
    class Inventive:
        def write(
            self,
            profile: Profile,
            sources: Sequence[RetrievedSource],
            *,
            as_of: date,
        ) -> Draft:
            beyond = (len(sources) + 1,)
            items = (DraftItem("Made up.", "", beyond), DraftItem("Real.", "", (1,)))
            return Draft((DraftSection(profile.interests[0], items),))

    index.add("a", {TELEMEDICINE: 0.9})

    briefing = pipeline(index, Inventive()).run(
        PROFILE, window_start=WINDOW_START, as_of=AS_OF
    )

    assert "Real." in briefing.markdown
    assert "Made up." not in briefing.markdown


def test_the_stand_ins_run_offline_over_an_empty_index() -> None:
    briefing = GeneratePipeline(
        embedder=FakeEmbedder(),
        records=InMemorySourceRecordStore(),
        vectors=InMemoryVectorStore(),
        writer=FakeWriter(),
        min_score=-1.0,
    ).run(PROFILE, window_start=WINDOW_START, as_of=AS_OF)

    assert briefing.markdown.startswith("# Morning briefing, 6 May 2025\n")
