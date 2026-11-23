"""Contract tests: every `SourceRecordStore` and `VectorStore` must pass these.

The `records` and `vectors` fixtures in `conftest.py` give each test every
implementation in turn. Add a new one to their params.
"""

import math
import uuid
from dataclasses import fields, replace
from datetime import date

import pytest

from rag.models import (
    INDEXED,
    CheckResult,
    SearchHit,
    Source,
    Status,
    VectorKind,
    VectorRecord,
)
from rag.stores import SourceRecordStore, VectorStore

MODEL = "fake-embedding-2"
AS_OF = date(2025, 5, 6)


def id_of(name: str) -> str:
    """The same id for the same name, so tests can call things `s1`."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, name))


def source(
    name: str = "s1",
    url: str = "https://example.com/a",
    content_hash: str = "h1",
    published_at: date | None = None,
    first_seen_at: date | None = AS_OF,
) -> Source:
    return Source(
        id=id_of(name),
        url=url,
        title="A title",
        description="",
        raw_text="text",
        first_seen_at=first_seen_at,
        cleaned_text="text",
        content_hash=content_hash,
        published_at=published_at,
        status=INDEXED,
    )


EVERY_FIELD = Source(
    id=id_of("every field"),
    url="https://example.com/every-field",
    title="Telemedicine rules",
    description="What changes in May.",
    raw_text="[Home](/) Telemedicine rules change.",
    source_type="web_results",
    first_seen_at=date(2025, 5, 3),
    cleaned_text="Telemedicine rules change.",
    content_hash="h2",
    cleaner_version="lines-1",
    published_at=date(2025, 5, 2),
    date_method="url",
    summary="The rules change.",
    regions=("GB", "EU"),
    topics=("telemedicine",),
    language="en",
    is_article=False,
    suspected_injection=True,
    enrich_prompt_version="prompt-1",
    embedding_model=MODEL,
    cluster_id=id_of("story"),
    is_primary=True,
    check_results=(
        CheckResult("invalid_input", "pass"),
        CheckResult("unsafe_url", "reject", "blocklisted"),
    ),
    status=Status("rejected", "unsafe_url"),
)


class TestSourceRecordStore:
    def test_an_unknown_source_is_not_found(self, records: SourceRecordStore) -> None:
        assert records.get(id_of("missing")) is None
        assert records.get_by_url("https://example.com/missing") is None

    def test_a_saved_source_is_found_by_id_and_by_url(
        self, records: SourceRecordStore
    ) -> None:
        records.upsert(source())

        assert records.get(id_of("s1")) == source()
        assert records.get_by_url("https://example.com/a") == source()

    def test_a_source_keeps_every_field(self, records: SourceRecordStore) -> None:
        defaults = source()
        same = [
            f.name
            for f in fields(Source)
            if getattr(EVERY_FIELD, f.name) == getattr(defaults, f.name)
        ]
        assert same == [], "give each field of EVERY_FIELD a value of its own"

        records.upsert(EVERY_FIELD)

        assert records.get(EVERY_FIELD.id) == EVERY_FIELD

    def test_a_source_still_being_processed_has_no_status(
        self, records: SourceRecordStore
    ) -> None:
        records.upsert(replace(source(), status=None))

        found = records.get(id_of("s1"))
        assert found is not None
        assert found.status is None

    def test_saving_the_same_source_again_replaces_it(
        self, records: SourceRecordStore
    ) -> None:
        records.upsert(source(content_hash="old"))
        records.upsert(source(content_hash="new"))

        found = records.get_by_url("https://example.com/a")
        assert found is not None
        assert found.content_hash == "new"

    @pytest.mark.parametrize(
        ("before", "after"),
        [
            (None, date(2025, 5, 2)),
            (date(2025, 5, 2), None),
            (date(2025, 5, 2), date(2025, 5, 3)),
            (date(2025, 4, 27), date(2025, 4, 28)),
            (date(2024, 12, 31), date(2025, 1, 1)),
        ],
        ids=["found", "lost", "same week", "next week", "across a new year"],
    )
    def test_a_source_whose_published_date_changes_is_still_one_source(
        self, records: SourceRecordStore, before: date | None, after: date | None
    ) -> None:
        records.upsert(source(published_at=before))
        records.upsert(source(published_at=after))

        assert records.get(id_of("s1")) == source(published_at=after)
        assert records.get_by_url("https://example.com/a") == source(published_at=after)

    def test_a_source_replaces_itself_only(self, records: SourceRecordStore) -> None:
        other = source("s2", url="https://example.com/b", published_at=AS_OF)
        records.upsert(other)
        records.upsert(source(published_at=AS_OF))
        records.upsert(source(published_at=date(2025, 4, 1)))

        assert records.get(other.id) == other

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            (date(2025, 5, 1), date(2025, 5, 6)),
            (date(2025, 5, 6), date(2025, 5, 1)),
        ],
        ids=["seen again later", "seen again in a run for an earlier day"],
    )
    def test_the_earliest_day_a_source_was_seen_is_kept(
        self, records: SourceRecordStore, first: date, second: date
    ) -> None:
        records.upsert(source(first_seen_at=first))
        records.upsert(source(first_seen_at=second, content_hash="new"))

        found = records.get(id_of("s1"))
        assert found is not None
        assert found.first_seen_at == date(2025, 5, 1)
        assert found.content_hash == "new"

    def test_a_source_that_does_not_say_when_it_was_first_seen_is_refused(
        self, records: SourceRecordStore
    ) -> None:
        with pytest.raises(ValueError, match="first seen"):
            records.upsert(source(first_seen_at=None))

        assert records.get(id_of("s1")) is None

    @pytest.mark.parametrize("character", ["\x00", "\ud800"])
    def test_a_source_can_hold_any_character(
        self, records: SourceRecordStore, character: str
    ) -> None:
        odd = f"Before{character}after"
        url = f"https://example.com/{odd}"
        assert records.get_by_url(url) is None
        records.upsert(
            replace(
                source(url=url),
                title=odd,
                raw_text=odd,
                cleaned_text=odd,
                topics=(odd,),
                regions=(odd,),
            )
        )

        found = records.get_by_url(url)
        assert found is not None
        assert found.id == id_of("s1")
        for text in (found.title, found.raw_text, found.cleaned_text, *found.topics):
            assert text.startswith("Before") and text.endswith("after")

    def test_a_url_can_be_very_long(self, records: SourceRecordStore) -> None:
        url = "https://example.com/" + "".join(f"{n}/" for n in range(5000))
        records.upsert(source(url=url))

        assert records.get_by_url(url) == source(url=url)


RIGHT, UP, LEFT = (1.0, 0.0), (0.0, 1.0), (-1.0, 0.0)


def vector(
    name: str,
    source_name: str = "s1",
    text: str = "chunk",
    pointing: tuple[float, ...] = RIGHT,
    kind: VectorKind = "chunk",
    published_at: date | None = date(2025, 5, 2),
    regions: tuple[str, ...] = ("GB",),
    embedding_model: str = MODEL,
    flagged: bool = False,
) -> VectorRecord:
    return VectorRecord(
        id=id_of(name),
        source_id=id_of(source_name),
        kind=kind,
        text=text,
        vector=pointing,
        embedding_model=embedding_model,
        published_at=published_at,
        regions=regions,
        language="en",
        cluster_id=id_of(source_name),
        is_primary=True,
        flagged=flagged,
    )


class TestSavingVectors:
    def test_a_source_with_no_vectors_has_none(self, vectors: VectorStore) -> None:
        assert vectors.vectors_for(id_of("missing")) == []

    def test_saved_vectors_are_listed_for_their_source_only(
        self, vectors: VectorStore
    ) -> None:
        vectors.replace_source(id_of("s1"), [vector("s1:0"), vector("s1:1")])
        vectors.replace_source(id_of("s2"), [vector("s2:0", "s2")])

        assert vectors.vectors_for(id_of("s1")) == [vector("s1:0"), vector("s1:1")]

    def test_a_vector_keeps_every_field(self, vectors: VectorStore) -> None:
        saved = replace(
            vector("v", kind="source", regions=("GB", "EU"), flagged=True),
            language="de",
            cluster_id=id_of("another story"),
            is_primary=False,
        )
        undated = vector("undated", published_at=None, regions=())
        vectors.replace_source(id_of("s1"), [saved, undated])

        assert vectors.vectors_for(id_of("s1")) == [saved, undated]

    def test_vectors_are_listed_in_the_order_they_were_last_saved(
        self, vectors: VectorStore
    ) -> None:
        saved = [vector(f"s1:{n}") for n in range(16)]
        vectors.replace_source(id_of("s1"), saved)
        assert vectors.vectors_for(id_of("s1")) == saved

        vectors.replace_source(id_of("s1"), saved[::-1])
        assert vectors.vectors_for(id_of("s1")) == saved[::-1]

    def test_saving_the_same_vectors_again_changes_nothing(
        self, vectors: VectorStore
    ) -> None:
        vectors.replace_source(id_of("s1"), [vector("s1:0")])
        vectors.replace_source(id_of("s1"), [vector("s1:0")])

        assert vectors.vectors_for(id_of("s1")) == [vector("s1:0")]

    def test_replacing_a_source_keeps_only_its_new_vectors(
        self, vectors: VectorStore
    ) -> None:
        vectors.replace_source(
            id_of("s1"), [vector("s1:0"), vector("s1:1", text="old")]
        )

        vectors.replace_source(id_of("s1"), [vector("s1:1", text="new")])

        assert vectors.vectors_for(id_of("s1")) == [vector("s1:1", text="new")]

    def test_replacing_a_source_leaves_other_sources_alone(
        self, vectors: VectorStore
    ) -> None:
        vectors.replace_source(id_of("s1"), [vector("s1:0")])
        vectors.replace_source(id_of("s2"), [vector("s2:0", "s2")])

        vectors.replace_source(id_of("s1"), [])

        assert vectors.vectors_for(id_of("s1")) == []
        assert vectors.vectors_for(id_of("s2")) == [vector("s2:0", "s2")]

    @pytest.mark.parametrize("character", ["\x00", "\ud800"])
    def test_a_chunk_can_hold_any_character(
        self, vectors: VectorStore, character: str
    ) -> None:
        odd = vector("odd", text=f"Before{character}after")
        vectors.replace_source(id_of("s1"), [odd])

        [found] = vectors.vectors_for(id_of("s1"))
        assert found.text.startswith("Before") and found.text.endswith("after")

    def test_a_vector_comes_back_the_same_to_32_bits(
        self, vectors: VectorStore
    ) -> None:
        pointing = (0.6, 0.8)
        vectors.replace_source(id_of("s1"), [vector("v", pointing=pointing)])

        [found] = vectors.vectors_for(id_of("s1"))
        assert found.vector == pytest.approx(pointing, rel=1e-6)


def search(
    vectors: VectorStore,
    query: tuple[float, ...] = RIGHT,
    *,
    embedding_model: str = MODEL,
    kind: VectorKind = "chunk",
    window_start: date = date(2025, 4, 6),
    regions: tuple[str, ...] = (),
    limit: int = 10,
) -> list[SearchHit]:
    return vectors.search(
        query,
        embedding_model=embedding_model,
        kind=kind,
        window_start=window_start,
        as_of=AS_OF,
        regions=regions,
        limit=limit,
    )


def texts(hits: list[SearchHit]) -> set[str]:
    return {hit.text for hit in hits}


class TestSearch:
    def test_an_empty_store_has_nothing_to_find(self, vectors: VectorStore) -> None:
        assert search(vectors) == []

    def test_the_most_similar_vectors_come_first_with_their_similarity(
        self, vectors: VectorStore
    ) -> None:
        slanted = (0.6, 0.8)
        vectors.replace_source(
            id_of("s1"),
            [
                vector("left", text="left", pointing=LEFT),
                vector("slanted", text="slanted", pointing=slanted),
                vector("right", text="right", pointing=RIGHT),
                vector("up", text="up", pointing=UP),
            ],
        )

        hits = search(vectors, RIGHT)

        assert [hit.text for hit in hits] == ["right", "slanted", "up", "left"]
        for hit, similarity in zip(hits, [1.0, 0.6, 0.0, -1.0], strict=True):
            assert math.isclose(hit.score, similarity, abs_tol=1e-6)

    def test_a_search_finds_no_more_than_its_limit(self, vectors: VectorStore) -> None:
        vectors.replace_source(
            id_of("s1"),
            [vector("best", text="best"), vector("next", pointing=UP)],
        )

        assert texts(search(vectors, limit=1)) == {"best"}

    def test_a_hit_carries_what_results_are_filtered_and_grouped_on(
        self, vectors: VectorStore
    ) -> None:
        saved = replace(
            vector("v", regions=("GB", "EU")),
            cluster_id=id_of("another story"),
            language="de",
            is_primary=False,
        )
        vectors.replace_source(id_of("s1"), [saved])

        [hit] = search(vectors)

        assert math.isclose(hit.score, 1.0, abs_tol=1e-6)
        assert replace(hit, score=1.0) == SearchHit(
            vector_id=id_of("v"),
            source_id=id_of("s1"),
            text="chunk",
            score=1.0,
            published_at=date(2025, 5, 2),
            regions=("GB", "EU"),
            language="de",
            cluster_id=id_of("another story"),
            is_primary=False,
        )

    def test_only_vectors_published_in_the_window_are_found(
        self, vectors: VectorStore
    ) -> None:
        days = [date(2025, 4, 5), date(2025, 4, 6), AS_OF, date(2025, 5, 7)]
        vectors.replace_source(
            id_of("s1"),
            [vector(str(day), text=str(day), published_at=day) for day in days],
        )

        found = texts(search(vectors, window_start=date(2025, 4, 6)))

        assert found == {"2025-04-06", "2025-05-06"}

    def test_an_undated_vector_is_never_found(self, vectors: VectorStore) -> None:
        vectors.replace_source(id_of("s1"), [vector("v", published_at=None)])

        assert search(vectors, window_start=date.min) == []

    def test_with_regions_only_vectors_about_one_of_them_are_found(
        self, vectors: VectorStore
    ) -> None:
        vectors.replace_source(
            id_of("s1"),
            [
                vector("gb", text="GB", regions=("GB",)),
                vector("both", text="US and EU", regions=("US", "EU")),
                vector("fr", text="FR", regions=("FR",)),
                vector("none", text="none", regions=()),
            ],
        )

        assert texts(search(vectors, regions=("GB", "EU"))) == {"GB", "US and EU"}
        assert texts(search(vectors, regions=())) == {"GB", "US and EU", "FR", "none"}

    def test_the_window_and_the_regions_both_hold(self, vectors: VectorStore) -> None:
        old = date(2025, 1, 1)
        vectors.replace_source(
            id_of("s1"),
            [
                vector("both", text="both"),
                vector("old", text="old", published_at=old),
                vector("abroad", text="abroad", regions=("US",)),
            ],
        )

        assert texts(search(vectors, regions=("GB",))) == {"both"}

    def test_chunks_and_source_vectors_are_searched_apart(
        self, vectors: VectorStore
    ) -> None:
        vectors.replace_source(
            id_of("s1"),
            [vector("c", text="chunk"), vector("s", text="source", kind="source")],
        )

        assert texts(search(vectors, kind="chunk")) == {"chunk"}
        assert texts(search(vectors, kind="source")) == {"source"}

    def test_vectors_of_another_model_are_not_compared(
        self, vectors: VectorStore
    ) -> None:
        vectors.replace_source(id_of("s1"), [vector("v", embedding_model="old")])

        assert search(vectors) == []
        assert len(search(vectors, embedding_model="old")) == 1

    def test_a_flagged_vector_is_never_found(self, vectors: VectorStore) -> None:
        vectors.replace_source(id_of("s1"), [vector("v", flagged=True)])

        assert search(vectors) == []

    def test_a_vector_that_was_replaced_is_not_found(
        self, vectors: VectorStore
    ) -> None:
        vectors.replace_source(id_of("s1"), [vector("v")])
        vectors.replace_source(id_of("s1"), [])

        assert search(vectors) == []
