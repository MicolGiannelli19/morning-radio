from datetime import date

import pytest

from pipeline.index.dates import DateFinding, Dater, UrlDater
from pipeline.index.models import RawSource

AS_OF = date(2025, 5, 6)


def raw(url: str, text: str = "Body text") -> RawSource:
    return RawSource(ref_id="r", url=url, title="t", description="", text=text)


def find(url: str) -> DateFinding | None:
    dater: Dater = UrlDater()
    return dater.find_date(raw(url), cleaned_text="Body text", as_of=AS_OF)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://www.forbes.com/sites/x/2025/04/10/why-companies/", date(2025, 4, 10)),
        ("https://cinea.ec.europa.eu/news/life-calls-2025-04-24_en", date(2025, 4, 24)),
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
        # Not a real date.
        "https://example.com/2025/13/40/story",
        # A long id that happens to start with 2025.
        "https://www.businesswire.com/news/home/20250430445202/en/story",
    ],
)
def test_no_date_is_guessed(url: str) -> None:
    assert find(url) is None


def test_a_date_after_the_as_of_date_is_rejected() -> None:
    assert find("https://example.com/2025/05/07/tomorrow") is None


def test_the_url_dater_ignores_the_text() -> None:
    finding = UrlDater().find_date(
        raw("https://example.com/story", text="Published 2 May 2025"),
        cleaned_text="Published 2 May 2025",
        as_of=AS_OF,
    )
    assert finding is None
