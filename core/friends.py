"""
Friends (#96): queries and actions shared by the Friends page, the header badge
(#81), profiles (#97), friends-only events (#98), friends going (#85) and
invitations (#86).

Two users are friends when a request between them, in either direction, was
accepted. A request the other way round accepts the pending one, so two users
never both have an open request to each other.
"""

import enum

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Exists, F, Func, IntegerField, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce, Lower
from django.utils import timezone

from accounts import usernames
from accounts.models import Profile
from core import people, resend
from core.models import Event, EventAttendance, FriendRequest
from core.visibility import visible_events

Status = FriendRequest.Status


class Relationship(enum.Enum):
    NONE = "none"
    SENT = "sent"          # the viewer asked; pending, or declined without telling them
    RECEIVED = "received"  # the other user asked and the viewer has not answered
    FRIENDS = "friends"


class SendResult(enum.Enum):
    SENT = "sent"
    BECAME_FRIENDS = "became_friends"
    ALREADY_SENT = "already_sent"
    ALREADY_FRIENDS = "already_friends"
    NOT_ALLOWED = "not_allowed"


def _between(a, b):
    return Q(sender=a, recipient=b) | Q(sender=b, recipient=a)


def friend_ids(user):
    """A Q on User matching `user`'s friends, built from two subqueries."""
    accepted = FriendRequest.objects.filter(status=Status.ACCEPTED)
    return (
        Q(pk__in=accepted.filter(sender=user).values("recipient_id"))
        | Q(pk__in=accepted.filter(recipient=user).values("sender_id"))
    )


def friends_of(user):
    return get_user_model().objects.filter(friend_ids(user))


def friends_list(user):
    """The Friends page list (#97): friends sorted by name, profiles selected."""
    return (
        friends_of(user)
        .select_related("profile__program")
        .order_by(Lower("profile__display_name"), "profile__username")
    )


def attendance_visible_to(viewer, attendee):
    """
    Whether `viewer` may see which events `attendee` is going to (#41, #83).

    The attendee's choice is Profile.attendance_visibility (friends, program,
    school or everyone; default everyone). Every place that shows another user's
    going status calls this function, or attendance_visible_q() for many users
    at once, so the rule lives in one place and is enforced on the server.
    """
    if viewer is None or attendee is None:
        return False
    return get_user_model().objects.filter(pk=attendee.pk).filter(attendance_visible_q(viewer)).exists()


def attendance_visible_q(viewer):
    """
    Queryset form of attendance_visible_to(): a Q on User matching the users whose
    going status `viewer` may see. Fails closed: a viewer with no program never
    matches a program or school group, and an anonymous viewer sees only "everyone".
    """
    Choice = Profile.AttendanceVisibility
    # No profile row yet means the default, everyone.
    allowed = Q(profile__isnull=True) | Q(profile__attendance_visibility=Choice.EVERYONE)
    if viewer is None or not viewer.is_authenticated:
        return allowed
    mine = Profile.objects.filter(user=viewer)
    return (
        allowed
        | Q(pk=viewer.pk)
        | (Q(profile__attendance_visibility=Choice.FRIENDS) & friend_ids(viewer))
        | Q(
            profile__attendance_visibility=Choice.PROGRAM,
            profile__program=Subquery(mine.values("program_id")[:1]),
        )
        | Q(
            profile__attendance_visibility=Choice.SCHOOL,
            profile__program__school=Subquery(mine.values("program__school_id")[:1]),
        )
    )


def are_friends(a, b):
    if a is None or b is None or a.pk == b.pk:
        return False
    return FriendRequest.objects.filter(_between(a, b), status=Status.ACCEPTED).exists()


def incoming_request_count(user):
    """Pending requests sent to `user`: the red counters (#81, #96)."""
    return FriendRequest.objects.filter(recipient=user, status=Status.PENDING).count()


def findable_users():
    """Users who finished onboarding and have a username."""
    return (
        get_user_model().objects
        .filter(profile__onboarding_complete=True, is_active=True)
        .exclude(profile__username="")
        .select_related("profile__program")
    )


