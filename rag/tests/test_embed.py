"""Contract tests: every `Embedder` must pass these. Add a new one to the fixture's params.

The OpenAI one talks to a made-up server, which answers as the fake would.
"""

import json
import math
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from notebooks.generate.scenarios import WordCountEmbedder
from rag.embed import Embedder, FakeEmbedder
from rag.failures import RunFatal
from rag.openai import OpenAIEmbedder


class EmbeddingServer:
    def __init__(self) -> None:
        self.asked: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.asked.append(body)
        vectors = FakeEmbedder(body["dimensions"]).embed(body["input"])
        data = [
            {"object": "embedding", "index": index, "embedding": vector}
            for index, vector in enumerate(vectors)
        ]
        return httpx.Response(
            200,
            json={
                "object": "list",
                "data": data,
                "model": body["model"],
                "usage": {"prompt_tokens": 1, "total_tokens": 1},
            },
        )


@pytest.fixture
def server() -> EmbeddingServer:
    return EmbeddingServer()


@pytest.fixture(params=["fake", "openai", "word-counts"])
def embedder(request: pytest.FixtureRequest, server: EmbeddingServer) -> Embedder:
    if request.param == "fake":
        return FakeEmbedder(dimensions=16)
    if request.param == "word-counts":
        return WordCountEmbedder()  # The Generate notebooks' made-up embedder.
    return openai_embedder(server)


def openai_embedder(server: EmbeddingServer) -> OpenAIEmbedder:
    return OpenAIEmbedder(
        api_key=SecretStr("made-up-key"),
        http_client=httpx.Client(transport=httpx.MockTransport(server)),
    )


def test_one_vector_per_text_of_the_model_size(embedder: Embedder) -> None:
    vectors = embedder.embed(["a", "b", "c"])

    assert len(vectors) == 3
    assert all(len(v) == embedder.dimensions for v in vectors)


def test_the_same_text_always_gets_the_same_vector(embedder: Embedder) -> None:
    [alone] = embedder.embed(["hello"])
    [_, among_others] = embedder.embed(["goodbye", "hello"])
    assert alone == pytest.approx(among_others)


def test_different_texts_get_different_vectors(embedder: Embedder) -> None:
    first, second = embedder.embed(["hello", "goodbye"])
    assert first != second


def test_vectors_have_unit_length_like_openai_embeddings(embedder: Embedder) -> None:
    [vector] = embedder.embed(["hello"])
    assert math.isclose(math.sqrt(sum(x * x for x in vector)), 1.0, rel_tol=1e-6)


def test_no_texts_means_no_vectors(embedder: Embedder) -> None:
    assert embedder.embed([]) == []


def test_the_embedder_names_its_model_for_the_record() -> None:
    assert FakeEmbedder(dimensions=8).model == "fake-embedding-8"


def test_openai_is_sent_the_texts_the_model_and_the_dimensions(
    server: EmbeddingServer,
) -> None:
    openai_embedder(server).embed(["a", "b"])

    [asked] = server.asked
    assert asked["input"] == ["a", "b"]
    assert asked["model"] == "text-embedding-3-small"
    assert asked["dimensions"] == 1536


@pytest.mark.parametrize("status", [401, 403])
def test_a_key_openai_refuses_stops_the_run_without_quoting_it(status: int) -> None:
    def refuses(_: httpx.Request) -> httpx.Response:
        error = {"message": "Incorrect API key provided: made-up-key", "type": "x"}
        return httpx.Response(status, json={"error": error})

    embedder = OpenAIEmbedder(
        api_key=SecretStr("made-up-key"),
        http_client=httpx.Client(transport=httpx.MockTransport(refuses)),
    )

    with pytest.raises(RunFatal) as raised:
        embedder.embed(["A chunk."])

    assert "made-up-key" not in str(raised.value)
    assert raised.value.__cause__ is None and raised.value.__suppress_context__


def test_any_other_error_from_openai_is_left_to_fail_one_source() -> None:
    def broken(_: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "bad", "type": "x"}})

    embedder = OpenAIEmbedder(
        api_key=SecretStr("made-up-key"),
        http_client=httpx.Client(transport=httpx.MockTransport(broken)),
    )

    with pytest.raises(Exception) as raised:
        embedder.embed(["A chunk."])

    assert not isinstance(raised.value, RunFatal)
