"""The Index pipeline: every stage, in the order of `decisions/index-pipeline.md`.

    1. Load      SourceLoader → normalise URL          checks: on_load
    2. Clean     cleaned text → content hash           checks: after_clean
    3. Date      by rules: loader → URL → text
    4. Enrich    one LLM read per source               checks: after_enrich
    5. Chunk + embed
    6. Group     near-duplicates → cluster_id, is_primary
    7. Store     upsert vectors → then mark the source indexed

Free checks come first, then cheap ones, then the paid steps. Each stage sits
behind an interface, so this module only decides the order of the stages. Which
sources go no further is decided by the checks (ADR 0003), never here.

One bad source never stops a run (I9): an error in any stage ends that source as
`failed:<reason>`, and a later run tries it again until it is `dead`
(decision 25, `retries.py`).
"""

import logging
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import date

from rag.embed import Embedder
from rag.failures import UNEXPECTED, reason_for
from rag.index.checks import Checks
from rag.index.chunk import Chunker
from rag.index.clean import Cleaner, content_hash
from rag.index.dates import Dater
from rag.index.enrich import Enricher
from rag.index.loaders import SourceLoader
from rag.index.models import RawSource, Run, RunCounts
from rag.index.retries import FailedSource, FailedSourceStore, RetryPolicy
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
from rag.window import window_start

log = logging.getLogger(__name__)

DUE_PER_PAGE = 100
"""How many failed sources, each with its text, are held at a time."""


