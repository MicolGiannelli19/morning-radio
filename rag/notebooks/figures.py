"""The pictures the notebooks draw. They show values they are given and compute none."""

from collections.abc import Mapping, Sequence
from datetime import date

import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import FancyBboxPatch

SURFACE, INK, MUTED, GREY = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3de"
BLUE, PALE_BLUE = "#2a78d6", "#cde2fb"
DIVERGING = LinearSegmentedColormap.from_list("", ["#d03b3b", "#f0efec", BLUE])

STEPS = ("Load", "Clean", "Date", "Enrich", "Chunk", "Embed", "Group", "Store")
GENERATE_STEPS = ("Retrieve", "Write", "Render")
CHECKED = ("Load", "Clean", "Date", "Enrich")
VERDICTS = {
    "pass": "#d5efd5",
    "reject": "#f6cccc",
    "fail": "#fbe0d4",
    "flag": "#fdebc4",
    "skip": GREY,
}


def _axes(width: float, height: float, title: str = "") -> Axes:
    _, axes = plt.subplots(
        figsize=(width, height), dpi=110, facecolor=SURFACE, layout="constrained"
    )
    axes.set_facecolor(SURFACE)
    axes.spines[:].set_visible(False)
    axes.tick_params(length=0, colors=MUTED, labelsize=9)
    if title:
        axes.set_title(title, loc="left", color=INK, fontsize=11, pad=10)
    return axes


def _box(axes: Axes, x: float, y: float, w: float, text: str, fill: str) -> None:
    axes.add_patch(
        FancyBboxPatch(
            (x, y - 0.3), w, 0.6, "round,pad=0,rounding_size=0.1", fc=fill, ec="none"
        )
    )
    ink = "white" if fill == BLUE else INK
    size = min(9, 450 / max(1, len(text)))  # Long text shrinks to fit its box.
    axes.text(x + w / 2, y, text, ha="center", va="center", color=ink, fontsize=size)


def steps(current: str = "", names: Sequence[str] = STEPS) -> None:
    """Every step of a pipeline in order, with the current one filled in.

    Index's steps by default. Only those in `CHECKED` have checks after them.
    """
    axes = _axes(
        10 * len(names) / len(STEPS), 1.3 if set(names) & set(CHECKED) else 0.8
    )
    for i, step in enumerate(names):
        _box(axes, i, 0, 0.8, step, BLUE if step == current else GREY)
        if i:
            axes.annotate(
                "",
                (i, 0),
                (i - 0.2, 0),
                arrowprops={"arrowstyle": "->", "color": MUTED},
            )
        if step in CHECKED:
            _box(axes, i, -0.8, 0.8, "checks", BLUE if current == "checks" else GREY)
    checked = bool(set(names) & set(CHECKED))
    axes.set(xlim=(-0.1, len(names)), ylim=(-1.2 if checked else -0.4, 0.4))
    axes.axis("off")
    plt.show()


def flow(title: str, links: Sequence[tuple[str, str]]) -> None:
    """Arrows from each thing on the left to the one it becomes on the right."""
    lefts = list(dict.fromkeys(left for left, _ in links))
    rights = list(dict.fromkeys(right for _, right in links))
    rows = max(len(lefts), len(rights))
    axes = _axes(10, 0.55 * rows + 0.5, title)

    def heights(names: list[str]) -> dict[str, float]:
        gap = rows / len(names)
        return {name: rows - (i + 0.5) * gap for i, name in enumerate(names)}

    left_at, right_at = heights(lefts), heights(rights)
    for left, y in left_at.items():
        _box(axes, 0, y, 4.6, left, GREY)
    for right, y in right_at.items():
        _box(axes, 5.4, y, 4.6, right, PALE_BLUE)
    for left, right in links:
        axes.annotate(
            "",
            (5.4, right_at[right]),
            (4.6, left_at[left]),
            arrowprops={"arrowstyle": "->", "color": MUTED},
        )
    axes.set(xlim=(0, 10), ylim=(-0.1, rows))
    axes.axis("off")
    plt.show()


def bars(title: str, values: Mapping[str, int]) -> None:
    """One bar per name, with its value at the end."""
    axes = _axes(8, 0.4 * len(values) + 0.6, title)
    drawn = axes.barh(list(values), list(values.values()), height=0.5, color=BLUE)
    axes.bar_label(drawn, padding=4, color=INK, fontsize=9)
    axes.set_ylim(len(values) - 0.5, -0.5)
    axes.set_xticks([])
    axes.set_xlim(0, max(1, *values.values()) * 1.1)
    plt.show()


def verdicts(title: str, rows: Mapping[str, Mapping[str, str]]) -> None:
    """What each check said about each source, and nothing where it didn't run."""
    columns = list(dict.fromkeys(name for row in rows.values() for name in row))
    axes = _axes(10, 0.5 * len(rows) + 0.9, title)
    for y, row in enumerate(rows.values()):
        for x, column in enumerate(columns):
            verdict = row.get(column, "")
            _box(axes, x - 0.46, y, 0.92, verdict, VERDICTS.get(verdict, SURFACE))
    axes.set_xticks(range(len(columns)), columns)
    axes.set_yticks(range(len(rows)), list(rows))
    axes.set(xlim=(-0.5, len(columns) - 0.5), ylim=(len(rows) - 0.5, -0.5))
    plt.show()


def timeline(
    title: str, found: Mapping[str, date], *, window: tuple[date, date]
) -> None:
    """Each published date, over the window briefings may draw from."""
    axes = _axes(10, 0.5 * len(found) + 0.9, title)
    start, end = (day.toordinal() for day in window)
    days = [day.toordinal() for day in found.values()]
    axes.axvspan(start, end, color=PALE_BLUE, alpha=0.5, lw=0)
    axes.scatter(days, list(found), s=70, color=BLUE, zorder=2)
    for name, day, x in zip(found, found.values(), days, strict=True):
        axes.annotate(
            f"{day}",
            (x, name),
            (8, 0),
            textcoords="offset points",
            va="center",
            fontsize=9,
        )
    axes.set_xticks([start, end], [f"{day}" for day in window])
    axes.set_ylim(len(found) - 0.5, -0.5)
    plt.show()


def segments(title: str, lengths: Mapping[str, int]) -> None:
    """One text as a strip, cut where its pieces end."""
    axes = _axes(10, 1.1, title)
    start = 0
    for i, (name, length) in enumerate(lengths.items()):
        fill = PALE_BLUE if i % 2 else BLUE
        axes.barh(0, length, left=start, height=0.5, color=fill, ec=SURFACE, lw=2)
        ink = INK if i % 2 else "white"
        axes.text(
            start + length / 2, 0, name, ha="center", va="center", color=ink, fontsize=8
        )
        start += length
    axes.set_yticks([])
    axes.set_xlabel("characters", color=MUTED, fontsize=9)
    plt.show()


def heatmap(
    title: str,
    values: Sequence[Sequence[float]],
    *,
    rows: Sequence[str],
    columns: Sequence[str],
) -> None:
    """Numbers from -1 (red) to 1 (blue), written in their cells."""
    axes = _axes(8, 0.5 * len(rows) + 1.2, title)
    axes.imshow(values, cmap=DIVERGING, vmin=-1, vmax=1, aspect="auto")
    for y, row in enumerate(values):
        for x, value in enumerate(row):
            ink = "white" if abs(value) > 0.6 else INK
            axes.text(
                x, y, f"{value:.2f}", ha="center", va="center", color=ink, fontsize=8
            )
    axes.set_xticks(range(len(columns)), columns)
    axes.set_yticks(range(len(rows)), rows)
    plt.show()
