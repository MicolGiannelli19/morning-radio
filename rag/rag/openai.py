"""The OpenAI embedder (decision 22), through LangChain (ADR 0007)."""

from collections.abc import Sequence

import httpx
from langchain_openai import OpenAIEmbeddings
from pydantic import SecretStr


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
        return self._embeddings.embed_documents(list(texts)) if texts else []
