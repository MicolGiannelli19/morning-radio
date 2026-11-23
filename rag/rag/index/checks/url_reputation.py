"""Whether a URL is known to be dangerous (decision 26).

Google Web Risk will be the real implementation. It needs a paid key, so until
one is set up the check that uses this records itself as skipped. Before a real
client is added, the check must move after the unchanged-page skip or cache its
answers, or every unchanged page is paid for in every run.
"""

from collections.abc import Iterable
from typing import Protocol


class ReputationUnavailable(Exception):
    """The service couldn't answer now: a timeout, rate limit or server error."""


class UrlReputationService(Protocol):
    def is_dangerous(self, url: str) -> bool:
        """Whether the service lists this URL as dangerous.

        Raises `ReputationUnavailable` if it can't say, and never guesses.
        """
        ...


class FakeUrlReputationService:
    """Offline fake: the URLs it was given are dangerous, and no others."""

    def __init__(
        self, dangerous: Iterable[str] = (), *, unavailable: bool = False
    ) -> None:
        self._dangerous = frozenset(dangerous)
        self._unavailable = unavailable

    def is_dangerous(self, url: str) -> bool:
        if self._unavailable:
            raise ReputationUnavailable("the fake was told to be unavailable")
        return url in self._dangerous
