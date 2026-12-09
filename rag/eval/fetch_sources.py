"""One-off: fetch the text of the eval set's Wikipedia sources (MIC-75).

    uv run python -m eval.fetch_sources

Reads `sets/source-candidates.json`, fetches each article once as plain text, and
writes `sets/sources.json` in the format `JsonFileLoader` reads, so the current
Index pipeline loads it unchanged. It saves as it goes, so a stopped run can be
started again and fetches only what is left. Each source keeps the revision it was fetched
at and its licence.

This is sample data for the eval, not a source connector. Wikipedia-specific code
belongs in its connector, so this is thrown away once Epic 2 builds one: the one
exception to that rule (R9 in the design review, and `docs/rag/rag.md`).
"""

import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from eval.interests import CANDIDATES_PATH
from eval.sets import SETS_DIR

SOURCES_PATH = SETS_DIR / "sources.json"
API = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "morning-radio-eval/0.1 (one-off fetch of sample eval data)"
LICENCE = "CC BY-SA 4.0"

TRAILING_SECTIONS = {
    "References",
    "See also",
    "External links",
    "Notes",
    "Further reading",
    "Bibliography",
    "Sources",
    "Citations",
    "Footnotes",
    "Notes and references",
    "Explanatory notes",
    "Works cited",
}
"""Top-level sections that only point elsewhere. The article stops at the first one."""

HEADING = re.compile(r"^(=+)\s*(.*?)\s*\1$")

type GetJson = Callable[[Mapping[str, str]], Any]
type Sleep = Callable[[float], None]

PAUSE = 1.0
"""Seconds between articles when run for real, to stay under Wikipedia's rate limit."""


class RateLimited(Exception):
    """Wikipedia said too many requests, and how long to wait before the next one."""

    def __init__(self, retry_after: float) -> None:
        super().__init__(f"rate limited, retry after {retry_after}s")
        self.retry_after = retry_after


@dataclass(frozen=True, slots=True)
class FetchedSource:
    """One Wikipedia article as fetched, before it is written out as a source."""

    title: str
    url: str
    revision_id: int
    text: str
    disambiguation: bool = False
    """A "may refer to" page that lists other articles, not an article itself."""


def source_titles(candidates: Mapping[str, Iterable[Mapping[str, Any]]]) -> list[str]:
    """Every article the cases name, once each, in the order first named."""
    return list(dict.fromkeys(c["title"] for cs in candidates.values() for c in cs))


def strip_trailing_sections(text: str) -> str:
    """The article body: trailing clutter sections dropped, headings kept as plain lines."""
    lines: list[str] = []
    for line in text.splitlines():
        heading = HEADING.match(line.strip())
        if heading is None:
            lines.append(line)
        elif len(heading.group(1)) == 2 and heading.group(2) in TRAILING_SECTIONS:
            break
        else:
            lines.append(heading.group(2))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def fetch_source(title: str, get_json: GetJson) -> FetchedSource | None:
    """The article's plain text at its current revision, or None if it doesn't exist.
    A disambiguation page comes back marked, so the run can report it."""
    response = get_json(
        {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            "prop": "extracts|revisions|info|pageprops",
            "explaintext": "1",
            "exsectionformat": "wiki",
            "rvprop": "ids",
            "inprop": "url",
            "ppprop": "disambiguation",
            "titles": title,
        }
    )
    page = response["query"]["pages"][0]
    if page.get("missing") or "extract" not in page:
        return None
    return FetchedSource(
        title=page["title"],
        url=page["fullurl"],
        revision_id=page["revisions"][0]["revid"],
        text=strip_trailing_sections(page["extract"]),
        disambiguation="disambiguation" in page.get("pageprops", {}),
    )


def with_retries(get_json: GetJson, *, sleep: Sleep, tries: int = 5) -> GetJson:
    """`get_json`, waiting as long as Wikipedia asks and trying again when rate limited."""

    def get(params: Mapping[str, str]) -> Any:
        for _ in range(tries - 1):
            try:
                return get_json(params)
            except RateLimited as limited:
                sleep(limited.retry_after)
        return get_json(params)

    return get


