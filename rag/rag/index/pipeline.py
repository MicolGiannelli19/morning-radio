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
from rag.index.retries import RetryPolicy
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
        self.retries = retries

    def run(self, loader: SourceLoader, *, as_of: date) -> Run:
        """Index every source the loader gives, with `as_of` as the as-of date.

        The loader is read twice: once to check every source and choose one
        version per URL, then to index the chosen versions.
        """
        started = time.perf_counter()
        counts = RunCounts()
        loaded = self._pick_one_version_per_url(loader)
        for raw in loader.load():
            counts.loaded += 1
            status = self._index_one(raw, loaded, as_of, counts)
            counts.count_status(status, domain=domain_of(raw.url))
        return Run(
            id=str(uuid.uuid4()),
            as_of=as_of,
            config=self._config(loader),
            counts=counts,
            duration_seconds=time.perf_counter() - started,
        )

    def retry_dead(self) -> int:
        """Forget the failed attempts of the dead sources, and say how many there were.

        They are processed again by the next run, with every attempt back, which
        is what `brief index --retry-dead` is for once whatever broke is fixed.
        """
        return self.records.clear_dead_failures()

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
        version that was stopped is kept from winning the page. An error here
        belongs to this source alone (I9): it becomes a failure that the second
        pass records, where what is already saved for the page is known.
        """
        source = _source_from(raw)
        try:
            source = self.checks.run("on_load", source)
            if _stopped(source):
                return source, None
            return source, len(self.cleaner.clean(raw.text, url=source.url))
        except Exception as error:  # noqa: BLE001 - every error is one source's failure
            reason = _reason_for(error, url=source.url)
            return replace(source, status=Status("failed", reason)), None

    def _stop(
        self, source: Source, stored: Source | None, status: Status, *, as_of: date
    ) -> Status:
        """End a source a check rejected or failed, and take it out of the index.

        A rejected version replaces whatever was saved for the page, as any newer
        version does (ADR 0002), and its vectors go first so it can't be found
        half-way through. Saving it also clears any failure the page carried: a
        rejection is permanent, so nothing about it is tried again. A failure is
        temporary, and `_fail` keeps what is saved.
        """
        if status.kind == "failed":
            return self._fail(source, stored, reason=status.reason, as_of=as_of)
        if not source.url:
            return status  # No URL is no identity: there is nothing to save it under.
        if stored is not None:
            self.vectors.replace_source(source.id, [])
        self.records.upsert(source)
        return status

    def _fail(
        self, source: Source, stored: Source | None, *, reason: str, as_of: date
    ) -> Status:
        """Record one failed attempt, so that a later run tries the source again.

        What is saved about the page doesn't change: a failure says nothing about
        its content, so a version that is already indexed stays searchable and a
        rejection stays rejected. A page with nothing saved yet gets a record of
        the attempt alone: no text and no content hash, because nothing about
        this version was indexed, and the count has to survive the run so that
        the source can be given up on as `dead` (decision 25).
        """
        if not source.url:
            # No URL is no identity, so there is nothing to count the attempts under.
            log.warning("a source with no URL failed: %s", reason)
            return Status("failed", reason)
        failure = self.retries.after_failing(
            stored.failure if stored is not None else None, reason=reason, as_of=as_of
        )
        log.warning(
            "%s failed: %s (attempt %d, %s)",
            source.url,
            reason,
            failure.attempts,
            "dead" if failure.is_dead else f"next attempt on {failure.retry_after}",
        )
        bare = replace(
            source, raw_text="", cleaned_text="", content_hash="", status=None
        )
        self.records.upsert(replace(stored or bare, failure=failure))
        return failure.status

    def _index_one(
        self, raw: RawSource, loaded: _Loaded, as_of: date, counts: RunCounts
    ) -> Status:
        """What happens to one source in this run, and the status it ends with."""
        # 1. Load: the checks already ran, while choosing versions.
        check_results, status = loaded.checked[raw.ref_id]
        source = replace(_source_from(raw), check_results=check_results, status=status)
        stored = self.records.get_by_url(source.url) if source.url else None
        outstanding = stored.failure if stored is not None else None
        if outstanding is not None and not outstanding.due(as_of):
            # Waiting for its next attempt, or dead: nothing is done or paid for.
            return outstanding.status
        if stopped := _stopped(source):
            if source.url in loaded.chosen:
                return stopped  # A good version of this page is indexed instead.
            # Nothing has read the text, and it may be huge or unsafe: don't keep it.
            return self._stop(
                replace(source, raw_text=""), stored, stopped, as_of=as_of
            )
        if loaded.chosen[source.url] != raw.ref_id:
            return SKIPPED  # A longer version of this page is in the same run.
        try:
            return self._process(source, stored, raw, as_of=as_of, counts=counts)
        except Exception as error:  # noqa: BLE001 - every error is one source's failure
            reason = _reason_for(error, url=source.url)
            return self._fail(source, stored, reason=reason, as_of=as_of)

    def _process(
        self,
        source: Source,
        stored: Source | None,
        raw: RawSource,
        *,
        as_of: date,
        counts: RunCounts,
    ) -> Status:
        """Stages 2 to 7, for a source that reached them. Any error is its failure."""
        # 2. Clean
        cleaned = self.cleaner.clean(raw.text, url=source.url)
        source = replace(
            source,
            cleaned_text=cleaned,
            content_hash=content_hash(cleaned),
            cleaner_version=self.cleaner.version,
        )
        if stored is not None and stored.content_hash == source.content_hash:
            if stored.failure is not None:
                # Back to the version that is indexed, so no attempt is outstanding.
                self.records.upsert(replace(stored, failure=None))
            return SKIPPED  # Unchanged since the last run, so nothing is paid for.
        if stored is not None:
            log.info("%s changed: hash %s replaced", source.url, stored.content_hash)
        source = self.checks.run("after_clean", source)
        if stopped := _stopped(source):
            return self._stop(source, stored, stopped, as_of=as_of)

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
            return self._stop(source, stored, stopped, as_of=as_of)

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
        # The record is the new version, so any failure the page carried is over.
        final = source.status or INDEXED
        self.records.upsert(replace(source, status=final))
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
