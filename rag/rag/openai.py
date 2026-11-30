"""The OpenAI embedder (decision 22), through LangChain (ADR 0007).

Also how every OpenAI component reports a refused key: it stops the run (I9).
"""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager

import httpx
import openai
from langchain_openai import OpenAIEmbeddings
from pydantic import SecretStr

from rag.failures import RunFatal


@contextmanager
def refused_key_stops_the_run() -> Iterator[None]:
    """A key OpenAI refuses fails every call the same way, so it is `RunFatal`.

    Every other error is left to fail the one source it happened on.
    """
    try:
        yield
    except (openai.AuthenticationError, openai.PermissionDeniedError) as error:
        # Not chained: OpenAI's message quotes part of the key.
        raise RunFatal(f"OpenAI refused the API key ({type(error).__name__})") from None


class OpenAIEmbedder:
    def __init__(
        self,
        *,
        api_key: SecretStr,
        model: str = "text-embedding-3-small",
        dimensions: int = 1536,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.model = model
        self.dimensions = dimensions
        self._embeddings = OpenAIEmbeddings(
            model=model,
            dimensions=dimensions,
            api_key=api_key,
            # The length check splits long texts with a tokeniser it downloads.
            # Chunks are far below the model's limit.
            check_embedding_ctx_length=False,
            http_client=http_client,
        )

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        with refused_key_stops_the_run():
            return self._embeddings.embed_documents(list(texts))
