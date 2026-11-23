"""The fixture sources: one per thing a source can be, and what should become of it.

They are in `fixtures/index/cases.json`. An `excerpt` is a few real lines of the
sample, as they were scraped, and the rest is made up. `text` is a list of lines,
repeated `repeat` times. `expected` holds:

- `status`, `published_at` and `date_method` once the whole pipeline is built
- `must_survive`: text the cleaner must keep, however it is wrapped
- `clutter`: whole lines it must drop
- `pending`: the ticket that decides the `status` or the `date`, until it is built
"""

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from rag.index.models import RawSource
from rag.models import DateMethod

FILE = Path(__file__).parents[1] / "fixtures" / "index" / "cases.json"
AS_OF = date(2025, 5, 6)
BLOCKLIST = ("blocklisted.example",)
"""What tests that run the checks on the cases must blocklist."""


@dataclass(frozen=True, slots=True)
class Case:
    name: str
    source: RawSource
    status: str | None
    published_at: date | None
    date_method: DateMethod | None
    must_survive: tuple[str, ...]
    clutter: tuple[str, ...]
    pending: dict[str, str] = field(default_factory=dict)


def _case(name: str, item: dict[str, Any]) -> Case:
    expected = item["expected"]
    published = expected["published_at"]
    return Case(
        name=name,
        source=RawSource(
            ref_id=name,
            url=item["url"],
            title=item["title"],
            description=item["description"],
            text="\n".join(item["text"] * item.get("repeat", 1)),
            source_type="web_results",
        ),
        status=expected["status"],
        published_at=date.fromisoformat(published) if published else None,
        date_method=expected["date_method"],
        must_survive=tuple(expected["must_survive"]),
        clutter=tuple(expected["clutter"]),
        pending=expected.get("pending", {}),
    )


CASES = {
    name: _case(name, item)
    for name, item in json.loads(FILE.read_text(encoding="utf-8")).items()
}
