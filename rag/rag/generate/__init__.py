"""Generate: turn one user's profile and the index into a cited Markdown briefing.

A `Retriever` finds the sources, a `Writer` drafts from them, and a `Renderer`
turns the draft into Markdown that can only cite those sources.
"""

from rag.generate.pipeline import GeneratePipeline

__all__ = ["GeneratePipeline"]
