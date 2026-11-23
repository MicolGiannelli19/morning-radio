"""Contract tests: every `SourceRecordStore` and `VectorStore` must pass these.

Add a real implementation to the fixture params and it runs the same tests.
"""

from collections.abc import Callable
from dataclasses import replace
from datetime import date

import pytest

from rag.models import INDEXED, CheckResult, Source, Status, VectorRecord
from rag.stores import (
    InMemorySourceRecordStore,
    InMemoryVectorStore,
    SourceRecordStore,
    VectorStore,
)


@pytest.fixture(params=[InMemorySourceRecordStore])
def records(request: pytest.FixtureRequest) -> SourceRecordStore:
    factory: Callable[[], SourceRecordStore] = request.param
    return factory()


@pytest.fixture(params=[InMemoryVectorStore])
def vectors(request: pytest.FixtureRequest) -> VectorStore:
    factory: Callable[[], VectorStore] = request.param
    return factory()


def source(
    id: str = "s1", url: str = "https://example.com/a", content_hash: str = "h1"
) -> Source:
    return Source(
        id=id,
        url=url,
        title="A title",
        description="",
        raw_text="text",
        cleaned_text="text",
        content_hash=content_hash,
        status=INDEXED,
    )


def vector(id: str, source_id: str = "s1", text: str = "chunk") -> VectorRecord:
    return VectorRecord(
        id=id,
        source_id=source_id,
        kind="chunk",
        text=text,
        vector=(0.6, 0.8),
        embedding_model="fake-embedding-2",
        published_at=date(2025, 5, 2),
        regions=("GB",),
        language="en",
        cluster_id=source_id,
        is_primary=True,
        flagged=False,
    )


def test_a_source_keeps_its_status_and_check_results(
    records: SourceRecordStore,
) -> None:
    rejected = replace(
        source(),
        status=Status("rejected", "unsafe_url"),
        check_results=(
            CheckResult("invalid_input", "pass"),
            CheckResult("unsafe_url", "reject", "unsafe_url"),
        ),
    )
    records.upsert(rejected)
    assert records.get(rejected.id) == rejected


class TestSourceRecordStore:
    def test_an_unknown_source_is_not_found(self, records: SourceRecordStore) -> None:
        assert records.get("missing") is None
        assert records.get_by_url("https://example.com/missing") is None

    def test_a_saved_source_is_found_by_id_and_by_url(
        self, records: SourceRecordStore
    ) -> None:
        records.upsert(source())

        assert records.get("s1") == source()
        assert records.get_by_url("https://example.com/a") == source()

    def test_saving_the_same_source_again_replaces_it(
        self, records: SourceRecordStore
    ) -> None:
        records.upsert(source(content_hash="old"))
        records.upsert(source(content_hash="new"))

        found = records.get_by_url("https://example.com/a")
        assert found is not None
        assert found.content_hash == "new"


class TestVectorStore:
    def test_a_source_with_no_vectors_has_none(self, vectors: VectorStore) -> None:
        assert vectors.vectors_for("missing") == []

    def test_saved_vectors_are_listed_for_their_source_only(
        self, vectors: VectorStore
    ) -> None:
        vectors.replace_source("s1", [vector("s1:0"), vector("s1:1")])
        vectors.replace_source("s2", [vector("s2:0", source_id="s2")])

        assert vectors.vectors_for("s1") == [vector("s1:0"), vector("s1:1")]

    def test_saving_the_same_vectors_again_changes_nothing(
        self, vectors: VectorStore
    ) -> None:
        vectors.replace_source("s1", [vector("s1:0")])
        vectors.replace_source("s1", [vector("s1:0")])

        assert vectors.vectors_for("s1") == [vector("s1:0")]

    def test_replacing_a_source_keeps_only_its_new_vectors(
        self, vectors: VectorStore
    ) -> None:
        vectors.replace_source("s1", [vector("s1:0"), vector("s1:1", text="old")])

        vectors.replace_source("s1", [vector("s1:1", text="new")])

        assert vectors.vectors_for("s1") == [vector("s1:1", text="new")]

    def test_replacing_a_source_leaves_other_sources_alone(
        self, vectors: VectorStore
    ) -> None:
        vectors.replace_source("s1", [vector("s1:0")])
        vectors.replace_source("s2", [vector("s2:0", source_id="s2")])

        vectors.replace_source("s1", [])

        assert vectors.vectors_for("s1") == []
        assert vectors.vectors_for("s2") == [vector("s2:0", source_id="s2")]
