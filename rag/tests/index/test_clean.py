import re
import time

import pytest

from rag.index.clean import (
    Cleaner,
    LineRuleCleaner,
    PassThroughCleaner,
    SiteRules,
    content_hash,
)

URL = "https://example.com/a"
PROSE = "The council approved the new budget on Monday evening."


def clean(text: str, *, url: str = URL) -> str:
    return LineRuleCleaner().clean(text, url=url)


def survives(line: str) -> bool:
    """Whether a line is kept, on its own between two paragraphs."""
    return line.strip() in clean(f"{PROSE}\n\n{line}\n\n{PROSE}").split("\n")


# The contract: every `Cleaner` must pass these.


@pytest.fixture(params=[PassThroughCleaner, LineRuleCleaner])
def cleaner(request: pytest.FixtureRequest) -> Cleaner:
    made: Cleaner = request.param()
    return made


def test_a_cleaner_has_a_version_for_the_record(cleaner: Cleaner) -> None:
    assert cleaner.version


def test_plain_paragraphs_are_kept_as_they_are(cleaner: Cleaner) -> None:
    text = f"# A title\n\n{PROSE}\n\n{PROSE}"
    assert cleaner.clean(text, url=URL) == text


@pytest.mark.parametrize("url", ["", "not a url", "http://[bad"])
def test_a_source_with_no_usable_url_is_still_cleaned(
    cleaner: Cleaner, url: str
) -> None:
    assert cleaner.clean(PROSE, url=url) == PROSE


def test_no_text_stays_no_text(cleaner: Cleaner) -> None:
    assert cleaner.clean("", url=URL) == ""


def test_the_same_text_is_always_cleaned_the_same_way(cleaner: Cleaner) -> None:
    text = f"[Home](https://x.com)\n\n{PROSE}\nMenu"
    assert cleaner.clean(text, url=URL) == cleaner.clean(text, url=URL)


# Links, images and iframes


@pytest.mark.parametrize(
    "line",
    [
        "[Home](https://example.com/)",
        "- [News](https://example.com/news)",
        "1. [The first of many stories](https://example.com/1)",
        "### [Another story](https://example.com/2)",
        "[A](https://x.com/a) | [B](https://x.com/b)",
        '[Titled](https://x.com "A title (with brackets)")',
        "[Brackets](https://x.com/a_(b))",
        r"[Escaped \[R-TN\]](https://x.com)",
        "[![Logo](https://x.com/l.png)](https://x.com)",
        "![A photo of the council](https://x.com/photo.jpg)",
        "- ![](data:image/png;base64,AAAA)",
        "[iframe](https://ads.example.com/frame.html)",
        "[Facebook](javascript:void(0)) [Twitter](javascript:void(0);)",
        "[Write to the whole newsroom](mailto:news@example.com)",
        "* * *",
        "|  |  |",
    ],
)
def test_a_line_of_only_links_or_images_is_dropped(line: str) -> None:
    assert not survives(line)


def test_a_link_split_over_lines_is_one_link() -> None:
    card = "[![](https://x.com/i.png)\\\n\\\n**A long card title on a listing page**\\\n\\\nRead more](https://x.com)"
    assert clean(f"{PROSE}\n\n{card}\n\n{PROSE}") == f"{PROSE}\n\n{PROSE}"


def test_a_bracket_in_one_paragraph_does_not_swallow_the_next() -> None:
    text = f"An open [ bracket is left in this line.\n\n{PROSE} [x](https://x.com)"
    assert clean(text) == text


def test_a_link_never_reaches_over_a_blank_line() -> None:
    text = f"An open [ bracket is left in this line.\n\n{PROSE}](https://x.com)"
    assert clean(text) == text


def test_line_breaks_inside_a_line_become_spaces() -> None:
    assert clean(f"{PROSE}<br>{PROSE}<BR/>{PROSE}") == f"{PROSE} {PROSE} {PROSE}"


def test_the_backslash_of_a_hard_line_break_is_removed() -> None:
    assert clean(f"{PROSE}\\\n{PROSE}\\\\") == f"{PROSE}\n{PROSE}"


def test_links_inside_a_sentence_are_kept() -> None:
    line = "The [report](https://example.com/r) was published by the council."
    assert survives(line)


def test_images_and_iframes_inside_a_line_are_removed_and_the_text_stays() -> None:
    line = f"[iframe](about:blank){PROSE}![](https://x.com/i.png)"
    assert clean(line) == PROSE


def test_the_word_timeframe_is_not_an_iframe() -> None:
    assert survives("The timeframe for the new rules has not been decided yet.")


