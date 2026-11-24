"""The stores, as fixtures: the in-memory ones, and the real ones where they are running.

The real stores are the Compose services (`make stores`), or whatever the two
`INDEX_TEST_*` variables point at. Tests never use the stores `brief` is set up
with: they make a database and collections of their own, and remove them after.

Where a real store isn't running its tests are skipped, unless `REQUIRE_STORES`
is set, as `make test` does, so that they can't be skipped by accident.
"""

import os
import uuid
from collections.abc import Iterator
from typing import NoReturn

import langsmith.utils
import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from qdrant_client import QdrantClient

from brief.config import settings
from rag import postgres
from rag.index.runs import InMemoryRunStore, PostgresRunStore, RunStore
from rag.postgres import PostgresSourceRecordStore
from rag.qdrant import QdrantVectorStore
from rag.stores import (
    InMemorySourceRecordStore,
    InMemoryVectorStore,
    SourceRecordStore,
    VectorStore,
)

DATABASE_URL = os.environ.get(
    "INDEX_TEST_DATABASE_URL",
    f"postgresql://index@127.0.0.1:{os.environ.get('INDEX_DB_PORT', 5433)}/index",
)
QDRANT_URL = os.environ.get(
    "INDEX_TEST_QDRANT_URL",
    f"http://127.0.0.1:{os.environ.get('QDRANT_PORT', 6333)}",
)


def _not_running(what: str) -> NoReturn:
    message = f"{what} isn't running: start it with `make stores`"
    if os.environ.get("REQUIRE_STORES"):
        pytest.fail(message)
    pytest.skip(message)


@pytest.fixture(autouse=True)
def offline_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever the developer's `.env` says, `brief` uses the in-memory stores and calls no one.

    An implementation that is given a fake OpenAI server of its own still can't
    be sent to another one, or traced, by the environment.
    """
    monkeypatch.setattr(settings, "INDEX_DATABASE_URL", None)
    monkeypatch.setattr(settings, "QDRANT_URL", None)
    monkeypatch.setattr(settings, "QDRANT_API_KEY", None)
    monkeypatch.setattr(settings, "OPENAI_API_KEY", None)
    for name in ("OPENAI_BASE_URL", "OPENAI_API_BASE", "OPENAI_PROXY"):
        monkeypatch.delenv(name, raising=False)
    for name in ("TRACING", "TRACING_V2"):
        monkeypatch.setenv(f"LANGSMITH_{name}", "false")
        monkeypatch.setenv(f"LANGCHAIN_{name}", "false")
    langsmith.utils.get_env_var.cache_clear()  # type: ignore[attr-defined]


@pytest.fixture(scope="session")
def postgres_server() -> Iterator[psycopg.Connection]:
    try:
        server = psycopg.connect(DATABASE_URL, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError:
        _not_running("Postgres")
    with server:
        yield server


@pytest.fixture
def empty_database(postgres_server: psycopg.Connection) -> Iterator[str]:
    """The URL of a database with nothing in it."""
    name = f"test_{uuid.uuid4().hex}"
    create = sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name))
    drop = sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name))
    postgres_server.execute(create)
    yield make_conninfo(DATABASE_URL, dbname=name)
    postgres_server.execute(drop)


@pytest.fixture
def database(empty_database: str) -> Iterator[postgres.Connection]:
    """A database with the tables and no rows."""
    with postgres.connect(empty_database) as connection:
        postgres.migrate(connection)
        yield connection


@pytest.fixture(scope="session")
def qdrant_server() -> Iterator[QdrantClient]:
    client = QdrantClient(url=QDRANT_URL, timeout=10, check_compatibility=False)
    try:
        client.get_collections()
    except Exception:  # The client has one error per way to be unreachable.
        _not_running("Qdrant")
    yield client
    client.close()


@pytest.fixture
def qdrant_url(request: pytest.FixtureRequest) -> str:
    request.getfixturevalue("qdrant_server")  # Skips the test if it isn't running.
    return QDRANT_URL


@pytest.fixture
def collection(qdrant_server: QdrantClient) -> Iterator[str]:
    """The name of a collection that doesn't exist yet."""
    name = f"test_{uuid.uuid4().hex}"
    yield name
    qdrant_server.delete_collection(name)


@pytest.fixture(params=["memory", "postgres"])
def records(request: pytest.FixtureRequest) -> SourceRecordStore:
    if request.param == "memory":
        return InMemorySourceRecordStore()
    return PostgresSourceRecordStore(request.getfixturevalue("database"))


@pytest.fixture(params=["memory", "postgres"])
def runs(request: pytest.FixtureRequest) -> RunStore:
    if request.param == "memory":
        return InMemoryRunStore()
    return PostgresRunStore(request.getfixturevalue("database"))


@pytest.fixture(params=["memory", "qdrant", "qdrant offline"])
def vectors(request: pytest.FixtureRequest) -> VectorStore:
    """Offline, `qdrant-client` runs the same calls inside the process."""
    if request.param == "memory":
        return InMemoryVectorStore()
    if request.param == "qdrant":
        client = request.getfixturevalue("qdrant_server")
        name = request.getfixturevalue("collection")
    else:
        client, name = QdrantClient(":memory:"), "test"
    store = QdrantVectorStore(client, collection=name, dimensions=2)
    store.create()
    return store
