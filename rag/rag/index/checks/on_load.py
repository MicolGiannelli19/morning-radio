"""Checks on the raw source, before any text is read (decision 26)."""

from typing import Annotated
from urllib.parse import urlsplit

from pydantic import AfterValidator, PositiveInt

from rag.index.checks.base import Check, CheckSettings, registry
from rag.index.checks.url_reputation import ReputationUnavailable
from rag.index.urls import domain_of
from rag.models import CheckResult, Source

SAFE_SCHEMES = frozenset({"http", "https"})


@registry.register
class InvalidInput(Check[CheckSettings]):
    """No URL or no text: there is nothing to index."""

    name = "invalid_input"
    hook = "on_load"
    cost = "free"

    def run(self, source: Source) -> CheckResult:
        if not source.url or not source.raw_text.strip():
            return self.reject()
        return self.passed()


def _as_domain(entry: str) -> str:
    """The spelling `domain_of` gives, so an entry can't silently match nothing."""
    domain = domain_of(f"https://{entry}")
    if not domain or domain != entry.lower().removeprefix("www.").removesuffix("."):
        raise ValueError(f"{entry!r} is not a plain domain, such as example.com")
    return domain


class UnsafeUrlSettings(CheckSettings):
    blocklist: frozenset[Annotated[str, AfterValidator(_as_domain)]]


@registry.register
class UnsafeUrl(Check[UnsafeUrlSettings]):
    """A link users should never be given: not a web link, or a blocklisted site.

    A blocklisted domain covers its subdomains. A URL whose site can't be told
    for certain is unsafe too, because it can't be compared with the blocklist.
    """

    name = "unsafe_url"
    hook = "on_load"
    cost = "free"
    settings_type = UnsafeUrlSettings

    def run(self, source: Source) -> CheckResult:
        domain = domain_of(source.url)
        if urlsplit(source.url).scheme not in SAFE_SCHEMES or not domain:
            return self.reject()
        labels = domain.split(".")
        parents = {".".join(labels[i:]) for i in range(len(labels))}
        if parents & self.settings.blocklist:
            return self.reject()
        return self.passed()


class TooLargeSettings(CheckSettings):
    max_chars: PositiveInt


@registry.register
class TooLarge(Check[TooLargeSettings]):
    """More raw text than a web page has, so nothing later reads or stores it."""

    name = "too_large"
    hook = "on_load"
    cost = "free"
    settings_type = TooLargeSettings

    def run(self, source: Source) -> CheckResult:
        if len(source.raw_text) > self.settings.max_chars:
            return self.reject()
        return self.passed()


@registry.register
class UrlReputationCheck(Check[CheckSettings]):
    """A URL that Google Web Risk lists as dangerous. Same reason as `unsafe_url`."""

    name = "url_reputation"
    hook = "on_load"
    cost = "paid"

    def run(self, source: Source) -> CheckResult:
        reputation = self.services.url_reputation
        if reputation is None:
            return self.skip("not_configured")
        try:
            dangerous = reputation.is_dangerous(source.url)
        except ReputationUnavailable:
            return self.fail("url_reputation_unavailable")
        return self.reject("unsafe_url") if dangerous else self.passed()
