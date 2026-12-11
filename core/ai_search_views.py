"""
AI search endpoints (#36). OpenRouter is called only here on the server, never
from the browser. Every failure returns a friendly JSON error; manual search
keeps working.
"""

import logging

from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from core import ai_assistant, ai_limits, ai_search, llm, voice
from core.models import AIUsage
from core.photo_storage import StorageUnavailable
from core.photo_validation import validate_event_photo
from core.search import EventSearchForm
from core.search_views import events_json

logger = logging.getLogger(__name__)

UNAVAILABLE = "AI search isn't available right now. Try again in a moment; manual search still works."
UNREADABLE = "The AI's answer didn't make sense. Try rephrasing, or use the filters."


def error(message, status, **extra):
    return JsonResponse({"error": message, **extra}, status=status)


@login_required
@never_cache
@require_POST
def ai_search_view(request):
    """POST message=... [image=<file>] -> {intent, reply, filters, notes, count, events}.

    The image (a poster, for example) is read in memory by the upload handler,
    validated and converted, sent to the model and never stored.
    """
    message = (request.POST.get("message") or "").strip()
    upload = request.FILES.get("image")
    # Set by core.upload_handlers while the body is read (above), when the
    # upload is too big or more than one file.
    if getattr(request, "photo_upload_error", None):
        return error(request.photo_upload_error, 400)
    if not message and not upload:
        return error("Type what you're looking for, or attach a poster.", 400)
    if len(message) > ai_search.MAX_MESSAGE_CHARS:
        return error(f"Keep your message under {ai_search.MAX_MESSAGE_CHARS} characters.", 400)
    if not llm.configured():
        return error(UNAVAILABLE, 503)

    image = None
    if upload:
        try:
            image = validate_event_photo(upload)  # (bytes, content_type), HEIC -> JPEG
        except ValidationError as exc:
            return error(exc.messages[0], 400)
        except StorageUnavailable:
            return error("Image search isn't available right now. You can still type.", 503)

    now = timezone.now()
    kind = AIUsage.Kind.IMAGE_SEARCH if image else AIUsage.Kind.SEARCH
    try:
        ai_limits.reserve(request.user, kind, now=now)
    except ai_limits.LimitReached as exc:
        return error(str(exc), 429, limit=True)

    history = request.session.get(ai_search.HISTORY_SESSION_KEY, [])
    try:
        result = ai_search.search(message, history, now=now, image=image, user=request.user)
    except llm.LLMInvalidResponse:
        return error(UNREADABLE, 502)
    except llm.LLMUnavailable:
        return error(UNAVAILABLE, 503)

    if result["intent"] == ai_search.INTENT_OFF_TOPIC:
        # A fixed refusal built here, never the model's text (#172). Nothing is
        # searched and the turn stays out of the history, so it can't steer later turns.
        return JsonResponse({
            "intent": ai_search.INTENT_OFF_TOPIC,
            "reply": ai_assistant.refusal(request.user),
            "filters": {},
            "notes": [],
            "count": 0,
            "total": 0,
            "events": [],
            "view_all": False,
        })

    history = (history + result["history"])[-ai_search.MAX_HISTORY_MESSAGES:]
    request.session[ai_search.HISTORY_SESSION_KEY] = history
    events = events_json(result["events"], request.user)
    return JsonResponse({
        "intent": ai_search.INTENT_SEARCH,
        "reply": result["reply"],
        "filters": result["filters"],
        "notes": result["notes"],
        "count": len(events),
        "total": result["total"],
        "events": events,
        # More than fit: "View all" opens the filters with the same search (#172).
        "view_all": result["total"] > len(events),
    })


@login_required
@never_cache
@require_POST
def ai_suggest_view(request):
    """POST kind=find|today|weekend|friends [+ find filters] -> the capped events (#172).

    Fixed server-side rules, never the model: no OpenRouter call, no usage
    limit and no AIUsage row, so the buttons work when the AI is down or used up.
    """
    kind = request.POST.get("kind", "")
    if kind not in ai_assistant.SUGGESTION_KINDS:
        return error("Choose one of the suggestions.", 400)
    if kind == "friends":
        # Not a search: no filters, and no "View all" (there is no list to open).
        events, total = ai_assistant.capped(ai_assistant.friends_events(request.user))
        events = events_json(events, request.user)
        return JsonResponse({
            "kind": kind,
            "reply": ai_assistant.suggestion_reply(kind, len(events), total),
            "filters": {},
            "count": len(events),
            "total": total,
            "events": events,
            "view_all": False,
        })

    filters = ai_assistant.suggestion_filters(kind, request.POST)
    if filters is None:
        return error(ai_assistant.FIND_REQUIRED, 400)
    form = EventSearchForm(filters, now=timezone.now())
    if not form.is_valid():
        errors = {field: [str(message) for message in messages]
                  for field, messages in form.errors.items()}
        return error(" ".join(" ".join(messages) for messages in errors.values()), 400,
                     errors=errors)
    events, total = ai_assistant.capped(form.search(user=request.user))
    events = events_json(events, request.user)
    return JsonResponse({
        "kind": kind,
        "reply": ai_assistant.suggestion_reply(kind, len(events), total),
        "filters": filters,
        "count": len(events),
        "total": total,
        "events": events,
        "view_all": total > len(events),
    })


@login_required
@never_cache
@require_POST
def ai_search_reset_view(request):
    """"New chat": forget the conversation."""
    request.session.pop(ai_search.HISTORY_SESSION_KEY, None)
    return JsonResponse({"ok": True})


@login_required
@never_cache
@require_POST
def ai_transcribe_view(request):
    """POST audio=<16 kHz mono WAV> [kind=preview] -> {"text": "..."} (#194).

    The final transcription's words go back to the browser, which sends them
    through ai_search_view like a typed message. `kind=preview` transcribes a
    ~2.5 s piece while the user is still speaking, for the live transcript; it
    has its own budget. The recording is read in memory and never stored.
    """
    preview = request.POST.get("kind") == "preview"
    if getattr(request, "photo_upload_error", None):  # too big or several files
        return error(voice.TOO_LONG, 400)
    upload = request.FILES.get("audio")
    if upload is None:
        return error(voice.NOT_WAV, 400)
    data = upload.read(voice.MAX_AUDIO_BYTES + 1)
    try:
        voice.validate_wav(data)
    except ValidationError as exc:
        return error(exc.messages[0], 400)
    if not llm.configured():
        return error(UNAVAILABLE, 503)
    try:
        ai_limits.reserve(request.user, AIUsage.Kind.VOICE_PREVIEW if preview
                          else AIUsage.Kind.VOICE_TRANSCRIPTION)
    except ai_limits.LimitReached as exc:
        return error(str(exc), 429, limit=True)
    try:
        text = voice.transcribe(data, preview=preview)
    except llm.LLMUnavailable:  # also LLMInvalidResponse
        logger.warning("voice transcription failed")
        return error("Voice input isn't available right now. Try again in a moment, or type instead.", 503)
    return JsonResponse({"text": text})
