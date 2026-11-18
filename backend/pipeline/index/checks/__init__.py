"""Source checks (ADR 0003, I13).

The pipeline calls `run(hook, source)` at three fixed points and nothing else,
so adding or changing a check never touches pipeline code. The registry, the
config file and the checks themselves come with the checks issue (MIC-33);
until then every source passes.
"""

from typing import Literal

from pipeline.index.models import Source

Hook = Literal["on_load", "after_clean", "after_enrich"]


def run(hook: Hook, source: Source) -> None:
    """Run every check registered at `hook` against `source`. None are registered yet."""
    del hook, source
