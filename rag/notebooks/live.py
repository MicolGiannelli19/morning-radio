"""The real models, for the notebook cells tagged `live`. Each call is paid for.

`brief` picks them (`brief/cli.py`), with the key from the repo-root `.env`.
`tests/test_notebooks.py` leaves `live` cells out, so the tests stay offline and
free, and what a `live` cell shows is saved from the last run with a key.
"""

from brief.cli import no_tracing, pick_embedder, pick_enricher, pick_writer
from brief.config import settings
from rag.embed import Embedder
from rag.generate.write import Writer
from rag.index.enrich import Enricher

NO_KEY = (
    "No `OPENAI_API_KEY` in the repo-root `.env`, so this cell calls nothing. "
    "Set it and run the cell again."
)


def _with_key() -> bool:
    """Whether `brief` would pick the real models. LangSmith tracing stays off."""
    no_tracing()
    return settings.OPENAI_API_KEY is not None


def enricher() -> Enricher | None:
    """The real enricher, or None without a key."""
    return pick_enricher() if _with_key() else None


def embedder() -> Embedder | None:
    """The real embedder, or None without a key."""
    return pick_embedder() if _with_key() else None


def writer() -> Writer | None:
    """The real writer, or None without a key."""
    return pick_writer() if _with_key() else None
