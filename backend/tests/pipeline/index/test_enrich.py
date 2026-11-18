from datetime import date

from pipeline.index.enrich import Enricher, Enrichment, FakeEnricher
from pipeline.index.models import Source


def source(description: str, cleaned_text: str) -> Source:
    return Source(
        id="s1",
        url="https://example.com/a",
        title="A title",
        description=description,
        raw_text=cleaned_text,
        cleaned_text=cleaned_text,
    )


def test_fake_enricher_summarises_with_the_description() -> None:
    enricher: Enricher = FakeEnricher()

    result = enricher.enrich(
        source("Startups raised a record amount.", "Long body..."),
        needs_date=True,
        as_of=date(2025, 5, 6),
    )

    assert result == Enrichment(
        summary="Startups raised a record amount.",
        regions=(),
        topics=(),
        language="en",
        is_article=True,
        suspected_injection=False,
        published_at=None,
        date_quote=None,
    )


def test_without_a_description_the_summary_is_the_start_of_the_text() -> None:
    body = "First sentence of the article. " * 20

    result = FakeEnricher().enrich(
        source("", body), needs_date=False, as_of=date(2025, 5, 6)
    )

    assert result.summary == body[:200].strip()


def test_fake_enricher_names_its_prompt_version() -> None:
    assert FakeEnricher().prompt_version == "fake-0"
