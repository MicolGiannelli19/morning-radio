"""A new cleaner version, over every pair of stores (ADR 0002).

An unchanged page is compared by cleaning its stored raw text again, so the raw
text has to come back from the store as the cleaner would have seen it.
"""

from datetime import date

from rag.embed import FakeEmbedder
from rag.index import IndexPipeline
from rag.index.checks import PassEverything
from rag.index.chunk import FixedSizeChunker
from rag.index.clean import Cleaner, LineRuleCleaner, SiteRules
from rag.index.dates import RuleDater
from rag.index.enrich import FakeEnricher
from rag.index.loaders import InMemoryLoader
from rag.index.models import RawSource
from rag.index.retries import InMemoryFailedSourceStore, RetryPolicy
from rag.stores import SourceRecordStore, VectorStore

AS_OF = date(2025, 5, 6)
URL = "https://example.com/2025/05/02/story"
OLD = LineRuleCleaner()
NEW = LineRuleCleaner(
    {"example.com": SiteRules("1", lambda text: text.replace("ADVERT ", ""))}
)


def index(
    records: SourceRecordStore, vectors: VectorStore, text: str, cleaner: Cleaner
) -> dict[str, int]:
    """Index one page, and give the counts by status."""
    pipeline = IndexPipeline(
        checks=PassEverything(),
        cleaner=cleaner,
        dater=RuleDater(),
        enricher=FakeEnricher(),
        chunker=FixedSizeChunker(),
        embedder=FakeEmbedder(dimensions=2),
        records=records,
        vectors=vectors,
        failed=InMemoryFailedSourceStore(),
        retries=RetryPolicy(),
    )
    page = RawSource(ref_id="a", url=URL, title="T", description="", text=text)
    return pipeline.run(InMemoryLoader([page]), as_of=AS_OF).counts.statuses


def test_a_new_cleaner_version_only_processes_a_page_that_changed(
    records: SourceRecordStore, vectors: VectorStore
) -> None:
    text = "ADVERT The council’s new budget: €2m.\r\n\r\n\tIt was debated on Monday."
    index(records, vectors, text, OLD)
    before = records.get_by_url(URL)
    assert before is not None
    assert before.cleaner_version == OLD.version
    vectors_before = vectors.vectors_for(before.id)

    assert index(records, vectors, text, NEW) == {"skipped": 1}
    assert records.get_by_url(URL) == before
    assert vectors.vectors_for(before.id) == vectors_before

    changed = text.replace("€2m", "€3m")
    assert index(records, vectors, changed, NEW) == {"indexed": 1}
    after = records.get_by_url(URL)
    assert after is not None
    assert after.cleaner_version == NEW.version
    assert vectors.vectors_for(before.id) != vectors_before
