"""
The one US date format the app shows (#121): month, day, year, e.g. "Dec 1, 2026".

Python code calls us_date() / us_datetime(); templates use the |us_date filter
(core/templatetags/date_tags.py); browser code uses usDate() in
core/static/core/dates.js. Machine formats (ISO in .ics, JSON and datetime
attributes, form inputs) stay as they are.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from django.utils import formats, timezone

US_DATE_FORMAT = "M j, Y"  # Dec 1, 2026
TIME_FORMAT = "g:i A"  # 7:00 PM
NEW_YORK = ZoneInfo("America/New_York")


def _local(value):
    if isinstance(value, datetime) and timezone.is_aware(value):
        return value.astimezone(NEW_YORK)
    return value


def us_date(value):
    """'Dec 1, 2026' for a date or datetime (aware datetimes in New York time)."""
    if value in (None, ""):
        return ""
    return formats.date_format(_local(value), US_DATE_FORMAT)


def us_datetime(value):
    """'Dec 1, 2026 · 7:00 PM' for a datetime, in New York time."""
    if value in (None, ""):
        return ""
    local = _local(value)
    return f"{us_date(local)} · {formats.date_format(local, TIME_FORMAT)}"
