"""One bad source never stops a run, and it is tried again until it is dead (I9).

Every attempt here is made by a whole run of the pipeline, with one component
that breaks.
"""

import json
import logging
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path

import pytest

from rag.embed import Embedder, FakeEmbedder
from rag.failures import StageFailure
from rag.index import IndexPipeline
from rag.index import pipeline as pipeline_module
from rag.index.checks import Checks, CheckServices, Hook, PassEverything, load_checks
from rag.index.checks.url_reputation import FakeUrlReputationService
from rag.index.chunk import FixedSizeChunker
from rag.index.clean import Cleaner, PassThroughCleaner
from rag.index.dates import UrlDater
from rag.index.enrich import Enricher, Enrichment, FakeEnricher
from rag.index.loaders import InMemoryLoader, JsonFileLoader
from rag.index.models import RawSource, Run
from rag.index.retries import FailedSource, InMemoryFailedSourceStore, RetryPolicy
from rag.index.urls import source_id_for
from rag.models import DEAD, INDEXED, Source, Status, VectorRecord
from rag.stores import InMemorySourceRecordStore, InMemoryVectorStore

AS_OF = date(2025, 5, 6)
NEXT_DAY = AS_OF + timedelta(days=1)
DUE = [AS_OF, NEXT_DAY, AS_OF + timedelta(days=3)]
"""The as-of dates of three runs, each on the day the next attempt is due."""

BROKEN = "https://example.com/broken"
FINE = "https://example.com/fine"
BROKEN_ID, FINE_ID = source_id_for(BROKEN), source_id_for(FINE)


def raw(url: str, text: str, *, ref_id: str = "a") -> RawSource:
    return RawSource(ref_id=ref_id, url=url, title="A title", description="", text=text)


BAD = raw(BROKEN, "A broken story.", ref_id="bad")
GOOD = raw(FINE, "A fine story.", ref_id="good")


