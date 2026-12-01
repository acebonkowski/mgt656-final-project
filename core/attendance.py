"""
Going status (#84): queries shared by search, the map and My Events (#82).
"""

from django.db.models import Q
from django.utils import timezone

from core.models import Event, EventAttendance
from core.visibility import visible_events


def exclude_not_going(events, user):
    """Hide the events `user` marked "Not going" (search, map pins, AI results)."""
    if user is None or not user.is_authenticated:
        return events
    # Subquery so both conditions must hold on the SAME attendance row; a
    # two-condition exclude() across a multi-valued relation matches them
    # independently (any user's "Not going" plus this user's any answer).
    hidden = EventAttendance.objects.filter(
        user=user, status=EventAttendance.Status.NOT_GOING
    ).values("event_id")
    return events.exclude(pk__in=hidden)


def upcoming_events(user, now=None):
    """
    My Events > Upcoming (#82): events the user hosts, or answered Going or
    Maybe, that have not ended. Events with no answer or "Not going" are left out.
    """
    now = now or timezone.now()
    answered = Q(
        attendances__user=user,
        attendances__status__in=[EventAttendance.Status.GOING, EventAttendance.Status.MAYBE],
    )
    return (
        visible_events(Event.objects.filter(end_at__gt=now), user)
        .filter(Q(creator=user) | answered)
        .distinct()
        .order_by("start_at", "pk")
    )


def can_answer(user, event, now=None):
    """The dropdown shows only to a logged-in non-host, until the event ends."""
    now = now or timezone.now()
    return (
        user.is_authenticated
        and event.creator_id != user.pk
        and event.end_at > now
    )
