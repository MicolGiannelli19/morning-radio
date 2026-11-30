"""The `brief` command line: the only bridge between `rag` and the App DB.

    brief index --source sample-data/sources_06-05-25.json
                [--as-of DATE | --offset-days N | --demo-start DATE]
                [--retry-dead]
    brief index --retry-dead
    brief index migrate
    brief generate (--all | --user ID |
                    --position TEXT --interest TEXT [--interest TEXT ...] --location TEXT)
                   [--as-of DATE | --offset-days N | --demo-start DATE]

The CLI picks the components, asks the clock for the as-of date once, runs the
pipeline, prints the run counts and decides where the Run record and the
briefings are saved.
"""

import argparse
import dataclasses
import json
import logging
import os
import sys
import time
import traceback
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from brief.app_db import FileAppDb, User
from brief.clock import (
    Clock,
    FixedClock,
    OffsetClock,
    SystemClock,
    one_month_before,
)
from brief.config import settings
from brief.logs import show_logs
from rag import postgres
from rag.embed import Embedder, FakeEmbedder
from rag.failures import RunFatal
from rag.generate import GeneratePipeline
from rag.generate.models import Profile
from rag.generate.render import MarkdownRenderer
from rag.generate.retrieve import InterestRetriever
from rag.generate.write import FakeWriter, OpenAIWriter, Writer
from rag.index import IndexPipeline
from rag.index.checks import CheckServices, load_checks
from rag.index.chunk import FixedSizeChunker
from rag.index.clean import LineRuleCleaner
from rag.index.dates import RuleDater
from rag.index.enrich import Enricher, FakeEnricher, OpenAIEnricher
from rag.index.loaders import JsonFileLoader
from rag.index.models import Run
from rag.index.retries import (
    FailedSourceStore,
    InMemoryFailedSourceStore,
    PostgresFailedSourceStore,
    RetryPolicy,
)
from rag.index.runs import InMemoryRunStore, PostgresRunStore, RunStore
from rag.openai import OpenAIEmbedder
from rag.postgres import PostgresSourceRecordStore
from rag.qdrant import QdrantVectorStore
from rag.stores import (
    InMemorySourceRecordStore,
    InMemoryVectorStore,
    SourceRecordStore,
    VectorStore,
)

DEMO_DATE = date(2025, 5, 6)
"""The newest date in the sample sources: the demo's as-of date on its first day."""


log = logging.getLogger(__name__)

OPENAI_MIN_SCORE = 0.3
"""How similar a chunk must be to an interest with OpenAI's embeddings."""

FAKE_MIN_SCORE = -1.0
"""Every chunk: the stand-in's vectors carry no meaning."""


def no_tracing() -> None:
    """Keep prompts and profiles out of LangSmith, whatever the environment says (ADR 0007)."""
    for prefix in ("LANGSMITH", "LANGCHAIN"):
        for name in ("TRACING", "TRACING_V2"):
            os.environ[f"{prefix}_{name}"] = "false"


def pick_embedder() -> Embedder:
    """The OpenAI embedder with `OPENAI_API_KEY`, otherwise the offline stand-in."""
    if (api_key := settings.OPENAI_API_KEY) is None:
        return FakeEmbedder()
    return OpenAIEmbedder(api_key=api_key)


def pick_enricher() -> Enricher:
    """The OpenAI enricher with `OPENAI_API_KEY`, otherwise the offline stand-in."""
    if (api_key := settings.OPENAI_API_KEY) is None:
        return FakeEnricher()
    return OpenAIEnricher(api_key=api_key)


def pick_writer() -> Writer:
    """The OpenAI writer with `OPENAI_API_KEY`, otherwise the offline stand-in."""
    if (api_key := settings.OPENAI_API_KEY) is None:
        return FakeWriter()
    return OpenAIWriter(api_key=api_key)


def stand_in_index_pipeline(
    records: SourceRecordStore | None = None,
    vectors: VectorStore | None = None,
    embedder: Embedder | None = None,
    enricher: Enricher | None = None,
    failed: FailedSourceStore | None = None,
) -> IndexPipeline:
    """The real checks, cleaner and dater, with stand-ins for the rest, fully offline.

    Each later Index issue swaps one of these for the real component. Without
    stores, in-memory ones are used, and they forget everything when the process
    ends. The embedder and the enricher are stand-ins too, unless they are given.
    """
    return IndexPipeline(
        # No Web Risk key yet, so the reputation check records itself as skipped.
        checks=load_checks(CheckServices()),
        cleaner=LineRuleCleaner(),
        dater=RuleDater(),
        enricher=enricher or FakeEnricher(),
        chunker=FixedSizeChunker(),
        embedder=embedder or FakeEmbedder(),
        records=records or InMemorySourceRecordStore(),
        vectors=vectors or InMemoryVectorStore(),
        failed=failed or InMemoryFailedSourceStore(),
        retries=RetryPolicy(),
    )


