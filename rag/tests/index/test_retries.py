"""How many attempts a failing source gets, and the contract every store of them keeps.

The contract tests run against every implementation: a new one joins the params
of the `store` fixture.
"""

from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from rag.index.models import RawSource
from rag.index.retries import (
    FailedSource,
    FailedSourceStore,
    InMemoryFailedSourceStore,
    PostgresFailedSourceStore,
    RetryPolicy,
)
from rag.index.urls import source_id_for
from rag.models import DEAD, Status

AS_OF = date(2025, 5, 6)

# Ids are UUIDs, as everywhere else, and in this order.
IDS = sorted(source_id_for(f"https://example.com/{n}") for n in range(5))
FIRST, SECOND, *_ = IDS


def raw(text: str = "The text.") -> RawSource:
    return RawSource("ref", "https://example.com/a", "A title", "", text)


def waiting(source_id: str = FIRST, *, until: date = AS_OF) -> FailedSource:
    return FailedSource(
        source_id=source_id,
        raw=raw(),
        attempts=1,
        reason="timeout",
        retry_after=until,
        loaded_on=date(2025, 5, 5),
    )


def dead(source_id: str = FIRST) -> FailedSource:
    return replace(waiting(source_id), attempts=3, retry_after=None)


class TestFailedSource:
    def test_a_source_that_is_waiting_keeps_the_reason_it_is_counted_under(
        self,
    ) -> None:
        assert waiting().status == Status("failed", "timeout")

    def test_a_source_is_due_from_the_day_it_waits_for(self) -> None:
        failed = waiting(until=date(2025, 5, 7))

        assert not failed.due(date(2025, 5, 6))
        assert failed.due(date(2025, 5, 7))
        assert failed.due(date(2025, 5, 8))

    def test_a_source_with_no_attempt_left_is_dead_and_never_due(self) -> None:
        assert dead().status == DEAD
        assert not dead().due(date(2099, 1, 1))


class TestRetryPolicy:
    def after(
        self,
        previous: FailedSource | None,
        *,
        as_of: date,
        reason: str = "timeout",
        version: RawSource | None = None,
        policy: RetryPolicy | None = None,
    ) -> FailedSource:
        return (policy or RetryPolicy()).after_failing(
            previous,
            source_id=FIRST,
            raw=version or raw(),
            reason=reason,
            as_of=as_of,
        )

    def test_the_first_failed_attempt_is_tried_again_the_next_day(self) -> None:
        assert self.after(None, as_of=AS_OF) == FailedSource(
            source_id=FIRST,
            raw=raw(),
            attempts=1,
            reason="timeout",
            retry_after=date(2025, 5, 7),
            loaded_on=AS_OF,
        )

    def test_each_wait_is_longer_than_the_one_before(self) -> None:
        policy = RetryPolicy(max_attempts=4)
        first = self.after(None, as_of=AS_OF, policy=policy)
        second = self.after(first, as_of=date(2025, 5, 7), policy=policy)
        third = self.after(second, as_of=date(2025, 5, 9), policy=policy)

        assert second.retry_after == date(2025, 5, 9)
        assert third.retry_after == date(2025, 5, 13)

    def test_the_third_failed_attempt_is_the_last(self) -> None:
        first = self.after(None, as_of=AS_OF)
        second = self.after(first, as_of=date(2025, 5, 7))
        third = self.after(second, as_of=date(2025, 5, 9))

        assert [f.attempts for f in (first, second, third)] == [1, 2, 3]
        assert [f.status.kind for f in (first, second, third)] == [
            "failed",
            "failed",
            "dead",
        ]

    def test_what_is_kept_is_the_last_version_and_the_last_reason(self) -> None:
        first = self.after(None, as_of=AS_OF)
        second = self.after(
            first, as_of=date(2025, 5, 7), reason="rate_limit", version=raw("Newer.")
        )

        assert (second.reason, second.raw) == ("rate_limit", raw("Newer."))

    def test_a_source_expires_by_the_date_its_version_was_first_loaded(self) -> None:
        first = self.after(None, as_of=AS_OF)
        same = self.after(first, as_of=date(2025, 5, 7))
        newer = self.after(first, as_of=date(2025, 5, 7), version=raw("Newer."))

        assert same.loaded_on == AS_OF
        assert newer.loaded_on == date(2025, 5, 7)

    def test_a_policy_can_give_fewer_attempts_and_wait_longer(self) -> None:
        policy = RetryPolicy(max_attempts=2, first_delay_days=7)
        first = self.after(None, as_of=AS_OF, policy=policy)
        second = self.after(first, as_of=date(2025, 5, 13), policy=policy)

        assert first.retry_after == date(2025, 5, 13)
        assert second.status == DEAD


