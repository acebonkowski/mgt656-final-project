"""
Host and attendees at the top of the event page and the map's event window
(#120): a host pill, then an attendees pill.

Only logged-in viewers see them, so a shared link does not expose names or
photos. Who is listed follows the same rules as friends going (#85):
Going answers only, attendance visibility (#83) applied, the event itself
already checked with core.visibility by the view.
"""

from django.contrib.auth import get_user_model
from django.db.models import BooleanField, Case, Value, When
from django.db.models.functions import Lower

from core import friends
from core.models import EventAttendance
from core.people import person

AVATARS_IN_PILL = 3  # overlapping photos on the attendees pill


def attendees_of(event, viewer):
    """
    Users who answered Going to `event`, friends first, then by name. The host
    has their own pill, so they are left out even with an old Going row.
    Logged-out viewers get nobody.
    """
    if viewer is None or not viewer.is_authenticated:
        return []
    is_friend = Case(When(friends.friend_ids(viewer), then=Value(True)),
                     default=Value(False), output_field=BooleanField())
    users = (
        get_user_model().objects
        .filter(is_active=True, attendances__event=event,
                attendances__status=EventAttendance.Status.GOING)
        .filter(friends.attendance_visible_q(viewer))  # #83
        .annotate(is_friend=is_friend)
        .select_related("profile__program")
        .order_by("-is_friend", Lower("profile__display_name"), "profile__username", "pk")
    )
    if event.creator_id:
        users = users.exclude(pk=event.creator_id)
    return list(users)


def _host(event, viewer):
    creator = (
        get_user_model().objects.select_related("profile__program")
        .filter(pk=event.creator_id, is_active=True).first()
    )
    if creator is None:
        return None
    host = person(creator)
    host["is_viewer"] = creator.pk == viewer.pk
    host["linked"] = bool(host["username"]) and friends.can_view_profile(viewer, creator)
    return host


def people_context(request, event):
    """Template context for core/_event_people.html."""
    viewer = request.user
    if not viewer.is_authenticated:
        return {"event_host": None, "attendees": [], "attendee_friend_count": 0}
    attendees = []
    for user in attendees_of(event, viewer):
        attendee = person(user)
        attendee["is_friend"] = user.is_friend
        attendee["is_viewer"] = user.pk == viewer.pk
        attendees.append(attendee)
    return {
        "event_host": _host(event, viewer) if event.creator_id else None,
        "attendees": attendees,
        "attendee_avatars": attendees[:AVATARS_IN_PILL],
        "attendee_friend_count": sum(1 for a in attendees if a["is_friend"]),
    }
