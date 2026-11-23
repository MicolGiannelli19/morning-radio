"""The Index DB's schema: its migrations, and the partitions sources are kept in."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date
from pathlib import Path
from traceback import format_exception

import pytest

from rag import postgres
from rag.postgres import Connection, PostgresSourceRecordStore
from tests.test_stores import source


def partitions(database: Connection) -> dict[str, int]:
    """Each partition of the source table, with how many sources it holds."""
    rows = database.execute(
        "SELECT c.oid::regclass::text AS name, count(s.id) AS sources "
        "FROM pg_class c JOIN pg_inherits i ON i.inhrelid = c.oid "
        "LEFT JOIN source s ON s.tableoid = c.oid "
        "WHERE i.inhparent = 'source'::regclass GROUP BY 1"
    )
    return {row["name"]: row["sources"] for row in rows}


class TestMigrations:
    def test_a_new_database_gets_every_migration_once(
        self, empty_database: str
    ) -> None:
        with postgres.connect(empty_database) as connection:
            assert postgres.pending_migrations(connection) != []

            applied = postgres.migrate(connection)

            assert applied[0] == "0001_source_and_run.sql"
            assert postgres.pending_migrations(connection) == []
            assert postgres.migrate(connection) == []

    def test_two_migrations_at_once_apply_each_migration_once(
        self, empty_database: str
    ) -> None:
        def run() -> list[str]:
            with postgres.connect(empty_database) as connection:
                return postgres.migrate(connection)

        with ThreadPoolExecutor() as pool:
            jobs = [pool.submit(run) for _ in range(4)]

        applied = [name for job in jobs for name in job.result()]
        assert sorted(applied) == sorted(set(applied)) != []

    def test_a_migration_that_fails_changes_nothing(
        self, empty_database: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "0001_fine.sql").write_text("CREATE TABLE fine (id int);")
        (tmp_path / "0002_broken.sql").write_text("CREATE TABLE broken (id nothing);")
        monkeypatch.setattr(postgres, "MIGRATIONS", tmp_path)

        with postgres.connect(empty_database) as connection:
            with pytest.raises(Exception, match="nothing"):
                postgres.migrate(connection)

            assert len(postgres.pending_migrations(connection)) == 2
            fine = connection.execute("SELECT to_regclass('fine') AS t").fetchone()
            assert fine == {"t": None}


def test_a_url_that_is_not_valid_is_not_repeated_in_the_error() -> None:
    """It may hold a password, and an error can end up in a log."""
    url = "postgres//index:secret@db/index"
    with pytest.raises(ValueError, match="not a valid Postgres URL") as error:
        postgres.connect(url)

    assert "secret" not in "".join(format_exception(error.value))


class TestPartitions:
    def test_sources_published_in_one_week_share_a_partition(
        self, database: Connection
    ) -> None:
        records = PostgresSourceRecordStore(database)
        days = {
            "sunday": date(2025, 5, 4),
            "monday": date(2025, 5, 5),
            "next sunday": date(2025, 5, 11),
        }
        for name, day in days.items():
            records.upsert(source(name, url=name, published_at=day))

        assert partitions(database) == {
            "source_2025_w18": 1,
            "source_2025_w19": 2,
            "source_undated": 0,
        }

    def test_undated_sources_have_a_partition_of_their_own(
        self, database: Connection
    ) -> None:
        records = PostgresSourceRecordStore(database)
        records.upsert(source("dated", url="dated", published_at=date(2025, 5, 5)))
        records.upsert(source("undated", url="undated"))

        assert partitions(database) == {"source_2025_w19": 1, "source_undated": 1}

    def test_a_source_moves_to_the_week_of_its_new_date(
        self, database: Connection
    ) -> None:
        records = PostgresSourceRecordStore(database)
        records.upsert(source())
        records.upsert(source(published_at=date(2025, 5, 5)))
        assert partitions(database) == {"source_2025_w19": 1, "source_undated": 0}

        records.upsert(source(published_at=date(2025, 5, 4)))
        assert partitions(database) == {
            "source_2025_w18": 1,
            "source_2025_w19": 0,
            "source_undated": 0,
        }

    def test_a_week_can_be_dropped_and_used_again(self, database: Connection) -> None:
        """The nightly expiry job will drop weeks (MIC-36)."""
        records = PostgresSourceRecordStore(database)
        records.upsert(source(published_at=date(2025, 5, 5)))
        database.execute("DROP TABLE source_2025_w19")
        assert records.get(source().id) is None

        records.upsert(source(published_at=date(2025, 5, 5)))

        assert partitions(database)["source_2025_w19"] == 1

    def test_one_source_saved_many_times_at_once_is_still_one_source(
        self, database: Connection, empty_database: str
    ) -> None:
        def save(day: int) -> None:
            with postgres.connect(empty_database) as connection:
                PostgresSourceRecordStore(connection).upsert(
                    replace(source(), published_at=date(2025, 5, day))
                )

        with ThreadPoolExecutor() as pool:
            jobs = [pool.submit(save, day) for day in range(1, 29, 3)]
        for job in jobs:
            job.result()

        assert sum(partitions(database).values()) == 1

    def test_saving_to_a_week_that_exists_does_not_wait_for_readers(
        self, database: Connection, empty_database: str
    ) -> None:
        """Making a partition does, and Generate may be reading."""
        records = PostgresSourceRecordStore(database)
        records.upsert(source(published_at=date(2025, 5, 5)))

        with postgres.connect(empty_database) as reader, reader.transaction():
            reader.execute("SELECT count(*) FROM source")
            database.execute("SET lock_timeout = '1s'")
            records.upsert(source(published_at=date(2025, 5, 6)))

        found = records.get(source().id)
        assert found is not None
        assert found.published_at == date(2025, 5, 6)