@pytest.fixture(params=["memory", "postgres"])
def store(request: pytest.FixtureRequest) -> FailedSourceStore:
    if request.param == "memory":
        return InMemoryFailedSourceStore()
    return PostgresFailedSourceStore(request.getfixturevalue("database"))


class TestFailedSourceStore:
    def test_a_source_that_never_failed_is_not_found(
        self, store: FailedSourceStore
    ) -> None:
        assert store.get(FIRST) is None

    def test_a_failed_source_is_found_with_the_version_that_failed(
        self, store: FailedSourceStore
    ) -> None:
        failed = replace(
            waiting(),
            raw=replace(
                raw(),
                published_at=date(2025, 5, 2),
                fetched_at=datetime(2025, 5, 2, 9, 30, tzinfo=UTC),
                source_type="w",
            ),
        )
        store.upsert(failed)

        assert store.get(FIRST) == failed
        assert store.get(SECOND) is None

    def test_saving_again_replaces_the_saved_one(
        self, store: FailedSourceStore
    ) -> None:
        store.upsert(waiting())
        store.upsert(dead())

        assert store.get(FIRST) == dead()

    def test_a_removed_source_is_not_found_and_removing_twice_is_harmless(
        self, store: FailedSourceStore
    ) -> None:
        store.upsert(waiting())
        store.remove(FIRST)
        store.remove(FIRST)

        assert store.get(FIRST) is None

    def test_only_sources_whose_wait_is_over_are_due(
        self, store: FailedSourceStore
    ) -> None:
        due, not_yet, gone = IDS[:3]
        store.upsert(waiting(due))
        store.upsert(waiting(not_yet, until=date(2025, 5, 7)))
        store.upsert(dead(gone))

        assert store.due(AS_OF, after="", limit=10) == [waiting(due)]

    def test_due_sources_are_read_a_page_at_a_time(
        self, store: FailedSourceStore
    ) -> None:
        for source_id in reversed(IDS):
            store.upsert(waiting(source_id))

        first = store.due(AS_OF, after="", limit=2)
        rest = store.due(AS_OF, after=first[-1].source_id, limit=10)

        assert [f.source_id for f in first] == IDS[:2]
        assert [f.source_id for f in rest] == IDS[2:]
        assert store.due(AS_OF, after=IDS[-1], limit=2) == []

    def test_requeued_dead_sources_are_due_with_every_attempt_back(
        self, store: FailedSourceStore
    ) -> None:
        gone, not_yet = IDS[:2]
        store.upsert(dead(gone))
        store.upsert(waiting(not_yet, until=date(2025, 5, 7)))

        assert store.requeue_dead() == 1
        assert store.requeue_dead() == 0

        requeued = replace(dead(gone), attempts=0, retry_after=dead(gone).loaded_on)
        assert store.get(gone) == requeued
        assert store.get(not_yet) == waiting(not_yet, until=date(2025, 5, 7))

    def test_sources_whose_version_was_loaded_before_a_day_are_removed(
        self, store: FailedSourceStore
    ) -> None:
        day = date(2025, 5, 5)
        older, old_and_dead, that_day = IDS[:3]
        store.upsert(replace(waiting(older), loaded_on=date(2025, 5, 4)))
        store.upsert(replace(dead(old_and_dead), loaded_on=date(2025, 5, 4)))
        store.upsert(replace(waiting(that_day), loaded_on=day))

        assert store.remove_loaded_before(day) == 2
        assert store.remove_loaded_before(day) == 0

        assert store.get(older) is None
        assert store.get(old_and_dead) is None
        assert store.get(that_day) is not None

    @pytest.mark.parametrize("character", ["\x00", "\ud800"])
    def test_a_failed_source_can_hold_any_character(
        self, store: FailedSourceStore, character: str
    ) -> None:
        store.upsert(replace(waiting(), raw=raw(f"Before{character}after")))

        saved = store.get(FIRST)
        assert saved is not None
        assert saved.raw.text.startswith("Before") and saved.raw.text.endswith("after")
