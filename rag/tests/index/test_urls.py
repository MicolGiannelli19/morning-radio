import pytest

from rag.index.urls import domain_of, normalise_url, source_id_for


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://WWW.Forbes.COM/sites/a", "https://www.forbes.com/sites/a"),
        ("https://example.com/a/", "https://example.com/a"),
        ("https://example.com/", "https://example.com"),
        ("https://example.com/a#section-2", "https://example.com/a"),
        (
            "https://example.com/a?utm_source=x&id=7&utm_medium=email&fbclid=abc",
            "https://example.com/a?id=7",
        ),
        ("https://example.com/a?gclid=1&mc_cid=2&mc_eid=3", "https://example.com/a"),
        ("HTTPS://example.com/a", "https://example.com/a"),
    ],
)
def test_normalise_url(raw: str, expected: str) -> None:
    assert normalise_url(raw) == expected


def test_path_and_query_keep_their_case() -> None:
    url = "https://example.com/Bills/HB1150.pdf?path=%2FBills%2F2025R"
    assert normalise_url(url) == url


def test_same_page_scraped_two_ways_has_one_identity() -> None:
    assert normalise_url("https://Example.com/story/?utm_campaign=x#top") == (
        normalise_url("https://example.com/story")
    )


def test_a_page_keeps_the_same_id_however_its_url_was_written() -> None:
    first = source_id_for(normalise_url("https://Example.com/story/?utm_source=x"))
    second = source_id_for(normalise_url("https://example.com/story#top"))
    assert first == second


def test_different_pages_get_different_ids() -> None:
    assert source_id_for("https://example.com/a") != source_id_for(
        "https://example.com/b"
    )


@pytest.mark.parametrize("broken", ["http://[bad", "https://exa]mple.com", "", "  "])
def test_text_that_is_not_a_url_has_no_normalised_form(broken: str) -> None:
    assert normalise_url(broken) == ""


@pytest.mark.parametrize(
    ("url", "domain"),
    [
        ("https://www.cms.gov/a", "cms.gov"),
        ("https://NEWS.Example.com:8443/a?b#c", "news.example.com"),
        ("https://example.com./a", "example.com"),
        ("https://bücher.example/a", "xn--bcher-kva.example"),
        (
            "https://evil\u3002com/a",
            "evil.com",
        ),  # A full stop only browsers read as one.
    ],
)
def test_the_domain_is_the_site_the_url_opens(url: str, domain: str) -> None:
    assert domain_of(url) == domain


@pytest.mark.parametrize(
    "url",
    [
        "",
        "/relative",
        "javascript:alert(1)",
        "http://[bad",
        "https:///example.com",
        "https://evil.com\\@good.com/a",  # Browsers open evil.com.
        "https://good.com@evil.com/a",
        "https://%65vil.com/a",
        "https://a b.com/a",
        "https://" + "a." * 200 + "com/",
        "https://" + "a" * 70 + ".com/",
        "https://[::1]/a",
    ],
)
def test_a_url_whose_site_is_not_certain_has_no_domain(url: str) -> None:
    assert domain_of(url) == ""


def test_a_url_that_is_not_valid_unicode_names_no_page() -> None:
    assert normalise_url("https://example.com/\ud800") == ""
