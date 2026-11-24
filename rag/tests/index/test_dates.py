from datetime import date

import pytest

from rag.index.dates import DateFinding, Dater, RuleDater
from rag.index.models import RawSource

AS_OF = date(2025, 5, 6)
NO_DATE_URL = "https://example.com/story"


def find(
    url: str = NO_DATE_URL,
    text: str = "Body text",
    *,
    published_at: date | None = None,
) -> DateFinding | None:
    dater: Dater = RuleDater()
    source = RawSource("r", url, "t", "", "Raw text", published_at=published_at)
    return dater.find_date(source, cleaned_text=text, as_of=AS_OF)


def test_the_first_rule_that_finds_a_date_wins() -> None:
    url, text, loader = (
        "https://example.com/2025/05/02/a",
        "1 May 2025",
        date(2025, 5, 3),
    )

    assert find(url, text, published_at=loader) == DateFinding(loader, "loader")
    assert find(url, text) == DateFinding(date(2025, 5, 2), "url")
    assert find(text=text) == DateFinding(date(2025, 5, 1), "text")
    assert find() is None


def test_a_date_after_the_as_of_date_is_rejected_by_every_rule() -> None:
    assert find(published_at=date(2025, 5, 7)) is None
    assert find("https://example.com/2025/05/07/tomorrow") is None
    assert find(text="7 May 2025") is None


def test_the_next_rule_tries_when_one_finds_only_a_future_date() -> None:
    found = find("https://example.com/2025/05/02/a", published_at=date(2030, 1, 1))
    assert found == DateFinding(date(2025, 5, 2), "url")


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://www.forbes.com/sites/x/2025/04/10/why-companies/", date(2025, 4, 10)),
        ("https://cinea.ec.europa.eu/news/life-calls-2025-04-24_en", date(2025, 4, 24)),
        ("https://www.mintz.com/2025-04-30-drug-pricing-order", date(2025, 4, 30)),
        ("https://www.uktech.news/ai/scheme-for-girls-20250506", date(2025, 5, 6)),
        (
            "https://docs.house.gov/meetings/IF/20250429/118178/doc.pdf",
            date(2025, 4, 29),
        ),
    ],
)
def test_a_date_in_the_url_is_found(url: str, expected: date) -> None:
    assert find(url) == DateFinding(published_at=expected, method="url")


@pytest.mark.parametrize(
    "url",
    [
        "https://policy.example.org/health/telemedicine-rules",
        # A year and month only: the day would be a guess.
        "https://www.whitehouse.gov/presidential-actions/2025/04/lowering-drug-prices/",
        # A year and month, then a title that starts with a number.
        "https://example.com/2025/04/10-ways-to-save",
        # Not a real date.
        "https://example.com/2025/13/40/story",
        # A long id that happens to start with 2025.
        "https://www.businesswire.com/news/home/20250430445202/en/story",
    ],
)
def test_no_date_is_guessed_from_the_url(url: str) -> None:
    assert find(url) is None


@pytest.mark.parametrize(
    "line",
    [
        "May 2, 2025",
        "2 May 2025",
        "- 02 May 2025",
        "**May 2, 2025**",
        "Date: Friday, May 2, 2025",
        "Published: May 2, 2025",
    ],
)
def test_a_line_that_is_only_a_date_dates_the_source(line: str) -> None:
    found = find(text=f"# A title\n\n{line}\n\nThe council met.")
    assert found == DateFinding(date(2025, 5, 2), "text")


@pytest.mark.parametrize(
    "line",
    [
        # Only a month.
        "# April 2025",
        # What the source covers, not when it was published.
        "# Measles Update — United States, January 1–April 17, 2025",
        "The council met on 2 May 2025.",
        "Last updated: 2 May 2025",
        "31 April 2025",
        "2 Monat 2025",
    ],
)
def test_no_date_is_guessed_from_the_text(line: str) -> None:
    assert find(text=f"# A title\n\n{line}\n\nThe council met.") is None


def test_lines_with_different_dates_are_not_chosen_between() -> None:
    """Such as today's date above the title, and then the page's own."""
    assert find(text="May 06, 2025\n\n# A title\n\nFriday, May 2, 2025") is None


def test_the_first_date_labelled_as_published_wins() -> None:
    text = "6 May 2025\n\nPublished: 2 May 2025\n\nPublished: 1 May 2025"
    assert find(text=text) == DateFinding(date(2025, 5, 2), "text")


def test_only_the_top_of_the_text_is_read() -> None:
    assert find(text="The council met.\n" * 200 + "2 May 2025") is None
