"""Where raw sources come from (I1).

The JSON file is the first `SourceLoader`. The Collect pipeline (the scraper)
becomes another one later, with nothing else in Index changing.
"""

import json
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any, Protocol

from rag.index.models import RawSource


class SourceLoader(Protocol):
    def load(self) -> Iterator[RawSource]:
        """Every raw source of this run, one at a time.

        A run calls `load()` more than once (first to choose one version per URL),
        so every call must yield the same sources. A streaming loader reads from
        a snapshot, such as the day's rows in a staging table, not a live queue.
        """
        ...


class JsonFileLoader:
    """Reads the `{"reference_by_id": {id: {...}}}` format of `sources_06-05-25.json`.

    The format is one JSON object, so the whole file is parsed at once. That is
    fine for files; the Collect pipeline's loader reads rows instead.
    """

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> Iterator[RawSource]:
        data = json.loads(self.path.read_text(encoding="utf-8"))
        for ref_id, item in data["reference_by_id"].items():
            yield _raw_source(ref_id, item)


def _raw_source(ref_id: str, item: Any) -> RawSource:
    """An entry that isn't an object loads as a source with nothing in it."""

    def text(field: str) -> str:
        value = item.get(field) if isinstance(item, dict) else None
        return value if isinstance(value, str) else ""

    return RawSource(
        ref_id=ref_id,
        url=text("url"),
        title=text("title"),
        description=text("description"),
        text=text("text"),
        source_type=text("source_type"),
    )


class InMemoryLoader:
    """Test fake: yields the sources it was given."""

    def __init__(self, sources: Iterable[RawSource]) -> None:
        self._sources = list(sources)

    def load(self) -> Iterator[RawSource]:
        yield from self._sources