class BreakingEnricher(FakeEnricher):
    """Raises for a source whose text says it is broken, and counts its calls."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error or StageFailure("server_error")
        self.fixed = False
        self.calls: list[str] = []

    def enrich(self, source: Source, *, needs_date: bool, as_of: date) -> Enrichment:
        self.calls.append(source.url)
        if "broken" in source.cleaned_text and not self.fixed:
            raise self.error
        return super().enrich(source, needs_date=needs_date, as_of=as_of)


class BreakingCleaner(PassThroughCleaner):
    def clean(self, text: str, *, url: str) -> str:
        if "broken" in text:
            raise ValueError("a bug in the cleaner")
        return super().clean(text, url=url)


class BreakingCheck:
    """Checks that raise at one hook, rather than saying that they failed."""

    version = "breaking-0"

    def __init__(self, at: Hook) -> None:
        self.at = at

    def run(self, hook: Hook, source: Source) -> Source:
        if hook == self.at and source.url == BROKEN:
            raise ConnectionError
        return source


class BreakingEmbedder(FakeEmbedder):
    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if any("broken" in text for text in texts):
            raise StageFailure("rate_limit")
        return super().embed(texts)


class BreakingVectorStore(InMemoryVectorStore):
    def __init__(self) -> None:
        super().__init__()
        self.fixed = False

    def replace_source(self, source_id: str, vectors: Sequence[VectorRecord]) -> None:
        if source_id == BROKEN_ID and not self.fixed:
            raise ConnectionError
        super().replace_source(source_id, vectors)


class BreakingRecordStore(InMemorySourceRecordStore):
    def __init__(self) -> None:
        super().__init__()
        self.fixed = False

    def upsert(self, source: Source) -> None:
        if source.url == BROKEN and not self.fixed:
            raise TimeoutError
        super().upsert(source)


class UnreadableRecordStore(InMemorySourceRecordStore):
    def get_by_url(self, url: str) -> Source | None:
        raise ConnectionError


class BreakingFailedSourceStore(InMemoryFailedSourceStore):
    def upsert(self, failed: FailedSource) -> None:
        raise ConnectionError


@pytest.fixture
def records() -> InMemorySourceRecordStore:
    return InMemorySourceRecordStore()


@pytest.fixture
def vectors() -> InMemoryVectorStore:
    return InMemoryVectorStore()


@pytest.fixture
def failed() -> InMemoryFailedSourceStore:
    return InMemoryFailedSourceStore()


@pytest.fixture
def enricher() -> BreakingEnricher:
    return BreakingEnricher()


class Pipelines:
    """Makes a pipeline over one set of stores, with whatever breaks in it."""

    def __init__(
        self,
        records: InMemorySourceRecordStore,
        vectors: InMemoryVectorStore,
        failed: InMemoryFailedSourceStore,
    ) -> None:
        self.records, self.vectors, self.failed = records, vectors, failed

    def make(
        self,
        *,
        checks: Checks | None = None,
        cleaner: Cleaner | None = None,
        enricher: Enricher | None = None,
        embedder: Embedder | None = None,
        records: InMemorySourceRecordStore | None = None,
        vectors: InMemoryVectorStore | None = None,
        failed: InMemoryFailedSourceStore | None = None,
    ) -> IndexPipeline:
        return IndexPipeline(
            checks=checks or PassEverything(),
            cleaner=cleaner or PassThroughCleaner(),
            dater=UrlDater(),
            enricher=enricher or FakeEnricher(),
            chunker=FixedSizeChunker(size=1000),
            embedder=embedder or FakeEmbedder(),
            records=records or self.records,
            vectors=vectors or self.vectors,
            failed=failed or self.failed,
            retries=RetryPolicy(),
        )


@pytest.fixture
def pipelines(
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
    failed: InMemoryFailedSourceStore,
) -> Pipelines:
    return Pipelines(records, vectors, failed)


@pytest.fixture
def pipeline(pipelines: Pipelines, enricher: BreakingEnricher) -> IndexPipeline:
    """A pipeline whose enricher fails for a source that says it is broken."""
    return pipelines.make(enricher=enricher)


def run(pipeline: IndexPipeline, *sources: RawSource, as_of: date = AS_OF) -> Run:
    return pipeline.run(InMemoryLoader(sources), as_of=as_of)


def statuses(
    pipeline: IndexPipeline, *sources: RawSource, as_of: date = AS_OF
) -> dict[str, int]:
    return run(pipeline, *sources, as_of=as_of).counts.statuses


# One bad source never stops a run


def test_a_source_that_always_fails_lets_the_run_finish_and_ends_dead(
    pipeline: IndexPipeline,
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
    failed: InMemoryFailedSourceStore,
) -> None:
    assert [statuses(pipeline, BAD, GOOD, as_of=day) for day in DUE] == [
        {"failed:server_error": 1, "indexed": 1},
        {"failed:server_error": 1, "skipped": 1},
        {"dead": 1, "skipped": 1},
    ]

    fine = records.get_by_url(FINE)
    assert fine is not None
    assert fine.status == INDEXED
    broken = failed.get(BROKEN_ID)
    assert broken is not None
    assert (broken.attempts, broken.status) == (3, DEAD)
    assert records.get_by_url(BROKEN) is None
    assert vectors.vectors_for(BROKEN_ID) == []


@pytest.mark.parametrize(
    ("broken", "reason"),
    [
        ({"checks": BreakingCheck("on_load")}, "unavailable"),
        ({"cleaner": BreakingCleaner()}, "unexpected_error"),
        ({"checks": BreakingCheck("after_clean")}, "unavailable"),
        ({"enricher": BreakingEnricher(TimeoutError())}, "timeout"),
        ({"enricher": BreakingEnricher(KeyError("summary"))}, "unexpected_error"),
        (
            {"enricher": BreakingEnricher(StageFailure("malformed_output"))},
            "malformed_output",
        ),
        ({"checks": BreakingCheck("after_enrich")}, "unavailable"),
        ({"embedder": BreakingEmbedder()}, "rate_limit"),
        ({"vectors": BreakingVectorStore()}, "unavailable"),
        ({"records": BreakingRecordStore()}, "timeout"),
    ],
    ids=lambda value: value if isinstance(value, str) else next(iter(value)),
)
def test_an_error_in_any_stage_fails_that_source_alone(
    pipelines: Pipelines, broken: dict[str, object], reason: str
) -> None:
    pipeline = pipelines.make(**broken)  # type: ignore[arg-type]

    assert statuses(pipeline, BAD, GOOD) == {f"failed:{reason}": 1, "indexed": 1}

    kept = pipelines.failed.get(BROKEN_ID)
    assert kept is not None
    assert (kept.attempts, kept.reason) == (1, reason)


def test_a_failure_that_cannot_be_recorded_does_not_stop_the_run(
    pipelines: Pipelines,
    enricher: BreakingEnricher,
    caplog: pytest.LogCaptureFixture,
) -> None:
    pipeline = pipelines.make(enricher=enricher, failed=BreakingFailedSourceStore())

    assert statuses(pipeline, BAD, GOOD) == {"failed:server_error": 1, "indexed": 1}
    assert "not recorded" in caplog.text


def test_a_source_with_no_url_that_fails_is_only_counted(
    pipeline: IndexPipeline, failed: InMemoryFailedSourceStore
) -> None:
    nameless = raw("", "A broken story.")

    assert statuses(pipeline, nameless, GOOD) == {
        "failed:server_error": 1,
        "indexed": 1,
    }
    assert failed.due(date(2099, 1, 1), after="", limit=10) == []


def test_an_entry_that_cannot_be_read_does_not_stop_the_run(
    pipelines: Pipelines, tmp_path: Path
) -> None:
    """JSON can hold half of a UTF-16 pair, which can't be encoded."""
    article = "A sentence of the article. " * 20
    path = tmp_path / "sources.json"
    path.write_text(
        json.dumps(
            {
                "reference_by_id": {
                    "a": {"url": "https://example.com/\ud800", "text": article},
                    "b": {"url": BROKEN, "text": f"\ud800 {article}"},
                    "c": {"url": FINE, "text": article},
                    "d": None,
                }
            }
        )
    )
    pipeline = pipelines.make(checks=load_checks(CheckServices()))

    assert pipeline.run(JsonFileLoader(path), as_of=AS_OF).counts.statuses == {
        "rejected:invalid_input": 2,
        "failed:unexpected_error": 1,
        "indexed": 1,
    }


