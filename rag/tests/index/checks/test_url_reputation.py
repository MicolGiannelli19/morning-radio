"""Contract tests: every `UrlReputationService` must pass these.

Add a real implementation to the fixture params and it runs the same tests.
"""

from collections.abc import Callable

import pytest

from rag.index.checks.url_reputation import (
    FakeUrlReputationService,
    ReputationUnavailable,
    UrlReputationService,
)

DANGEROUS = "https://malware.example.com/a"

Factory = Callable[..., UrlReputationService]


@pytest.fixture(params=[FakeUrlReputationService])
def factory(request: pytest.FixtureRequest) -> Factory:
    made: Factory = request.param
    return made


def test_a_listed_url_is_dangerous(factory: Factory) -> None:
    assert factory([DANGEROUS]).is_dangerous(DANGEROUS)


def test_a_url_that_is_not_listed_is_not_dangerous(factory: Factory) -> None:
    assert not factory([DANGEROUS]).is_dangerous("https://example.com/a")


def test_a_service_that_cannot_answer_says_so(factory: Factory) -> None:
    with pytest.raises(ReputationUnavailable):
        factory([DANGEROUS], unavailable=True).is_dangerous(DANGEROUS)
