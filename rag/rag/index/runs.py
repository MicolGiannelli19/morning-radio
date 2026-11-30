"""Where the records of Index runs are kept, next to the sources they produced (ADR 0001)."""

from dataclasses import asdict
from typing import Protocol

from psycopg.types.json import Jsonb

from rag.index.models import Run, RunCounts
from rag.postgres import Connection


class RunStore(Protocol):
    def save(self, run: Run) -> None:
        """Save the run, replacing any saved run with the same id."""
        ...

    def get(self, run_id: str) -> Run | None: ...


class InMemoryRunStore:
    """Offline fake. Its contents live only as long as the process."""

    def __init__(self) -> None:
        self._by_id: dict[str, Run] = {}

    def save(self, run: Run) -> None:
        self._by_id[run.id] = run

    def get(self, run_id: str) -> Run | None:
        return self._by_id.get(run_id)


class PostgresRunStore:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def save(self, run: Run) -> None:
        self._connection.execute(
            "INSERT INTO run (id, as_of, config, counts, duration_seconds) "
            "VALUES (%(id)s, %(as_of)s, %(config)s, %(counts)s, %(duration_seconds)s) "
            "ON CONFLICT (id) DO UPDATE SET as_of = EXCLUDED.as_of, "
            "config = EXCLUDED.config, counts = EXCLUDED.counts, "
            "duration_seconds = EXCLUDED.duration_seconds",
            asdict(run)
            | {"config": Jsonb(run.config), "counts": Jsonb(asdict(run.counts))},
        )

    def get(self, run_id: str) -> Run | None:
        row = self._connection.execute(
            "SELECT id, as_of, config, counts, duration_seconds FROM run WHERE id = %s",
            [run_id],
        ).fetchone()
        if row is None:
            return None
        return Run(**row | {"id": str(row["id"]), "counts": RunCounts(**row["counts"])})
