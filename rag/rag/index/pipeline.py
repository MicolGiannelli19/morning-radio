"""The Index pipeline: every stage, in the order of `decisions/index-pipeline.md`.

    1. Load      SourceLoader → normalise URL          checks: on_load
    2. Clean     cleaned text → content hash           checks: after_clean
    3. Date      by rules: loader → URL → text         checks: after_date
    4. Enrich    one LLM read per source               checks: after_enrich
    5. Chunk + embed
    6. Group     near-duplicates → cluster_id, is_primary
    7. Store     save the record → upsert vectors → then mark the source indexed

Free checks come first, then cheap ones, then the paid steps. Each stage sits
behind an interface, so this module only decides the order of the stages and what
becomes of a source that can't finish them. Which sources go no further is decided
by the checks (ADR 0003), never here.

One bad source never stops a run (I9): an error in any stage ends that source as
`failed:<reason>`, and a later run tries it again until it is `dead`
(decision 25, `retries.py`). Only `RunFatal`, an error every source would hit
the same way, stops the run.
"""

import logging
import time
import traceback
import uuid
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import date
from functools import partial
from itertools import batched

from rag.embed import Embedder
from rag.failures import UNEXPECTED, RunFatal, reason_for
from rag.index.checks import Checks
from rag.index.chunk import Chunker
from rag.index.clean import Cleaner, content_hash
from rag.index.dates import Dater
from rag.index.enrich import Enricher, accepted_date
from rag.index.loaders import SourceLoader
from rag.index.models import RawSource, Run, RunCounts
from rag.index.progress import ProgressReports, StepTallies
from rag.index.retries import FailedSource, FailedSourceStore, RetryPolicy
from rag.index.urls import domain_of, normalise_url, source_id_for
from rag.index.window import window_start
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

DUE_PER_PAGE = 100
"""How many failed sources, each with its text, are held at a time."""


_Rank = tuple[int, int]
"""How good a copy of a page is: usable before failed before rejected, then its length."""
_REJECTED, _FAILED, _USABLE = range(3)