def test_a_failed_source_is_logged_with_the_reason_it_is_counted_under(
    pipeline: IndexPipeline, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger="rag.index.pipeline"):
        run(pipeline, BAD, GOOD)

    [record] = caplog.records
    assert BROKEN in record.getMessage()
    assert "server_error" in record.getMessage()
    assert record.exc_info is None


def test_an_error_no_stage_named_is_logged_with_its_traceback(
    pipelines: Pipelines, caplog: pytest.LogCaptureFixture
) -> None:
    run(pipelines.make(enricher=BreakingEnricher(KeyError("summary"))), BAD)

    assert any(record.exc_info for record in caplog.records)


# A failure is tried again


def test_a_source_that_fails_once_and_then_works_ends_indexed(
    pipeline: IndexPipeline,
    enricher: BreakingEnricher,
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
    failed: InMemoryFailedSourceStore,
) -> None:
    assert statuses(pipeline, BAD) == {"failed:server_error": 1}
    enricher.fixed = True

    assert statuses(pipeline, BAD, as_of=NEXT_DAY) == {"indexed": 1}

    indexed = records.get_by_url(BROKEN)
    assert indexed is not None
    assert indexed.status == INDEXED
    assert vectors.vectors_for(BROKEN_ID) != []
    assert failed.get(BROKEN_ID) is None


