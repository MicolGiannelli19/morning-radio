"""The `brief` command line: the only bridge between `rag` and the App DB.

    brief index --source sample-data/sources_06-05-25.json
                [--as-of DATE | --offset-days N | --demo-start DATE]
                [--retry-dead]
    brief index --retry-dead

The CLI picks the components, asks the clock for the as-of date once, runs the
pipeline, prints the run counts and decides where the Run record is saved.
"""

import argparse
import dataclasses
import json
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from brief.clock import Clock, FixedClock, OffsetClock, SystemClock
from brief.config import settings
from rag.embed import FakeEmbedder
from rag.index import IndexPipeline
from rag.index.checks import CheckServices, load_checks
from rag.index.chunk import FixedSizeChunker
from rag.index.clean import LineRuleCleaner
from rag.index.dates import UrlDater
from rag.index.enrich import FakeEnricher
from rag.index.loaders import JsonFileLoader
from rag.index.models import Run
from rag.index.retries import InMemoryFailedSourceStore, RetryPolicy
from rag.stores import InMemorySourceRecordStore, InMemoryVectorStore

DEMO_DATE = date(2025, 5, 6)
"""The newest date in the sample sources: the demo's as-of date on its first day."""


def stand_in_index_pipeline() -> IndexPipeline:
    """The real checks and cleaner, with simple stand-ins for the rest, fully offline.

    Each later Index issue swaps one of these for the real component. The
    in-memory stores forget everything when the process ends.
    """
    return IndexPipeline(
        # No Web Risk key yet, so the reputation check records itself as skipped.
        checks=load_checks(CheckServices()),
        cleaner=LineRuleCleaner(),
        dater=UrlDater(),
        enricher=FakeEnricher(),
        chunker=FixedSizeChunker(),
        embedder=FakeEmbedder(),
        records=InMemorySourceRecordStore(),
        vectors=InMemoryVectorStore(),
        failed=InMemoryFailedSourceStore(),
        retries=RetryPolicy(),
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="brief", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    index = commands.add_parser("index", help="Index the sources in a file.")
    index.add_argument("--source", type=Path, help="A sources JSON file.")
    when = index.add_mutually_exclusive_group()
    when.add_argument(
        "--as-of",
        type=date.fromisoformat,
        help="Treat this date (YYYY-MM-DD) as today.",
    )
    when.add_argument(
        "--offset-days",
        type=int,
        help="Shift today by this many days (negative moves back).",
    )
    when.add_argument(
        "--demo-start",
        type=date.fromisoformat,
        help=f"The real date (UTC) the demo started: the as-of date is {DEMO_DATE} that day "
        "and moves forward one day per real day.",
    )
    index.add_argument(
        "--retry-dead",
        action="store_true",
        help="Give every dead source its attempts back, once whatever made them fail is "
        "fixed. They are tried in this run, or in the next one if there is no --source.",
    )
    index.add_argument(
        "--runs-dir",
        type=Path,
        default=settings.APP_DATA_DIR / "runs",
        help="Where the Run record is saved.",
    )
    return parser


def _clock(args: argparse.Namespace) -> Clock:
    if args.as_of is not None:
        return FixedClock(args.as_of)
    if args.offset_days is not None:
        return OffsetClock(SystemClock(), days=args.offset_days)
    if args.demo_start is not None:
        return OffsetClock.landing_on(
            DEMO_DATE, starting=args.demo_start, base=SystemClock()
        )
    return SystemClock()


TOP_DOMAINS = 3
"""How many domains are printed per status. The run record has them all."""


def _top_domains(domains: dict[str, int]) -> str:
    if not domains:
        return ""
    ordered = sorted(domains.items(), key=lambda item: (-item[1], item[0]))
    named = [f"{domain} {n}" for domain, n in ordered[:TOP_DOMAINS]]
    if len(ordered) > TOP_DOMAINS:
        named.append(f"{len(ordered) - TOP_DOMAINS} more")
    return f"  ({', '.join(named)})"


def _summary(run: Run) -> str:
    counts = run.counts
    width = max([9, *(len(status) for status in counts.statuses)])
    lines = [
        f"Index run {run.id} as of {run.as_of.isoformat()} ({run.duration_seconds:.2f}s)",
        f"  {'loaded':<{width}} {counts.loaded}",
        f"  {'retried':<{width}} {counts.retried}",
        *(
            f"  {status:<{width}} {n}{_top_domains(counts.domains.get(status, {}))}"
            for status, n in sorted(counts.statuses.items())
        ),
        f"  {'chunks':<{width}} {counts.chunks}",
    ]
    if counts.dated_by:
        # Each method in turn, then the sources no method could date.
        ordered = sorted(
            counts.dated_by.items(), key=lambda item: (item[0] == "undated", item[0])
        )
        methods = ", ".join(f"{method} {n}" for method, n in ordered)
        lines.append(f"  {'dated by':<{width}} {methods}")
    return "\n".join(lines)


def _save(run: Run, runs_dir: Path) -> Path:
    runs_dir.mkdir(parents=True, exist_ok=True)
    path = runs_dir / f"index-{run.id}.json"
    path.write_text(json.dumps(dataclasses.asdict(run), default=str, indent=2))
    return path


def main(
    argv: Sequence[str] | None = None, *, index_pipeline: IndexPipeline | None = None
) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.source is None and not args.retry_dead:
        parser.error("brief index needs --source or --retry-dead")
    pipeline = index_pipeline or stand_in_index_pipeline()
    as_of = _clock(args).as_of()
    if args.retry_dead:
        requeued = pipeline.retry_dead(as_of=as_of)
        sys.stdout.write(f"Dead sources to try again: {requeued}\n")
    if args.source is None:
        return 0
    run = pipeline.run(JsonFileLoader(args.source), as_of=as_of)
    saved = _save(run, args.runs_dir)
    sys.stdout.write(f"{_summary(run)}\nRun record saved to {saved}\n")
    if isinstance(pipeline.records, InMemorySourceRecordStore):
        sys.stdout.write(
            "Note: in-memory stores: nothing is kept after this run, so the next "
            "run starts empty.\n"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