class _CheckFailed(Exception):
    """A check couldn't answer, so the source can't go on in this run."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class Loaded:
    """What the first pass over the sources leaves for the second, without their text.

    `checked` is what the `on_load` checks said by `ref_id`, and `chosen` is
    the `ref_id` of the one version that stands for each URL in this run.
    """

    checked: dict[str, tuple[tuple[CheckResult, ...], Status | None]]
    chosen: dict[str, str]


@dataclass(frozen=True, slots=True)
class _Attempt:
    """One version of a page to process, with what `on_load` said about it.

    `settled` is set when there is nothing to do: another copy stands for the page.
    """

    raw: RawSource
    source: Source
    settled: Status | None = None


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
        that are due come last, except the pages the loader gave again: those
        were already tried, with their newest version. A `RunFatal` error stops
        the run, and is raised.
        """
        started = time.perf_counter()
        run_id = str(uuid.uuid4())
        counts = RunCounts()
        self.failed.remove_loaded_before(window_start(as_of))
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

    def retry_dead(self) -> int:
        """Make the dead sources due in the next run, and say how many there were.

        This is what `brief index --retry-dead` is for, once whatever made them
        fail is fixed.
        """
        return self.failed.requeue_dead()

    def _attempts(
        self, loader: SourceLoader, loaded: Loaded, as_of: date, counts: RunCounts
    ) -> Iterator[_Attempt]:
        """Every loaded source, then the failed sources that are due."""
        for raw in loader.load():
            counts.loaded += 1
            check_results, status = loaded.checked[raw.ref_id]
            source = replace(
                _source_from(raw),
                first_seen_at=as_of,
                check_results=check_results,
                status=status,
            )
            settled = None
            if loaded.chosen[source.url] != raw.ref_id:
                # Another version of this page is in the same run.
                settled = _stopped(source) or SKIPPED
            yield _Attempt(raw, source, settled)
        for failed in self._due(as_of):
            source, _ = self._checked_and_ranked(failed.raw, as_of)
            if source.url in loaded.chosen:
                continue
            counts.retried += 1
            yield _Attempt(failed.raw, replace(source, first_seen_at=failed.loaded_on))

    def _due(self, as_of: date) -> Iterator[FailedSource]:
        """The failed sources that may be tried again, a page of them at a time.

        If they can't be read, the run keeps what it has already done, and a later
        one tries them.
        """
        after = ""
        while True:
            try:
                page = self.failed.due(as_of, after=after, limit=DUE_PER_PAGE)
            except Exception as error:  # noqa: BLE001 - the rest of the run is done
                log.error("failed sources could not be read", exc_info=error)
                return
            if not page:
                return
            yield from page
            after = page[-1].source_id

    def _index(
        self,
        loader: SourceLoader,
        as_of: date,
        counts: RunCounts,
        steps: StepTallies,
    ) -> None:
        """Both passes over the sources, then the failed ones that are due, logging
        progress about every tenth of the loaded sources."""
        with steps.timed("load"):
            loaded = self.pick_one_version_per_url(loader, as_of)
        total = len(loaded.checked)
        steps.add("load", taken=total, passed=len(loaded.chosen))
        started = time.perf_counter()
        reports = ProgressReports(total)
        attempts = self._attempts(loader, loaded, as_of, counts)
        with ThreadPoolExecutor(max_workers=ENRICH_AT_ONCE) as threads:
            for group in batched(attempts, ENRICH_AT_ONCE, strict=False):
                ready = [
                    self._guarded(
                        a, as_of, partial(self._prepare, a, as_of, counts, steps)
                    )
                    for a in group
                ]
                with steps.timed("enrich"):
                    enriched = list(
                        threads.map(partial(self._enrich, as_of=as_of), ready)
                    )
                for attempt, source in zip(group, enriched, strict=True):
                    status = self._guarded(
                        attempt,
                        as_of,
                        partial(self._finish, source, as_of, counts, steps),
                    )
                    counts.count_status(status, domain=domain_of(attempt.raw.url))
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
            "failed_source_store": type(self.failed).__name__,
            "vector_store": type(self.vectors).__name__,
        }

    def pick_one_version_per_url(self, loader: SourceLoader, as_of: date) -> Loaded:
        """Stage 1, Load: run the `on_load` checks, then choose one version of each page.

        `run` calls this as its first pass over the loader. It is public so the
        Load step can be run, and shown, on its own.

        When one URL arrives more than once in a run, the version with the
        longest cleaned text wins (ADR 0002). A version that was stopped only wins
        if every one was, so a bad copy never displaces a good one. One that failed
        comes before one that was rejected, because it may yet turn out to be good.
        Only results, ids and ranks are kept, so this pass stays small however
        many sources there are.
        """
        checked: dict[str, tuple[tuple[CheckResult, ...], Status | None]] = {}
        best: dict[str, tuple[_Rank, str]] = {}
        for raw in loader.load():
            source, rank = self._checked_and_ranked(raw, as_of)
            checked[raw.ref_id] = (source.check_results, source.status)
            if source.url not in best or rank > best[source.url][0]:
                best[source.url] = (rank, raw.ref_id)
        return Loaded(
            checked=checked, chosen={url: ref_id for url, (_, ref_id) in best.items()}
        )

    def _checked_and_ranked(self, raw: RawSource, as_of: date) -> tuple[Source, _Rank]:
        """One source's `on_load` results, and its rank among the copies of its page.

        A source that was stopped isn't cleaned. An error here is this source's
        alone (I9), and becomes its failure in the second pass.
        """
        source = _source_from(raw)
        try:
            source = self.checks.run("on_load", source, as_of=as_of)
            stopped = _stopped(source)
            if stopped is None:
                cleaned = self.cleaner.clean(raw.text, url=source.url)
                return source, (_USABLE, len(cleaned))
        except RunFatal:
            raise
        except Exception as error:  # noqa: BLE001 - any error is this source's failure
            stopped = Status("failed", _reason_for(error, url=source.url))
            source = replace(source, status=stopped)
        rank = _REJECTED if stopped.kind == "rejected" else _FAILED
        return source, (rank, len(raw.text))

    def _guarded[T](
        self, attempt: _Attempt, as_of: date, step: Callable[[], T]
    ) -> T | Status:
        """Run one step for a source, and record it as a failure if it can't finish.

        `RunFatal` is the one error that isn't the source's: it stops the run.
        """
        try:
            return step()
        except RunFatal:
            raise
        except _CheckFailed as failure:
            reason = failure.reason
        except Exception as error:  # noqa: BLE001 - any error is this source's failure
            reason = _reason_for(error, url=attempt.source.url)
        return self._fail(attempt, reason=reason, as_of=as_of)

    def _fail(self, attempt: _Attempt, *, reason: str, as_of: date) -> Status:
        """Keep the source, so that a later run tries it again until it is dead.

        Nothing is done to what is saved about the page: a version that is already
        indexed stays searchable. An attempt made before the source was due isn't
        counted, so repeating a run can't use them up.
        """
        source, raw = attempt.source, attempt.raw
        stopped = _stopped(source)
        if stopped is not None and stopped.kind == "rejected":
            # A rejection that couldn't be saved: its text may be huge or unsafe.
            raw = replace(raw, text="")
        status = Status("failed", reason)
        if not source.url:
            # No URL is no identity, so there is nothing to keep it under.
            log.warning("a source with no URL failed: %s", reason)
            return status
        try:
            previous = self.failed.get(source.id)
            if previous is not None and not previous.due(as_of):
                return self._keep_waiting(previous, raw, as_of=as_of)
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

    def _keep_waiting(
        self, failed: FailedSource, raw: RawSource, *, as_of: date
    ) -> Status:
        """Leave a source that isn't due alone, but keep its newest version (ADR 0002)."""
        if raw != failed.raw:
            self.failed.upsert(replace(failed, raw=raw, loaded_on=as_of))
        return failed.status

    def _stop(self, source: Source, status: Status) -> Status:
        """End a source a check rejected, and take it out of the index.

        A rejected version replaces whatever was saved for the page, as any newer
        version does (ADR 0002). A failed attempt may have saved vectors and no
        record. A rejection is permanent, so a failure the page carried is over.
        A check that failed decides nothing, so it fails the attempt like any
        other error.
        """
        if status.kind == "failed":
            raise _CheckFailed(status.reason)
        if source.url:
            stored = self.records.get_by_url(source.url)
            if stored is not None or self.failed.get(source.id) is not None:
                self._save(source, [], status)
            else:
                self.records.upsert(source)
            self._forget_failure(source)
        return status

    def _forget_failure(self, source: Source) -> None:
        """Forget an earlier failure, now that the page has been settled.

        If that can't be saved, the page is still settled. It is only processed
        once more, when its next attempt would have been due.
        """
        try:
            self.failed.remove(source.id)
        except Exception as error:  # noqa: BLE001 - the source itself has finished
            log.error("%s: failure not removed", source.url, exc_info=error)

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
        attempt: _Attempt,
        as_of: date,
        counts: RunCounts,
        steps: StepTallies,
    ) -> Source | Status:
        """Stages 1 to 3: the source to enrich, or the status that ends it here."""
        if attempt.settled is not None:
            return attempt.settled
        # 1. Load: the checks already ran, while choosing versions.
        source, raw = attempt.source, attempt.raw
        stopped = _stopped(source)
        if stopped is not None and stopped.kind == "rejected":
            # Nothing has read the text, and it may be huge or unsafe: don't keep it.
            # Even a dead page is taken out: its link may now be unsafe.
            return self._stop(replace(source, raw_text=""), stopped)
        failed = self.failed.get(source.id) if source.url else None
        if failed is not None and not failed.due(as_of):
            return self._keep_waiting(failed, raw, as_of=as_of)
        if stopped is not None:
            raise _CheckFailed(stopped.reason)

        # 2. Clean
        with steps.timed("clean"):
            source, stopped = self._clean(source, raw, as_of, failed)
        steps.count("clean", passed=stopped is None)
        if stopped:
            return stopped

        # 3. Date by rules. A source they can't date carries on, for the LLM to try.
        with steps.timed("date"):
            source, stopped = self._date(source, raw, as_of, counts)
        steps.count("date", passed=stopped is None)
        return stopped or source

    def _clean(
        self,
        source: Source,
        raw: RawSource,
        as_of: date,
        failed: FailedSource | None,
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
        elif stored is not None and stored.status is not None and not failed:
            # Unchanged since the last run, so nothing is paid for. After a failure
            # it is done in full: an attempt that broke while saving may have left
            # vectors that don't match the record.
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

    def _enrich(
        self, source: Source | Status, as_of: date
    ) -> Source | Status | Exception:
        """Stage 4, the slow paid call. It runs in a thread, so it uses no store.

        An error is handed back rather than raised, so that `_finish` records it
        for this source alone, or stops the run if it is `RunFatal`.
        """
        if isinstance(source, Status):
            return source
        try:
            enrichment = self.enricher.enrich(
                source, needs_date=source.published_at is None, as_of=as_of
            )
        except Exception as error:  # noqa: BLE001 - raised again by `_finish`
            return error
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
        source: Source | Status | Exception,
        as_of: date,
        counts: RunCounts,
        steps: StepTallies,
    ) -> Status:
        """The checks after Enrich, then stages 5 to 7."""
        if isinstance(source, Exception):
            steps.count("enrich", passed=False)
            raise source
        if isinstance(source, Status):
            return source
        counts.count_date_method(source.date_method)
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
        self._forget_failure(source)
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
    with where it happened. Not its message, which may quote the source or the
    request. The failure itself is logged either way.
    """
    reason = reason_for(error)
    if reason == UNEXPECTED:
        log.error(
            "%s: unexpected error %s\n%s",
            url or "(no url)",
            type(error).__name__,
            "".join(traceback.format_tb(error.__traceback__)),
        )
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