def test_a_failed_source_the_loader_does_not_give_again_is_still_tried_again(
    pipeline: IndexPipeline,
    enricher: BreakingEnricher,
    records: InMemorySourceRecordStore,
) -> None:
    """Each run is given only what is new, so the failed version has to be kept."""
    run(pipeline, BAD)
    enricher.fixed = True

    second = run(pipeline, GOOD, as_of=NEXT_DAY)

    assert (second.counts.loaded, second.counts.retried) == (1, 1)
    assert second.counts.statuses == {"indexed": 2}
    indexed = records.get_by_url(BROKEN)
    assert indexed is not None
    assert (indexed.status, indexed.raw_text) == (INDEXED, BAD.text)


def test_a_failed_source_the_loader_gives_again_is_tried_once(
    pipeline: IndexPipeline, enricher: BreakingEnricher
) -> None:
    run(pipeline, BAD)

    second = run(pipeline, BAD, as_of=NEXT_DAY)

    assert (second.counts.loaded, second.counts.retried) == (1, 0)
    assert enricher.calls == [BROKEN, BROKEN]


@pytest.mark.parametrize("loaded_again", [True, False])
def test_a_source_waiting_for_its_next_attempt_is_not_paid_for(
    pipeline: IndexPipeline, enricher: BreakingEnricher, loaded_again: bool
) -> None:
    run(pipeline, BAD)
    run(pipeline, BAD, as_of=NEXT_DAY)
    paid = list(enricher.calls)

    day_after = run(
        pipeline, *([BAD] if loaded_again else []), as_of=AS_OF + timedelta(days=2)
    )

    assert enricher.calls == paid
    expected = {"failed:server_error": 1} if loaded_again else {}
    assert day_after.counts.statuses == expected


def test_repeating_a_run_does_not_use_up_the_attempts(
    pipelines: Pipelines, failed: InMemoryFailedSourceStore
) -> None:
    """Wherever it breaks, even before a run knows that the source is waiting."""
    cleaning = pipelines.make(cleaner=BreakingCleaner())
    loading = pipelines.make(checks=BreakingCheck("on_load"))
    reading = pipelines.make(records=UnreadableRecordStore())

    for pipeline in (reading, reading, loading, loading, cleaning, cleaning):
        run(pipeline, BAD)

    kept = failed.get(BROKEN_ID)
    assert kept is not None
    assert kept.attempts == 1


def test_two_copies_of_a_page_that_both_fail_are_one_attempt(
    pipelines: Pipelines, failed: InMemoryFailedSourceStore
) -> None:
    copy = raw(BROKEN, "A broken story, again.", ref_id="copy")

    run(pipelines.make(cleaner=BreakingCleaner()), BAD, copy)

    kept = failed.get(BROKEN_ID)
    assert kept is not None
    assert kept.attempts == 1


def test_a_copy_that_fails_on_load_never_displaces_a_good_one(
    pipelines: Pipelines,
    records: InMemorySourceRecordStore,
    failed: InMemoryFailedSourceStore,
) -> None:
    copy = raw(BROKEN, "A fine story.", ref_id="copy")

    assert statuses(pipelines.make(cleaner=BreakingCleaner()), BAD, copy) == {
        "failed:unexpected_error": 1,
        "indexed": 1,
    }
    indexed = records.get_by_url(BROKEN)
    assert indexed is not None
    assert indexed.raw_text == "A fine story."
    assert failed.get(BROKEN_ID) is None


def test_every_due_source_is_tried_however_many_pages_they_fill(
    pipeline: IndexPipeline,
    enricher: BreakingEnricher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pipeline_module, "DUE_PER_PAGE", 2)
    many = [raw(f"{BROKEN}/{n}", "A broken story.", ref_id=str(n)) for n in range(5)]
    run(pipeline, *many)

    assert run(pipeline, as_of=NEXT_DAY).counts.statuses == {"failed:server_error": 5}
    enricher.fixed = True
    assert run(pipeline, as_of=DUE[2]).counts.statuses == {"indexed": 5}


# What is saved about the page, and newer versions of it


def test_a_failure_leaves_the_version_already_indexed_alone(
    pipeline: IndexPipeline,
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
) -> None:
    run(pipeline, raw(BROKEN, "A fine story."))
    before = records.get_by_url(BROKEN), vectors.vectors_for(BROKEN_ID)

    for day in DUE:
        run(pipeline, BAD, as_of=day)

    assert (records.get_by_url(BROKEN), vectors.vectors_for(BROKEN_ID)) == before


