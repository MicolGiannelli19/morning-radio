"""Source checks (ADR 0003, I13): everything that decides whether a source can be used.

The pipeline calls `Checks.run(hook, source)` at three fixed points and nothing
else. To add a check, write a `Check` class registered with `@registry.register`
and give it an entry in `checks.toml`. No pipeline code changes.
"""

# Importing a module of checks is what registers them.
from rag.index.checks import after_clean, on_load
from rag.index.checks.base import (
    Check,
    CheckServices,
    CheckSettings,
    CostTier,
    Hook,
    Registry,
    registry,
)
from rag.index.checks.runner import (
    Checks,
    ChecksConfigError,
    ConfiguredChecks,
    PassEverything,
    load_checks,
)

__all__ = [
    "Check",
    "CheckServices",
    "CheckSettings",
    "Checks",
    "ChecksConfigError",
    "ConfiguredChecks",
    "CostTier",
    "Hook",
    "PassEverything",
    "Registry",
    "after_clean",
    "load_checks",
    "on_load",
    "registry",
]