def get_json_from_wikipedia(params: Mapping[str, str]) -> Any:
    request = urllib.request.Request(
        f"{API}?{urllib.parse.urlencode(params)}", headers={"User-Agent": USER_AGENT}
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
            return json.load(response)
    except urllib.error.HTTPError as error:
        if error.code in (429, 503):
            raise RateLimited(float(error.headers.get("Retry-After") or 5)) from error
        raise


def _no_sleep(seconds: float) -> None:
    del seconds


def main(
    candidates_path: Path = CANDIDATES_PATH,
    out_path: Path = SOURCES_PATH,
    *,
    get_json: GetJson,
    now: datetime | None = None,
    sleep: Sleep = _no_sleep,
    pause: float = 0.0,
    save_every: int = 25,
) -> int:
    """Fetch every article not already in `out_path`, saving as it goes, so a stopped
    run picks up where it left off."""
    fetched_at = (now or datetime.now(UTC)).isoformat()
    titles = source_titles(json.loads(candidates_path.read_text()))
    sources = _saved_sources(out_path)
    have = {source["title"] for source in sources.values()}
    todo = [title for title in titles if title not in have]
    sys.stderr.write(f"{len(have)} articles already fetched, {len(todo)} to go.\n")
    missing: list[str] = []
    failed: list[str] = []
    disambiguations: list[str] = []
    for n, title in enumerate(todo, start=1):
        sys.stderr.write(f"[{n}/{len(todo)}] {title}\n")
        # One request at a time, with a pause, which is what Wikipedia asks of clients.
        sleep(pause)
        try:
            fetched = fetch_source(title, get_json)
        except (RateLimited, OSError, ValueError, KeyError) as error:
            sys.stderr.write(f"  failed: {error}\n")
            failed.append(title)
            continue
        if fetched is None:
            missing.append(title)
            continue
        if fetched.disambiguation:
            disambiguations.append(title)
            continue
        sources[f"wikipedia:{fetched.title}"] = _source(fetched, fetched_at)
        if n % save_every == 0:
            _save(out_path, sources)
    _save(out_path, sources)
    _report(len(sources), missing, failed, disambiguations)
    return 1 if missing or failed or disambiguations else 0


def _saved_sources(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    sources: dict[str, dict[str, Any]] = json.loads(path.read_text())["reference_by_id"]
    return sources


def _save(path: Path, sources: Mapping[str, Mapping[str, Any]]) -> None:
    # Written to a temporary file first, so a run stopped mid-write leaves the old file.
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps({"reference_by_id": sources}, ensure_ascii=False, indent=1) + "\n"
    )
    temporary.replace(path)


def _source(fetched: FetchedSource, fetched_at: str) -> dict[str, Any]:
    return {
        "url": fetched.url,
        "title": fetched.title,
        "description": "",
        "text": fetched.text,
        "source_type": "wikipedia",
        "revision_id": fetched.revision_id,
        "fetched_at": fetched_at,
        "licence": LICENCE,
        "attribution": f'From the Wikipedia article "{fetched.title}", '
        f"by its contributors, under {LICENCE}.",
    }


def _report(
    fetched: int,
    missing: Sequence[str],
    failed: Sequence[str],
    disambiguations: Sequence[str],
) -> None:
    sys.stderr.write(f"Fetched {fetched} articles.\n")
    for title in missing:
        sys.stderr.write(f"Missing: {title}\n")
    for title in failed:
        sys.stderr.write(f"Failed: {title}\n")
    for title in disambiguations:
        sys.stderr.write(
            f"Disambiguation page: {title} (pick one of the articles it lists)\n"
        )


if __name__ == "__main__":
    sys.exit(
        main(
            get_json=with_retries(get_json_from_wikipedia, sleep=time.sleep),
            sleep=time.sleep,
            pause=PAUSE,
        )
    )
