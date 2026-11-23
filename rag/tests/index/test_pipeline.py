import logging
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from rag.embed import FakeEmbedder
from rag.failures import StageFailure
from rag.index import IndexPipeline
from rag.index.checks import (
    Check,
    Checks,
    CheckServices,
    CheckSettings,
    PassEverything,
    Registry,
    load_checks,
)
from rag.index.chunk import FixedSizeChunker
from rag.index.clean import (
    Cleaner,
    LineRuleCleaner,
    PassThroughCleaner,
    SiteRules,
    content_hash,
)
from rag.index.dates import UrlDater
from rag.index.enrich import Enricher, Enrichment, FakeEnricher
from rag.index.loaders import InMemoryLoader, JsonFileLoader
from rag.index.models import RawSource
from rag.index.retries import RetryPolicy
from rag.models import INDEXED, CheckResult, Failure, Source, Status
from rag.stores import InMemorySourceRecordStore, InMemoryVectorStore

FIXTURE = Path(__file__).parents[1] / "fixtures" / "index" / "sources_small.json"
AS_OF = date(2025, 5, 6)

AI_FUNDING = "https://news.example.com/2025/05/02/ai-funding"
TELEMEDICINE = "https://policy.example.org/health/telemedicine-rules"
CLINICAL_AI = "https://health.example.net/guidance/clinical-ai-2025-04-28"


@pytest.fixture
def records() -> InMemorySourceRecordStore:
    return InMemorySourceRecordStore()


@pytest.fixture
def vectors() -> InMemoryVectorStore:
    return InMemoryVectorStore()


