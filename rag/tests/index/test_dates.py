import time
from datetime import date

import pytest

from rag.index.dates import (
    DateFinding,
    Dater,
    LoaderDater,
    RuleDater,
    TextDater,
    UrlDater,
)
from rag.index.models import RawSource

AS_OF = date(2025, 5, 6)
NO_DATE_URL = "https://example.com/story"


def raw(url: str = NO_DATE_URL, *, published_at: date | None = None) -> RawSource:
    return RawSource(
        ref_id="r",
        url=url,
        title="t",
        description="",
        text="Raw text",
        published_at=published_at,
    )


def find(
    dater: Dater, source: RawSource, text: str = "Body text", *, as_of: date = AS_OF
) -> DateFinding | None:
    return dater.find_date(source, cleaned_text=text, as_of=as_of)


# The contract: every `Dater` must pass these. Each is given a source it can date,
# published on 2 May 2025.

DATABLE: list[tuple[Dater, RawSource, str]] = [
    (LoaderDater(), raw(published_at=date(2025, 5, 2)), "Body text"),
    (UrlDater(), raw("https://example.com/2025/05/02/story"), "Body text"),
    (TextDater(), raw(), "May 2, 2025\n\nBody text"),
    (RuleDater(), raw("https://example.com/2025/05/02/story"), "Body text"),
]
each_dater = pytest.mark.parametrize(
    ("dater", "source", "text"),
    DATABLE,
    ids=[type(dater).__name__ for dater, _, _ in DATABLE],
)


@each_dater
def test_a_dater_gives_the_date_and_how_it_was_found(
    dater: Dater, source: RawSource, text: str
) -> None:
    found = find(dater, source, text)
    assert found is not None
    assert found.published_at == date(2025, 5, 2)


@each_dater
def test_the_as_of_date_itself_is_not_in_the_future(
    dater: Dater, source: RawSource, text: str
) -> None:
    assert find(dater, source, text, as_of=date(2025, 5, 2)) is not None


@each_dater
def test_a_date_after_the_as_of_date_is_never_returned(
    dater: Dater, source: RawSource, text: str
) -> None:
    assert find(dater, source, text, as_of=date(2025, 5, 1)) is None


@pytest.mark.parametrize(
    "dater", [dater for dater, _, _ in DATABLE], ids=lambda dater: type(dater).__name__
)
def test_a_source_with_no_date_is_not_dated(dater: Dater) -> None:
    assert find(dater, raw(), "Body text") is None


# The loader


def test_the_loaders_date_is_taken_as_it_is() -> None:
    source = raw(published_at=date(2025, 5, 2))
    assert find(LoaderDater(), source) == DateFinding(date(2025, 5, 2), "loader")


# The URL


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
        ("https://urbreath.eu/2025/04/07", date(2025, 4, 7)),
        ("https://example.com/2025/04/07?page=2", date(2025, 4, 7)),
    ],
)
def test_a_date_in_the_url_is_found(url: str, expected: date) -> None:
    assert find(UrlDater(), raw(url)) == DateFinding(expected, "url")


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
        # What the page is asked to show, not when it was published.
        "https://example.com/events?from=2025-05-01",
        "https://example.com/events#2025-05-01",
    ],
)
def test_no_date_is_guessed_from_a_url(url: str) -> None:
    assert find(UrlDater(), raw(url)) is None


def test_a_url_that_is_not_one_has_no_date() -> None:
    assert find(UrlDater(), raw("http://[bad/2025/05/02/story")) is None


def test_the_url_dater_ignores_the_text() -> None:
    assert find(UrlDater(), raw(), "Published 2 May 2025") is None


# The rules together


def test_the_loader_comes_before_the_url_and_the_url_before_the_text() -> None:
    url, text = "https://example.com/2025/05/02/story", "1 May 2025"
    both = raw(url, published_at=date(2025, 5, 3))

    assert find(RuleDater(), both, text) == DateFinding(date(2025, 5, 3), "loader")
    assert find(RuleDater(), raw(url), text) == DateFinding(date(2025, 5, 2), "url")
    assert find(RuleDater(), raw(), text) == DateFinding(date(2025, 5, 1), "text")


def test_a_rule_that_only_finds_a_future_date_leaves_it_to_the_next_rule() -> None:
    source = raw("https://example.com/2025/05/02/story", published_at=date(2030, 1, 1))
    assert find(RuleDater(), source) == DateFinding(date(2025, 5, 2), "url")


def test_the_rules_can_be_swapped() -> None:
    source = raw("https://example.com/2025/05/02/story")
    assert find(RuleDater([LoaderDater()]), source) is None


# The text


def in_text(text: str, *, as_of: date = AS_OF) -> date | None:
    found = find(TextDater(), raw(), text, as_of=as_of)
    assert found is None or found.method == "text"
    return found.published_at if found else None


