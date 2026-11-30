"""A run that is cut off between the two stores, over every pair of stores.

The vectors are saved before the record says the source is indexed (decision 6),
so a source that was cut off is never recorded as indexed, and the next run
redoes it.
"""

from collections.abc import Sequence
from contextlib import suppress
from datetime import date
from pathlib import Path

import pytest

from rag.embed import FakeEmbedder
from rag.index import IndexPipeline
from rag.index.checks import Check, CheckServices, CheckSettings, Registry, load_checks
from rag.index.checks.after_date import StaleOnArrival
from rag.index.chunk import FixedSizeChunker
from rag.index.clean import PassThroughCleaner
from rag.index.dates import RuleDater
from rag.index.enrich import FakeEnricher
from rag.index.loaders import InMemoryLoader
from rag.index.models import RawSource
from rag.index.retries import InMemoryFailedSourceStore, RetryPolicy
from rag.models import INDEXED, CheckResult, Source, VectorRecord
from rag.stores import SourceRecordStore, VectorStore

AS_OF = date(2025, 5, 6)
URL = "https://example.com/2025/05/02/story"
OLD, NEW = "The old text of the story. " * 10, "The new text of the story. " * 10
REJECTED = "Nothing an article would say."


class Interrupted(BaseException):
    """The process is lost, so nothing in the run can catch it as a source's failure."""


class CutOffBeforeTheStatus:
    """A record store that is lost, once, when a source is about to get its status."""

    def __init__(self, records: SourceRecordStore) -> None:
        self._records = records
        self.lost = False

    def get(self, source_id: str) -> Source | None:
        return self._records.get(source_id)

    def get_by_url(self, url: str) -> Source | None:
        return self._records.get_by_url(url)

    def upsert(self, source: Source) -> None:
        if source.status is not None and not self.lost:
            self.lost = True
            raise Interrupted
        self._records.upsert(source)


class CutOffBeforeTheVectors:
    """A vector store that is lost, once, when a source's vectors are replaced."""

    def __init__(self, vectors: VectorStore) -> None:
        self._vectors = vectors
        self.lost = False
        self.vectors_for = vectors.vectors_for
        self.search = vectors.search

    def replace_source(self, source_id: str, vectors: Sequence[VectorRecord]) -> None:
        if not self.lost:
            self.lost = True
            raise Interrupted
        self._vectors.replace_source(source_id, vectors)


@pytest.fixture(params=["before the vectors", "before the status"])
def cut_off(
    request: pytest.FixtureRequest, records: SourceRecordStore, vectors: VectorStore
) -> tuple[SourceRecordStore, VectorStore]:
    """The same stores, where the next run is cut off part-way."""
    if request.param == "before the vectors":
        return records, CutOffBeforeTheVectors(vectors)
    return CutOffBeforeTheStatus(records), vectors


@pytest.fixture
def config(tmp_path: Path) -> Path:
    config = tmp_path / "checks.toml"
    config.write_text(
        "[no_article]\nenabled = true\n"
        "[stale_on_arrival]\nenabled = true\nmax_age_months = 1\n"
    )
    return config


def index(
    records: SourceRecordStore,
    vectors: VectorStore,
    text: str,
    config: Path,
    as_of: date = AS_OF,
) -> dict[str, int]:
    """Index one page, and give the counts by status."""
    registered = Registry()
    registered.register(StaleOnArrival)

    @registered.register
    class NoArticle(Check[CheckSettings]):
        name = "no_article"
        hook = "after_clean"
        cost = "free"

        def run(self, source: Source) -> CheckResult:
            return self.reject() if source.cleaned_text == REJECTED else self.passed()

    pipeline = IndexPipeline(
        checks=load_checks(CheckServices(), config_file=config, registered=registered),
        cleaner=PassThroughCleaner(),
        dater=RuleDater(),
        enricher=FakeEnricher(),
        chunker=FixedSizeChunker(size=100),
        embedder=FakeEmbedder(dimensions=2),
        records=records,
        vectors=vectors,
        failed=InMemoryFailedSourceStore(),
        retries=RetryPolicy(),
    )
    page = RawSource(ref_id="a", url=URL, title="T", description="", text=text)
    return pipeline.run(InMemoryLoader([page]), as_of=as_of).counts.statuses