@pytest.fixture
def pipeline(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> IndexPipeline:
    return pipeline_with(PassEverything(), records, vectors)


def pipeline_with(
    checks: Checks,
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
    *,
    enricher: Enricher | None = None,
    cleaner: Cleaner | None = None,
) -> IndexPipeline:
    return IndexPipeline(
        checks=checks,
        cleaner=cleaner or PassThroughCleaner(),
        retries=RetryPolicy(),
        dater=UrlDater(),
        enricher=enricher or FakeEnricher(),
        chunker=FixedSizeChunker(size=1000),
        embedder=FakeEmbedder(dimensions=8),
        records=records,
        vectors=vectors,
    )


def raw(ref_id: str, url: str, text: str) -> RawSource:
    return RawSource(ref_id=ref_id, url=url, title="A title", description="", text=text)


def test_a_run_indexes_each_page_once_and_reports_the_counts(
    pipeline: IndexPipeline, records: InMemorySourceRecordStore
) -> None:
    run = pipeline.run(JsonFileLoader(FIXTURE), as_of=AS_OF)

    assert run.as_of == AS_OF
    assert run.counts.loaded == 4
    # Two versions of the AI funding page arrive in the same run: one is skipped.
    assert run.counts.statuses == {"indexed": 3, "skipped": 1}
    for url in (AI_FUNDING, TELEMEDICINE, CLINICAL_AI):
        found = records.get_by_url(url)
        assert found is not None
        assert found.status == INDEXED


@pytest.mark.parametrize("order", ["shorter first", "longer first"])
def test_the_longer_version_of_a_page_wins_within_a_run(
    pipeline: IndexPipeline, records: InMemorySourceRecordStore, order: str
) -> None:
    shorter = raw("a", "https://example.com/story", "The story.")
    longer = raw(
        "b", "https://example.com/story/#top", "The story.\n\n[Subscribe](https://x)"
    )
    sources = [shorter, longer] if order == "shorter first" else [longer, shorter]

    run = pipeline.run(InMemoryLoader(sources), as_of=AS_OF)

    assert run.counts.statuses == {"indexed": 1, "skipped": 1}
    found = records.get_by_url("https://example.com/story")
    assert found is not None
    assert found.raw_text == longer.text


def test_running_twice_gives_the_same_records_and_skips_everything(
    pipeline: IndexPipeline, records: InMemorySourceRecordStore
) -> None:
    pipeline.run(JsonFileLoader(FIXTURE), as_of=AS_OF)
    first = [records.get_by_url(url) for url in (AI_FUNDING, TELEMEDICINE, CLINICAL_AI)]

    second_run = pipeline.run(JsonFileLoader(FIXTURE), as_of=AS_OF)

    assert second_run.counts.statuses == {"skipped": 4}
    assert [
        records.get_by_url(url) for url in (AI_FUNDING, TELEMEDICINE, CLINICAL_AI)
    ] == first


def test_a_page_that_changed_since_the_last_run_replaces_the_old_version(
    pipeline: IndexPipeline, records: InMemorySourceRecordStore
) -> None:
    pipeline.run(
        InMemoryLoader([raw("a", "https://example.com/story", "Old text.")]),
        as_of=AS_OF,
    )

    run = pipeline.run(
        InMemoryLoader([raw("b", "https://example.com/story", "New text.")]),
        as_of=AS_OF,
    )

    assert run.counts.statuses == {"indexed": 1}
    found = records.get_by_url("https://example.com/story")
    assert found is not None
    assert found.cleaned_text == "New text."


def test_clutter_does_not_make_a_copy_of_a_page_the_longer_one(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    url, story = "https://example.com/story", "The council approved the new budget."
    menu = "[A menu entry](https://example.com)\n\n" * 20
    cluttered = raw("a", url, f"{menu}{story}")
    longer = raw("b", url, f"{story} It takes effect in the new year.")

    pipeline_with(PassEverything(), records, vectors, cleaner=LineRuleCleaner()).run(
        InMemoryLoader([cluttered, longer]), as_of=AS_OF
    )

    found = records.get_by_url(url)
    assert found is not None
    assert found.raw_text == longer.text


def test_the_hash_of_the_version_that_was_replaced_is_logged(
    pipeline: IndexPipeline, caplog: pytest.LogCaptureFixture
) -> None:
    url = "https://example.com/story"
    pipeline.run(InMemoryLoader([raw("a", url, "Old text.")]), as_of=AS_OF)

    with caplog.at_level(logging.INFO, logger="rag.index.pipeline"):
        pipeline.run(InMemoryLoader([raw("b", url, "New text.")]), as_of=AS_OF)

    assert content_hash("Old text.") in caplog.text


def test_a_page_whose_clutter_changed_is_skipped(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    pipeline = pipeline_with(
        PassEverything(), records, vectors, cleaner=LineRuleCleaner()
    )
    url, story = "https://example.com/story", "The council approved the new budget."
    pipeline.run(InMemoryLoader([raw("a", url, story)]), as_of=AS_OF)

    with_menu = f"[Home](https://example.com)\n\n{story}\n\nWe use cookies."
    run = pipeline.run(InMemoryLoader([raw("b", url, with_menu)]), as_of=AS_OF)

    assert run.counts.statuses == {"skipped": 1}


def test_a_page_is_cleaned_with_the_rules_of_its_site(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    cleaner = LineRuleCleaner(
        {"example.com": SiteRules("1", lambda text: text.replace("ADVERT ", ""))}
    )
    story = "ADVERT The council approved the new budget."
    sources = [
        raw("a", "https://WWW.Example.com/story?utm_source=feed", story),
        raw("b", "https://example.org/story", story),
    ]

    pipeline_with(PassEverything(), records, vectors, cleaner=cleaner).run(
        InMemoryLoader(sources), as_of=AS_OF
    )

    ruled = records.get_by_url("https://www.example.com/story")
    other = records.get_by_url("https://example.org/story")
    assert ruled is not None and other is not None
    assert ruled.cleaned_text == "The council approved the new budget."
    assert ruled.cleaner_version == cleaner.version
    assert other.cleaned_text == story


def test_each_indexed_page_records_its_date_and_how_it_was_found(
    pipeline: IndexPipeline, records: InMemorySourceRecordStore
) -> None:
    run = pipeline.run(JsonFileLoader(FIXTURE), as_of=AS_OF)

    ai_funding = records.get_by_url(AI_FUNDING)
    telemedicine = records.get_by_url(TELEMEDICINE)
    assert ai_funding is not None and telemedicine is not None
    assert (ai_funding.published_at, ai_funding.date_method) == (
        date(2025, 5, 2),
        "url",
    )
    assert (telemedicine.published_at, telemedicine.date_method) == (None, None)
    assert run.counts.dated_by == {"url": 2, "undated": 1}


def test_an_indexed_page_has_chunk_vectors_and_one_title_and_summary_vector(
    pipeline: IndexPipeline,
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
) -> None:
    run = pipeline.run(JsonFileLoader(FIXTURE), as_of=AS_OF)

    source = records.get_by_url(CLINICAL_AI)
    assert source is not None
    stored = vectors.vectors_for(source.id)
    # About 3,900 characters in 1,000-character chunks, plus the source vector.
    assert [v.kind for v in stored] == ["chunk"] * 4 + ["source"]
    assert stored[-1].text.startswith("Guidance on clinical AI tools\n\n")
    for v in stored:
        assert v.source_id == source.id
        assert v.published_at == date(2025, 4, 28)
        assert v.embedding_model == "fake-embedding-8"
        assert len(v.vector) == 8
        assert (v.cluster_id, v.is_primary) == (source.id, True)
        assert not v.flagged
    assert source.summary
    assert source.enrich_prompt_version == "fake-0"
    assert source.embedding_model == "fake-embedding-8"
    assert run.counts.chunks == 4 + 1 + 1  # clinical AI, AI funding, telemedicine


def test_a_changed_page_keeps_no_chunks_from_its_old_version(
    pipeline: IndexPipeline,
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
) -> None:
    url = "https://example.com/story"
    pipeline.run(InMemoryLoader([raw("a", url, "Old text. " * 300)]), as_of=AS_OF)

    pipeline.run(InMemoryLoader([raw("b", url, "New text.")]), as_of=AS_OF)

    source = records.get_by_url(url)
    assert source is not None
    chunks = [v.text for v in vectors.vectors_for(source.id) if v.kind == "chunk"]
    assert chunks == ["New text."]


def test_the_run_records_the_components_and_versions_it_used(
    pipeline: IndexPipeline,
) -> None:
    run = pipeline.run(JsonFileLoader(FIXTURE), as_of=AS_OF)

    assert run.config == {
        "loader": "JsonFileLoader",
        "checks": "PassEverything",
        "checks_version": "pass-everything-0",
        "cleaner": "PassThroughCleaner",
        "cleaner_version": "passthrough-0",
        "dater": "UrlDater",
        "enricher": "FakeEnricher",
        "enrich_prompt_version": "fake-0",
        "chunker": "FixedSizeChunker",
        "embedder": "FakeEmbedder",
        "embedding_model": "fake-embedding-8",
        "record_store": "InMemorySourceRecordStore",
        "vector_store": "InMemoryVectorStore",
    }
    assert run.duration_seconds >= 0


# Checks. These run three at each hook: one that rejects a source whose title
# says so, one that flags it, and one that fails it.


def checks_by_title() -> Registry:
    """A check per hook and verdict, which fires on sources titled "<verdict> <hook>"."""
    made = Registry()
    for at in ("on_load", "after_clean", "after_enrich"):
        for says in ("reject", "flag", "fail"):

            class ByTitle(Check[CheckSettings]):
                name = f"{says}_{at}"
                hook = at
                cost = "free"

                def run(self, source: Source) -> CheckResult:
                    verdict, _, reason = self.name.partition("_")
                    if source.title != f"{verdict} {reason}":
                        return self.passed()
                    if verdict == "reject":
                        return self.reject("bad")
                    return self.flag("odd") if verdict == "flag" else self.fail("down")

            made.register(ByTitle)
    return made


@pytest.fixture
def checked(
    tmp_path: Path, records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> IndexPipeline:
    registered = checks_by_title()
    config = tmp_path / "checks.toml"
    config.write_text("".join(f"[{c.name}]\nenabled = true\n" for c in registered))
    checks = load_checks(CheckServices(), config_file=config, registered=registered)
    return pipeline_with(checks, records, vectors, enricher=CountingEnricher())


class CountingEnricher(FakeEnricher):
    """Knows which sources reached the paid step."""

    def __init__(self) -> None:
        self.enriched: list[str] = []

    def enrich(self, source: Source, *, needs_date: bool, as_of: date) -> Enrichment:
        self.enriched.append(source.url)
        return super().enrich(source, needs_date=needs_date, as_of=as_of)


URL = "https://example.com/story"


def titled(title: str, *, text: str = "The story.", ref_id: str = "a") -> RawSource:
    return RawSource(ref_id=ref_id, url=URL, title=title, description="", text=text)


HOOKS = ("on_load", "after_clean", "after_enrich")


@pytest.mark.parametrize("hook", HOOKS)
def test_a_rejected_source_is_recorded_but_not_searchable(
    checked: IndexPipeline,
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
    hook: str,
) -> None:
    run = checked.run(InMemoryLoader([titled(f"reject {hook}")]), as_of=AS_OF)

    assert run.counts.statuses == {"rejected:bad": 1}
    assert run.counts.domains == {"rejected:bad": {"example.com": 1}}
    saved = records.get_by_url(URL)
    assert saved is not None
    assert saved.status == Status("rejected", "bad")
    assert saved.check_results[-1].verdict == "reject"
    assert vectors.vectors_for(saved.id) == []
    assert run.counts.chunks == 0


@pytest.mark.parametrize("hook", ["on_load", "after_clean"])
def test_a_source_stopped_before_enrichment_is_never_paid_for(
    checked: IndexPipeline, hook: str
) -> None:
    checked.run(InMemoryLoader([titled(f"reject {hook}")]), as_of=AS_OF)

    assert isinstance(checked.enricher, CountingEnricher)
    assert checked.enricher.enriched == []


@pytest.mark.parametrize("hook", HOOKS)
def test_a_flagged_source_is_indexed_and_its_vectors_say_it_is_held_back(
    checked: IndexPipeline,
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
    hook: str,
) -> None:
    run = checked.run(InMemoryLoader([titled(f"flag {hook}")]), as_of=AS_OF)

    assert run.counts.statuses == {"flagged:odd": 1}
    assert run.counts.domains == {"flagged:odd": {"example.com": 1}}
    saved = records.get_by_url(URL)
    assert saved is not None
    assert saved.status == Status("flagged", "odd")
    stored = vectors.vectors_for(saved.id)
    assert stored and all(v.flagged for v in stored)


@pytest.mark.parametrize("hook", HOOKS)
def test_a_source_a_check_failed_is_tried_again_by_a_later_run(
    checked: IndexPipeline, records: InMemorySourceRecordStore, hook: str
) -> None:
    failed = checked.run(InMemoryLoader([titled(f"fail {hook}")]), as_of=AS_OF)
    assert failed.counts.statuses == {"failed:down": 1}
    attempted = records.get_by_url(URL)
    assert attempted is not None
    assert attempted.failure == Failure(
        attempts=1, reason="down", retry_after=AS_OF + timedelta(days=1)
    )

    retried = checked.run(
        InMemoryLoader([titled("fine")]), as_of=AS_OF + timedelta(days=1)
    )
    assert retried.counts.statuses == {"indexed": 1}
    indexed = records.get_by_url(URL)
    assert indexed is not None
    assert (indexed.status, indexed.failure) == (INDEXED, None)


@pytest.mark.parametrize("hook", HOOKS)
def test_a_failure_records_the_attempt_and_leaves_what_is_indexed_alone(
    checked: IndexPipeline,
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
    hook: str,
) -> None:
    checked.run(InMemoryLoader([titled("fine", text="Old.")]), as_of=AS_OF)
    before = records.get_by_url(URL)
    assert before is not None

    checked.run(InMemoryLoader([titled(f"fail {hook}", text="New.")]), as_of=AS_OF)

    after = records.get_by_url(URL)
    assert after is not None
    assert after.failure is not None and after.failure.attempts == 1
    assert replace(after, failure=None) == before  # The old version is untouched.
    assert vectors.vectors_for(before.id) != []


@pytest.mark.parametrize("hook", HOOKS)
def test_a_rejected_version_takes_the_version_already_indexed_out_of_the_index(
    checked: IndexPipeline,
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
    hook: str,
) -> None:
    checked.run(InMemoryLoader([titled("fine", text="Old.")]), as_of=AS_OF)

    checked.run(InMemoryLoader([titled(f"reject {hook}", text="New.")]), as_of=AS_OF)

    saved = records.get_by_url(URL)
    assert saved is not None
    assert saved.status == Status("rejected", "bad")
    assert vectors.vectors_for(saved.id) == []


def test_an_unchanged_page_is_rejected_once_a_load_check_starts_rejecting_it(
    checked: IndexPipeline,
) -> None:
    """Such as a page on a site that has just been blocklisted."""
    checked.run(InMemoryLoader([titled("fine")]), as_of=AS_OF)

    run = checked.run(InMemoryLoader([titled("reject on_load")]), as_of=AS_OF)

    assert run.counts.statuses == {"rejected:bad": 1}


@pytest.mark.parametrize("hook", ["after_clean", "after_enrich"])
def test_a_rejected_source_is_not_retried_while_its_text_is_the_same(
    checked: IndexPipeline, hook: str
) -> None:
    source = titled(f"reject {hook}")
    checked.run(InMemoryLoader([source]), as_of=AS_OF)

    again = checked.run(InMemoryLoader([source]), as_of=AS_OF)

    assert again.counts.statuses == {"skipped": 1}


def test_the_text_of_a_source_rejected_on_load_is_not_kept(
    checked: IndexPipeline, records: InMemorySourceRecordStore
) -> None:
    checked.run(InMemoryLoader([titled("reject on_load")]), as_of=AS_OF)

    saved = records.get_by_url(URL)
    assert saved is not None
    assert (saved.raw_text, saved.cleaned_text) == ("", "")


@pytest.mark.parametrize("bad_first", [True, False])
def test_a_bad_copy_of_a_page_never_displaces_a_good_one_in_the_same_run(
    checked: IndexPipeline,
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
    bad_first: bool,
) -> None:
    bad = titled("reject on_load", text="Far longer. " * 50, ref_id="bad")
    good = titled("fine", ref_id="good")

    run = checked.run(
        InMemoryLoader([bad, good] if bad_first else [good, bad]), as_of=AS_OF
    )

    assert run.counts.statuses == {"indexed": 1, "rejected:bad": 1}
    saved = records.get_by_url(URL)
    assert saved is not None
    assert saved.status == INDEXED
    assert vectors.vectors_for(saved.id) != []


def test_one_malformed_or_missing_url_does_not_stop_the_run(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    sources = [
        raw("a", "http://[bad", "Text."),
        raw("b", "", "Text."),
        raw("c", "javascript:alert(1)", "Text."),
        raw("d", "https://example.com/fine", "A sentence of the article. " * 20),
        raw("e", "https://example.com/empty", "  \n "),
    ]

    run = pipeline_with(load_checks(CheckServices()), records, vectors).run(
        InMemoryLoader(sources), as_of=AS_OF
    )

    assert run.counts.statuses == {
        "indexed": 1,
        "rejected:invalid_input": 3,
        "rejected:unsafe_url": 1,
    }
    assert run.counts.domains == {
        "rejected:invalid_input": {"(no domain)": 2, "example.com": 1},
        "rejected:unsafe_url": {"(no domain)": 1},
    }
    # A source with no URL has no identity, so there is nothing to save it under.
    assert records.get_by_url("") is None


def test_a_rejection_is_never_tried_again_even_after_a_failure(
    checked: IndexPipeline, records: InMemorySourceRecordStore
) -> None:
    checked.run(InMemoryLoader([titled("fail after_clean")]), as_of=AS_OF)

    rejected = checked.run(
        InMemoryLoader([titled("reject after_clean", text="Other text.")]),
        as_of=AS_OF + timedelta(days=1),
    )

    assert rejected.counts.statuses == {"rejected:bad": 1}
    saved = records.get_by_url(URL)
    assert saved is not None
    assert saved.status == Status("rejected", "bad")
    assert saved.failure is None


def test_a_new_check_needs_only_a_class_and_a_config_entry(
    tmp_path: Path, records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    registered = Registry()

    @registered.register
    class NoPressReleases(Check[CheckSettings]):
        name = "no_press_releases"
        hook = "after_clean"
        cost = "free"

        def run(self, source: Source) -> CheckResult:
            found = "FOR IMMEDIATE RELEASE" in source.cleaned_text
            return self.reject() if found else self.passed()

    config = tmp_path / "checks.toml"
    config.write_text("[no_press_releases]\nenabled = true\n")
    checks = load_checks(CheckServices(), config_file=config, registered=registered)

    run = pipeline_with(checks, records, vectors).run(
        InMemoryLoader(
            [
                raw("a", "https://example.com/pr", "FOR IMMEDIATE RELEASE: buy it."),
                raw("b", "https://example.com/news", "Something happened."),
            ]
        ),
        as_of=AS_OF,
    )

    assert run.counts.statuses == {"indexed": 1, "rejected:no_press_releases": 1}


# Failures and retries. A stage that raises fails only its own source (I9), and
# the source is tried again in later runs until it is dead (decision 25).


class BreakingEnricher(FakeEnricher):
    """Raises for any source whose text says it is broken, and counts its calls."""

    def __init__(self, *, fails: int = 100, error: Exception | None = None) -> None:
        self.fails = fails
        self.error = error or StageFailure("server_error")
        self.calls: list[str] = []

    def enrich(self, source: Source, *, needs_date: bool, as_of: date) -> Enrichment:
        self.calls.append(source.url)
        if "broken" in source.cleaned_text and self.fails > 0:
            self.fails -= 1
            raise self.error
        return super().enrich(source, needs_date=needs_date, as_of=as_of)


class BreakingCleaner:
    """Raises for any source whose text says it is broken, before a version is chosen."""

    version = "breaking-0"

    def clean(self, text: str, *, url: str) -> str:
        del url
        if "broken" in text:
            raise StageFailure("unexpected_error")
        return text


BROKEN = "https://example.com/broken"
FINE = "https://example.com/fine"
DUE = [AS_OF, AS_OF + timedelta(days=1), AS_OF + timedelta(days=3)]
"""The as-of dates of three runs, each on the day the next attempt is due."""


def two_sources() -> list[RawSource]:
    return [raw("a", BROKEN, "A broken story."), raw("b", FINE, "A fine story.")]


def test_a_source_that_keeps_failing_lets_the_run_finish_and_ends_dead(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    pipeline = pipeline_with(
        PassEverything(), records, vectors, enricher=BreakingEnricher()
    )

    runs = [pipeline.run(InMemoryLoader(two_sources()), as_of=day) for day in DUE]

    assert [run.counts.statuses for run in runs] == [
        {"failed:server_error": 1, "indexed": 1},
        {"failed:server_error": 1, "skipped": 1},
        {"dead": 1, "skipped": 1},
    ]
    fine = records.get_by_url(FINE)
    broken = records.get_by_url(BROKEN)
    assert fine is not None and broken is not None
    assert fine.status == INDEXED
    assert broken.failure == Failure(
        attempts=3, reason="server_error", retry_after=None
    )
    assert broken.status is None  # Nothing about this page has been indexed.
    assert vectors.vectors_for(broken.id) == []


def test_a_source_that_fails_once_and_then_works_ends_indexed(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    pipeline = pipeline_with(
        PassEverything(), records, vectors, enricher=BreakingEnricher(fails=1)
    )
    sources = [raw("a", BROKEN, "A broken story.")]

    first = pipeline.run(InMemoryLoader(sources), as_of=AS_OF)
    second = pipeline.run(InMemoryLoader(sources), as_of=DUE[1])

    assert first.counts.statuses == {"failed:server_error": 1}
    assert second.counts.statuses == {"indexed": 1}
    indexed = records.get_by_url(BROKEN)
    assert indexed is not None
    assert (indexed.status, indexed.failure) == (INDEXED, None)
    assert vectors.vectors_for(indexed.id) != []


def test_a_source_waiting_for_its_next_attempt_is_not_paid_for_again(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    enricher = BreakingEnricher()
    pipeline = pipeline_with(PassEverything(), records, vectors, enricher=enricher)
    sources = [raw("a", BROKEN, "A broken story.")]
    pipeline.run(InMemoryLoader(sources), as_of=AS_OF)

    same_day = pipeline.run(InMemoryLoader(sources), as_of=AS_OF)

    assert same_day.counts.statuses == {"failed:server_error": 1}
    assert enricher.calls == [BROKEN]  # The second run didn't read it again.


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (StageFailure("rate_limit"), "failed:rate_limit"),
        (RuntimeError("something nobody expected"), "failed:unexpected_error"),
    ],
)
def test_any_error_in_a_stage_is_counted_under_a_reason(
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
    error: Exception,
    status: str,
) -> None:
    pipeline = pipeline_with(
        PassEverything(), records, vectors, enricher=BreakingEnricher(error=error)
    )

    run = pipeline.run(InMemoryLoader(two_sources()), as_of=AS_OF)

    assert run.counts.statuses == {status: 1, "indexed": 1}


def test_a_source_that_breaks_before_a_version_is_chosen_fails_on_its_own(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    pipeline = pipeline_with(
        PassEverything(), records, vectors, cleaner=BreakingCleaner()
    )

    run = pipeline.run(InMemoryLoader(two_sources()), as_of=AS_OF)

    assert run.counts.statuses == {"failed:unexpected_error": 1, "indexed": 1}
    broken = records.get_by_url(BROKEN)
    assert broken is not None
    assert broken.failure is not None
    assert broken.failure.attempts == 1


def test_a_failed_source_is_logged_with_the_reason_it_is_counted_under(
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
    caplog: pytest.LogCaptureFixture,
) -> None:
    pipeline = pipeline_with(
        PassEverything(), records, vectors, enricher=BreakingEnricher()
    )

    with caplog.at_level(logging.WARNING, logger="rag.index.pipeline"):
        pipeline.run(InMemoryLoader(two_sources()), as_of=AS_OF)

    assert BROKEN in caplog.text
    assert "server_error" in caplog.text


def test_the_text_of_a_source_that_only_failed_is_not_kept(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    """Nothing has used it, and a retry is given the page again by the loader."""
    pipeline = pipeline_with(
        PassEverything(), records, vectors, enricher=BreakingEnricher()
    )

    pipeline.run(InMemoryLoader(two_sources()), as_of=AS_OF)

    broken = records.get_by_url(BROKEN)
    assert broken is not None
    assert (broken.raw_text, broken.cleaned_text, broken.content_hash) == ("", "", "")


def test_a_source_with_no_url_that_fails_is_only_counted(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    """With no URL there is no page to count the attempts against."""
    pipeline = pipeline_with(
        PassEverything(), records, vectors, enricher=BreakingEnricher()
    )

    run = pipeline.run(InMemoryLoader([raw("a", "", "A broken story.")]), as_of=AS_OF)

    assert run.counts.statuses == {"failed:server_error": 1}
    assert records.get_by_url("") is None


def test_a_dead_source_is_tried_again_after_retry_dead(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    pipeline = pipeline_with(
        PassEverything(), records, vectors, enricher=BreakingEnricher(fails=3)
    )
    sources = [raw("a", BROKEN, "A broken story.")]
    for day in DUE:
        pipeline.run(InMemoryLoader(sources), as_of=day)

    assert pipeline.retry_dead() == 1
    after_the_fix = pipeline.run(InMemoryLoader(sources), as_of=DUE[-1])

    assert after_the_fix.counts.statuses == {"indexed": 1}
    indexed = records.get_by_url(BROKEN)
    assert indexed is not None
    assert (indexed.status, indexed.failure) == (INDEXED, None)


def test_a_source_that_never_failed_is_left_alone_by_retry_dead(
    pipeline: IndexPipeline, records: InMemorySourceRecordStore
) -> None:
    pipeline.run(JsonFileLoader(FIXTURE), as_of=AS_OF)

    assert pipeline.retry_dead() == 0

    indexed = records.get_by_url(AI_FUNDING)
    assert indexed is not None
    assert indexed.status == INDEXED


def test_a_failure_is_forgotten_when_the_page_goes_back_to_the_indexed_version(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    enricher = BreakingEnricher()
    pipeline = pipeline_with(PassEverything(), records, vectors, enricher=enricher)
    pipeline.run(InMemoryLoader([raw("a", BROKEN, "A fine story.")]), as_of=AS_OF)
    pipeline.run(InMemoryLoader([raw("b", BROKEN, "A broken story.")]), as_of=AS_OF)

    unchanged = pipeline.run(
        InMemoryLoader([raw("c", BROKEN, "A fine story.")]), as_of=DUE[1]
    )

    assert unchanged.counts.statuses == {"skipped": 1}
    source = records.get_by_url(BROKEN)
    assert source is not None
    assert (source.status, source.failure) == (INDEXED, None)
