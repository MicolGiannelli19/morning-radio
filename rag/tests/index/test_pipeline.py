import logging
import re
import threading
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any, get_args

import pytest

from rag.embed import Embedder, FakeEmbedder
from rag.failures import RunFatal
from rag.index import IndexPipeline
from rag.index.checks import (
    Check,
    Checks,
    CheckServices,
    CheckSettings,
    Hook,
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
from rag.index.dates import RuleDater
from rag.index.enrich import Enricher, Enrichment, FakeEnricher
from rag.index.loaders import InMemoryLoader, JsonFileLoader
from rag.index.models import RawSource, Run
from rag.index.pipeline import ENRICH_AT_ONCE
from rag.index.retries import InMemoryFailedSourceStore, RetryPolicy
from rag.models import INDEXED, CheckResult, Source, Status
from rag.stores import InMemorySourceRecordStore, InMemoryVectorStore

FIXTURE = Path(__file__).parents[1] / "fixtures" / "index" / "sources_small.json"
AS_OF = date(2025, 5, 6)

AI_FUNDING = "https://news.example.com/2025/05/02/ai-funding"
TELEMEDICINE = "https://policy.example.org/health/telemedicine-rules"
CLINICAL_AI = "https://health.example.net/guidance/clinical-ai-2025-04-28"
URL = "https://example.com/story"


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
    embedder: Embedder | None = None,
) -> IndexPipeline:
    return IndexPipeline(
        checks=checks,
        cleaner=cleaner or PassThroughCleaner(),
        dater=RuleDater(),
        enricher=enricher or FakeEnricher(),
        chunker=FixedSizeChunker(size=1000),
        embedder=embedder or FakeEmbedder(dimensions=8),
        records=records,
        vectors=vectors,
        failed=InMemoryFailedSourceStore(),
        retries=RetryPolicy(),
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


def test_a_source_that_changes_keeps_the_as_of_date_it_was_first_seen(
    pipeline: IndexPipeline, records: InMemorySourceRecordStore
) -> None:
    url = "https://example.com/story"
    pipeline.run(InMemoryLoader([raw("a", url, "Old text.")]), as_of=date(2025, 5, 6))
    pipeline.run(InMemoryLoader([raw("b", url, "New text.")]), as_of=date(2025, 5, 7))

    found = records.get_by_url(url)
    assert found is not None
    assert found.cleaned_text == "New text."
    assert found.first_seen_at == date(2025, 5, 6)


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


# A new cleaner version: the same stores, run over with one version and then another.

ADVERT = "ADVERT "
WITHOUT_ADVERTS = SiteRules("1", lambda text: text.replace(ADVERT, ""))
OLD = LineRuleCleaner()
NEW = LineRuleCleaner({"example.com": WITHOUT_ADVERTS})


class RecordingCleaner(PassThroughCleaner):
    """Knows which texts it cleaned."""

    def __init__(self) -> None:
        self.cleaned: list[str] = []

    def clean(self, text: str, *, url: str) -> str:
        self.cleaned.append(text)
        return super().clean(text, url=url)


class CountingEmbedder(FakeEmbedder):
    """Knows which texts were paid for."""

    def __init__(self) -> None:
        super().__init__()
        self.embedded: list[str] = []

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.embedded.extend(texts)
        return super().embed(texts)


def test_an_unchanged_page_is_not_paid_for_again_when_only_the_cleaner_changed(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    page = InMemoryLoader([raw("a", URL, f"{ADVERT}The council approved the budget.")])
    pipeline_with(PassEverything(), records, vectors, cleaner=OLD).run(
        page, as_of=AS_OF
    )
    before = records.get_by_url(URL)
    assert before is not None
    assert before.cleaner_version == OLD.version != NEW.version
    vectors_before = vectors.vectors_for(before.id)
    enricher, embedder = CountingEnricher(), CountingEmbedder()

    run = pipeline_with(
        PassEverything(),
        records,
        vectors,
        cleaner=NEW,
        enricher=enricher,
        embedder=embedder,
    ).run(page, as_of=AS_OF)

    assert run.counts.statuses == {"skipped": 1}
    assert (enricher.enriched, embedder.embedded) == ([], [])
    assert records.get_by_url(URL) == before
    assert vectors.vectors_for(before.id) == vectors_before


def test_a_page_that_changed_is_processed_with_the_new_cleaner_version(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    pipeline_with(PassEverything(), records, vectors, cleaner=OLD).run(
        InMemoryLoader([raw("a", URL, f"{ADVERT}The budget is being debated.")]),
        as_of=AS_OF,
    )
    enricher, embedder = CountingEnricher(), CountingEmbedder()

    run = pipeline_with(
        PassEverything(),
        records,
        vectors,
        cleaner=NEW,
        enricher=enricher,
        embedder=embedder,
    ).run(
        InMemoryLoader([raw("b", URL, f"{ADVERT}The council approved the budget.")]),
        as_of=AS_OF,
    )

    assert run.counts.statuses == {"indexed": 1}
    assert enricher.enriched == [URL]
    assert "The council approved the budget." in embedder.embedded
    found = records.get_by_url(URL)
    assert found is not None
    assert found.cleaner_version == NEW.version
    assert found.cleaned_text == "The council approved the budget."


def test_a_page_that_only_lost_what_the_new_cleaner_drops_is_unchanged(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    pipeline_with(PassEverything(), records, vectors, cleaner=OLD).run(
        InMemoryLoader([raw("a", URL, f"{ADVERT}The council approved the budget.")]),
        as_of=AS_OF,
    )

    run = pipeline_with(PassEverything(), records, vectors, cleaner=NEW).run(
        InMemoryLoader([raw("b", URL, "The council approved the budget.")]),
        as_of=AS_OF,
    )

    assert run.counts.statuses == {"skipped": 1}


def test_a_rejected_page_stays_rejected_when_only_the_cleaner_changed(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    """Even if the new version would keep enough of it, as the pass-through would."""
    links = "[A link to another page of the same site](https://example.com)\n\n" * 20
    page = InMemoryLoader([raw("a", URL, links)])
    checks = load_checks(CheckServices())
    first = pipeline_with(checks, records, vectors, cleaner=OLD).run(page, as_of=AS_OF)
    assert first.counts.statuses == {"rejected:extraction_failed": 1}
    before = records.get_by_url(URL)

    run = pipeline_with(checks, records, vectors).run(page, as_of=AS_OF)

    assert run.counts.statuses == {"skipped": 1}
    assert records.get_by_url(URL) == before


def test_with_the_same_cleaner_version_the_stored_text_is_not_cleaned_again(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    cleaner = RecordingCleaner()
    pipeline = pipeline_with(PassEverything(), records, vectors, cleaner=cleaner)
    pipeline.run(InMemoryLoader([raw("a", URL, "Old text.")]), as_of=AS_OF)
    cleaner.cleaned.clear()

    pipeline.run(InMemoryLoader([raw("b", URL, "New text.")]), as_of=AS_OF)

    assert set(cleaner.cleaned) == {"New text."}


def test_a_page_rejected_on_load_is_processed_when_it_comes_back(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    """Even as a menu, which cleans to nothing, like the text that was never kept."""
    pipeline = pipeline_with(
        load_checks(CheckServices()), records, vectors, cleaner=LineRuleCleaner()
    )
    first = pipeline.run(InMemoryLoader([raw("a", URL, " ")]), as_of=AS_OF)
    assert first.counts.statuses == {"rejected:invalid_input": 1}

    run = pipeline.run(InMemoryLoader([raw("b", URL, "Menu")]), as_of=AS_OF)

    assert run.counts.statuses == {"rejected:extraction_failed": 1}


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
        "dater": "RuleDater",
        "enricher": "FakeEnricher",
        "enrich_prompt_version": "fake-0",
        "chunker": "FixedSizeChunker",
        "embedder": "FakeEmbedder",
        "embedding_model": "fake-embedding-8",
        "record_store": "InMemorySourceRecordStore",
        "failed_source_store": "InMemoryFailedSourceStore",
        "vector_store": "InMemoryVectorStore",
    }
    assert run.duration_seconds >= 0


# Checks. These run three at each hook: one that rejects a source whose title
# says so, one that flags it, and one that fails it.


HOOKS: tuple[Hook, ...] = get_args(Hook)


def checks_by_title() -> Registry:
    """A check per hook and verdict, which fires on sources titled "<verdict> <hook>"."""
    made = Registry()
    for at in HOOKS:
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


def titled(title: str, *, text: str = "The story.", ref_id: str = "a") -> RawSource:
    return RawSource(ref_id=ref_id, url=URL, title=title, description="", text=text)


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


@pytest.mark.parametrize("hook", ["on_load", "after_clean", "after_date"])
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
    assert records.get_by_url(URL) is None

    retried = checked.run(
        InMemoryLoader([titled("fine")]), as_of=AS_OF + timedelta(days=1)
    )
    assert retried.counts.statuses == {"indexed": 1}


@pytest.mark.parametrize("hook", HOOKS)
def test_a_failure_leaves_the_version_already_indexed_alone(
    checked: IndexPipeline,
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
    hook: str,
) -> None:
    checked.run(InMemoryLoader([titled("fine", text="Old.")]), as_of=AS_OF)
    before = records.get_by_url(URL)
    assert before is not None

    checked.run(InMemoryLoader([titled(f"fail {hook}", text="New.")]), as_of=AS_OF)

    assert records.get_by_url(URL) == before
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


@pytest.mark.parametrize("hook", ["after_clean", "after_date", "after_enrich"])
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


def test_the_load_step_on_its_own_chooses_a_copy_per_page_and_saves_nothing(
    checked: IndexPipeline, records: InMemorySourceRecordStore
) -> None:
    bad = titled("reject on_load", text="Far longer. " * 50, ref_id="bad")
    good = titled("fine", ref_id="good")

    loaded = checked.pick_one_version_per_url(InMemoryLoader([bad, good]), AS_OF)

    assert loaded.chosen == {URL: "good"}
    assert loaded.checked["good"][1] is None
    rejected = loaded.checked["bad"][1]
    assert rejected is not None
    assert rejected.ends_processing
    assert records.get_by_url(URL) is None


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


BODY = "The council approved the new budget on Monday. " * 10


def test_a_source_older_than_the_window_never_reaches_the_enricher(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    enricher = CountingEnricher()
    stale, fresh = (
        "https://example.com/2025/04/05/a",
        "https://example.com/2025/04/06/b",
    )
    undated = "https://example.com/c"
    sources = [raw(url, url, BODY + url) for url in (stale, fresh, undated)]

    run = pipeline_with(
        load_checks(CheckServices()), records, vectors, enricher=enricher
    ).run(InMemoryLoader(sources), as_of=AS_OF)

    assert sorted(enricher.enriched) == [fresh, undated]
    assert run.counts.statuses == {"indexed": 2, "rejected:stale_on_arrival": 1}
    assert run.counts.dated_by == {"url": 2, "undated": 1}
    saved = records.get_by_url(stale)
    assert saved is not None
    assert saved.published_at == date(2025, 4, 5)
    assert vectors.vectors_for(saved.id) == []


def test_a_source_records_which_rule_dated_it(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    scraped = replace(
        raw("a", "https://example.com/a", BODY), published_at=date(2025, 5, 1)
    )
    in_url = raw("b", "https://example.com/2025/05/02/b", BODY)
    in_text = raw("c", "https://example.com/c", f"3 May 2025\n\n{BODY}")
    nowhere = raw("d", "https://example.com/d", f"Story. {BODY}")

    run = pipeline_with(load_checks(CheckServices()), records, vectors).run(
        InMemoryLoader([scraped, in_url, in_text, nowhere]), as_of=AS_OF
    )

    assert run.counts.dated_by == {"loader": 1, "url": 1, "text": 1, "undated": 1}
    saved = [records.get_by_url(s.url) for s in (scraped, in_url, in_text, nowhere)]
    assert [s and (s.published_at, s.date_method) for s in saved] == [
        (date(2025, 5, 1), "loader"),
        (date(2025, 5, 2), "url"),
        (date(2025, 5, 3), "text"),
        (None, None),
    ]


# What the enricher says. This one is told what to say about each URL.


class ToldWhatToSay(FakeEnricher):
    prompt_version = "told-1"

    def __init__(self, says: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        self._says = says or {}

    def enrich(self, source: Source, *, needs_date: bool, as_of: date) -> Enrichment:
        enrichment = super().enrich(source, needs_date=needs_date, as_of=as_of)
        return replace(enrichment, **self._says.get(source.url, {}))


def enrich_one(
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
    says: Mapping[str, Any],
    *,
    url: str = URL,
    text: str = f"The page says Friday 2 May 2025. {BODY}",
) -> tuple[Run, Source]:
    """Index one page with the real checks, and give what was saved."""
    run = pipeline_with(
        load_checks(CheckServices()),
        records,
        vectors,
        enricher=ToldWhatToSay({url: says}),
    ).run(InMemoryLoader([raw("a", url, text)]), as_of=AS_OF)
    saved = records.get_by_url(url)
    assert saved is not None
    return run, saved


def test_the_llm_dates_a_source_the_rules_could_not(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    run, saved = enrich_one(
        records,
        vectors,
        {"published_at": date(2025, 5, 2), "date_quote": "Friday 2 May 2025"},
    )

    assert (saved.published_at, saved.date_method) == (date(2025, 5, 2), "llm")
    assert saved.status == INDEXED
    assert saved.enrich_prompt_version == "told-1"
    assert run.counts.dated_by == {"llm": 1}
    assert {v.published_at for v in vectors.vectors_for(saved.id)} == {date(2025, 5, 2)}


@pytest.mark.parametrize(
    ("published_at", "quote"),
    [
        (date(2025, 5, 2), "Published 2 May 2025"),
        (date(2025, 5, 2), None),
        (date(2025, 5, 7), "Friday 2 May 2025"),
    ],
    ids=["a quote not in the text", "no quote", "a date after the as-of date"],
)
def test_an_llm_date_that_does_not_count_leaves_the_source_undated(
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
    published_at: date,
    quote: str | None,
) -> None:
    run, saved = enrich_one(
        records, vectors, {"published_at": published_at, "date_quote": quote}
    )

    assert (saved.published_at, saved.date_method) == (None, None)
    assert saved.status == INDEXED
    assert run.counts.dated_by == {"undated": 1}


def test_an_llm_date_before_the_window_is_rejected(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    run, saved = enrich_one(
        records,
        vectors,
        {"published_at": date(2025, 4, 5), "date_quote": "The page says"},
    )

    assert saved.status == Status("rejected", "stale_on_arrival")
    assert saved.date_method == "llm"
    assert vectors.vectors_for(saved.id) == []
    assert run.counts.dated_by == {"llm": 1}


def test_the_date_the_rules_found_is_never_replaced(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    _, saved = enrich_one(
        records,
        vectors,
        {"published_at": date(2025, 5, 2), "date_quote": "Friday 2 May 2025"},
        url="https://example.com/2025/05/04/a",
    )

    assert (saved.published_at, saved.date_method) == (date(2025, 5, 4), "url")


class FailsFor(FakeEnricher):
    def __init__(self, url: str) -> None:
        self._url = url

    def enrich(self, source: Source, *, needs_date: bool, as_of: date) -> Enrichment:
        if source.url == self._url:
            raise TimeoutError(f"no answer about {source.cleaned_text}")
        return super().enrich(source, needs_date=needs_date, as_of=as_of)


def test_a_source_that_could_not_be_enriched_fails_and_the_others_are_indexed(
    records: InMemorySourceRecordStore,
    vectors: InMemoryVectorStore,
    caplog: pytest.LogCaptureFixture,
) -> None:
    sources = [raw(str(n), f"https://example.com/{n}", BODY) for n in range(20)]
    bad = sources[3].url
    checks = load_checks(CheckServices())

    run = pipeline_with(checks, records, vectors, enricher=FailsFor(bad)).run(
        InMemoryLoader(sources), as_of=AS_OF
    )

    assert run.counts.loaded == 20
    assert run.counts.statuses == {"failed:timeout": 1, "indexed": 19}
    assert run.counts.dated_by == {"undated": 19}
    assert records.get_by_url(bad) is None
    assert f"{bad} failed: timeout" in caplog.text
    assert BODY not in caplog.text

    again = pipeline_with(checks, records, vectors).run(
        InMemoryLoader(sources), as_of=AS_OF
    )
    assert again.counts.statuses == {"indexed": 1, "skipped": 19}


def test_a_page_whose_new_version_could_not_be_enriched_keeps_its_old_one(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    _, before = enrich_one(records, vectors, {})
    vectors_before = vectors.vectors_for(before.id)

    pipeline_with(
        load_checks(CheckServices()), records, vectors, enricher=FailsFor(URL)
    ).run(InMemoryLoader([raw("b", URL, f"New. {BODY}")]), as_of=AS_OF)

    assert records.get_by_url(URL) == before
    assert vectors.vectors_for(before.id) == vectors_before


class WaitsForCompany(FakeEnricher):
    """Answers only once eight sources are being read, and knows the most there were."""

    def __init__(self) -> None:
        self._together = threading.Barrier(ENRICH_AT_ONCE, timeout=10)
        self._lock = threading.Lock()
        self._now = 0
        self.most = 0

    def enrich(self, source: Source, *, needs_date: bool, as_of: date) -> Enrichment:
        with self._lock:
            self._now += 1
            self.most = max(self.most, self._now)
        self._together.wait()
        with self._lock:
            self._now -= 1
        return super().enrich(source, needs_date=needs_date, as_of=as_of)


def test_sources_are_enriched_at_the_same_time_up_to_the_limit(
    records: InMemorySourceRecordStore, vectors: InMemoryVectorStore
) -> None:
    enricher = WaitsForCompany()
    sources = [
        raw(str(n), f"https://example.com/{n}", f"{n}. {BODY}")
        for n in range(2 * ENRICH_AT_ONCE)
    ]

    run = pipeline_with(PassEverything(), records, vectors, enricher=enricher).run(
        InMemoryLoader(sources), as_of=AS_OF
    )

    assert run.counts.statuses == {"indexed": 2 * ENRICH_AT_ONCE}
    assert enricher.most == ENRICH_AT_ONCE
    for n, source in enumerate(sources):  # Each got its own answer.
        saved = records.get_by_url(source.url)
        assert saved is not None and saved.summary.startswith(f"{n}. ")


def test_a_run_logs_its_start_its_progress_each_step_and_its_end(
    pipeline: IndexPipeline, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="rag.index.pipeline"):
        run = pipeline.run(JsonFileLoader(FIXTURE), as_of=date(2025, 5, 6))

    logged = caplog.text
    short_id = run.id[:8]
    assert f"Index run {short_id} started, as of 2025-05-06" in logged
    assert "Index progress  4 of 4 sources (100%), 3 indexed" in logged
    assert re.search(r"Index steps  load\s+4\s+3\s+\d+\.\d\ds", logged)
    for step in ("clean", "date", "enrich", "embed", "store"):
        assert re.search(rf"Index steps  {step}\s+3\s+3\s+\d+\.\d\ds", logged)
    assert f"Index run {short_id} finished: 4 sources in, 3 indexed" in logged
    assert BODY not in logged


def test_a_run_that_stops_logs_where_and_why_but_not_the_message(
    pipeline: IndexPipeline,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Only an error that would fail every source stops the run (MIC-35).
    def broken(_texts: object) -> list[list[float]]:
        raise RunFatal("a private detail")

    monkeypatch.setattr(pipeline.embedder, "embed", broken)

    with pytest.raises(RunFatal):
        pipeline.run(JsonFileLoader(FIXTURE), as_of=date(2025, 5, 6))

    # Sources are counted as they are read, a batch at a time: all 4 are read.
    assert "stopped at source 4 after" in caplog.text
    assert "RunFatal" in caplog.text
    assert "a private detail" not in caplog.text
