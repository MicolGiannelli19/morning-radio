"""How the notebooks show a scenario's input and output, as Markdown."""

from collections.abc import Iterable, Sequence

from IPython.display import Markdown

CUT_AT = 40


def markdown(parts: Iterable[str]) -> Markdown:
    return Markdown("\n\n".join(parts))


def fenced(text: str, language: str = "") -> str:
    return f"```{language}\n{text.strip()}\n```"


def table(
    header: Sequence[str], rows: Iterable[Sequence[object]], *, cut: Iterable[str] = ()
) -> str:
    """A Markdown table. The columns in `cut` are shortened, and blank text shows as a string."""
    cut = set(cut)

    def cell(name: str, value: object) -> str:
        shown = value if isinstance(value, str) else repr(value)
        if not shown.strip():
            return f"`{shown!r}`".replace("'", '"')
        shown = " ".join(shown.split())
        if name in cut and len(shown) > CUT_AT:
            shown = shown[:CUT_AT] + "…"
        return shown.replace("|", "\\|")

    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    lines += [
        "| " + " | ".join(cell(h, v) for h, v in zip(header, row, strict=True)) + " |"
        for row in rows
    ]
    return "\n".join(lines)
