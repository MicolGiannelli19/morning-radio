"""Index: turn raw web sources into Source records and vectors.

Every stage sits behind an interface (a `Protocol` in the stage's module), and
each interface has a simple implementation or an in-memory fake. Later issues
replace those one at a time. The stage order is in `decisions/index-pipeline.md`.
"""

from pipeline.index.pipeline import IndexPipeline

__all__ = ["IndexPipeline"]
