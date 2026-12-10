"""Tidy the text of scraped events that were cut mid-word before #167.

Safe to run again. For listed (not ended) scraped events only; events made by
users are never touched, and nothing is overwritten if it changed meanwhile:

- A description that an old import cut at 300 characters is trimmed back to
  the last whole word, and flagged so the event page shows its "more" link.
- A title that an old import cut at 50 characters gets an AI headline (one
  call each, counted against the app-wide daily cap), or, when the AI is not
  available or the cap is used up, is trimmed back to the last whole word.

The AI only sees the cut title and the description, so a backfilled headline
can be weaker than one made at import from the full title. Run with --dry-run
first to review what would change.
"""

import logging
from types import SimpleNamespace

from django.core.management.base import BaseCommand
from django.utils import timezone

from core import ai_limits, llm
from core.event_import import enrichment
from core.models import EVENT_DESCRIPTION_MAX_LENGTH, EVENT_NAME_MAX_LENGTH, AIUsage, Event

logger = logging.getLogger(__name__)
TRAILING = " ,;:-\u2013\u2014"


def positive_int(value):
    number = int(value)
    if number < 1:
        raise ValueError("must be at least 1")
    return number


def scraped_events(now):
    """Listed events made by an importer, soonest first."""
    return Event.objects.exclude(source="").filter(end_at__gte=now).order_by("start_at", "pk")


def cut_by_old_import(text, limit):
    """Old imports cut to exactly `limit` characters ending in "..."; that is the tell."""
    return len(text) == limit and text.endswith("...")


def trim_to_word(text):
    """Drop the last, possibly partial, word before the dots."""
    body = text[:-3]
    if " " in body:
        body = body.rsplit(" ", 1)[0]
    return body.rstrip(TRAILING) + "..."


class Command(BaseCommand):
    help = "Trim scraped descriptions and titles that were cut mid-word, and write AI headlines for the titles."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true",
                            help="List what would change and today's AI budget; make no AI calls, change nothing.")
        parser.add_argument("--limit", type=positive_int, default=None,
                            help="Make at most this many AI headline calls.")

    def handle(self, *args, **options):
        now = timezone.now()
        limit = options["limit"]
        dry_run = options["dry_run"]
        events = list(scraped_events(now).only("pk", "name", "description", "description_truncated", "start_at"))
        descriptions = [e for e in events if not e.description_truncated
                        and cut_by_old_import(e.description, EVENT_DESCRIPTION_MAX_LENGTH)]
        titles = [e for e in events if cut_by_old_import(e.name, EVENT_NAME_MAX_LENGTH)]
        remaining = ai_limits.global_remaining(now)
        ai_ready = llm.configured()
        planned_ai = min(len(titles), remaining if ai_ready else 0, limit if limit is not None else len(titles))
        self.stdout.write(
            f"{len(descriptions)} description(s) and {len(titles)} title(s) were cut by an old import. "
            f"App-wide AI calls left today: {remaining}. Will ask the AI for up to {planned_ai} headline(s)."
        )
        if not ai_ready:
            self.stdout.write(self.style.WARNING("AI is not configured: titles will only be trimmed to a whole word."))

        counts = {"descriptions_fixed": 0, "headlines": 0, "titles_trimmed": 0, "failed": 0, "unchanged": 0}
        for event in descriptions:
            fixed = trim_to_word(event.description)
            self.stdout.write(f"  description #{event.pk}: ...{event.description[-30:]!r} -> ...{fixed[-30:]!r}")
            if dry_run:
                continue
            changed = Event.objects.filter(pk=event.pk, description=event.description).update(
                description=fixed, description_truncated=True)
            counts["descriptions_fixed"] += changed
            counts["unchanged"] += 1 - changed

        calls = 0
        stopped_at_cap = False
        for event in titles:
            trimmed = trim_to_word(event.name)
            use_ai = ai_ready and not stopped_at_cap and (limit is None or calls < limit)
            if dry_run:
                self.stdout.write(f"  title #{event.pk}: {event.name!r} -> "
                                  + ("AI headline (trim fallback: " if use_ai else "trim: ") + repr(trimmed)
                                  + (")" if use_ai else ""))
                continue
            new_name, by_ai = trimmed, False
            if use_ai:
                try:
                    ai_limits.reserve_system(AIUsage.Kind.HEADLINE_GENERATION)
                except ai_limits.LimitReached as exc:
                    stopped_at_cap = True
                    self.stdout.write(self.style.WARNING(f"Stopped asking the AI: {exc}"))
                else:
                    calls += 1
                    try:
                        new_name = enrichment.ai_headline(SimpleNamespace(name=event.name, description=event.description))
                        by_ai = True
                    except Exception as exc:  # one failure must not stop the rest
                        counts["failed"] += 1
                        logger.warning("fix_scraped_text headline_failed event=%s type=%s",
                                       event.pk, type(exc).__name__)
                        self.stdout.write(f"  headline failed, trimming instead: #{event.pk} ({type(exc).__name__})")
            if new_name == event.name:
                counts["unchanged"] += 1
                continue
            changed = Event.objects.filter(pk=event.pk, name=event.name).update(name=new_name)
            if not changed:
                counts["unchanged"] += 1
                continue
            counts["headlines" if by_ai else "titles_trimmed"] += 1
            self.stdout.write(f"  title #{event.pk}: {event.name!r} -> {new_name!r}")

        if dry_run:
            self.stdout.write("Dry run: no AI calls made, nothing changed.")
            return
        summary = ", ".join(f"{name}={value}" for name, value in counts.items())
        self.stdout.write(f"Done: ai_calls={calls}, {summary}, stopped_at_cap={stopped_at_cap}.")
