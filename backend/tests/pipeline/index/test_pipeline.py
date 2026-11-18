from datetime import date
from pathlib import Path

import pytest

from pipeline.index.chunk import FixedSizeChunker
from pipeline.index.clean import PassThroughCleaner
from pipeline.index.dates import UrlDater
from pipeline.index.embed import FakeEmbedder
from pipeline.index.enrich import FakeEnricher
from pipeline.index.loaders import InMemoryLoader, JsonFileLoader
from pipeline.index.models import RawSource
from pipeline.index.pipeline import IndexPipeline
from pipeline.index.stores import InMemorySourceRecordStore, InMemoryVectorStore

FIXTURE = Path(__file__).parents[2] / "fixtures" / "index" / "sources_small.json"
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
    return IndexPipeline(
        cleaner=PassThroughCleaner(),
        dater=UrlDater(),
        enricher=FakeEnricher(),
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
        assert found.status == "indexed"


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
