"""Chunk (I4): split cleaned text into chunks that are searched on their own.

The real chunker splits on headings and paragraphs into about 800 tokens with
some overlap and the title at the start of each chunk (decision 14).
"""

from typing import Protocol

MAX_CHUNKS = 15
"""In news what matters is near the top, and the cap bounds the cost of long pages."""


class Chunker(Protocol):
    def chunk(self, text: str) -> list[str]:
        """The chunks of `text`, in order. No text means no chunks."""
        ...


class FixedSizeChunker:
    """Walking-skeleton stand-in: fixed-size character slices, no overlap."""

    def __init__(self, size: int = 3200, max_chunks: int = MAX_CHUNKS) -> None:
        self.size = size
        self.max_chunks = max_chunks

    def chunk(self, text: str) -> list[str]:
        pieces = (
            text[i : i + self.size].strip() for i in range(0, len(text), self.size)
        )
        return [piece for piece in pieces if piece][: self.max_chunks]