def generate_pipeline(
    records: SourceRecordStore, vectors: VectorStore
) -> GeneratePipeline:
    """OpenAI if its key is set, and the offline stand-ins if not."""
    fake = settings.OPENAI_API_KEY is None
    return GeneratePipeline(
        retriever=InterestRetriever(
            embedder=pick_embedder(),
            records=records,
            vectors=vectors,
            min_score=FAKE_MIN_SCORE if fake else OPENAI_MIN_SCORE,
        ),
        writer=pick_writer(),
        renderer=MarkdownRenderer(),
    )


@contextmanager
def _real_stores() -> Iterator[tuple[postgres.Connection, QdrantVectorStore]]:
    """The index's Postgres and Qdrant, from the settings."""
    database_url, api_key = settings.INDEX_DATABASE_URL, settings.QDRANT_API_KEY
    assert database_url is not None and settings.QDRANT_URL is not None
    with postgres.connect(database_url.get_secret_value()) as connection:
        vectors = QdrantVectorStore.connect(
            settings.QDRANT_URL,
            api_key=api_key.get_secret_value() if api_key else None,
            collection=settings.QDRANT_COLLECTION,
            dimensions=pick_embedder().dimensions,
        )
        try:
            yield connection, vectors
        finally:
            vectors.close()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="brief", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    index = commands.add_parser("index", help="Index the sources in a file.")
    index.add_subparsers(dest="action").add_parser(
        "migrate", help="Create or update the index's tables and vector collection."
    )
    index.add_argument("--source", type=Path, help="A sources JSON file.")
    _add_clock_options(index)
    index.add_argument(
        "--retry-dead",
        action="store_true",
        help="Re-queue every dead source, once whatever made them fail is fixed. They are "
        "tried in this run, or in the next one if there is no --source.",
    )
    index.add_argument(
        "--runs-dir",
        type=Path,
        default=settings.APP_DATA_DIR / "runs",
        help="Where the Run record is saved.",
    )

    generate = commands.add_parser(
        "generate", help="Write briefings from the index and save them."
    )
    who = generate.add_mutually_exclusive_group()
    who.add_argument("--all", action="store_true", help="For every user.")
    who.add_argument("--user", help="For the user with this id.")
    typed = generate.add_argument_group(
        "a profile typed here",
        "Instead of a user: the briefing is printed, and nothing is saved.",
    )
    typed.add_argument(
        "--position", metavar="TEXT", help="The reader's role, as in a profile."
    )
    typed.add_argument(
        "--interest",
        action="append",
        dest="interests",
        metavar="TEXT",
        help="One interest. Repeat it for each one.",
    )
    typed.add_argument(
        "--location", metavar="TEXT", help="Where the reader is, as in a profile."
    )
    _add_clock_options(generate)
    generate.add_argument(
        "--app-data-dir",
        type=Path,
        default=settings.APP_DATA_DIR,
        help="Where profiles are read from and briefings are saved.",
    )
    return parser


