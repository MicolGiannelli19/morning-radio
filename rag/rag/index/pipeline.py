"""The Index pipeline: every stage, in the order of `decisions/index-pipeline.md`.

    1. Load      SourceLoader → normalise URL          checks: on_load
    2. Clean     cleaned text → content hash           checks: after_clean
    3. Date      by rules: loader → URL → text         checks: after_date
    4. Enrich    one LLM read per source               checks: after_enrich
    5. Chunk + embed
    6. Group     near-duplicates → cluster_id, is_primary
    7. Store     save the record → upsert vectors → then mark the source indexed

Free checks come first, then cheap ones, then the paid steps. Each stage sits
behind an interface, so this module only decides the order of the stages. Which
sources go no further is decided by the checks (ADR 0003), never here.
"""

import logging
import time
import uuid
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import date
from functools import partial
from itertools import batched

from rag.embed import Embedder
from rag.index.checks import Checks
from rag.index.chunk import Chunker
from rag.index.clean import Cleaner, content_hash
from rag.index.dates import Dater
from rag.index.enrich import Enricher, accepted_date
from rag.index.loaders import SourceLoader
from rag.index.models import RawSource, Run, RunCounts
from rag.index.progress import ProgressReports, StepTallies
from rag.index.urls import domain_of, normalise_url, source_id_for
from rag.models import (
    INDEXED,
    SKIPPED,
    CheckResult,
    Source,
    Status,
    VectorKind,
    VectorRecord,
)
from rag.stores import SourceRecordStore, VectorStore

log = logging.getLogger(__name__)

ENRICH_AT_ONCE = 8
"""How many sources are taken at a time, so how many enricher calls run at once."""


@dataclass(frozen=True, slots=True)
class Loaded:
    """What the first pass over the sources leaves for the second, without their text.

    `checked` is what the `on_load` checks said by `ref_id`, and `chosen` is
    the `ref_id` of the version to index for each URL that has a usable one.
    """

    checked: dict[str, tuple[tuple[CheckResult, ...], Status | None]]
    chosen: dict[str, str]


