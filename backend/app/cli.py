"""The `brief` command: the only bridge between the pipeline and the app's data.

    brief index --source sample-data/sources_06-05-25.json
                [--as-of DATE | --offset-days N | --demo-start DATE]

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

from app.core.config import settings
from pipeline.index.chunk import FixedSizeChunker
from pipeline.index.clean import PassThroughCleaner
from pipeline.index.clock import Clock, FixedClock, OffsetClock, SystemClock
from pipeline.index.dates import UrlDater
from pipeline.index.embed import FakeEmbedder
from pipeline.index.enrich import FakeEnricher
from pipeline.index.loaders import JsonFileLoader
from pipeline.index.models import Run
from pipeline.index.pipeline import IndexPipeline
from pipeline.index.stores import InMemorySourceRecordStore, InMemoryVectorStore

DEMO_DATE = date(2025, 5, 6)
"""The newest date in the sample sources: the demo's as-of date on its first day."""


def stand_in_index_pipeline() -> IndexPipeline:
    """The walking skeleton: simple stand-ins and in-memory stores, fully offline.

    Each later Index issue swaps one of these for the real component. The
    in-memory stores forget everything when the process ends.
    """
    return IndexPipeline(
        cleaner=PassThroughCleaner(),
        dater=UrlDater(),
        enricher=FakeEnricher(),
        chunker=FixedSizeChunker(),
        embedder=FakeEmbedder(),
        records=InMemorySourceRecordStore(),
        vectors=InMemoryVectorStore(),
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="brief", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    index = commands.add_parser("index", help="Index the sources in a file.")
    index.add_argument(
        "--source", type=Path, required=True, help="A sources JSON file."
    )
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
        help=f"The real date the demo started: the as-of date is {DEMO_DATE} that day "
        "and moves forward one day per real day.",
    )
    index.add_argument(
        "--runs-dir",
        type=Path,
        default=settings.DATA_DIR / "runs",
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


def _summary(run: Run) -> str:
    counts = run.counts
    lines = [
        f"Index run {run.id} as of {run.as_of.isoformat()} ({run.duration_seconds:.2f}s)",
        f"  {'loaded':<9} {counts.loaded}",
        *(f"  {status:<9} {n}" for status, n in sorted(counts.statuses.items())),
        f"  {'chunks':<9} {counts.chunks}",
    ]
    if counts.dated_by:
        # Each method in turn, then the sources no method could date.
        ordered = sorted(
            counts.dated_by.items(), key=lambda item: (item[0] == "undated", item[0])
        )
        methods = ", ".join(f"{method} {n}" for method, n in ordered)
        lines.append(f"  {'dated by':<9} {methods}")
    return "\n".join(lines)


def _save(run: Run, runs_dir: Path) -> Path:
    runs_dir.mkdir(parents=True, exist_ok=True)
    path = runs_dir / f"index-{run.id}.json"
    path.write_text(json.dumps(dataclasses.asdict(run), default=str, indent=2))
    return path


def main(
    argv: Sequence[str] | None = None, *, index_pipeline: IndexPipeline | None = None
) -> int:
    args = _parser().parse_args(argv)
    pipeline = index_pipeline or stand_in_index_pipeline()
    run = pipeline.run(JsonFileLoader(args.source), as_of=_clock(args).as_of())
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
