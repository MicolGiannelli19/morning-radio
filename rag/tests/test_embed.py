import math

from rag.embed import Embedder, FakeEmbedder


def test_one_vector_per_text_of_the_model_size() -> None:
    embedder: Embedder = FakeEmbedder(dimensions=8)

    vectors = embedder.embed(["a", "b", "c"])

    assert len(vectors) == 3
    assert all(len(v) == 8 for v in vectors)


def test_the_same_text_always_gets_the_same_vector() -> None:
    assert FakeEmbedder().embed(["hello"]) == FakeEmbedder().embed(["hello"])


def test_different_texts_get_different_vectors() -> None:
    first, second = FakeEmbedder().embed(["hello", "goodbye"])
    assert first != second


def test_vectors_have_unit_length_like_openai_embeddings() -> None:
    [vector] = FakeEmbedder(dimensions=16).embed(["hello"])
    assert math.isclose(math.sqrt(sum(x * x for x in vector)), 1.0)


def test_no_texts_means_no_vectors() -> None:
    assert FakeEmbedder().embed([]) == []


def test_the_embedder_says_how_long_its_vectors_are() -> None:
    embedder: Embedder = FakeEmbedder(dimensions=16)
    [vector] = embedder.embed(["hello"])
    assert embedder.dimensions == len(vector)


def test_the_embedder_names_its_model_for_the_record() -> None:
    assert FakeEmbedder(dimensions=8).model == "fake-embedding-8"
