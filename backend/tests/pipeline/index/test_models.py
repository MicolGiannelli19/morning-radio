from pipeline.index.models import RunCounts


def test_run_counts_start_empty() -> None:
    counts = RunCounts()
    assert (counts.loaded, counts.statuses, counts.dated_by, counts.chunks) == (
        0,
        {},
        {},
        0,
    )


def test_each_status_is_counted() -> None:
    counts = RunCounts()
    for status in ("indexed", "skipped", "indexed"):
        counts.count_status(status)
    assert counts.statuses == {"indexed": 2, "skipped": 1}


def test_sources_no_method_could_date_are_counted_as_undated() -> None:
    counts = RunCounts()
    for method in ("url", None, "url", None, None):
        counts.count_date_method(method)
    assert counts.dated_by == {"url": 2, "undated": 3}
