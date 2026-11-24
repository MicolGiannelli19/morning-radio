"""Contract tests: every `RunStore` must pass these."""

import uuid
from dataclasses import replace
from datetime import date

from rag.index.models import Run, RunCounts
from rag.index.runs import RunStore
from rag.models import INDEXED, Status

RUN = Run(
    id=str(uuid.uuid5(uuid.NAMESPACE_URL, "run")),
    as_of=date(2025, 5, 6),
    config={"cleaner": "LineRuleCleaner", "cleaner_version": "lines-1"},
    counts=RunCounts(loaded=3, chunks=4),
    duration_seconds=1.5,
)
RUN.counts.count_status(INDEXED, domain="example.com")
RUN.counts.count_status(Status("rejected", "unsafe_url"), domain="example.com")
RUN.counts.count_date_method("url")


def test_an_unknown_run_is_not_found(runs: RunStore) -> None:
    assert runs.get(RUN.id) is None


def test_a_saved_run_keeps_every_field(runs: RunStore) -> None:
    runs.save(RUN)

    assert runs.get(RUN.id) == RUN


def test_saving_the_same_run_again_replaces_it(runs: RunStore) -> None:
    runs.save(RUN)
    again = replace(
        RUN,
        as_of=date(2025, 5, 7),
        config={},
        counts=RunCounts(),
        duration_seconds=2.0,
    )
    runs.save(again)

    assert runs.get(RUN.id) == again
