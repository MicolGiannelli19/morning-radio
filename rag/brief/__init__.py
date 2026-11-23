"""The `brief` command: picks each pipeline's components, runs it, and saves results.

It is the only code that touches the App DB, and it does so through the App DB
contract, never by importing the app (ADR 0006).
"""
