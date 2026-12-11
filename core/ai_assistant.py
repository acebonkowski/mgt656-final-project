"""
AI assistant (#172): the fixed texts of the Ask AI chat, in one place.

The greeting, the refusal and the re-engagement prompt are built here on the
server, never by the model, so an off-topic or injected request can't change
what the student sees. The page gets every text from client_texts(); the
JavaScript holds no copies, and the tests import these constants.
"""

from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from accounts.models import Profile
from core.attendance import exclude_not_going
from core.friends import attendance_visible_q, friends_of, with_friends_going
from core.models import Event, EventAttendance
from core.visibility import visible_events

GREETING = "Hi {username}! What would you like to do?"
REFUSAL = (
    "Sorry {username}, I can only help you find events in New Haven. "
    "What would you like to do instead?"
)
REENGAGE = "What would you like to do instead?"
EMPTY_LIST = "No events match."
EMPTY_FRIENDS = "None of your friends have upcoming events yet."
FIND_REQUIRED = "Pick a category or a date first."
VIEW_ALL = "View All"
USERNAME_FALLBACK = "there"

# The four suggestion buttons, in this order: (kind, label). Title Case like every
# other button in the app (core/tests/test_ui_polish.py, TitleCaseTests).
SUGGESTIONS = [
    ("find", "Find an Event"),
    ("today", "Today's Events"),
    ("weekend", "This Weekend's Events"),
    ("friends", "What Are My Friends Doing?"),
]
SUGGESTION_KINDS = [kind for kind, _ in SUGGESTIONS]

# Most events one answer lists; "View all" opens the rest in the filters.
SUGGESTION_LIMIT = 5

# Every suggestion answer comes with a message (#192). "{where}" is "today",
# "this weekend" or "that match"; the friends' list never mentions a total (#172).
FOUND_ONE = "I found 1 event {where}."
FOUND_MANY = "I found {total} events {where}."
FIRST_SHOWN = " Here are the first {shown}."
FRIENDS_ONE = "Here's the next event your friends are going to."
FRIENDS_MANY = "Here are the next {shown} events your friends are going to."
NONE_TODAY = "There are no events today."
NONE_WEEKEND = "There are no events this weekend."
SUGGESTION_WHERE = {"today": "today", "weekend": "this weekend", "find": "that match"}


def display_username(user):
    """The user's Profile.username, or "there" when it is blank or missing."""
    if user is None or not user.is_authenticated:
        return USERNAME_FALLBACK
    try:
        username = user.profile.username
    except Profile.DoesNotExist:
        username = ""
    return username or USERNAME_FALLBACK


def greeting(user):
    return GREETING.format(username=display_username(user))


def refusal(user):
    return REFUSAL.format(username=display_username(user))


def client_texts(user):
    """Everything the chat needs to say without the model, for the page's JSON block."""
    return {
        "greeting": greeting(user),
        "reengage": REENGAGE,
        "empty": EMPTY_LIST,
        "empty_friends": EMPTY_FRIENDS,
        "find_required": FIND_REQUIRED,
        "view_all": VIEW_ALL,
        "limit": SUGGESTION_LIMIT,
        "suggestions": [{"kind": kind, "label": label} for kind, label in SUGGESTIONS],
    }


def suggestion_reply(kind, shown, total):
    """The message that comes with a suggestion's events (#192), never empty."""
    if kind == "friends":
        if not shown:
            return EMPTY_FRIENDS
        return FRIENDS_ONE if shown == 1 else FRIENDS_MANY.format(shown=shown)
    if not total:
        return {"today": NONE_TODAY, "weekend": NONE_WEEKEND}.get(kind, EMPTY_LIST)
    where = SUGGESTION_WHERE[kind]
    if kind == "find" and total == 1:
        where = "that matches"
    reply = FOUND_ONE.format(where=where) if total == 1 else FOUND_MANY.format(total=total, where=where)
    if total > shown:
        reply += FIRST_SHOWN.format(shown=shown)
    return reply


def capped(events, limit=SUGGESTION_LIMIT):
    """(first `limit` events as a list, number of all matches) for a queryset."""
    total = events.count()
    return list(events[:limit]), total


# "Find an event" (#172): at least one of these must be set.
FIND_FIELDS = ("category", "date_from", "date_to", "time_from", "time_to")


def suggestion_filters(kind, post):
    """
    Search filters (query-parameter shape) for a suggestion button, from fixed
    rules, never the model. None when "Find an event" has no filter at all.
    """
    if kind in ("today", "weekend"):
        return {"when": kind}
    data = {}
    categories = [value for value in post.getlist("category") if value]
    if categories:
        data["category"] = categories
    for field in FIND_FIELDS[1:]:
        value = (post.get(field) or "").strip()
        if value:
            data[field] = value
    return data or None


def friends_events(viewer, now=None):
    """
    "What are my friends doing?" (#172): events that have not ended which a
    friend hosts or answered Going, merged across all friends, earliest first,
    each event once. The same set as the union of friends.upcoming_events_of()
    over the viewer's friends (attendance visibility #83, event visibility #41),
    in one query; events the viewer marked "Not going" are hidden as in search (#84).
    """
    now = now or timezone.now()
    friends = friends_of(viewer).filter(attendance_visible_q(viewer))
    going = EventAttendance.objects.filter(
        event=OuterRef("pk"), user__in=friends, status=EventAttendance.Status.GOING)
    events = (
        visible_events(Event.objects.filter(end_at__gt=now), viewer)
        .filter(Q(creator__in=friends) | Exists(going))
    )
    events = exclude_not_going(events, viewer)
    return with_friends_going(events, viewer).order_by("start_at", "pk")