@pytest.mark.parametrize("state", ["waiting", "dead"])
def test_the_newest_version_replaces_the_one_kept_for_the_next_attempt(
    pipeline: IndexPipeline, failed: InMemoryFailedSourceStore, state: str
) -> None:
    for day in DUE if state == "dead" else DUE[:1]:
        run(pipeline, BAD, as_of=day)
    before = failed.get(BROKEN_ID)
    assert before is not None
    newer = raw(BROKEN, "A broken story, with a correction.")

    assert statuses(pipeline, newer, as_of=DUE[-1] if state == "dead" else AS_OF) == {
        str(before.status): 1
    }

    kept = failed.get(BROKEN_ID)
    assert kept is not None
    assert kept.raw == newer
    assert (kept.attempts, kept.status) == (before.attempts, before.status)


@pytest.mark.parametrize("state", ["waiting", "dead"])
def test_a_failure_is_forgotten_when_the_page_goes_back_to_the_indexed_version(
    pipeline: IndexPipeline, failed: InMemoryFailedSourceStore, state: str
) -> None:
    old = raw(BROKEN, "A fine story.")
    run(pipeline, old)
    for day in DUE if state == "dead" else DUE[:1]:
        run(pipeline, BAD, as_of=day)

    assert statuses(pipeline, old, as_of=DUE[-1]) == {"skipped": 1}
    assert failed.get(BROKEN_ID) is None


# Rejections are permanent


@pytest.mark.parametrize("state", ["waiting", "dead"])
def test_a_page_whose_link_becomes_unsafe_is_taken_out_even_while_it_is_failing(
    pipeline: IndexPipeline,
    pipelines: Pipelines,
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
    failed: InMemoryFailedSourceStore,
    state: str,
) -> None:
    run(pipeline, raw(BROKEN, "A fine story."))
    for day in DUE if state == "dead" else DUE[:1]:
        run(pipeline, BAD, as_of=day)
    assert vectors.vectors_for(BROKEN_ID) != []
    unsafe = load_checks(
        CheckServices(url_reputation=FakeUrlReputationService({BROKEN}))
    )

    assert statuses(pipelines.make(checks=unsafe), BAD, as_of=DUE[-1]) == {
        "rejected:unsafe_url": 1
    }

    saved = records.get_by_url(BROKEN)
    assert saved is not None
    assert saved.status == Status("rejected", "unsafe_url")
    assert vectors.vectors_for(BROKEN_ID) == []
    assert failed.get(BROKEN_ID) is None


def test_a_rejected_source_is_never_retried(
    pipeline: IndexPipeline, pipelines: Pipelines, failed: InMemoryFailedSourceStore
) -> None:
    unsafe = load_checks(
        CheckServices(url_reputation=FakeUrlReputationService({BROKEN}))
    )
    run(pipelines.make(checks=unsafe), BAD)

    for day in (NEXT_DAY, AS_OF + timedelta(days=20)):
        later = run(pipeline, as_of=day)
        assert (later.counts.retried, later.counts.statuses) == (0, {})
    assert failed.get(BROKEN_ID) is None
    assert pipeline.retry_dead(as_of=NEXT_DAY) == 0


def test_a_retry_that_is_rejected_is_the_last(
    pipeline: IndexPipeline, pipelines: Pipelines, failed: InMemoryFailedSourceStore
) -> None:
    run(pipeline, BAD)
    unsafe = load_checks(
        CheckServices(url_reputation=FakeUrlReputationService({BROKEN}))
    )

    retried = run(pipelines.make(checks=unsafe), as_of=NEXT_DAY)

    assert retried.counts.statuses == {"rejected:unsafe_url": 1}
    assert failed.get(BROKEN_ID) is None