def index_cut_off(
    stores: tuple[SourceRecordStore, VectorStore],
    text: str,
    config: Path,
    as_of: date = AS_OF,
) -> None:
    with suppress(Interrupted):
        index(*stores, text, config, as_of)
    assert any(getattr(store, "lost", False) for store in stores), "it wasn't cut off"


def is_indexed(records: SourceRecordStore) -> bool:
    saved = records.get_by_url(URL)
    return saved is not None and saved.status == INDEXED


def found_text(vectors: VectorStore) -> str:
    """The text of every chunk a search can find."""
    hits = vectors.search(
        (1.0, 0.0),
        embedding_model="fake-embedding-2",
        kind="chunk",
        window_start=date(2025, 4, 6),
        as_of=AS_OF,
        limit=100,
    )
    return " ".join(hit.text for hit in hits)


def test_a_new_source_is_not_indexed_and_the_next_run_indexes_it(
    cut_off: tuple[SourceRecordStore, VectorStore],
    records: SourceRecordStore,
    vectors: VectorStore,
    config: Path,
) -> None:
    index_cut_off(cut_off, NEW, config)
    assert not is_indexed(records)

    assert index(records, vectors, NEW, config) == {"indexed": 1}

    assert is_indexed(records)
    assert "new text" in found_text(vectors)
    assert index(records, vectors, NEW, config) == {"skipped": 1}


@pytest.mark.parametrize(
    ("next_text", "found", "gone"),
    [(NEW, "new text", "old text"), (OLD, "old text", "new text")],
    ids=["the page is the same", "the page changed back"],
)
def test_a_changed_source_is_not_indexed_and_the_next_run_indexes_it(
    cut_off: tuple[SourceRecordStore, VectorStore],
    records: SourceRecordStore,
    vectors: VectorStore,
    config: Path,
    next_text: str,
    found: str,
    gone: str,
) -> None:
    index(records, vectors, OLD, config)

    index_cut_off(cut_off, NEW, config)
    assert not is_indexed(records)

    assert index(records, vectors, next_text, config) == {"indexed": 1}
    assert is_indexed(records)
    assert found in found_text(vectors)
    assert gone not in found_text(vectors)


@pytest.mark.parametrize(
    ("next_text", "found"),
    [(REJECTED, ""), (OLD, "old text")],
    ids=["the page is the same", "the page changed back"],
)
def test_a_source_that_is_now_rejected_is_not_indexed_and_the_next_run_settles_it(
    cut_off: tuple[SourceRecordStore, VectorStore],
    records: SourceRecordStore,
    vectors: VectorStore,
    config: Path,
    next_text: str,
    found: str,
) -> None:
    index(records, vectors, OLD, config)

    index_cut_off(cut_off, REJECTED, config)
    assert not is_indexed(records)

    index(records, vectors, next_text, config)
    assert is_indexed(records) == bool(found)
    assert found in found_text(vectors) and bool(found_text(vectors)) == bool(found)


def test_a_source_that_is_now_stale_is_not_indexed_and_the_next_run_settles_it(
    cut_off: tuple[SourceRecordStore, VectorStore],
    records: SourceRecordStore,
    vectors: VectorStore,
    config: Path,
) -> None:
    index(records, vectors, OLD, config)
    assert "old text" in found_text(vectors)
    stale_by = date(2025, 6, 3)

    index_cut_off(cut_off, NEW, config, stale_by)
    cut_short = records.get_by_url(URL)
    assert cut_short is not None and cut_short.status is None

    statuses = index(records, vectors, NEW, config, stale_by)
    assert statuses == {"rejected:stale_on_arrival": 1}
    saved = records.get_by_url(URL)
    assert saved is not None and str(saved.status) == "rejected:stale_on_arrival"
    assert found_text(vectors) == ""
    assert vectors.vectors_for(saved.id) == []