class IndexPipeline:
    def __init__(
        self,
        *,
        checks: Checks,
        cleaner: Cleaner,
        dater: Dater,
        enricher: Enricher,
        chunker: Chunker,
        embedder: Embedder,
        records: SourceRecordStore,
        vectors: VectorStore,
    ) -> None:
        self.checks = checks
        self.cleaner = cleaner
        self.dater = dater
        self.enricher = enricher
        self.chunker = chunker
        self.embedder = embedder
        self.records = records
        self.vectors = vectors

    def run(self, loader: SourceLoader, *, as_of: date) -> Run:
        """Index every source the loader gives, with `as_of` as the as-of date.

        The loader is read twice: once to check every source and choose one
        version per URL, then to index the chosen versions.
        """
        started = time.perf_counter()
        run_id = str(uuid.uuid4())
        counts = RunCounts()
        steps = StepTallies("load", "clean", "date", "enrich", "embed", "store")
        short_id = run_id[:8]  # Enough to tell runs apart. The Run record has it whole.
        log.info("Index run %s started, as of %s", short_id, as_of)
        try:
            self._index(loader, as_of, counts, steps)
        except BaseException as error:
            # Not its message, which may quote a source or a request.
            log.error(
                "Index run %s stopped at source %d after %.2fs: %s",
                short_id,
                counts.loaded,
                time.perf_counter() - started,
                type(error).__name__,
            )
            raise
        duration = time.perf_counter() - started
        for line in steps.table():
            log.info("Index steps  %s", line)
        log.info(
            "Index run %s finished: %d sources in, %d indexed, %.2fs",
            short_id,
            counts.loaded,
            counts.statuses.get(str(INDEXED), 0),
            duration,
        )
        return Run(
            id=run_id,
            as_of=as_of,
            config=self._config(loader),
            counts=counts,
            duration_seconds=duration,
        )

    def _index(
        self,
        loader: SourceLoader,
        as_of: date,
        counts: RunCounts,
        steps: StepTallies,
    ) -> None:
        """Both passes over the sources, logging progress about every tenth of them."""
        with steps.timed("load"):
            loaded = self.pick_one_version_per_url(loader, as_of)
        total = len(loaded.checked)
        steps.add("load", taken=total, passed=len(loaded.chosen))
        started = time.perf_counter()
        reports = ProgressReports(total)
        with ThreadPoolExecutor(max_workers=ENRICH_AT_ONCE) as threads:
            for group in batched(loader.load(), ENRICH_AT_ONCE, strict=False):
                ready = [
                    self._prepare(raw, loaded, as_of, counts, steps) for raw in group
                ]
                with steps.timed("enrich"):
                    enriched = list(
                        threads.map(partial(self._enrich, as_of=as_of), ready)
                    )
                for raw, source in zip(group, enriched, strict=True):
                    counts.loaded += 1
                    status = self._finish(source, as_of, counts, steps)
                    counts.count_status(status, domain=domain_of(raw.url))
                if reports.due(counts.loaded):
                    log.info(
                        "Index progress  %*d of %d sources (%3d%%), %d indexed, %.1fs so far",
                        len(str(total)),
                        counts.loaded,
                        total,
                        100 * counts.loaded // max(total, 1),
                        counts.statuses.get(str(INDEXED), 0),
                        time.perf_counter() - started,
                    )

    def _config(self, loader: SourceLoader) -> dict[str, str]:
        """Which component and version did each step, so runs can be compared."""
        return {
            "loader": type(loader).__name__,
            "checks": type(self.checks).__name__,
            "checks_version": self.checks.version,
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

    def pick_one_version_per_url(self, loader: SourceLoader, as_of: date) -> Loaded:
        """Stage 1, Load: run the `on_load` checks, then choose one version of each page.

        `run` calls this as its first pass over the loader. It is public so the
        Load step can be run, and shown, on its own.

        When one URL arrives more than once in a run, the version with the
        longest cleaned text wins (ADR 0002). A version that was stopped can't
        win, so a bad copy never displaces a good one, and it isn't cleaned.
        Only results, ids and lengths are kept, so this pass stays small however
        many sources there are.
        """
        checked: dict[str, tuple[tuple[CheckResult, ...], Status | None]] = {}
        best: dict[str, tuple[int, str]] = {}
        for raw in loader.load():
            source = self.checks.run("on_load", _source_from(raw), as_of=as_of)
            checked[raw.ref_id] = (source.check_results, source.status)
            if _stopped(source):
                continue
            length = len(self.cleaner.clean(raw.text, url=source.url))
            if source.url not in best or length > best[source.url][0]:
                best[source.url] = (length, raw.ref_id)
        return Loaded(
            checked=checked, chosen={url: ref_id for url, (_, ref_id) in best.items()}
        )

    def _stop(self, source: Source, status: Status) -> Status:
        """End a source a check rejected or failed, and take it out of the index.

        A rejected version replaces whatever was saved for the page, as any newer
        version does (ADR 0002). A failure is temporary, so it leaves what is
        saved alone and the next run tries again.
        """
        if status.kind == "rejected" and source.url:
            if self.records.get_by_url(source.url) is not None:
                self._save(source, [], status)
            else:
                self.records.upsert(source)
        return status

    def _comparable_hash(self, stored: Source) -> str:
        """The stored source's hash, or the one the current cleaner would give it.

        A new cleaner version changes hashes, so only hashes from the same version
        say whether a page changed (ADR 0002). Applying the new version to unchanged
        pages is left to a backfill (decision 23). A source rejected on load has no
        raw text and no hash, so nothing matches it.
        """
        if stored.cleaner_version == self.cleaner.version or not stored.raw_text:
            return stored.content_hash
        return content_hash(self.cleaner.clean(stored.raw_text, url=stored.url))

    def _save(
        self, source: Source, vectors: Sequence[VectorRecord], status: Status
    ) -> None:
        """Save a source in both stores, so that being cut off part-way can't go unnoticed.

        The record has no status until its vectors are in (decision 6), and a
        record with no status is never skipped as unchanged. So a run that is cut
        off leaves the source not indexed, and the next one redoes it.
        """
        self.records.upsert(replace(source, status=None))
        self.vectors.replace_source(source.id, vectors)
        self.records.upsert(replace(source, status=status))

    def _prepare(
        self,
        raw: RawSource,
        loaded: Loaded,
        as_of: date,
        counts: RunCounts,
        steps: StepTallies,
    ) -> Source | Status:
        """Stages 1 to 3: the source to enrich, or the status that ends it here."""
        # 1. Load: the checks already ran, while choosing versions.
        check_results, status = loaded.checked[raw.ref_id]
        source = replace(
            _source_from(raw),
            first_seen_at=as_of,
            check_results=check_results,
            status=status,
        )
        if stopped := _stopped(source):
            if source.url in loaded.chosen:
                return stopped  # A good version of this page is indexed instead.
            # Nothing has read the text, and it may be huge or unsafe: don't keep it.
            return self._stop(replace(source, raw_text=""), stopped)
        if loaded.chosen[source.url] != raw.ref_id:
            return SKIPPED  # A longer version of this page is in the same run.

        # 2. Clean
        with steps.timed("clean"):
            source, stopped = self._clean(source, raw, as_of)
        steps.count("clean", passed=stopped is None)
        if stopped:
            return stopped

        # 3. Date by rules. A source they can't date carries on, for the LLM to try.
        with steps.timed("date"):
            source, stopped = self._date(source, raw, as_of, counts)
        steps.count("date", passed=stopped is None)
        return stopped or source

    def _clean(
        self, source: Source, raw: RawSource, as_of: date
    ) -> tuple[Source, Status | None]:
        """The cleaned source, and the status that ends it here, or None."""
        cleaned = self.cleaner.clean(raw.text, url=source.url)
        source = replace(
            source,
            cleaned_text=cleaned,
            content_hash=content_hash(cleaned),
            cleaner_version=self.cleaner.version,
        )
        stored = self.records.get_by_url(source.url)
        if stored is not None and self._comparable_hash(stored) != source.content_hash:
            log.info("%s changed: hash %s replaced", source.url, stored.content_hash)
        elif stored is not None and stored.status is not None:
            # Unchanged since the last run, so nothing is paid for.
            return source, SKIPPED
        source = self.checks.run("after_clean", source, as_of=as_of)
        if stopped := _stopped(source):
            return source, self._stop(source, stopped)
        return source, None

    def _date(
        self, source: Source, raw: RawSource, as_of: date, counts: RunCounts
    ) -> tuple[Source, Status | None]:
        """The dated source, and the status that ends it here, or None."""
        finding = self.dater.find_date(
            raw, cleaned_text=source.cleaned_text, as_of=as_of
        )
        if finding is not None:
            source = replace(
                source, published_at=finding.published_at, date_method=finding.method
            )
        source = self.checks.run("after_date", source, as_of=as_of)
        if stopped := _stopped(source):
            counts.count_date_method(source.date_method)
            return source, self._stop(source, stopped)
        return source, None

    def _enrich(self, source: Source | Status, as_of: date) -> Source | Status:
        """Stage 4, the slow paid call. It runs in a thread, so it uses no store.

        One that still fails after the client's retries is a temporary error: the
        source fails, and a later run tries it again (decision 25).
        """
        if isinstance(source, Status):
            return source
        try:
            enrichment = self.enricher.enrich(
                source, needs_date=source.published_at is None, as_of=as_of
            )
        except Exception as error:
            # Not its message, which may quote the source or the request.
            log.error("%s was not enriched: %s", source.url, type(error).__name__)
            return replace(source, status=Status("failed", "enrichment_failed"))
        if source.published_at is None:
            found = accepted_date(
                enrichment, cleaned_text=source.cleaned_text, as_of=as_of
            )
            source = replace(
                source, published_at=found, date_method="llm" if found else None
            )
        return replace(
            source,
            summary=enrichment.summary,
            regions=enrichment.regions,
            topics=enrichment.topics,
            language=enrichment.language,
            is_article=enrichment.is_article,
            suspected_injection=enrichment.suspected_injection,
            enrich_prompt_version=self.enricher.prompt_version,
        )

    def _finish(
        self,
        source: Source | Status,
        as_of: date,
        counts: RunCounts,
        steps: StepTallies,
    ) -> Status:
        """The checks after Enrich, then stages 5 to 7."""
        if isinstance(source, Status):
            return source
        counts.count_date_method(source.date_method)
        if stopped := _stopped(source):
            steps.count("enrich", passed=False)
            return self._stop(source, stopped)
        source = self.checks.run("after_enrich", source, as_of=as_of)
        stopped = _stopped(source)
        steps.count("enrich", passed=stopped is None)
        if stopped:
            return self._stop(source, stopped)

        # 5. Chunk + embed: the chunks, plus one title-and-summary text for grouping.
        with steps.timed("embed"):
            chunks = self.chunker.chunk(source.cleaned_text)
            title_and_summary = f"{source.title}\n\n{source.summary}"
            *chunk_vectors, source_vector = self.embedder.embed(
                [*chunks, title_and_summary]
            )
        steps.count("embed", passed=True)
        source = replace(source, embedding_model=self.embedder.model)
        counts.chunks += len(chunks)

        # 6. Group. Until near-duplicate grouping exists, every source is its own story.
        source = replace(source, cluster_id=source.id, is_primary=True)

        # 7. Store. Only a flag can have set the status by now: held back, but still indexed.
        final = source.status or INDEXED
        with steps.timed("store"):
            self._save(
                source,
                [
                    *(
                        _vector_record(source, "chunk", i, text, vector)
                        for i, (text, vector) in enumerate(
                            zip(chunks, chunk_vectors, strict=True)
                        )
                    ),
                    _vector_record(
                        source, "source", 0, title_and_summary, source_vector
                    ),
                ],
                final,
            )
        steps.count("store", passed=True)
        return final


def _source_from(raw: RawSource) -> Source:
    url = normalise_url(raw.url)
    return Source(
        id=source_id_for(url),
        url=url,
        title=raw.title,
        description=raw.description,
        raw_text=raw.text,
        source_type=raw.source_type,
    )


def _stopped(source: Source) -> Status | None:
    """The status that ends this source here, or None if it carries on."""
    if source.status is not None and source.status.ends_processing:
        return source.status
    return None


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
        flagged=source.status is not None and source.status.kind == "flagged",
    )