def find_user(query, viewer):
    """
    The one user whose username or email is exactly `query`, ignoring case, or
    None. No partial matches, so search cannot list the directory. The viewer
    never finds themselves.
    """
    query = (query or "").strip()
    if not query:
        return None
    if "@" in query:
        match = Q(email__iexact=query) | Q(username__iexact=query)  # User.username is the email
    else:
        match = Q(profile__username=usernames.normalize(query))
    return findable_users().filter(match).exclude(pk=viewer.pk).first()


def find_by_username(username):
    return findable_users().filter(profile__username=usernames.normalize(username)).first()


def relationship(viewer, other):
    """(Relationship, the request that decides it or None)."""
    requests = list(FriendRequest.objects.filter(_between(viewer, other)))
    for request in requests:
        if request.status == Status.ACCEPTED:
            return Relationship.FRIENDS, request
    for request in requests:
        if request.sender_id == viewer.pk:
            return Relationship.SENT, request
    for request in requests:
        if request.status == Status.PENDING:
            return Relationship.RECEIVED, request
    # The viewer declined the other user's request: sending again accepts it.
    return Relationship.NONE, None


def send_request(sender, recipient, now=None):
    now = now or timezone.now()
    if recipient is None or sender.pk == recipient.pk:
        return SendResult.NOT_ALLOWED
    try:
        with transaction.atomic():
            rows = {
                r.sender_id: r
                for r in FriendRequest.objects.select_for_update().filter(_between(sender, recipient))
            }
            mine, theirs = rows.get(sender.pk), rows.get(recipient.pk)
            if any(r.status == Status.ACCEPTED for r in rows.values()):
                return SendResult.ALREADY_FRIENDS
            if theirs is not None:
                # They asked first (even if this user declined): accept it.
                theirs.status = Status.ACCEPTED
                theirs.responded_at = now
                theirs.save(update_fields=["status", "responded_at"])
                return SendResult.BECAME_FRIENDS
            if mine is not None:
                return SendResult.ALREADY_SENT
            FriendRequest.objects.create(sender=sender, recipient=recipient, last_sent_at=now)
    except IntegrityError:
        # The same request was created at the same moment.
        return SendResult.ALREADY_SENT
    return SendResult.SENT


def respond(request_id, recipient, accept, now=None):
    """Accept or decline a pending request sent to `recipient`. False if there is none."""
    now = now or timezone.now()
    updated = FriendRequest.objects.filter(
        pk=request_id, recipient=recipient, status=Status.PENDING
    ).update(status=Status.ACCEPTED if accept else Status.DECLINED, responded_at=now)
    return bool(updated)


def resend_request(request_id, sender, now=None):
    """
    Resend `sender`'s request. Returns None on success, or why it was refused.
    A declined request becomes pending again (the sender was never told).
    """
    now = now or timezone.now()
    with transaction.atomic():
        request = (
            FriendRequest.objects.select_for_update()
            .filter(pk=request_id, sender=sender)
            .exclude(status=Status.ACCEPTED)
            .first()
        )
        if request is None:
            return "That request can't be resent."
        refusal = resend.resend_refusal(request.last_sent_at, request.resend_count, now)
        if refusal:
            return refusal
        request.last_sent_at = now
        request.resend_count += 1
        request.status = Status.PENDING
        request.responded_at = None
        request.save(update_fields=["last_sent_at", "resend_count", "status", "responded_at"])
    return None


def received_requests(user):
    return (
        FriendRequest.objects.filter(recipient=user, status=Status.PENDING)
        .select_related("sender__profile__program")
        .order_by("-last_sent_at", "-pk")
    )


def sent_requests(user):
    return (
        FriendRequest.objects.filter(sender=user)
        .exclude(status=Status.ACCEPTED)
        .select_related("recipient__profile__program")
        .order_by("-last_sent_at", "-pk")
    )


def can_view_profile(viewer, other):
    """
    Profiles (#97) are open to friends and to the two users of a pending
    request (either direction). Everyone else gets a 404.
    """
    if viewer.pk == other.pk:
        return True
    state, _ = relationship(viewer, other)
    return state != Relationship.NONE


