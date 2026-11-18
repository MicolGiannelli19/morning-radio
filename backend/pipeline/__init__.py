"""The pipelines behind `brief`: Index now, Generate later.

This package never imports FastAPI or anything from `app`. The `brief` CLI is
the only bridge between it and the app's database.
"""