@pytest.mark.parametrize(
    "line",
    [
        "May 2, 2025",
        "MAY 02, 2025",
        "2 May 2025",
        "2nd May, 2025",
        "2025-05-02",
        "2025/05/02",
        "2025-05-02T09:30:00Z",
        "Fri, 2 May 2025",
        "Friday, May 2, 2025, 10:41am EDT",
        "6:39 AM PST · May 2, 2025",
        "2. May 2025",
        "- 2 May 2025",
        "##### 2 May 2025",
        "**May 2, 2025**",
        "Date: May 2, 2025",
        "on May 2, 2025",
        "May 2, 2025 \\- 28 min read",
        "By [Noah Tong](https://example.com/noah)May 2, 2025 2:35pm",
        "By Jane O’Neil, Sam Roe and Ali Khan | May 2, 2025",
        "May 2, 2025 \\|[Emily Cook](https://example.com/e)\\|[Sam Roe](https://x.com/s)",
        "[May 2, 2025](https://example.com/archive)",
        "Published: May 2, 2025",
        "Published2 May 2025",
        "PUBLISHED 2 May 2025",
        "Published \\- May 2, 2025 03:31 pm IST",
        "Posted by [Ann](https://example.com/ann) \\| May 2, 2025 \\| [Africa](https://x.com)",
        "Published: May 02, 2025. Publicly Released: May 02, 2025.",
        "Today is 3 May 2025\n\n3 May 2025 \\| Published: 2 May 2025",
        "\x00 Published: 2 May 2025",
        "From:[Department](https://gov.uk/d), and [Minister](https://gov.uk/m)Published2 May 2025",
    ],
)
def test_a_line_that_is_only_a_date_dates_the_page(line: str) -> None:
    assert in_text(f"# A title\n\n{line}\n\nThe council met.") == date(2025, 5, 2)


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("25.04.2025", date(2025, 4, 25)),
        ("28/04/2025 - 15:00 GMT+2", date(2025, 4, 28)),
        ("04/28/2025", date(2025, 4, 28)),
        ("05/05/2025", date(2025, 5, 5)),
        ("Sept. 9, 2024", date(2024, 9, 9)),
    ],
)
def test_a_numeric_date_counts_when_only_one_part_can_be_the_month(
    line: str, expected: date
) -> None:
    assert in_text(line) == expected


@pytest.mark.parametrize("line", ["04/02/2025", "09-04-2025 - 00:28", "9.4.2025"])
def test_a_numeric_date_that_reads_two_ways_is_not_guessed(line: str) -> None:
    assert in_text(line) is None


@pytest.mark.parametrize(
    "start",
    [
        "JERSEY CITY, N.J., May 2, 2025 /PRNewswire/ -- ",
        "HONG KONG, May 2, 2025 -- ",
        "Dublin, May 02, 2025 (GLOBE NEWSWIRE) -- ",
        "London, UK -- 2 May 2025 -- ",
        "ATLANTA – May 2, 2025 – ",
        "SPRING HOUSE, Pa., (May 2, 2025) – ",
        "Melbourne Australia \\| 2 May 2025 -- ",
        "BRIDGEWATER, New Jersey and BENGALURU, India, May 2, 2025 -- ",
        "LONDON, UNITED KINGDOM, May 2, 2025 / [EINPresswire](https://x.com)/ \\-\\- ",
        "**CHICAGO**, May 2, 2025 — ",
    ],
)
def test_the_dateline_of_a_press_release_dates_the_page(start: str) -> None:
    body = "The company said today that the product is approved. " * 10
    assert in_text(f"# A title\n\n{start}{body}") == date(2025, 5, 2)


@pytest.mark.parametrize(
    "line",
    [
        # Prose, and titles
        "On April 15, 2025, the President signed an order.",
        "The forum, held on 2 April 2025, showed how cities use data.",
        "Measles Update — United States, January 1–April 17, 2025",
        "Health Dose: April 29, 2025",
        "In a speech in Paris, April 3, 2025 – the day after the vote – he agreed.",
        "New Rules May 2, 2025 – what the council decided about its budget",
        "BOSTON, May 2025 -- The company said today that the product is approved.",
        # Not when it was published
        "Last updated: 2 May 2025",
        "Updated on May 2, 2025",
        "Updated – May 2, 2025 – by the editors of the health and science desks",
        "Register – May 2, 2025 – sign up now",
        "10:30am on May 2, 2025",
        "RECEIVED 30 January 2025",
        "Closes 5 May 2025",
        "**Date of Approval:** April 30, 2025",
        "Deadline date: 1 May 2025",
        "Public event 5 May 2025",
        "By May 2, 2025",
        "From Friday May 2, 2025",
        # An event: a range of days or of times
        "15 April 2025 - 2 May 2025",
        "2-4 April 2025",
        "January 1–April 17, 2025",
        "to 2 May 2025",
        "Fri, 2 May 2025 19:00 - 22:00 GMT+1",
        "Paris, France – 2 May 2025 – 4 May 2025",
        "Paris, France – 1 May 2025 – 2 May 2025: cities meet to talk about water supply",
        # Not a date
        "31 April 2025",
        "2025.04.24.25326361",
        # Only a month
        "April 2025",
        "# April 2025",
        "Published In : Apr 2025",
    ],
)
def test_no_date_is_guessed_from_the_text(line: str) -> None:
    assert in_text(f"# A title\n\n{line}\n\nThe council met.") is None


