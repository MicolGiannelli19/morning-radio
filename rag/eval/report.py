"""The printed form of an eval result: what ran, its scores, and every output, to read by eye."""

from collections.abc import Mapping

from eval.harness import EvalResult


def _table(rows: Mapping[str, str]) -> list[str]:
    width = max((len(name) for name in rows), default=0)
    return [f"  {name:<{width}}  {value}" for name, value in rows.items()]


def report[Case, Output](result: EvalResult[Case, Output]) -> str:
    lines = [
        f"Eval {result.eval_name} on {result.today.isoformat()} at {result.commit}",
        "",
        "Settings",
        *_table(result.settings),
        "",
        "Scores",
        *_table({name: f"{score:.2f}" for name, score in result.scores.items()}),
        "",
        "Outputs",
    ]
    for case, output in result.outputs:
        lines += [repr(case), f"  -> {output!r}", ""]
    return "\n".join(lines)