def upcoming_events_of(friend, viewer, now=None):
    """
    A friend's profile (#97): events that have not ended which the friend hosts
    or answered Going, limited to what the viewer may see (#41). Maybe and Not
    going are left out.
    """
    if not attendance_visible_to(viewer, friend):
        return Event.objects.none()
    now = now or timezone.now()
    going = Q(attendances__user=friend, attendances__status=EventAttendance.Status.GOING)
    return (
        visible_events(Event.objects.filter(end_at__gt=now), viewer)
        .filter(Q(creator=friend) | going)
        .distinct()
        .order_by("start_at", "pk")
    )


def _going_friends(viewer, event_ref):
    """
    Friends going (#85): the viewer's friends who answered Going to the event,
    or who host it (hosts count as going, #84). Maybe and Not going do not
    count, the viewer never counts, and attendance visibility (#83) applies.

    `event_ref` is an event id, or an OuterRef for the per-event map count, so
    the list on the event page and the count on the map use the same rule.
    """
    answered_going = EventAttendance.objects.filter(
        user=OuterRef("pk"), event=event_ref, status=EventAttendance.Status.GOING
    )
    hosting = Event.objects.filter(pk=event_ref, creator=OuterRef("pk"))
    return (
        friends_of(viewer)
        .filter(attendance_visible_q(viewer))
        .filter(Exists(answered_going) | Exists(hosting))
    )


class _Count(Func):
    # COUNT without GROUP BY, so it can be a correlated subquery.
    function = "COUNT"
    output_field = IntegerField()


def with_friends_going(events, viewer):
    """
    Annotate each event with `friends_going`, the number of the viewer's
    friends going (#85), in one query for all events. 0 for logged-out viewers.
    """
    if viewer is None or not viewer.is_authenticated:
        return events.annotate(friends_going=Value(0, output_field=IntegerField()))
    count = _going_friends(viewer, OuterRef(OuterRef("pk"))).annotate(n=_Count(F("pk"))).values("n")
    return events.annotate(friends_going=Coalesce(Subquery(count), 0))


PIN_FRIENDS_LIMIT = 3  # avatars on a map pin before only the number shows (#114)


def friends_going_people(event_ids, viewer, limit=PIN_FRIENDS_LIMIT):
    """
    The first `limit` friends going to each event, for the avatars on map
    pins (#114): {event_id: [person, ...]}, sorted by name like the event page.

    Same rule as _going_friends() (accepted friends who answered Going or host
    the event, attendance visibility), in two queries for all events. Callers
    pass only ids of events the viewer may see (core.visibility).
    """
    event_ids = list(event_ids)
    if viewer is None or not viewer.is_authenticated or not event_ids:
        return {}
    friends = friends_of(viewer).filter(attendance_visible_q(viewer))
    going = {event_id: {} for event_id in event_ids}
    attendances = EventAttendance.objects.filter(
        event_id__in=event_ids, status=EventAttendance.Status.GOING, user__in=friends,
    ).select_related("user__profile")
    for attendance in attendances:
        going[attendance.event_id][attendance.user_id] = attendance.user
    hosted = Event.objects.filter(pk__in=event_ids, creator__in=friends).select_related("creator__profile")
    for event in hosted:
        going[event.pk][event.creator_id] = event.creator

    def sort_key(user):
        profile = getattr(user, "profile", None)
        return ((profile.display_name if profile else "").lower(), profile.username if profile else "")

    return {
        event_id: [people.pin_person(user) for user in sorted(users.values(), key=sort_key)[:limit]]
        for event_id, users in going.items()
        if users
    }


def friends_going_to(event, viewer):
    """The friends going to one event (#85), sorted by name, for the event page."""
    if viewer is None or not viewer.is_authenticated:
        return []
    return list(
        _going_friends(viewer, event.pk)
        .select_related("profile")
        .order_by(Lower("profile__display_name"), "profile__username")
    )
