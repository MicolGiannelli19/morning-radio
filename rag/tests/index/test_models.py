from rag.index.models import RunCounts
from rag.models import INDEXED, SKIPPED, Status


def test_run_counts_start_empty() -> None:
    counts = RunCounts()
    assert (counts.loaded, counts.retried, counts.chunks) == (0, 0, 0)
    assert (counts.statuses, counts.domains, counts.dated_by) == ({}, {}, {})


def test_each_status_is_counted() -> None:
    counts = RunCounts()
    for status in (INDEXED, SKIPPED, INDEXED):
        counts.count_status(status, domain="example.com")
    assert counts.statuses == {"indexed": 2, "skipped": 1}


def test_rejected_and_flagged_sources_are_counted_per_reason_and_per_domain() -> None:
    counts = RunCounts()
    for status, domain in [
        (Status("rejected", "too_large"), "a.com"),
        (Status("rejected", "too_large"), "a.com"),
        (Status("rejected", "too_large"), "b.com"),
        (Status("rejected", "unsafe_url"), ""),
        (Status("flagged", "suspected_injection"), "a.com"),
        (Status("failed", "timeout"), "a.com"),
        (INDEXED, "a.com"),
    ]:
        counts.count_status(status, domain=domain)

    assert counts.statuses == {
        "rejected:too_large": 3,
        "rejected:unsafe_url": 1,
        "flagged:suspected_injection": 1,
        "failed:timeout": 1,
        "indexed": 1,
    }
    assert counts.domains == {
        "rejected:too_large": {"a.com": 2, "b.com": 1},
        "rejected:unsafe_url": {"(no domain)": 1},
        "flagged:suspected_injection": {"a.com": 1},
    }


def test_sources_no_method_could_date_are_counted_as_undated() -> None:
    counts = RunCounts()
    for method in ("url", None, "url", None, None):
        counts.count_date_method(method)
    assert counts.dated_by == {"url": 2, "undated": 3}
