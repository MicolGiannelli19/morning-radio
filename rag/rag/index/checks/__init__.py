"""Source checks (ADR 0003, I13): everything that decides whether a source can be used.

The pipeline calls `Checks.run(hook, source)` at four fixed points and nothing
else. To add a check, write a `Check` class (or an `AsOfCheck`, if it compares
dates) registered with `@registry.register` and give it an entry in
`checks.toml`. No pipeline code changes.
"""

# Importing a module of checks is what registers them.
from rag.index.checks import after_clean, after_date, after_enrich, on_load
from rag.index.checks.base import (
    AsOfCheck,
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
    "AsOfCheck",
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
    "after_date",
    "after_enrich",
    "load_checks",
    "on_load",
    "registry",
]
