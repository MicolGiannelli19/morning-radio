"""The notebooks run, and the outputs saved in them are what the code gives now.

Cells tagged `live` call the real models, which are paid for and don't answer the same
way twice, so they are left out: the tests stay offline and free.
"""

from copy import deepcopy
from pathlib import Path
from typing import Any

import nbformat
import pytest
from nbclient import NotebookClient

PROJECT = Path(__file__).parents[1]
NOTEBOOKS = sorted((PROJECT / "notebooks").rglob("*.ipynb"))


def outputs(notebook: nbformat.NotebookNode) -> list[Any]:
    """What each code cell shows, without execution counts, timings and log messages.

    The pixels of a picture differ between machines, so only its size counts. The
    cell that draws it also shows the values.
    """
    return [
        [
            {
                kind: kind if kind == "image/png" else shown
                for kind, shown in out.data.items()
            }
            for out in cell.outputs
            if out.output_type != "stream"
        ]
        for cell in notebook.cells
        if cell.cell_type == "code"
    ]


def offline(notebook: nbformat.NotebookNode) -> nbformat.NotebookNode:
    """The notebook without its `live` cells."""
    kept = deepcopy(notebook)
    kept.cells = [
        cell for cell in kept.cells if "live" not in cell.metadata.get("tags", [])
    ]
    return kept


def test_there_are_notebooks_to_check() -> None:
    assert NOTEBOOKS


@pytest.mark.parametrize("path", NOTEBOOKS, ids=lambda path: path.name)
def test_a_notebook_shows_what_its_code_gives(path: Path) -> None:
    saved = offline(nbformat.read(path, as_version=4))  # type: ignore[no-untyped-call]
    fresh = deepcopy(saved)

    NotebookClient(
        fresh, timeout=60, resources={"metadata": {"path": str(path.parent)}}
    ).execute()

    assert outputs(saved) == outputs(fresh), (
        "stale: run `uv run jupyter execute --inplace notebooks/*/*.ipynb`"
    )