def test_a_rejection_removes_vectors_that_a_failed_attempt_left_with_no_record(
    pipelines: Pipelines, vectors: InMemoryVectorStore
) -> None:
    broken = BreakingRecordStore()
    run(pipelines.make(records=broken), BAD)
    assert vectors.vectors_for(BROKEN_ID) != []
    broken.fixed = True
    unsafe = load_checks(
        CheckServices(url_reputation=FakeUrlReputationService({BROKEN}))
    )

    run(pipelines.make(checks=unsafe, records=broken), as_of=NEXT_DAY)

    assert vectors.vectors_for(BROKEN_ID) == []


def test_a_rejection_that_could_not_be_saved_is_tried_again(
    pipelines: Pipelines,
) -> None:
    broken = BreakingVectorStore()
    broken.fixed = True
    run(pipelines.make(vectors=broken), raw(BROKEN, "A fine story."))
    broken.fixed = False
    unsafe = pipelines.make(
        vectors=broken,
        checks=load_checks(
            CheckServices(url_reputation=FakeUrlReputationService({BROKEN}))
        ),
    )
    assert statuses(unsafe, BAD) == {"failed:unavailable": 1}
    broken.fixed = True

    assert statuses(unsafe, as_of=NEXT_DAY) == {"rejected:unsafe_url": 1}
    assert broken.vectors_for(BROKEN_ID) == []


# Dead sources


def test_a_dead_source_is_left_alone(
    pipeline: IndexPipeline, enricher: BreakingEnricher
) -> None:
    for day in DUE:
        run(pipeline, BAD, as_of=day)
    enricher.fixed = True
    paid = list(enricher.calls)

    later = AS_OF + timedelta(days=10)
    assert statuses(pipeline, BAD, as_of=later) == {"dead": 1}
    assert run(pipeline, as_of=later).counts.retried == 0
    assert enricher.calls == paid


@pytest.mark.parametrize("loaded_again", [True, False])
def test_a_dead_source_is_tried_again_after_retry_dead(
    pipeline: IndexPipeline,
    enricher: BreakingEnricher,
    failed: InMemoryFailedSourceStore,
    loaded_again: bool,
) -> None:
    for day in DUE:
        run(pipeline, BAD, as_of=day)
    enricher.fixed = True

    assert pipeline.retry_dead(as_of=DUE[-1]) == 1

    sources = [BAD] if loaded_again else []
    assert statuses(pipeline, *sources, as_of=DUE[-1]) == {"indexed": 1}
    assert failed.get(BROKEN_ID) is None


def test_a_dead_source_that_still_fails_has_every_attempt_back(
    pipeline: IndexPipeline, failed: InMemoryFailedSourceStore
) -> None:
    for day in DUE:
        run(pipeline, BAD, as_of=day)
    pipeline.retry_dead(as_of=DUE[-1])

    assert statuses(pipeline, as_of=DUE[-1]) == {"failed:server_error": 1}

    again = failed.get(BROKEN_ID)
    assert again is not None
    assert again.attempts == 1


def test_retry_dead_leaves_sources_that_are_waiting_or_indexed(
    pipeline: IndexPipeline, failed: InMemoryFailedSourceStore
) -> None:
    run(pipeline, BAD, GOOD)
    before = failed.get(BROKEN_ID)

    assert pipeline.retry_dead(as_of=AS_OF) == 0

    assert failed.get(BROKEN_ID) == before
    assert failed.get(FINE_ID) is None


@pytest.mark.parametrize("retried", [False, True])
def test_a_dead_source_expires_with_the_window(
    pipeline: IndexPipeline, failed: InMemoryFailedSourceStore, retried: bool
) -> None:
    """A month after it first failed, and re-queuing it doesn't start that again."""
    for day in DUE:
        run(pipeline, BAD, as_of=day)
    if retried:
        pipeline.retry_dead(as_of=DUE[-1])

    run(pipeline, as_of=date(2025, 6, 6))
    assert failed.get(BROKEN_ID) is not None

    last = run(pipeline, as_of=date(2025, 6, 7))
    assert failed.get(BROKEN_ID) is None
    assert last.counts.retried == 0
