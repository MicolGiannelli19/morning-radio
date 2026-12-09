"""The walkthrough notebooks run from top to bottom, offline.

Each one starts with `REAL_MODELS = True`. The test sets it to False, so the
stand-ins are used and nothing is paid for. Their outputs aren't compared: the
input is there to be edited, and the real models answer differently each time.
"""

from pathlib import Path

import nbformat
import pytest
from nbclient import NotebookClient

NOTEBOOKS = sorted((Path(__file__).parents[1] / "notebooks").glob("*.ipynb"))
REAL = "REAL_MODELS = True"


def test_there_are_notebooks_to_check() -> None:
    assert NOTEBOOKS


@pytest.mark.parametrize("path", NOTEBOOKS, ids=lambda path: path.name)
def test_a_notebook_runs_offline(path: Path) -> None:
    notebook = nbformat.read(path, as_version=4)  # type: ignore[no-untyped-call]
    first = next(cell for cell in notebook.cells if cell.cell_type == "code")
    assert REAL in first.source, f"the first code cell should set {REAL}"
    first.source = first.source.replace(REAL, "REAL_MODELS = False")

    NotebookClient(
        notebook, timeout=120, resources={"metadata": {"path": str(path.parent)}}
    ).execute()
