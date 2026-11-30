"""Which code may import which (ADR 0006).

The app is a separate project with its own venv, so importing it from here
fails anyway. These tests keep the two rules a shared venv can't enforce: the
`rag` package never imports the `brief` command, and nothing here imports a web
framework.

The stores can be swapped (ADR 0001), so only their implementations import a
database client. LangChain stays inside the implementations that use it (ADR 0007).
"""

import ast
from pathlib import Path

import pytest

PROJECT = Path(__file__).parents[1]
WEB = {"app", "fastapi", "starlette"}
DATABASE_CLIENTS = {"psycopg", "qdrant_client"}
STORE_IMPLEMENTATIONS = {
    "rag/postgres.py",
    "rag/qdrant.py",
    "rag/index/runs.py",
    "rag/index/retries.py",
}
LANGCHAIN = {"langchain_core", "langchain_openai", "langsmith"}
LANGCHAIN_IMPLEMENTATIONS = {
    "rag/openai.py",
    "rag/generate/write.py",
    "rag/index/enrich.py",
}


def imported_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text())
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return {name.split(".")[0] for name in names}


def modules(package: str) -> list[Path]:
    return sorted((PROJECT / package).rglob("*.py"))


def label(path: Path) -> str:
    return str(path.relative_to(PROJECT))


@pytest.mark.parametrize("path", modules("rag"), ids=label)
def test_the_rag_package_never_imports_the_brief_command_or_the_app(path: Path) -> None:
    assert imported_roots(path).isdisjoint(WEB | {"brief"})


@pytest.mark.parametrize("path", modules("brief"), ids=label)
def test_the_brief_command_never_imports_the_app(path: Path) -> None:
    assert imported_roots(path).isdisjoint(WEB)


@pytest.mark.parametrize("path", [*modules("rag"), *modules("brief")], ids=label)
def test_only_the_store_implementations_import_a_database_client(path: Path) -> None:
    if label(path) not in STORE_IMPLEMENTATIONS:
        assert imported_roots(path).isdisjoint(DATABASE_CLIENTS)


@pytest.mark.parametrize("path", [*modules("rag"), *modules("brief")], ids=label)
def test_only_the_implementations_that_use_it_import_langchain(path: Path) -> None:
    if label(path) not in LANGCHAIN_IMPLEMENTATIONS:
        assert imported_roots(path).isdisjoint(LANGCHAIN)