@pytest.mark.parametrize(
    ("text", "left"),
    [
        (
            "Read [the notes](javascript:alert(1)) of the meeting.",
            "Read the notes of the meeting.",
        ),
        (
            "Write to [the office](mailto:a@example.com) before Friday.",
            "Write to the office before Friday.",
        ),
        (
            "See [the annex](/annex) for the complete list of rules.",
            "See the annex for the complete list of rules.",
        ),
        (
            "Read [the notes](HTTPS://example.com/n) of the meeting.",
            "Read [the notes](HTTPS://example.com/n) of the meeting.",
        ),
        (
            "Read the notes <javascript:alert(1)> of the meeting.",
            "Read the notes  of the meeting.",
        ),
    ],
)
def test_only_web_links_stay_links(text: str, left: str) -> None:
    assert clean(text) == left


@pytest.mark.parametrize(
    "link",
    [
        "[x](javascript:alert(1))",
        "[x]( javascript:alert(1))",
        "[x](<javascript:alert(1)>)",
        "[x](JaVaScRiPt:alert(1))",
        "[x](&#106;avascript:alert(1))",
        "[x](java\tscript:alert(1))",
        "[x](java\x01script:alert(1))",
        "[x](data:text/html,<b>)",
        "[a [b] c](javascript:alert(1))",
        "\\\\[x](javascript:alert(1))",
        "[x](javascript:((unbalanced)",
        "[x](\njavascript:alert(1))",
        "![x](javascript:alert(1))",
    ],
)
def test_no_way_of_writing_an_unsafe_link_leaves_a_link(link: str) -> None:
    text = clean(f"{PROSE} {link} {PROSE}")
    assert not re.search(r"\]\((?!<?https?://)", text, re.I)


@pytest.mark.parametrize(
    "definition",
    ["[x]: javascript:alert(1)", "[x]: <javascript:alert(1)>", "[x]:data:text/html,b"],
)
def test_an_unsafe_link_definition_is_dropped(definition: str) -> None:
    text = clean(f"{PROSE} See [the notes][x].\n\n{definition}")
    assert text == f"{PROSE} See [the notes][x]."


def test_a_footnote_is_not_a_link_definition() -> None:
    assert survives("[1]: The council has eleven members in total.")


# Cookie and newsletter text


@pytest.mark.parametrize(
    "line",
    [
        "We use cookies to give you the best experience.",
        "This site uses cookies. Visit our [cookies policy page](https://x.com).",
        "We’d like to set additional cookies to understand how you use GOV.UK.",
        "Accept additional cookiesReject additional cookies",
        "By continuing to browse the site you agree to our use of cookies.",
        "## Cookies on GOV.UK",
        "#### Strictly Necessary Cookies",
        "Performance cookies are used to understand how visitors use the site.",
        "| _ga | 2 years | This cookie is set by Google Analytics. |",
        "Subscribe to our newsletter",
        "**Sign up** for our weekly e-mail alerts and never miss a story.",
        "Our best stories, delivered straight to your inbox.",
        "### Newsletters",
        # Banners whose sentence is short and says nothing to the reader.
        "We use cookies.",
        "We use cookies to improve this site.",
        # From the sample: the reader agrees in the continuous tense.
        "By continuing to browse the site you are agreeing to our use of cookies.",
    ],
)
def test_cookie_and_newsletter_text_is_dropped(line: str) -> None:
    assert not survives(line)


@pytest.mark.parametrize(
    "line",
    [
        "Tracking cookies are used by most news sites, the regulator found.",
        "Third-party cookies are being phased out, and advertisers are worried.",
        "The EU wants websites to let people reject all cookies with one click.",
        "Google's assistant can now summarise the emails in your inbox.",
        "The publisher's newsletter has two million subscribers.",
        "Schools can sign up to the charter until the end of the year.",
        # A banner's own words, in a sentence that reports on them (MIC-48).
        "By using cookies, advertisers can track users across sites, the regulator said.",
        "By continuing to collect cookies without consent, Google broke the law, the court ruled.",
        "Marketing cookies are being phased out by Chrome next year, Google confirmed.",
        "These cookies are the target of the EU's new ePrivacy regulation.",
        "Accept all cookies buttons must now sit next to a reject button, the EDPB said.",
        "We use cookies, Meta admitted in a filing, to profile teenagers.",
        "The cookie is set by the ad server and used to track you across the web.",
        "Register to vote by Friday, election officials urged, as e-mails reminded residents.",
        "Sign up rates for the bank's new email alerts doubled after the outage.",
        "Subscribe to our newsletter campaigns grew 40% at the Guardian last year, it reported.",
        "The scam emails were delivered straight to your inbox by a botnet, police said.",
        # "our" and "us" are the site's own words, but news uses them too.
        "We use cookies to track our readers, the paper's editor admitted in court.",
        "This site uses cookies lawfully, the court told us in its ruling today.",
    ],
)
def test_news_about_cookies_and_newsletters_is_kept(line: str) -> None:
    assert survives(line)


