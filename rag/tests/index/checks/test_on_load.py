"""Each `on_load` check on its own."""

from typing import Any

import pytest
from pydantic import ValidationError

from rag.index.checks import Check, CheckServices, CheckSettings
from rag.index.checks.on_load import (
    InvalidInput,
    TooLarge,
    TooLargeSettings,
    UnsafeUrl,
    UnsafeUrlSettings,
    UrlReputation,
)
from rag.index.checks.url_reputation import (
    FakeUrlReputationService,
    UrlReputationService,
)
from rag.index.urls import normalise_url
from rag.models import CheckResult, Source

NO_SERVICES = CheckServices()
ON = CheckSettings(enabled=True)


def source(url: str = "https://example.com/a", text: str = "Some text.") -> Source:
    return Source(
        id="s1", url=normalise_url(url), title="T", description="", raw_text=text
    )


def unsafe_url(*blocklist: str) -> UnsafeUrl:
    settings = UnsafeUrlSettings.model_validate(
        {"enabled": True, "blocklist": list(blocklist)}
    )
    return UnsafeUrl(settings, NO_SERVICES)


def reputation(service: UrlReputationService | None) -> UrlReputation:
    return UrlReputation(ON, CheckServices(url_reputation=service))


@pytest.mark.parametrize(
    "check",
    [
        InvalidInput(ON, NO_SERVICES),
        unsafe_url("evil.com"),
        TooLarge(TooLargeSettings(enabled=True, max_chars=100), NO_SERVICES),
        reputation(FakeUrlReputationService()),
    ],
    ids=lambda check: check.name,
)
def test_a_normal_source_passes(check: Check[Any]) -> None:
    assert check.hook == "on_load"
    assert check.run(source()) == CheckResult(check.name, "pass")


@pytest.mark.parametrize(
    "bad",
    [source(url=""), source(url="http://[bad"), source(text=""), source(text=" \n\t")],
    ids=["no url", "malformed url", "no text", "blank text"],
)
def test_a_source_with_no_url_or_no_text_is_invalid(bad: Source) -> None:
    result = InvalidInput(ON, NO_SERVICES).run(bad)
    assert result == CheckResult("invalid_input", "reject", "invalid_input")


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "JavaScript:alert(1)",
        "data:text/html,hi",
        "file:///etc/passwd",
        "ftp://example.com/a",
        "example.com/a",
        "//example.com/a",
        "https://evil.com\\@good.com/a",
        "https://good.com@evil.com/a",
    ],
)
def test_a_link_that_is_not_plainly_a_web_page_is_unsafe(url: str) -> None:
    result = unsafe_url().run(source(url))
    assert result == CheckResult("unsafe_url", "reject", "unsafe_url")


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.com/a",
        "http://EVIL.com",
        "https://www.evil.com/a",
        "https://news.evil.com:8443/a",
        "https://evil.com./a",
        "https://evil。com/a",
    ],
)
def test_a_blocklisted_domain_and_its_subdomains_are_unsafe(url: str) -> None:
    result = unsafe_url("evil.com").run(source(url))
    assert result == CheckResult("unsafe_url", "reject", "unsafe_url")


@pytest.mark.parametrize(
    "url", ["https://notevil.com", "https://evil.com.example.org", "https://evil.co"]
)
def test_a_domain_that_only_looks_like_a_blocklisted_one_is_safe(url: str) -> None:
    assert unsafe_url("evil.com").run(source(url)).verdict == "pass"


@pytest.mark.parametrize("entry", ["WWW.Evil.com", "evil.com.", "Evil.COM"])
def test_a_blocklist_entry_matches_however_it_is_written(entry: str) -> None:
    assert unsafe_url(entry).run(source("https://evil.com/a")).verdict == "reject"


@pytest.mark.parametrize("entry", ["https://evil.com", "evil.com/a", "*.evil.com", ""])
def test_a_blocklist_entry_that_could_never_match_is_an_error(entry: str) -> None:
    with pytest.raises(ValidationError):
        unsafe_url(entry)


def test_text_over_the_limit_is_too_large_and_text_at_it_is_not() -> None:
    check = TooLarge(TooLargeSettings(enabled=True, max_chars=10), NO_SERVICES)
    assert check.run(source(text="x" * 10)).verdict == "pass"
    assert check.run(source(text="x" * 11)) == CheckResult(
        "too_large", "reject", "too_large"
    )


def test_a_url_with_a_bad_reputation_is_rejected_as_unsafe() -> None:
    check = reputation(FakeUrlReputationService(["https://example.com/a"]))
    assert check.run(source()) == CheckResult("url_reputation", "reject", "unsafe_url")


def test_without_a_reputation_service_the_check_records_itself_as_skipped() -> None:
    assert reputation(None).run(source()) == CheckResult(
        "url_reputation", "skip", "not_configured"
    )


def test_an_unavailable_reputation_service_is_a_temporary_failure() -> None:
    check = reputation(FakeUrlReputationService(unavailable=True))
    assert check.run(source()) == CheckResult(
        "url_reputation", "fail", "url_reputation_unavailable"
    )
