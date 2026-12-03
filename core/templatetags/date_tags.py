"""
{{ value|us_date }}: the app's one date format, "Dec 1, 2026" (#121).

expects_localtime makes Django convert aware datetimes to the current time
zone first, so the filter respects {% timezone %} like the built-in |date.
"""

from django import template
from django.utils import formats

from core.dates import US_DATE_FORMAT

register = template.Library()


@register.filter(expects_localtime=True)
def us_date(value):
    if value in (None, ""):
        return ""
    try:
        return formats.date_format(value, US_DATE_FORMAT)
    except AttributeError:
        return ""
