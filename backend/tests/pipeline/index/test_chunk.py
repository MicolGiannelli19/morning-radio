from pipeline.index.chunk import Chunker, FixedSizeChunker


def test_text_is_cut_into_pieces_of_the_given_size() -> None:
    chunker: Chunker = FixedSizeChunker(size=4, max_chunks=15)
    assert chunker.chunk("abcdefghij") == ["abcd", "efgh", "ij"]


def test_short_text_is_one_chunk() -> None:
    assert FixedSizeChunker(size=100, max_chunks=15).chunk("short") == ["short"]


def test_no_text_means_no_chunks() -> None:
    assert FixedSizeChunker(size=4, max_chunks=15).chunk("   ") == []


def test_long_text_stops_at_the_chunk_cap() -> None:
    assert FixedSizeChunker(size=1, max_chunks=3).chunk("abcdef") == ["a", "b", "c"]


def test_whitespace_only_pieces_are_dropped() -> None:
    assert FixedSizeChunker(size=3, max_chunks=15).chunk("abc   def") == ["abc", "def"]
