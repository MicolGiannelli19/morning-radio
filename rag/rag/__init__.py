"""The pipelines behind `brief`: Index now, Generate later.

Shared by both: the Source and vector records (`models`), the stores Index
writes and Generate searches (`stores`), and the embedder (`embed`). Each
pipeline has its own subpackage.

This package never imports the `brief` command, FastAPI or the app. It takes
its inputs as arguments and returns its results, so it can be tested without
a database (ADR 0006).
"""
