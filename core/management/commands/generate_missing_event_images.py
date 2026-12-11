"""Give every listed event without an image an AI image (#123).

One-off backfill that is safe to run again: it only picks events whose image
is still empty or the default bulldog, never overwrites an image, uses the
shared Yale illustration style (#122) and stops at the app-wide daily AI cap
(core.ai_limits). Run with --dry-run first.
"""

import logging

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core import ai_limits, llm, photo_storage
from core.event_import import enrichment
from core.models import DEFAULT_EVENT_IMAGE, AIUsage, Event

logger = logging.getLogger(__name__)
NO_IMAGE = ("", DEFAULT_EVENT_IMAGE)


def positive_int(value):
    number = int(value)
    if number < 1:
        raise ValueError("must be at least 1")
    return number


def missing_image_events(now):
    """Listed events (not ended yet) that still have no image, soonest first."""
    return Event.objects.filter(image__in=NO_IMAGE, end_at__gte=now).order_by("start_at", "pk")


class Command(BaseCommand):
    help = "Generate Yale-style AI images for listed events that have none. Never overwrites an image."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true",
                            help="List the events and today's AI budget; make no AI calls and change nothing.")
        parser.add_argument("--limit", type=positive_int, default=None,
                            help="Make at most this many AI image calls.")

    def handle(self, *args, **options):
        # Printed first, also on --dry-run, so a wrong local .env value shows before any upload (#155).
        self.stdout.write(f"Target bucket: {settings.SUPABASE_EVENT_PHOTO_BUCKET}")
        now = timezone.now()
        limit = options["limit"]
        events = list(missing_image_events(now).only("pk", "name", "description", "start_at", "image"))
        remaining = ai_limits.global_remaining(now)
        planned = min(len(events), remaining, limit if limit is not None else len(events))
        self.stdout.write(
            f"{len(events)} listed event(s) without an image. "
            f"App-wide AI calls left today: {remaining}. Will generate up to {planned}."
        )

        if options["dry_run"]:
            for event in events[:planned]:
                self.stdout.write(f"  would generate: #{event.pk} {event.start_at:%Y-%m-%d} {event.name}")
            self.stdout.write("Dry run: no AI calls made, nothing changed.")
            return

        if not llm.image_configured():
            raise CommandError("AI image generation is not configured (OPENROUTER_API_KEY / OPENROUTER_IMAGE_MODEL).")
        if not photo_storage.configured():
            raise CommandError("Event image storage is not configured (SUPABASE_STORAGE_URL / SUPABASE_STORAGE_KEY).")

        counts = {"generated": 0, "failed": 0, "skipped_has_image": 0}
        calls = 0
        stopped_at_cap = False
        for event in events:
            if limit is not None and calls >= limit:
                break
            # An image may have been added since the list was read; don't spend a call on it.
            if not Event.objects.filter(pk=event.pk, image__in=NO_IMAGE).exists():
                counts["skipped_has_image"] += 1
                continue
            try:
                ai_limits.reserve_system(AIUsage.Kind.IMAGE_GENERATION)
            except ai_limits.LimitReached as exc:
                stopped_at_cap = True
                self.stdout.write(self.style.WARNING(f"Stopped: {exc}"))
                break
            calls += 1
            try:
                saved = enrichment.generate_event_image(event, key_prefix="events/generated")
            except Exception as exc:  # one failure must not stop the rest
                counts["failed"] += 1
                logger.warning("generate_missing_event_images failed event=%s type=%s",
                               event.pk, type(exc).__name__)
                self.stdout.write(f"  failed: #{event.pk} {event.name} ({type(exc).__name__})")
                continue
            if saved:
                counts["generated"] += 1
                self.stdout.write(f"  generated: #{event.pk} {event.name}")
            else:
                counts["skipped_has_image"] += 1
                self.stdout.write(f"  skipped (got an image meanwhile): #{event.pk} {event.name}")

        left = missing_image_events(timezone.now()).count()
        summary = ", ".join(f"{name}={value}" for name, value in counts.items())
        self.stdout.write(
            f"Done: ai_calls={calls}, {summary}, stopped_at_cap={stopped_at_cap}, "
            f"still_without_image={left}."
        )
