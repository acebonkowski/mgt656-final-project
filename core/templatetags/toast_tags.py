"""
Toast messages (#127): split Django messages into toasts (extra_tags="toast")
and the rest, so the toast partial and a page's own message list each show
only theirs, and neither renders an empty list.
"""

from django import template

register = template.Library()

TOAST_TAG = "toast"


def _is_toast(message):
    return TOAST_TAG in (message.extra_tags or "").split()


@register.filter
def toasts(messages):
    return [message for message in messages if _is_toast(message)]


@register.filter
def without_toasts(messages):
    return [message for message in messages if not _is_toast(message)]
