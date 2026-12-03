"""
Event search endpoint (#35).

Kept apart from core/views.py (#31, #32) so the search work and those PRs
don't edit the same file.
"""

from zoneinfo import ZoneInfo

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.dates import us_datetime
from core.friends import friends_going_people
from core.search import EventSearchForm

NEW_YORK = ZoneInfo("America/New_York")


def event_json(event, friends_going_people=()):
    """
    One search result. The first six keys match #31's map_config.events, so
    the map can draw search results with the same marker code.
    """
    return {
        "id": event.pk,
        "name": event.name,
        "location": event.location,
        "latitude": float(event.latitude),
        "longitude": float(event.longitude),
        "price": event.price_label,
        "friends_going": getattr(event, "friends_going", 0),  # (#85)
        "friends_going_people": list(friends_going_people),  # avatars on the pin (#114)
        "category": event.category,
        "category_label": event.get_category_display(),
        "start_at": event.start_at.astimezone(NEW_YORK).isoformat(),
        "end_at": event.end_at.astimezone(NEW_YORK).isoformat(),
        "start_label": us_datetime(event.start_at),  # "Dec 1, 2026 · 7:00 PM" (#121)
        "image_url": event.image_url,  # the default bulldog when there is none (#79)
        # Same key the map's own event list uses (#32).
        "url": reverse("event_detail", kwargs={"event_id": event.pk}),
        "detail_url": reverse("event_detail", kwargs={"event_id": event.pk}),
        "popup_url": reverse("event_detail_popup", kwargs={"event_id": event.pk}),
    }


def events_json(events, viewer):
    """event_json() for a list, with the friends on each pin in one batch (#114)."""
    events = list(events)
    # Only events with a friend going need the extra queries.
    people = friends_going_people(
        [event.pk for event in events if getattr(event, "friends_going", 0)], viewer)
    return [event_json(event, people.get(event.pk, ())) for event in events]


@login_required
@never_cache
@require_http_methods(["GET"])
def search_events_view(request):
    """GET /events/search/?q=&category=&when=&date_from=&... -> matching events."""
    form = EventSearchForm(request.GET)
    if not form.is_valid():
        errors = {field: [str(message) for message in messages]
                  for field, messages in form.errors.items()}
        return JsonResponse({"errors": errors}, status=400)
    events = events_json(form.search(user=request.user), request.user)
    return JsonResponse({"count": len(events), "events": events})
