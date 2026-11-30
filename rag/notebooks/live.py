"""The real models, for the notebook cells tagged `live`. Each call is paid for.

The key comes from the repo-root `.env`, as for `brief`. `tests/test_notebooks.py`
leaves `live` cells out, so the tests stay offline and free, and what a `live` cell
shows is saved from the last run with a key.
"""

from brief.cli import no_tracing
from brief.config import settings
from rag.generate.write import OpenAIWriter
from rag.index.enrich import OpenAIEnricher
from rag.openai import OpenAIEmbedder

NO_KEY = (
    "No `OPENAI_API_KEY` in the repo-root `.env`, so this cell calls nothing. "
    "Set it and run the cell again."
)


def enricher() -> OpenAIEnricher | None:
    """The real enricher, or None without a key."""
    no_tracing()
    key = settings.OPENAI_API_KEY
    return OpenAIEnricher(api_key=key) if key else None


def embedder() -> OpenAIEmbedder | None:
    """The real embedder, or None without a key."""
    no_tracing()
    key = settings.OPENAI_API_KEY
    return OpenAIEmbedder(api_key=key) if key else None


def writer() -> OpenAIWriter | None:
    """The real writer, or None without a key."""
    no_tracing()
    key = settings.OPENAI_API_KEY
    return OpenAIWriter(api_key=key) if key else None
