"""The window (I14): how far back anything is kept, or drawn on by a briefing."""

import calendar
from datetime import date


def window_start(as_of: date) -> date:
    """The first day of the longest window ending on `as_of`: the same day a month before.

    A day the month before doesn't have gives that month's last day.
    """
    year, month = (
        (as_of.year, as_of.month - 1) if as_of.month > 1 else (as_of.year - 1, 12)
    )
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(as_of.day, last_day))
