"""Clean (I2): strip page clutter so mostly the article body is left.

The content hash is taken from the cleaned text, so a change of cleaner can
change hashes. That is why every record keeps the `version` that cleaned it.
"""

import hashlib
from typing import Protocol


class Cleaner(Protocol):
    version: str

    def clean(self, text: str) -> str: ...


class PassThroughCleaner:
    """Walking-skeleton stand-in: returns the text unchanged."""

    version = "passthrough-0"

    def clean(self, text: str) -> str:
        return text


def content_hash(cleaned_text: str) -> str:
    """How a change is detected: a hash of the cleaned text, so clutter-only changes don't count."""
    return hashlib.sha256(cleaned_text.encode()).hexdigest()
