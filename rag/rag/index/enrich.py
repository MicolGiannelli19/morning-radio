"""Enrich: one structured LLM read per source (decision 18).

Only sources that passed every earlier check reach this paid step. The real
enricher sends them to the Batch API and falls back to direct calls after a
deadline; both sit behind `Enricher`.
"""

from dataclasses import dataclass
from datetime import date
from typing import Protocol

from rag.models import Source

SUMMARY_CHARS = 200


@dataclass(frozen=True, slots=True)
class Enrichment:
    summary: str
    regions: tuple[str, ...]
    topics: tuple[str, ...]
    language: str
    is_article: bool
    suspected_injection: bool
    # Only asked for when the rules found no date. The quote must appear in the text.
    published_at: date | None
    date_quote: str | None


class Enricher(Protocol):
    prompt_version: str

    def enrich(self, source: Source, *, needs_date: bool, as_of: date) -> Enrichment:
        """Read one source. A date is only asked for when `needs_date`, and never after `as_of`.

        Raises `StageFailure` (`failures.py`) if it can't: the source is tried
        again in a later run.
        """
        ...


class FakeEnricher:
    """Walking-skeleton stand-in: no LLM, no tags, never finds a date."""

    prompt_version = "fake-0"

    def enrich(self, source: Source, *, needs_date: bool, as_of: date) -> Enrichment:
        return Enrichment(
            summary=source.description or source.cleaned_text[:SUMMARY_CHARS].strip(),
            regions=(),
            topics=(),
            language="en",
            is_article=True,
            suspected_injection=False,
            published_at=None,
            date_quote=None,
        )
