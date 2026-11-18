"""The Index pipeline: every stage, in the order of `decisions/index-pipeline.md`.

    1. Load      SourceLoader → normalise URL          checks: on_load
    2. Clean     cleaned text → content hash           checks: after_clean
    3. Date      by rules: loader → URL → text
    4. Enrich    one LLM read per source               checks: after_enrich
    5. Chunk + embed
    6. Group     near-duplicates → cluster_id, is_primary
    7. Store     upsert vectors → then mark the source indexed

Free checks come first, then cheap ones, then the paid steps. Each stage sits
behind an interface, so this module only decides the order of the stages and
the status each source ends with.
"""

import logging
import time
import uuid
from dataclasses import replace
from datetime import date

from pipeline.index import checks
from pipeline.index.chunk import Chunker
from pipeline.index.clean import Cleaner, content_hash
from pipeline.index.dates import Dater
from pipeline.index.embed import Embedder
from pipeline.index.enrich import Enricher
from pipeline.index.loaders import SourceLoader
from pipeline.index.models import (
    RawSource,
    Run,
    RunCounts,
    Source,
    Status,
    VectorKind,
    VectorRecord,
)
from pipeline.index.stores import SourceRecordStore, VectorStore
from pipeline.index.urls import normalise_url, source_id_for

log = logging.getLogger(__name__)


class IndexPipeline:
    def __init__(
        self,
        *,
        cleaner: Cleaner,
        dater: Dater,
        enricher: Enricher,
        chunker: Chunker,
        embedder: Embedder,
        records: SourceRecordStore,
        vectors: VectorStore,
    ) -> None:
        self.cleaner = cleaner
        self.dater = dater
        self.enricher = enricher
        self.chunker = chunker
        self.embedder = embedder
        self.records = records
        self.vectors = vectors

    def run(self, loader: SourceLoader, *, as_of: date) -> Run:
        """Index every source the loader gives, with `as_of` as the as-of date.

        The loader is read twice: once to choose one version per URL, then to
        index the chosen versions.
        """
        started = time.perf_counter()
        counts = RunCounts()
        winners = self._pick_one_version_per_url(loader)
        for raw in loader.load():
            counts.loaded += 1
            counts.count_status(self._index_one(raw, winners, as_of, counts))
        return Run(
            id=str(uuid.uuid4()),
            as_of=as_of,
            config=self._config(loader),
            counts=counts,
            duration_seconds=time.perf_counter() - started,
        )

    def _config(self, loader: SourceLoader) -> dict[str, str]:
        """Which component and version did each step, so runs can be compared."""
        return {
            "loader": type(loader).__name__,
            "cleaner": type(self.cleaner).__name__,
            "cleaner_version": self.cleaner.version,
            "dater": type(self.dater).__name__,
            "enricher": type(self.enricher).__name__,
            "enrich_prompt_version": self.enricher.prompt_version,
            "chunker": type(self.chunker).__name__,
            "embedder": type(self.embedder).__name__,
            "embedding_model": self.embedder.model,
            "record_store": type(self.records).__name__,
            "vector_store": type(self.vectors).__name__,
        }

    def _pick_one_version_per_url(self, loader: SourceLoader) -> dict[str, str]:
        """For each URL in this run, the `ref_id` of the version to index.

        When one URL arrives more than once in a run, the version with the
        longest cleaned text wins (ADR 0002). Only ids and lengths are kept, so
        this pass stays small however many sources there are.
        """
        best: dict[str, tuple[int, str]] = {}
        for raw in loader.load():
            url = normalise_url(raw.url)
            length = len(self.cleaner.clean(raw.text))
            if url not in best or length > best[url][0]:
                best[url] = (length, raw.ref_id)
        return {url: ref_id for url, (_, ref_id) in best.items()}

    def _index_one(
        self, raw: RawSource, winners: dict[str, str], as_of: date, counts: RunCounts
    ) -> Status:
        # 1. Load
        url = normalise_url(raw.url)
        source = Source(
            id=source_id_for(url),
            url=url,
            title=raw.title,
            description=raw.description,
            raw_text=raw.text,
            source_type=raw.source_type,
        )
        checks.run("on_load", source)
        if winners[url] != raw.ref_id:
            return "skipped"  # A longer version of this page is in the same run.

        # 2. Clean
        cleaned = self.cleaner.clean(raw.text)
        source = replace(
            source,
            cleaned_text=cleaned,
            content_hash=content_hash(cleaned),
            cleaner_version=self.cleaner.version,
        )
        stored = self.records.get_by_url(url)
        if stored is not None and stored.content_hash == source.content_hash:
            return "skipped"  # Unchanged since the last run, so nothing is paid for.
        if stored is not None:
            log.info("%s changed: hash %s replaced", url, stored.content_hash)
        checks.run("after_clean", source)

        # 3. Date by rules. Stale-on-arrival rejection comes with the dating issue.
        finding = self.dater.find_date(raw, cleaned_text=cleaned, as_of=as_of)
        if finding is not None:
            source = replace(
                source, published_at=finding.published_at, date_method=finding.method
            )
        counts.count_date_method(source.date_method)

        # 4. Enrich. Accepting an LLM date (with its quote) comes with the dating issue.
        enrichment = self.enricher.enrich(
            source, needs_date=finding is None, as_of=as_of
        )
        source = replace(
            source,
            summary=enrichment.summary,
            regions=enrichment.regions,
            topics=enrichment.topics,
            language=enrichment.language,
            is_article=enrichment.is_article,
            suspected_injection=enrichment.suspected_injection,
            enrich_prompt_version=self.enricher.prompt_version,
        )
        checks.run("after_enrich", source)

        # 5. Chunk + embed: the chunks, plus one title-and-summary text for grouping.
        chunks = self.chunker.chunk(source.cleaned_text)
        title_and_summary = f"{source.title}\n\n{source.summary}"
        *chunk_vectors, source_vector = self.embedder.embed(
            [*chunks, title_and_summary]
        )
        source = replace(source, embedding_model=self.embedder.model)
        counts.chunks += len(chunks)

        # 6. Group. Until near-duplicate grouping exists, every source is its own story.
        source = replace(source, cluster_id=source.id, is_primary=True)

        # 7. Store: vectors first, and the record says indexed only once they are in.
        self.vectors.replace_source(
            source.id,
            [
                *(
                    _vector_record(source, "chunk", i, text, vector)
                    for i, (text, vector) in enumerate(
                        zip(chunks, chunk_vectors, strict=True)
                    )
                ),
                _vector_record(source, "source", 0, title_and_summary, source_vector),
            ],
        )
        self.records.upsert(replace(source, status="indexed"))
        return "indexed"


def _vector_record(
    source: Source, kind: VectorKind, index: int, text: str, vector: list[float]
) -> VectorRecord:
    """A vector with the fields searches filter on. Its id is stable, so saving repeats safely."""
    return VectorRecord(
        id=str(uuid.uuid5(uuid.UUID(source.id), f"{kind}:{index}")),
        source_id=source.id,
        kind=kind,
        text=text,
        vector=tuple(vector),
        embedding_model=source.embedding_model,
        published_at=source.published_at,
        regions=source.regions,
        language=source.language,
        cluster_id=source.cluster_id,
        is_primary=source.is_primary,
    )