def test_a_long_paragraph_is_never_cookie_text() -> None:
    assert survives(f"“We use cookies,” the site told the court. {PROSE * 12}")


# Short lines


@pytest.mark.parametrize("line", ["Menu", "Share", "3 min read", "- Print", "12"])
def test_a_short_line_on_its_own_is_dropped(line: str) -> None:
    assert not survives(line)


@pytest.mark.parametrize(
    "line",
    [
        "May 5, 2025",
        "5 May 2025",
        "5. Mai 2025",
        "2025-05-05",
        "05.05.2025",
        "Apr 2025",
    ],
)
def test_a_short_line_with_a_date_is_kept_for_dating(line: str) -> None:
    assert survives(line)


@pytest.mark.parametrize("line", ["# Budget", "## Why", "| A | 1 |", "| --- | --- |"])
def test_short_headings_and_table_rows_are_kept(line: str) -> None:
    assert survives(line)


def test_a_short_line_in_chinese_or_japanese_can_be_a_sentence() -> None:
    assert survives("市议会批准了新的预算。")


def test_the_last_word_of_wrapped_text_is_kept() -> None:
    text = "A study of inequality in the use of health care during\ndisruptions"
    assert clean(text) == text


def test_the_last_words_after_a_wrapped_line_with_a_date_are_kept() -> None:
    text = "The council said on 5 May 2025 that it would publish\nthe report."
    assert clean(text) == text


def test_the_first_words_of_wrapped_text_are_kept() -> None:
    text = "In its view,\nthe budget is enough for another year of work."
    assert clean(text) == text


def test_a_short_line_after_a_finished_sentence_is_not_wrapped_text() -> None:
    assert clean(f"{PROSE}\nShare") == PROSE


def test_a_short_line_after_a_blank_line_is_not_wrapped_text() -> None:
    assert clean("A heading with no full stop at the end\n\nShare") == (
        "A heading with no full stop at the end"
    )


def test_short_lines_do_not_keep_each_other() -> None:
    assert clean("Home\nNews\nSport\nWeather") == ""


def test_a_short_item_is_kept_next_to_a_longer_one_in_a_list() -> None:
    text = "- Lower costs\n- Shorter waiting times in every hospital\n\n- Fewer errors"
    assert clean(text) == text


def test_a_list_of_only_short_items_is_a_menu() -> None:
    assert clean(f"{PROSE}\n\n- Home\n- News\n- Sport") == PROSE


@pytest.mark.parametrize(
    "line", ["He resigned.", "She won!", "Why now?", "市议会批准。"]
)
def test_a_short_line_that_ends_a_sentence_is_text(line: str) -> None:
    assert survives(line)


@pytest.mark.parametrize("line", ["Follow us:", "More;", "Jane Doe", "LONDON"])
def test_a_short_line_that_does_not_end_a_sentence_is_still_dropped(line: str) -> None:
    assert not survives(line)


def test_a_list_of_only_short_items_after_a_colon_is_not_a_menu() -> None:
    text = "The council agreed three things:\n\n- Lower costs\n- More staff\n- Fewer errors"
    assert clean(text) == text


@pytest.mark.parametrize(
    "header",
    ["Manage your cookie settings:", "Menu:"],  # Dropped as clutter, and as short.
)
def test_a_dropped_line_cannot_promise_a_list(header: str) -> None:
    assert clean(f"{PROSE}\n\n{header}\n- Home\n- News") == PROSE


def test_a_colon_promises_only_the_list_that_follows_it() -> None:
    text = f"The council agreed on this:\n\n- Lower costs\n\n{PROSE}\n\n- Home\n- News"
    assert clean(text) == f"The council agreed on this:\n\n- Lower costs\n\n{PROSE}"


# Garbled text


def test_a_garbled_line_is_dropped_and_the_lines_around_it_stay() -> None:
    text = f"{PROSE}\nH\x8c¹¬i\x85g Ma ̈ze ́ i\x85 B¹}}ga ̈ia\n{PROSE}"
    assert clean(text) == f"{PROSE}\n\n{PROSE}"


def test_a_stray_control_character_does_not_cost_the_paragraph() -> None:
    assert clean(f"{PROSE} It wasn\x01t close. {PROSE}") == (
        f"{PROSE} It wasnt close. {PROSE}"
    )


