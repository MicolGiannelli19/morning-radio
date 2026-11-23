"""Embed (I4): turn texts into vectors.

Index embeds chunks and Generate embeds its queries, and both must use the same
model, so the embedder is shared. The real one calls `text-embedding-3-small`
at 1,536 dimensions (decision 22). Every vector records which model made it.
"""

import hashlib
import math
from collections.abc import Sequence
from typing import Protocol


class Embedder(Protocol):
    model: str

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """One vector per text, in the same order.

        Raises `StageFailure` (`failures.py`) if it can't: the source is tried
        again in a later run.
        """
        ...


class FakeEmbedder:
    """Offline stand-in: a unit vector derived from a hash of the text.

    The same text always gets the same vector, so runs are repeatable, but the
    vectors carry no meaning: similar texts are not close.
    """

    def __init__(self, dimensions: int = 8) -> None:
        self.dimensions = dimensions
        self.model = f"fake-embedding-{dimensions}"

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def _vector(self, text: str) -> list[float]:
        digest = hashlib.shake_256(text.encode()).digest(self.dimensions)
        raw = [byte / 127.5 - 1.0 for byte in digest]
        norm = math.sqrt(sum(x * x for x in raw)) or 1.0
        return [x / norm for x in raw]
