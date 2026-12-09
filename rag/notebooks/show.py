"""How the walkthrough notebooks show what a stage gave: tables, text side by side, and three plots.

Display only: every function is given values and computes nothing the pipeline uses.
"""

import html
from collections.abc import Mapping, Sequence

import matplotlib.pyplot as plt
import numpy as np
from IPython.display import HTML, Markdown

CUT_AT = 60
"""Longer cells are shortened, so a table fits on screen."""


def table(rows: Sequence[Mapping[str, object]]) -> Markdown:
    """A Markdown table with one row per mapping and its keys as the header."""
    if not rows:
        return Markdown("*(nothing)*")  # type: ignore[no-untyped-call]
    header = list(rows[0])

    def cell(value: object) -> str:
        shown = " ".join(str(value).split()) if value not in (None, "") else "–"
        if len(shown) > CUT_AT:
            shown = shown[:CUT_AT] + "…"
        return shown.replace("|", "\\|")

    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    lines += ["| " + " | ".join(cell(row[h]) for h in header) + " |" for row in rows]
    return Markdown("\n".join(lines))  # type: ignore[no-untyped-call]


def side_by_side(left_title: str, left: str, right_title: str, right: str) -> HTML:
    """Two texts next to each other, such as a page before and after cleaning."""

    def column(title: str, text: str) -> str:
        return (
            f"<div style='flex:1;min-width:0'><b>{html.escape(title)}</b>"
            f"<pre style='white-space:pre-wrap;font-size:12px'>{html.escape(text)}</pre></div>"
        )

    return HTML(  # type: ignore[no-untyped-call]
        f"<div style='display:flex;gap:16px'>{column(left_title, left)}{column(right_title, right)}</div>"
    )


def chunk_lengths(chunks: Mapping[str, Sequence[str]], *, size: int) -> None:
    """One bar per chunk, grouped by source, with the chunker's size as a line."""
    labels, lengths = [], []
    for source, texts in chunks.items():
        for i, text in enumerate(texts, start=1):
            labels.append(f"{source} #{i}")
            lengths.append(len(text))
    _, axes = plt.subplots(figsize=(8, 0.35 * len(labels) + 1))
    axes.barh(labels, lengths, color="#2a78d6")
    axes.axvline(size, color="#d03b3b", linestyle="--", label=f"chunk size ({size})")
    axes.invert_yaxis()
    axes.set_xlabel("characters")
    axes.legend(loc="lower right")
    axes.set_title("Chunk lengths", loc="left")
    plt.show()


def embedding_map(
    vectors: Mapping[str, Sequence[Sequence[float]]],
    *,
    queries: Mapping[str, Sequence[float]] | None = None,
    title: str = "Chunks, flattened to two dimensions",
) -> None:
    """Every vector as a point, coloured by its group, with queries as stars.

    The vectors are flattened with PCA, the two directions they vary along most.
    Distances on the map are only a rough picture of similarity.
    """
    queries = queries or {}
    groups = list(vectors)
    points = [v for group in groups for v in vectors[group]] + list(queries.values())
    matrix = np.array(points, dtype=float)
    centred = matrix - matrix.mean(axis=0)
    _, _, directions = np.linalg.svd(centred, full_matrices=False)
    flat = centred @ directions[:2].T

    _, axes = plt.subplots(figsize=(7, 5))
    start = 0
    for group in groups:
        end = start + len(vectors[group])
        axes.scatter(flat[start:end, 0], flat[start:end, 1], label=group, s=60)
        start = end
    for i, query in enumerate(queries):
        x, y = flat[start + i]
        axes.scatter([x], [y], marker="*", s=300, color="black")
        axes.annotate(query, (x, y), textcoords="offset points", xytext=(8, 6))
    axes.set_xticks([])
    axes.set_yticks([])
    axes.legend(fontsize=8, loc="best")
    axes.set_title(title, loc="left")
    plt.show()


def scores(by_interest: Mapping[str, Mapping[str, float]], *, min_score: float) -> None:
    """For each interest, the best chunk score of each source, with the cut-off as a line."""
    interests = list(by_interest)
    _, all_axes = plt.subplots(
        len(interests),
        1,
        figsize=(8, 1.6 * len(interests) + 0.5),
        squeeze=False,
        sharex=True,
    )
    for axes, interest in zip(all_axes[:, 0], interests, strict=True):
        found = by_interest[interest]
        names = list(found)
        values = [found[name] for name in names]
        colours = ["#2a78d6" if v >= min_score else "#c9c8c3" for v in values]
        axes.barh(names, values, color=colours)
        axes.axvline(min_score, color="#d03b3b", linestyle="--")
        axes.invert_yaxis()
        axes.set_title(interest, loc="left", fontsize=10)
    all_axes[-1, 0].set_xlabel(
        f"best chunk score (grey: below the cut-off of {min_score})"
    )
    plt.tight_layout()
    plt.show()