@pytest.mark.parametrize(
    ("text", "mended"),
    [
        # 31 characters: short enough that one stray would have made it garbled.
        ("He said it wasn\x92t close at all.", "He said it wasn’t close at all."),
        (
            "From 2020\x962025 the council spent more.",
            "From 2020–2025 the council spent more.",
        ),
        (
            "\x93We were wrong,\x94 the leader said.",
            "“We were wrong,” the leader said.",
        ),
        ("A dash\x97and another\x96in one line.", "A dash—and another–in one line."),
    ],
)
def test_a_quote_or_dash_written_in_windows_1252_is_read_as_one(
    text: str, mended: str
) -> None:
    assert clean(text) == mended


# The least garbled line of the sample's brochure: 40 characters, one of them a
# control character. … Œ ƒ are what the garbling is made of, not stray quotes.
LEAST_GARBLED = "Me ̈eÛÛa ́e: i} §¹a ̈ ́ie ̈e ¬\x83a ̈ ́che"


def test_the_rest_of_the_windows_1252_range_still_marks_a_line_as_garbled() -> None:
    assert clean("\n".join([PROSE, LEAST_GARBLED, PROSE])) == f"{PROSE}\n\n{PROSE}"


@pytest.mark.parametrize("end", ["\r\n", "\r", "\f"])
def test_other_line_endings_and_page_breaks_end_a_line(end: str) -> None:
    assert clean(f"{PROSE}{end}{PROSE}") == f"{PROSE}\n{PROSE}"


def test_at_most_one_blank_line_is_left_between_paragraphs() -> None:
    assert clean(f"\n\n{PROSE}\n\n\nMenu\n\n\n{PROSE}\n\n") == f"{PROSE}\n\n{PROSE}"


# Rules for one site


def without_ads(text: str) -> str:
    return text.replace("ADVERT: buy this excellent product today.", "")


AD = f"{PROSE}\n\nADVERT: buy this excellent product today."


@pytest.mark.parametrize(
    ("url", "applies"),
    [
        ("https://example.com/a", True),
        ("https://www.news.example.com/a", True),
        ("https://notexample.com/a", False),
        ("https://other.org/a", False),
    ],
)
def test_the_rules_of_a_site_cover_it_and_its_subdomains(
    url: str, applies: bool
) -> None:
    cleaner = LineRuleCleaner({"example.com": SiteRules("1", without_ads)})
    assert cleaner.clean(AD, url=url) == (PROSE if applies else AD)


def test_the_most_specific_site_wins() -> None:
    cleaner = LineRuleCleaner(
        {
            "example.com": SiteRules("1", lambda _: "The rules of the whole site."),
            "news.example.com": SiteRules("1", without_ads),
        }
    )
    assert cleaner.clean(AD, url="https://news.example.com/a") == PROSE


def test_a_change_to_the_rules_of_a_site_changes_the_version() -> None:
    versions = {
        LineRuleCleaner().version,
        LineRuleCleaner({"example.com": SiteRules("1", without_ads)}).version,
        LineRuleCleaner({"example.com": SiteRules("2", without_ads)}).version,
    }
    assert len(versions) == 3


# Pages are untrusted, so no page may take long to clean.


@pytest.mark.parametrize(
    "unit",
    [
        "[",
        "](",
        "[\\",
        "![\\",
        "[a](",
        '[a](b "',
        "[a\n",
        "[\\\n",
        "<a:",
        "* ",
        "- a\n\n",
        "a:\n- b\n",  # A colon leading into a list of short items.
        # Lines just under CLUTTER_LINE, the widest the cookie and form patterns
        # are ever searched on, where their two bounded spans multiply.
        "subscribe to our " * 35 + "\n",
        "we use cookies " * 39 + "\n",
        "by using cookies you " * 28 + "\n",
        "we use cookies\n",  # The patterns that need a second condition.
        "by using cookies you agree\n",
        "subscribe to our newsletter\n",
        "a.\n",  # Short lines that end a sentence.
        "\x92",  # Quotes written in Windows-1252.
    ],
)
def test_cleaning_time_does_not_explode_on_hostile_text(unit: str) -> None:
    started = time.perf_counter()
    clean(unit * (300_000 // len(unit)))
    assert time.perf_counter() - started < 5


# The content hash


def test_the_same_cleaned_text_always_has_the_same_hash() -> None:
    assert content_hash("The article body.") == content_hash("The article body.")


def test_a_changed_text_has_a_different_hash() -> None:
    assert content_hash("The article body.") != content_hash("The article body!")


def test_a_change_of_clutter_does_not_change_the_hash() -> None:
    menu = "[Home](https://x.com)\n\nWe use cookies to improve this site.\n\nShare"
    assert content_hash(clean(f"{menu}\n\n{PROSE}")) == content_hash(clean(PROSE))