def _add_clock_options(command: argparse.ArgumentParser) -> None:
    when = command.add_mutually_exclusive_group()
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
    # Numbers right-aligned, so their digits line up.
    digits = len(
        str(
            max(
                [
                    counts.loaded,
                    counts.retried,
                    counts.chunks,
                    *counts.statuses.values(),
                ]
            )
        )
    )
    lines = [
        f"Index run {run.id} as of {run.as_of.isoformat()} ({run.duration_seconds:.2f}s)",
        f"  {'loaded':<{width}} {counts.loaded:>{digits}}",
        f"  {'retried':<{width}} {counts.retried:>{digits}}",
        *(
            f"  {status:<{width}} {n:>{digits}}"
            f"{_top_domains(counts.domains.get(status, {}))}"
            for status, n in sorted(counts.statuses.items())
        ),
        f"  {'chunks':<{width}} {counts.chunks:>{digits}}",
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


def _migrate(connection: postgres.Connection, vectors: QdrantVectorStore) -> int:
    for name in postgres.migrate(connection):
        sys.stdout.write(f"Applied {name}\n")
    vectors.create()
    sys.stdout.write("The index's tables and vector collection are up to date.\n")
    return 0


def _index(args: argparse.Namespace, pipeline: IndexPipeline, runs: RunStore) -> int:
    if args.retry_dead:
        sys.stdout.write(f"Dead sources re-queued: {pipeline.retry_dead()}\n")
    if args.source is not None:
        try:
            run = pipeline.run(JsonFileLoader(args.source), as_of=_clock(args).as_of())
        except RunFatal as error:
            # Its message names the cause, never a key or a source's text.
            sys.stderr.write(f"Index run stopped: {error}\n")
            return 1
        saved = _save(run, args.runs_dir)
        runs.save(run)
        sys.stdout.write(f"{_summary(run)}\nRun record saved to {saved}\n")
    if isinstance(pipeline.records, InMemorySourceRecordStore):
        sys.stdout.write(
            "Note: in-memory stores: nothing is kept after this run, so the next "
            "run starts empty. Set INDEX_DATABASE_URL and QDRANT_URL to keep it.\n"
        )
    return 0


def _typed_profile(
    args: argparse.Namespace, parser: argparse.ArgumentParser
) -> Profile | None:
    """The profile given as flags, or None when a user is named instead."""
    parts = (args.position, args.interests, args.location)
    if args.all or args.user is not None:
        if any(part is not None for part in parts):
            parser.error("give a user (--all or --user) or a profile, not both")
        return None
    if not all(parts):
        parser.error(
            "brief generate needs --all, --user, or a profile: "
            "--position, at least one --interest, and --location"
        )
    return Profile(
        position=args.position,
        interests=tuple(args.interests),
        location=args.location,
    )


def _generate_for_profile(
    args: argparse.Namespace, pipeline: GeneratePipeline, profile: Profile
) -> int:
    """Print one briefing for a profile typed on the command line, for the demo.

    Nothing is saved and no user is sent it, so no story is left out as already sent.
    """
    as_of = _clock(args).as_of()
    if isinstance(pipeline.writer, FakeWriter):
        sys.stderr.write(
            "Note: OPENAI_API_KEY is not set, so this is a stand-in briefing.\n"
        )
    briefing = pipeline.run(profile, window_start=one_month_before(as_of), as_of=as_of)
    sys.stdout.write(briefing.markdown.rstrip("\n") + "\n")
    sys.stderr.write(
        f"\nBriefing as of {as_of}: {len(briefing.citations)} sources cited, "
        "not saved\n"
    )
    return 0


def _generate(args: argparse.Namespace, pipeline: GeneratePipeline) -> int:
    """Write each user's briefing. One user failing never stops the others (G10)."""
    app_db = FileAppDb(args.app_data_dir)
    as_of = _clock(args).as_of()
    users: Iterable[User] = app_db.users()
    if not args.all:
        user = app_db.user(args.user)
        if user is None:
            sys.stderr.write(f"There is no user with the id {args.user!r}.\n")
            return 1
        users = [user]
    if isinstance(pipeline.writer, FakeWriter):
        sys.stdout.write(
            "Note: OPENAI_API_KEY is not set, so these are stand-in briefings.\n"
        )
    written = failed = 0
    started = time.perf_counter()
    log.info("Generate run started, as of %s", as_of)
    for user in users:
        user_started = time.perf_counter()
        log.info("Briefing for user %s started", user.id)
        try:
            briefing = pipeline.run(
                user.profile, window_start=one_month_before(as_of), as_of=as_of
            )
            saved = app_db.save_briefing(user.id, as_of, briefing.markdown)
        except Exception as error:
            # Where it failed, but not its message, which may quote the profile.
            log.error(
                "No briefing for user %s: %s\n%s",
                user.id,
                type(error).__name__,
                "".join(traceback.format_tb(error.__traceback__)),
            )
            failed += 1
            continue
        written += 1
        log.info(
            "Briefing for user %s finished in %.2fs",
            user.id,
            time.perf_counter() - user_started,
        )
        sys.stdout.write(f"{saved}: {len(briefing.citations)} sources cited\n")
    log.info(
        "Generate run finished: %d users in, %d briefings out, %.2fs",
        written + failed,
        written,
        time.perf_counter() - started,
    )
    sys.stdout.write(f"Briefings as of {as_of}: {written} written, {failed} failed\n")
    return 0 if written and not failed else 1


def main(
    argv: Sequence[str] | None = None,
    *,
    index_pipeline: IndexPipeline | None = None,
    pipeline_for_generate: GeneratePipeline | None = None,
) -> int:
    show_logs()
    no_tracing()
    parser = _parser()
    args = parser.parse_args(argv)
    generating = args.command == "generate"
    profile = _typed_profile(args, parser) if generating else None

    def run_generate(pipeline: GeneratePipeline) -> int:
        if profile is not None:
            return _generate_for_profile(args, pipeline, profile)
        return _generate(args, pipeline)

    if generating and pipeline_for_generate is not None:
        return run_generate(pipeline_for_generate)
    migrating = not generating and args.action == "migrate"
    if not generating and not migrating and args.source is None and not args.retry_dead:
        parser.error("brief index needs --source or --retry-dead")
    if index_pipeline is not None:
        return _index(args, index_pipeline, InMemoryRunStore())

    real = [settings.INDEX_DATABASE_URL is not None, settings.QDRANT_URL is not None]
    if any(real) != all(real) or ((migrating or generating) and not all(real)):
        parser.error("set both INDEX_DATABASE_URL and QDRANT_URL to use real stores")
    if not any(real):
        return _index(args, stand_in_index_pipeline(), InMemoryRunStore())

    with _real_stores() as (connection, vectors):
        if migrating:
            return _migrate(connection, vectors)
        if postgres.pending_migrations(connection) or not vectors.is_ready():
            parser.error("the stores aren't set up: run `brief index migrate` first")
        records = PostgresSourceRecordStore(connection)
        if generating:
            return run_generate(generate_pipeline(records, vectors))
        pipeline = stand_in_index_pipeline(
            records,
            vectors,
            pick_embedder(),
            pick_enricher(),
            PostgresFailedSourceStore(connection),
        )
        return _index(args, pipeline, PostgresRunStore(connection))


if __name__ == "__main__":
    sys.exit(main())
