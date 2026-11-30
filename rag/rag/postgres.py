"""The Index DB: source records in Postgres, the index's source of truth (ADR 0001).

The index has its own Postgres server, apart from the app's. Its schema is the
SQL files in `migrations/`, which `brief index migrate` applies in order.
"""

from dataclasses import asdict, fields
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import DictRow, dict_row
from psycopg.types.json import Jsonb

from rag.models import CheckResult, Source, Status
from rag.stores import require_first_seen_at, storable

MIGRATIONS = Path(__file__).parent / "migrations"

Connection = psycopg.Connection[DictRow]


def connect(url: str) -> Connection:
    """Every statement commits on its own, unless it is inside a `transaction()`."""
    try:
        conninfo_to_dict(url)
    except psycopg.ProgrammingError:
        # The original error quotes the URL, which may hold a password.
        raise ValueError("not a valid Postgres URL") from None
    return psycopg.connect(
        url, autocommit=True, connect_timeout=10, row_factory=dict_row
    )


def pending_migrations(connection: Connection) -> list[str]:
    """The migrations this database hasn't had yet, in order."""
    applied: set[str] = set()
    if _exists(connection, "schema_migration"):
        rows = connection.execute("SELECT name FROM schema_migration")
        applied = {row["name"] for row in rows}
    names = sorted(path.name for path in MIGRATIONS.glob("*.sql"))
    return [name for name in names if name not in applied]


def migrate(connection: Connection) -> list[str]:
    """Apply what is pending, all of it or none of it. Safe to repeat, and to run twice at once."""
    with connection.transaction():
        _lock(connection, "schema_migration")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS schema_migration "
            "(name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        pending = pending_migrations(connection)
        for name in pending:
            connection.execute((MIGRATIONS / name).read_bytes())
            connection.execute("INSERT INTO schema_migration VALUES (%s)", [name])
    return pending


def _exists(connection: Connection, table: str) -> bool:
    found = connection.execute("SELECT to_regclass(%s) AS name", [table]).fetchone()
    return found is not None and found["name"] is not None


def _lock(connection: Connection, name: str) -> None:
    """Wait for anyone else holding `name`, then hold it until the transaction ends."""
    connection.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [name])


# Every field of a Source has the column of the same name, so a new field needs
# a migration. A status has two columns.
_COLUMNS = [*(field.name for field in fields(Source)), "status_reason"]
_NAMES = sql.SQL(", ").join(map(sql.Identifier, _COLUMNS))
_VALUES = sql.SQL(", ").join(map(sql.Placeholder, _COLUMNS))

_SELECT = sql.SQL("SELECT {} FROM source WHERE ").format(_NAMES)
_INSERT = sql.SQL("INSERT INTO source ({}) VALUES ({})").format(_NAMES, _VALUES)
_UPDATE = sql.SQL("UPDATE source SET ({}) = ROW ({}) WHERE id = %(id)s").format(
    _NAMES, _VALUES
)


class PostgresSourceRecordStore:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, source_id: str) -> Source | None:
        return self._one(sql.SQL("id = %s"), source_id)

    def get_by_url(self, url: str) -> Source | None:
        return self._one(sql.SQL("url = %s"), storable(url))

    def upsert(self, source: Source) -> None:
        row = _row_from(source)
        if source.published_at is not None:
            self._make_partition_for(source.published_at)
        with self._connection.transaction():
            _lock(self._connection, source.id)
            saved = self._connection.execute(
                "SELECT first_seen_at FROM source WHERE id = %s", [source.id]
            ).fetchone()
            if saved is None:
                self._connection.execute(_INSERT, row)
            else:
                row["first_seen_at"] = min(row["first_seen_at"], saved["first_seen_at"])
                # If the date changed, this moves the row to its new week.
                self._connection.execute(_UPDATE, row)

    def _one(self, condition: sql.SQL, value: str) -> Source | None:
        row = self._connection.execute(_SELECT + condition, [value]).fetchone()
        return None if row is None else _source_from(row)

    def _make_partition_for(self, published_at: date) -> None:
        """Make the week's partition the first time a source needs it."""
        year, week, weekday = published_at.isocalendar()
        name = f"source_{year}_w{week:02}"
        if _exists(self._connection, name):
            return  # Nearly always, so that saving doesn't wait for a lock.
        monday = published_at - timedelta(days=weekday - 1)
        with self._connection.transaction():
            _lock(self._connection, "source partitions")
            self._connection.execute(
                sql.SQL(
                    "CREATE TABLE IF NOT EXISTS {} PARTITION OF source "
                    "FOR VALUES FROM ({}) TO ({})"
                ).format(sql.Identifier(name), monday, monday + timedelta(days=7))
            )


def _row_from(source: Source) -> dict[str, Any]:
    row = {
        name: storable(value) if isinstance(value, str) else value
        for name in (field.name for field in fields(Source))
        for value in [getattr(source, name)]
    }
    return row | {
        "first_seen_at": require_first_seen_at(source),
        "regions": [storable(region) for region in source.regions],
        "topics": [storable(topic) for topic in source.topics],
        "check_results": Jsonb([asdict(result) for result in source.check_results]),
        "status": source.status.kind if source.status else None,
        "status_reason": source.status.reason if source.status else "",
    }


def _source_from(row: DictRow) -> Source:
    kind, reason = row["status"], row.pop("status_reason")
    return Source(
        **row
        | {
            "id": str(row["id"]),
            "regions": tuple(row["regions"]),
            "topics": tuple(row["topics"]),
            "check_results": tuple(CheckResult(**r) for r in row["check_results"]),
            "status": Status(kind, reason) if kind else None,
        }
    )
