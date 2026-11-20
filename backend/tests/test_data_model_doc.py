from pathlib import Path

import pytest

from scripts import gen_data_model_doc as gen


def test_data_model_doc_is_current() -> None:
    """docs/data-model.md matches the models and routes.

    If this fails, run `uv run python -m scripts.gen_data_model_doc`.
    """
    assert gen.main(["--check"]) == 0


def test_every_model_has_a_docstring() -> None:
    """The docstring is the model's description in the doc and in /docs."""
    undocumented = [m.__name__ for m in gen.app_models() if not m.__doc__]
    assert undocumented == []


def test_check_fails_and_write_fixes_a_stale_doc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    doc = tmp_path / "data-model.md"
    doc.write_text(
        f"# Hand-written\n\n{gen.DIAGRAM_BEGIN}\nold diagram\n{gen.DIAGRAM_END}\n"
        f"\n## Middle\n\n{gen.BEGIN}\nstale\n{gen.END}\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(gen, "DOC", doc)

    assert gen.main(["--check"]) == 1
    assert gen.main([]) == 0
    assert gen.main(["--check"]) == 0
    text = doc.read_text(encoding="utf-8")
    assert text.startswith("# Hand-written\n\n")
    assert "## Middle" in text
    assert "classDiagram" in text and "old diagram" not in text
    assert "### User" in text and "stale" not in text


def test_doc_without_markers_is_an_error() -> None:
    with pytest.raises(ValueError, match="markers"):
        gen.render("# No markers here")


def test_doc_missing_one_block_is_an_error() -> None:
    with pytest.raises(ValueError, match="DIAGRAM"):
        gen.render(f"{gen.BEGIN}\n{gen.END}\n")