class _CheckFailed(Exception):
    """A check couldn't answer, so the source can't go on in this run."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class _Loaded:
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
        failed: FailedSourceStore,
        retries: RetryPolicy,
    ) -> None:
        self.checks = checks
        self.cleaner = cleaner
        self.dater = dater
        self.enricher = enricher
        self.chunker = chunker
        self.embedder = embedder
        self.records = records
        self.vectors = vectors
        self.failed = failed
        self.retries = retries

    def run(self, loader: SourceLoader, *, as_of: date) -> Run:
        """Index every source the loader gives, with `as_of` as the as-of date.

        The loader is read twice: once to check every source and choose one
        version per URL, then to index the chosen versions. The failed sources
        that are due come last, so that one the loader gave again is tried once,
        with its newest version.
        """
        started = time.perf_counter()
        counts = RunCounts()
        self.failed.remove_first_failed_before(window_start(as_of))
        loaded = self._pick_one_version_per_url(loader)
        for raw in loader.load():
            counts.loaded += 1
            status = self._index_one(raw, loaded, as_of=as_of, counts=counts)
            counts.count_status(status, domain=domain_of(raw.url))
        for raw in self._due(as_of):
            counts.retried += 1
            source, _ = self._checked_and_measured(raw)
            status = self._settle(source, raw, as_of=as_of, counts=counts)
            counts.count_status(status, domain=domain_of(raw.url))
        return Run(
            id=str(uuid.uuid4()),
            as_of=as_of,
            config=self._config(loader),
            counts=counts,
            duration_seconds=time.perf_counter() - started,
        )

    def retry_dead(self, *, as_of: date) -> int:
        """Make the dead sources due again on `as_of`, and say how many there were.

        This is what `brief index --retry-dead` is for, once whatever made them
        fail is fixed.
        """
        return self.failed.requeue_dead(as_of=as_of)

    def _due(self, as_of: date) -> Iterator[RawSource]:
        """The failed sources that may be tried again, a page of them at a time."""
        after = ""
        while page := self.failed.due(as_of, after=after, limit=DUE_PER_PAGE):
            yield from (failed.raw for failed in page)
            after = page[-1].source_id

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
            "failed_source_store": type(self.failed).__name__,
            "vector_store": type(self.vectors).__name__,
        }

    def _pick_one_version_per_url(self, loader: SourceLoader) -> _Loaded:
        """Run the `on_load` checks, then choose one version of each page.

        When one URL arrives more than once in a run, the version with the
        longest cleaned text wins (ADR 0002). A version that was stopped can't
        win, so a bad copy never displaces a good one, and it isn't cleaned.
        Only results, ids and lengths are kept, so this pass stays small however
        many sources there are.
        """
        checked: dict[str, tuple[tuple[CheckResult, ...], Status | None]] = {}
        best: dict[str, tuple[int, str]] = {}
        for raw in loader.load():
            source, length = self._checked_and_measured(raw)
            checked[raw.ref_id] = (source.check_results, source.status)
            if length is None:
                continue
            if source.url not in best or length > best[source.url][0]:
                best[source.url] = (length, raw.ref_id)
        return _Loaded(
            checked=checked, chosen={url: ref_id for url, (_, ref_id) in best.items()}
        )

    def _checked_and_measured(self, raw: RawSource) -> tuple[Source, int | None]:
        """One source's `on_load` results, and how long its cleaned text is.

        The length is None for a source that goes no further, which is how a
        version that was stopped is kept from winning the page. An error here is
        this source's alone (I9), and becomes its failure in the second pass.
        """
        source = _source_from(raw)
        try:
            source = self.checks.run("on_load", source)
            if _stopped(source):
                return source, None
            return source, len(self.cleaner.clean(raw.text, url=source.url))
        except Exception as error:  # noqa: BLE001 - any error is this source's failure
            reason = _reason_for(error, url=source.url)
            return replace(source, status=Status("failed", reason)), None

    def _index_one(
        self, raw: RawSource, loaded: _Loaded, *, as_of: date, counts: RunCounts
    ) -> Status:
        """What happens to one loaded source, and the status it ends with."""
        # 1. Load: the checks already ran, while choosing versions.
        check_results, status = loaded.checked[raw.ref_id]
        source = replace(_source_from(raw), check_results=check_results, status=status)
        if loaded.chosen.get(source.url, raw.ref_id) != raw.ref_id:
            # Another version of this page is indexed instead.
            return _stopped(source) or SKIPPED
        return self._settle(source, raw, as_of=as_of, counts=counts)

    def _settle(
        self, source: Source, raw: RawSource, *, as_of: date, counts: RunCounts
    ) -> Status:
        """Process one version of a page, and record it as a failure if it can't finish."""
        try:
            return self._process(source, raw, as_of=as_of, counts=counts)
        except _CheckFailed as failure:
            reason = failure.reason
        except Exception as error:  # noqa: BLE001 - any error is this source's failure
            reason = _reason_for(error, url=source.url)
        return self._fail(source, raw, reason=reason, as_of=as_of)

    def _fail(
        self, source: Source, raw: RawSource, *, reason: str, as_of: date
    ) -> Status:
        """Keep the source, so that a later run tries it again until it is dead.

        What is saved about the page doesn't change: a version that is already
        indexed stays searchable. An attempt made before the source was due isn't
        counted, so repeating a run, or loading a page twice, can't use them up.
        """
        status = Status("failed", reason)
        if not source.url:
            # No URL is no identity, so there is nothing to keep it under.
            log.warning("a source with no URL failed: %s", reason)
            return status
        try:
            previous = self.failed.get(source.id)
            if previous is not None and not previous.due(as_of):
                return self._wait(previous, raw)
            failed = self.retries.after_failing(
                previous, source_id=source.id, raw=raw, reason=reason, as_of=as_of
            )
            self.failed.upsert(failed)
        except Exception as error:  # noqa: BLE001 - still one source's failure (I9)
            # It is only tried again if the loader gives it again.
            log.error(
                "%s failed: %s, and that was not recorded",
                source.url,
                reason,
                exc_info=error,
            )
            return status
        log.warning(
            "%s failed: %s (attempt %d, %s)",
            source.url,
            reason,
            failed.attempts,
            f"next on {failed.retry_after}" if failed.retry_after else "dead",
        )
        return failed.status

    def _wait(self, failed: FailedSource, raw: RawSource) -> Status:
        """Leave a source that isn't due alone, but keep its newest version (ADR 0002)."""
        if raw != failed.raw:
            self.failed.upsert(replace(failed, raw=raw))
        return failed.status

    def _stop(
        self,
        source: Source,
        status: Status,
        stored: Source | None,
        failed: FailedSource | None,
    ) -> Status:
        """End a source a check rejected, and take it out of the index.

        A rejected version replaces whatever was saved for the page, as any newer
        version does (ADR 0002), and its vectors go first so it can't be found
        half-way through. A failed attempt may have saved vectors and no record.
        A rejection is permanent, so a failure the page carried is over. A check
        that failed decides nothing, so it fails the attempt like any other error.
        """
        if status.kind == "failed":
            raise _CheckFailed(status.reason)
        if source.url:
            if stored is not None or failed is not None:
                self.vectors.replace_source(source.id, [])
            self.records.upsert(source)
            self._forget_failure(failed)
        return status

    def _forget_failure(self, failed: FailedSource | None) -> None:
        if failed is not None:
            self.failed.remove(failed.source_id)

    def _process(
        self, source: Source, raw: RawSource, *, as_of: date, counts: RunCounts
    ) -> Status:
        """Stages 2 to 7, and the status they lead to. Any error is for `_settle` to record."""
        stored = self.records.get_by_url(source.url) if source.url else None
        failed = self.failed.get(source.id) if source.url else None
        stopped = _stopped(source)
        if stopped is not None and stopped.kind == "rejected":
            # Nothing has read the text, and it may be huge or unsafe: don't keep it.
            # Even a dead page is taken out: its link may now be unsafe.
            return self._stop(replace(source, raw_text=""), stopped, stored, failed)

        if stopped is None:
            # 2. Clean
            cleaned = self.cleaner.clean(raw.text, url=source.url)
            source = replace(
                source,
                cleaned_text=cleaned,
                content_hash=content_hash(cleaned),
                cleaner_version=self.cleaner.version,
            )
            if stored is not None and stored.content_hash == source.content_hash:
                # Unchanged since the last run, so nothing is paid for. A newer
                # version that failed is gone from the page, so it is forgotten.
                self._forget_failure(failed)
                return SKIPPED
        if failed is not None and not failed.due(as_of):
            return self._wait(failed, raw)
        if stopped is not None:
            raise _CheckFailed(stopped.reason)
        if stored is not None:
            log.info("%s changed: hash %s replaced", source.url, stored.content_hash)
        source = self.checks.run("after_clean", source)
        if stopped := _stopped(source):
            return self._stop(source, stopped, stored, failed)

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
        source = self.checks.run("after_enrich", source)
        if stopped := _stopped(source):
            return self._stop(source, stopped, stored, failed)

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
        # Only a flag can have set the status by now: held back, but still indexed.
        final = source.status or INDEXED
        self.records.upsert(replace(source, status=final))
        self._forget_failure(failed)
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


def _reason_for(error: Exception, *, url: str) -> str:
    """The reason this error is counted under.

    An error no stage named is a bug rather than an outage, so it is logged here
    with its traceback. The failure itself is logged either way.
    """
    reason = reason_for(error)
    if reason == UNEXPECTED:
        log.error("%s: unexpected error", url or "(no url)", exc_info=error)
    return reason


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