@pytest.mark.parametrize(
    "before",
    [
        "Last updated",
        "Last updated:",
        "Deadline:",
        "This consultation closes at",
        "The offer is open until",
        "From:[Department](https://gov.uk/d)Published17 May 2018Last updated",
    ],
)
def test_a_date_on_the_line_after_what_it_is_for_is_not_the_published_date(
    before: str,
) -> None:
    text = f"# A title\n\n{before}\n\n2 May 2025\n\nThe council met."
    assert in_text(text) != date(2025, 5, 2)


def test_a_published_label_on_the_line_before_belongs_to_the_date() -> None:
    text = "2 April 2025\n\nThis report was\n\nPublished:\n\n2 May 2025"
    assert in_text(text) == date(2025, 5, 2)


def test_a_date_that_says_it_is_the_published_date_beats_one_that_does_not() -> None:
    text = "# A title\n\n22 January 2025\n\nPublished 29 March 2023\n\nThe council met."
    assert in_text(text) == date(2023, 3, 29)


def test_the_first_published_date_is_the_pages_own() -> None:
    text = "Published: May 5, 2025\n\nA story.\n\nPublished: May 1, 2025"
    assert in_text(text) == date(2025, 5, 5)


def test_an_update_on_the_same_line_is_not_the_published_date() -> None:
    line = "Apr 10, 2025, 06:00am EDTUpdated Apr 11, 2025, 03:20pm EDT"
    assert in_text(line) == date(2025, 4, 10)


def test_an_update_that_carries_on_to_the_next_line_is_not_the_published_date() -> None:
    text = "From:[Department](https://gov.uk/d)Published17 May 2018Last updated\n24 April 2025"
    assert in_text(text) == date(2018, 5, 17)


def test_a_published_month_leaves_the_day_to_a_line_that_agrees() -> None:
    assert in_text("Published: May 2025\n\n2 May 2025") == date(2025, 5, 2)
    assert in_text("Published: April 2025\n\n2 May 2025") is None


def test_lines_that_give_different_dates_are_not_chosen_between() -> None:
    """Such as today's date at the top of a page, or a list of other pages."""
    assert in_text("May 06, 2025\n\n# A title\n\nFriday, May 2, 2025") is None


def test_lines_that_give_the_same_date_agree() -> None:
    text = "May 2, 2025\n\nBOSTON, May 2, 2025 -- The company said today."
    assert in_text(text) == date(2025, 5, 2)


def test_a_month_must_agree_with_the_date() -> None:
    assert in_text("May 2, 2025\n\n# May 2025") == date(2025, 5, 2)
    assert in_text("# April 2025\n\nMay 2, 2025") is None


def test_the_future_date_of_an_event_is_not_the_published_date() -> None:
    assert in_text("Thu, 22 May 2025") is None


def test_only_the_top_of_the_text_is_read() -> None:
    paragraph = "The council approved the new budget on Monday.\n\n"
    assert in_text(paragraph * 10 + "2 May 2025") == date(2025, 5, 2)
    assert in_text(paragraph * 100 + "2 May 2025") is None


def test_the_addresses_of_links_do_not_count_towards_the_top() -> None:
    link = f"See [the report](https://example.com/{'a' * 500}) for more.\n\n"
    assert in_text(link * 10 + "2 May 2025") == date(2025, 5, 2)


@pytest.mark.parametrize(
    "line",
    [
        "[" * 100_000,
        "[a](x" * 40_000,
        "A, " * 60_000,
        "A " * 60_000 + "May 2, 2025",
        "By " + "Ann " * 40_000,
        "published " * 20_000,
        "1 " * 100_000,
        "May 2, 2025 " * 15_000,
        " " * 200_000 + "x",
        "May" + " " * 200_000 + "2, 2025",
        "updated" + ":" * 200_000,
        "12:" * 60_000,
        "|" * 200_000,
        "by By " * 30_000,
        "Updated – " * 20_000,
        "[a](b(c)" * 25_000,
        "Last last " * 20_000,
        "\n".join(["2 May 2025 x"] * 15_000),
    ],
    ids=lambda line: f"{line[:12]!r}",
)
def test_hostile_text_takes_no_time(line: str) -> None:
    started = time.perf_counter()
    in_text(line)
    assert time.perf_counter() - started < 1
