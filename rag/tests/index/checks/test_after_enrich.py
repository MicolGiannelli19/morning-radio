from dataclasses import replace
from datetime import date

import pytest

from rag.index.checks import CheckServices, load_checks
from rag.models import Source, Status

AS_OF = date(2025, 5, 6)
ENRICHED = Source(
    id="s1",
    url="https://example.com/a",
    title="T",
    description="",
    raw_text="Text.",
    summary="A summary.",
    published_at=date(2025, 5, 2),
    date_method="llm",
)


def status_of(source: Source) -> Status | None:
    """As the real checks and settings decide it."""
    checks = load_checks(CheckServices())
    return checks.run("after_enrich", source, as_of=AS_OF).status


def test_a_source_the_llm_found_nothing_wrong_with_passes_every_check() -> None:
    found = load_checks(CheckServices()).run("after_enrich", ENRICHED, as_of=AS_OF)

    assert found.status is None
    assert {(r.check, r.verdict) for r in found.check_results} == {
        ("not_article", "pass"),
        ("stale_llm_date", "pass"),
        ("suspected_injection", "pass"),
    }


def test_a_listing_page_is_rejected() -> None:
    source = replace(ENRICHED, is_article=False)
    assert status_of(source) == Status("rejected", "not_article")


def test_suspected_injection_is_flagged() -> None:
    source = replace(ENRICHED, suspected_injection=True)
    assert status_of(source) == Status("flagged", "suspected_injection")


def test_a_listing_page_with_injection_is_rejected_not_flagged() -> None:
    source = replace(ENRICHED, is_article=False, suspected_injection=True)
    assert status_of(source) == Status("rejected", "not_article")


def test_an_llm_date_before_the_window_is_rejected_for_the_same_reason_as_a_rule_date() -> (
    None
):
    source = replace(ENRICHED, published_at=date(2025, 4, 5))
    assert status_of(source) == Status("rejected", "stale_on_arrival")


@pytest.mark.parametrize("on", [date(2025, 4, 6), AS_OF])
def test_the_first_and_the_last_day_of_the_window_pass(on: date) -> None:
    assert status_of(replace(ENRICHED, published_at=on)) is None


def test_a_source_nothing_has_dated_passes() -> None:
    assert status_of(replace(ENRICHED, published_at=None, date_method=None)) is None
