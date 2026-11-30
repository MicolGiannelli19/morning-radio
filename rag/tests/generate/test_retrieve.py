"""Which sources a briefing is written from (G1-G3, G13)."""

from collections.abc import Collection
from datetime import date, timedelta

import pytest

from rag.generate.models import Profile, RetrievedSource
from rag.generate.retrieve import HITS_PER_INTEREST, MAX_SOURCES, Retriever
from rag.models import Status
from tests.generate.made_up import (
    AS_OF,
    PROFILE,
    WINDOW_START,
    Index,
    InterestEmbedder,
    id_of,
)

TELEMEDICINE, PRICING = PROFILE.interests
ONE_DAY = timedelta(days=1)


@pytest.fixture
def index() -> Index:
    return Index(InterestEmbedder(PROFILE.interests))


def found(
    index: Index,
    *,
    profile: Profile = PROFILE,
    exclude: Collection[str] = (),
) -> list[RetrievedSource]:
    retriever: Retriever = index.retriever()
    return retriever.retrieve(
        profile, window_start=WINDOW_START, as_of=AS_OF, exclude=exclude
    )


def titles(sources: list[RetrievedSource]) -> list[str]:
    return [source.title for source in sources]


def test_a_source_comes_with_its_record_and_the_interest_it_was_found_for(
    index: Index,
) -> None:
    index.add("a", {PRICING: 0.9})

    assert found(index) == [
        RetrievedSource(
            id=id_of("a"),
            url="https://example.com/a",
            title="Title a",
            published_at=AS_OF,
            summary="Summary a",
            interests=(PRICING,),
            chunks=("a chunk 1",),
        )
    ]


def test_an_excluded_source_is_never_selected(index: Index) -> None:
    index.add("sent", {TELEMEDICINE: 1.0}, {PRICING: 1.0})
    index.add("new", {TELEMEDICINE: 0.5})

    assert titles(found(index)) == ["Title sent", "Title new"]
    assert titles(found(index, exclude=[id_of("sent")])) == ["Title new"]


def test_no_source_of_an_excluded_story_is_selected(index: Index) -> None:
    index.add("first", {TELEMEDICINE: 0.9}, story="sent story")
    index.add("second", {PRICING: 0.9}, story="sent story", is_primary=False)

    assert found(index, exclude=[id_of("sent story")]) == []


@pytest.mark.parametrize(
    ("published_at", "selected"),
    [
        (WINDOW_START - ONE_DAY, False),
        (WINDOW_START, True),
        (AS_OF, True),
        (AS_OF + ONE_DAY, False),
        (None, False),
    ],
)
def test_only_a_source_published_in_the_window_is_selected(
    index: Index, published_at: date | None, selected: bool
) -> None:
    index.add("a", {TELEMEDICINE: 1.0}, published_at=published_at)

    assert bool(found(index)) is selected


@pytest.mark.parametrize("real", [WINDOW_START - ONE_DAY, AS_OF + ONE_DAY])
def test_a_vector_whose_date_is_out_of_date_does_not_let_its_source_in(
    index: Index, real: date
) -> None:
    index.add("a", {TELEMEDICINE: 1.0}, record_published_at=real)

    assert found(index) == []


def test_only_an_indexed_source_is_selected(index: Index) -> None:
    index.add("rejected", {TELEMEDICINE: 1.0}, status=Status("rejected", "unsafe_url"))
    index.add("held", {TELEMEDICINE: 1.0}, status=Status("flagged", "hate"))
    index.add("held back", {TELEMEDICINE: 1.0}, flagged=True)
    index.add("cut off", {TELEMEDICINE: 1.0}, status=None)
    index.add("not saved", {TELEMEDICINE: 1.0}, saved=False)

    assert found(index) == []


def test_an_interest_with_nothing_similar_enough_finds_nothing(index: Index) -> None:
    index.add("close", {TELEMEDICINE: 0.31})
    index.add("not close", {PRICING: 0.29})

    assert titles(found(index)) == ["Title close"]


def test_at_most_twelve_sources_are_selected(index: Index) -> None:
    for n in range(20):
        index.add(f"t{n}", {TELEMEDICINE: 0.9 - n / 100})

    assert titles(found(index)) == [f"Title t{n}" for n in range(12)]


def test_the_best_source_of_every_interest_is_selected() -> None:
    profile = Profile("Analyst", (TELEMEDICINE, PRICING, "Vaccines"), "USA")
    index = Index(InterestEmbedder(profile.interests))
    for n in range(20):  # Each is found for two interests, so it ranks above one.
        index.add(f"t{n}", {TELEMEDICINE: 0.7 - n / 100, PRICING: 0.7 - n / 100})
    index.add("v", {"Vaccines": 0.35})

    sources = found(index, profile=profile)

    assert len(sources) == MAX_SOURCES
    assert "Title v" in titles(sources)


def test_sources_outside_the_window_do_not_crowd_out_one_inside(index: Index) -> None:
    for n in range(HITS_PER_INTEREST):
        index.add(f"old{n}", {TELEMEDICINE: 0.9}, published_at=date(2025, 4, 5))
    index.add("new", {TELEMEDICINE: 0.5})

    assert titles(found(index)) == ["Title new"]


def test_more_interests_than_sources_still_get_their_best_source_each() -> None:
    interests = tuple(f"Interest {n}" for n in range(MAX_SOURCES + 2))
    index = Index(InterestEmbedder(interests))
    for interest in interests:
        index.add(f"first {interest}", {interest: 0.9})
        index.add(f"second {interest}", {interest: 0.8})

    sources = found(index, profile=Profile("Analyst", interests, "USA"))

    assert {source.interests for source in sources} == {(i,) for i in interests}
    assert len(sources) == len(interests)


def test_a_source_found_for_two_interests_comes_before_the_best_of_one(
    index: Index,
) -> None:
    index.add("one", {TELEMEDICINE: 0.9})
    index.add("both", {TELEMEDICINE: 0.6, PRICING: 0.6})

    sources = found(index)

    assert titles(sources) == ["Title both", "Title one"]
    assert sources[0].interests == (TELEMEDICINE, PRICING)


def test_sources_of_one_story_count_once_and_the_primary_source_is_cited(
    index: Index,
) -> None:
    index.add("copy", {TELEMEDICINE: 0.9}, story="s", is_primary=False)
    index.add("primary", {TELEMEDICINE: 0.8}, story="s")

    assert titles(found(index)) == ["Title primary"]


def test_the_writer_is_shown_the_two_best_chunks_best_first(index: Index) -> None:
    index.add(
        "a",
        {TELEMEDICINE: 0.5},
        {TELEMEDICINE: 0.9},
        {TELEMEDICINE: 0.7, PRICING: 0.6},
    )

    [source] = found(index)

    assert source.chunks == ("a chunk 2", "a chunk 3")


def test_a_profile_with_no_interests_finds_nothing(index: Index) -> None:
    index.add("a", {TELEMEDICINE: 0.9})

    assert found(index, profile=Profile("Analyst", (), "USA")) == []
