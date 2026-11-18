from typing import get_args

import pytest

from pipeline.index import checks
from pipeline.index.models import Source

SOURCE = Source(
    id="s1", url="https://example.com/a", title="t", description="", raw_text="x"
)


def test_there_are_three_fixed_hook_points() -> None:
    assert get_args(checks.Hook) == ("on_load", "after_clean", "after_enrich")


@pytest.mark.parametrize("hook", get_args(checks.Hook))
def test_no_checks_are_registered_yet_so_every_source_passes(hook: checks.Hook) -> None:
    checks.run(hook, SOURCE)  # Raises nothing and leaves the source as it was.
    assert SOURCE == Source(
        id="s1", url="https://example.com/a", title="t", description="", raw_text="x"
    )
