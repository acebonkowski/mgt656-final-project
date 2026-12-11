"""
Per-user AI usage limits (#36).

Call reserve() before every OpenRouter request. It raises LimitReached when a
limit is hit, otherwise it records the call (also when the request later
fails: it still used credits). Limits come from settings (environment
variables) and days run midnight to midnight in America/New_York.

Built to be shared: #31's AI image generation can add its own Kind and call
reserve() the same way.
"""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone

from core.models import AIUsage

NEW_YORK = ZoneInfo("America/New_York")


class LimitReached(Exception):
    """The message is safe to show to the user."""


# Live voice previews (#194): one per ~2.5 s of a recording of at most 30 s.
PREVIEWS_PER_VOICE_MESSAGE = 12
PREVIEWS_PER_MINUTE = 30
# Previews stop while the app-wide cap has this many calls or fewer left, so the
# final transcription and the search itself keep working.
PREVIEW_GLOBAL_RESERVE = 20


def start_of_day(now):
    local = now.astimezone(NEW_YORK)
    return datetime.combine(local.date(), time.min, tzinfo=NEW_YORK)


def is_exempt(user):
    """Graders (seeded accounts) and staff skip the per-user limits."""
    email = (user.email or user.get_username() or "").strip().lower()
    return user.is_staff or email in {e.lower() for e in settings.GRADER_EMAILS}


def check(user, kind, now=None):
    """Raise LimitReached if `user` may not make another `kind` call now."""
    now = now or timezone.now()
    today = start_of_day(now)

    used_today = AIUsage.objects.filter(created_at__gte=today).count()
    if used_today >= settings.AI_GLOBAL_DAILY_LIMIT:
        raise LimitReached(
            "AI search has reached today's limit for the whole app. "
            "Try again tomorrow; manual search still works."
        )
    if kind == AIUsage.Kind.VOICE_PREVIEW:
        _check_preview(user, now, today, settings.AI_GLOBAL_DAILY_LIMIT - used_today)
        return
    if is_exempt(user):
        return

    # A voice message is transcribed, then searched: its transcription has its own
    # counters (same limits), so it doesn't use up two search messages (#194).
    voice = AIUsage.Kind.VOICE_TRANSCRIPTION
    mine = AIUsage.objects.filter(user=user).exclude(kind=AIUsage.Kind.VOICE_PREVIEW)
    mine = mine.filter(kind=voice) if kind == voice else mine.exclude(kind=voice)
    if mine.filter(created_at__gte=now - timedelta(minutes=1)).count() >= settings.AI_SEARCH_PER_MINUTE_LIMIT:
        raise LimitReached("You're sending messages quickly. Wait a minute and try again.")
    if mine.filter(created_at__gte=today).count() >= settings.AI_SEARCH_DAILY_LIMIT:
        what = "voice messages" if kind == voice else "AI searches"
        raise LimitReached(
            f"You've used today's {settings.AI_SEARCH_DAILY_LIMIT} {what}. "
            "Try again tomorrow; manual search still works."
        )
    if kind == AIUsage.Kind.IMAGE_SEARCH and (
        mine.filter(kind=AIUsage.Kind.IMAGE_SEARCH, created_at__gte=today).count()
        >= settings.AI_IMAGE_SEARCH_DAILY_LIMIT
    ):
        raise LimitReached(
            f"You've used today's {settings.AI_IMAGE_SEARCH_DAILY_LIMIT} image searches. "
            "You can still type or say what you're looking for."
        )


def _check_preview(user, now, today, global_left):
    """Live previews have their own budget and give way to real messages (#194)."""
    if global_left <= PREVIEW_GLOBAL_RESERVE:
        raise LimitReached("Live transcript paused to save today's AI budget.")
    if is_exempt(user):
        return
    mine = AIUsage.objects.filter(user=user, kind=AIUsage.Kind.VOICE_PREVIEW)
    if mine.filter(created_at__gte=now - timedelta(minutes=1)).count() >= PREVIEWS_PER_MINUTE:
        raise LimitReached("Live transcript paused for a moment.")
    if mine.filter(created_at__gte=today).count() >= settings.AI_SEARCH_DAILY_LIMIT * PREVIEWS_PER_VOICE_MESSAGE:
        raise LimitReached("Live transcript is used up for today.")


def reserve(user, kind, now=None):
    """Check the limits, then record the call. Raises LimitReached."""
    now = now or timezone.now()
    check(user, kind, now)
    return AIUsage.objects.create(user=user, kind=kind, created_at=now)


def global_remaining(now=None):
    """Calls left today under the app-wide cap (never below zero)."""
    now = now or timezone.now()
    used = AIUsage.objects.filter(created_at__gte=start_of_day(now)).count()
    return max(settings.AI_GLOBAL_DAILY_LIMIT - used, 0)


def reserve_system(kind, now=None):
    """Reserve a call made by the app itself, not for a user (#123).

    Only the app-wide daily cap applies; the call is recorded with no user.
    Raises LimitReached when the cap is used up.
    """
    now = now or timezone.now()
    if not global_remaining(now):
        raise LimitReached("The app-wide daily AI limit is reached. Try again tomorrow.")
    return AIUsage.objects.create(user=None, kind=kind, created_at=now)
