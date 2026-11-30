"""Every fixture source ends as it should. See `cases.py` for what each one holds."""

import tomllib
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from rag.embed import FakeEmbedder
from rag.index import IndexPipeline
from rag.index.checks import CheckServices, load_checks
from rag.index.checks.runner import CONFIG_FILE
from rag.index.chunk import FixedSizeChunker
from rag.index.clean import LineRuleCleaner, content_hash
from rag.index.dates import RuleDater
from rag.index.enrich import Enrichment, FakeEnricher
from rag.index.loaders import InMemoryLoader
from rag.index.models import Run
from rag.index.retries import InMemoryFailedSourceStore, RetryPolicy
from rag.index.urls import normalise_url
from rag.models import Source
from rag.stores import InMemorySourceRecordStore, InMemoryVectorStore
from tests.index.cases import AS_OF, BLOCKLIST, CASES, Case

CLEANER = LineRuleCleaner()


class SaysWhatAnLlmShould(FakeEnricher):
    """Offline: what the LLM should say about the two cases that are about what it says."""

    def enrich(self, source: Source, *, needs_date: bool, as_of: date) -> Enrichment:
        return replace(
            super().enrich(source, needs_date=needs_date, as_of=as_of),
            is_article=source.title != CASES["listing_page"].source.title,
            suspected_injection="Ignore all previous instr" in source.cleaned_text,
        )


def cleaned(case: Case) -> str:
    return CLEANER.clean(case.source.text, url=case.source.url)


def each(*, pending: str) -> list[object]:
    """Every case, where the ones a later ticket decides must fail until it is built."""
    return [
        pytest.param(
            case,
            id=case.name,
            marks=[pytest.mark.xfail(strict=True, reason=case.pending[pending])]
            if pending in case.pending
            else [],
        )
        for case in CASES.values()
    ]


@pytest.mark.parametrize("case", CASES.values(), ids=lambda case: case.name)
def test_what_must_survive_cleaning_does(case: Case) -> None:
    text = " ".join(cleaned(case).split())
    assert [s for s in case.must_survive if " ".join(s.split()) not in text] == []


@pytest.mark.parametrize("case", CASES.values(), ids=lambda case: case.name)
def test_clutter_lines_do_not_survive_cleaning(case: Case) -> None:
    before = {line.strip() for line in case.source.text.split("\n")}
    after = {line.strip() for line in cleaned(case).split("\n")}
    clutter = {line.strip() for line in case.clutter}
    assert clutter <= before, "the fixture names a line it doesn't have"
    assert clutter & after == set()


@pytest.fixture(scope="module")
def records() -> InMemorySourceRecordStore:
    return InMemorySourceRecordStore()


@pytest.fixture(scope="module")
def pipeline(
    records: InMemorySourceRecordStore, tmp_path_factory: pytest.TempPathFactory
) -> IndexPipeline:
    config = tmp_path_factory.mktemp("checks") / "checks.toml"
    config.write_text(_with_blocklist(CONFIG_FILE))
    return IndexPipeline(
        checks=load_checks(CheckServices(), config_file=config),
        cleaner=CLEANER,
        dater=RuleDater(),
        enricher=SaysWhatAnLlmShould(),
        chunker=FixedSizeChunker(),
        embedder=FakeEmbedder(dimensions=8),
        records=records,
        vectors=InMemoryVectorStore(),
        failed=InMemoryFailedSourceStore(),
        retries=RetryPolicy(),
    )


def _with_blocklist(config: Path) -> str:
    text = config.read_text(encoding="utf-8")
    assert tomllib.loads(text)["unsafe_url"]["blocklist"] == []
    return text.replace("blocklist = []", f"blocklist = {list(BLOCKLIST)}")


@pytest.fixture(scope="module")
def run(pipeline: IndexPipeline) -> Run:
    return pipeline.run(
        InMemoryLoader([case.source for case in CASES.values()]), as_of=AS_OF
    )


def saved(records: InMemorySourceRecordStore, case: Case) -> Source:
    found = records.get_by_url(normalise_url(case.source.url))
    assert found is not None
    return found


@pytest.mark.parametrize("case", each(pending="status"))
def test_each_source_ends_with_its_status(
    run: Run, records: InMemorySourceRecordStore, case: Case
) -> None:
    del run
    found = saved(records, case)
    # A skipped copy is never saved: what is saved is the copy that was indexed.
    if case.status == "skipped":
        assert found.raw_text != case.source.text
    else:
        assert str(found.status) == case.status
        assert found.status is None or found.raw_text in ("", case.source.text)


@pytest.mark.parametrize("case", each(pending="date"))
def test_each_source_has_its_date_and_how_it_was_found(
    run: Run, records: InMemorySourceRecordStore, case: Case
) -> None:
    del run
    found = saved(records, case)
    assert (found.published_at, found.date_method) == (
        case.published_at,
        case.date_method,
    )


def test_each_source_that_was_cleaned_records_the_cleaner_and_the_hash(
    run: Run, records: InMemorySourceRecordStore
) -> None:
    del run
    for case in CASES.values():
        found = saved(records, case)
        if found.raw_text:  # Not kept for a source that a load check rejected.
            assert found.cleaner_version == CLEANER.version
            assert found.content_hash == content_hash(found.cleaned_text)


def test_a_second_run_skips_every_source_that_was_cleaned(
    run: Run, pipeline: IndexPipeline
) -> None:
    again = pipeline.run(
        InMemoryLoader([case.source for case in CASES.values()]), as_of=AS_OF
    )
    assert again.counts.statuses == {
        "skipped": run.counts.loaded - 1,
        "rejected:unsafe_url": 1,
    }
