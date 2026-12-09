"""
`python manage.py seed`: demo data and the grader accounts.

Safe to run more than once: it creates or updates, never duplicates. Run it
after every database reset and after the first deploy of an environment.

#6 seeds the two grader accounts. They have no usable password: they log in on
the Welcome screen with the fixed code from GRADER_FIXED_OTP. #7 adds the Yale
schools/programs, fake student profiles and the graders' profile fields here.
"""

from datetime import timedelta
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts import usernames
from accounts.models import Profile
from core import photo_storage
from core.models import DEFAULT_EVENT_IMAGE, Event, ProfilePhoto, Program, SavedSearch
from core.saved_searches import save_search
from core.yale_catalog import seed_catalog

# What the graders see (#164). Usernames are fixed so Kyle can find the accounts.
ADMIN_USERNAME, MEMBER_USERNAME = "kyle", "demo"
COVER_PATH = Path(__file__).resolve().parents[3] / "core/static/core/img/seed-event-cover.jpg"
OLD_SEEDED_USERNAMES = ("demo.admin", "demo.student")  # from #95; replaced, anything else is kept


class Command(BaseCommand):
    help = "Create or update demo data and the grader accounts (safe to run more than once)."

    @transaction.atomic
    def handle(self, *args, **options):
        seed_catalog()
        graders = [
            (settings.GRADER_ADMIN_EMAIL, True),    # admin: staff + superuser, can open /admin
            (settings.GRADER_MEMBER_EMAIL, False),  # member: a regular student
        ]
        for email, is_admin in graders:
            self._seed_grader(email.strip().lower(), is_admin)

        if not settings.GRADER_FIXED_OTP:
            self.stderr.write(self.style.WARNING(
                "GRADER_FIXED_OTP is not set: the grader accounts exist but can't log in."
            ))
        self.stdout.write(self.style.SUCCESS("Seed complete."))

    def _seed_grader(self, email, is_admin):
        user, created = get_user_model().objects.get_or_create(
            username=email, defaults={"email": email}
        )
        user.email = email
        user.is_active = True
        user.is_staff = is_admin
        user.is_superuser = is_admin
        user.set_unusable_password()
        user.save()
        profile, _ = Profile.objects.get_or_create(user=user)
        if not profile.display_name:
            profile.display_name = "Demo administrator" if is_admin else "Demo student"
        self._set_username(profile, ADMIN_USERNAME if is_admin else MEMBER_USERNAME)
        if not profile.program_id:
            profile.program = Program.objects.get(
                school__name="School of Management", name="Master of Business Administration (M.B.A.)")
        profile.onboarding_complete = True
        profile.save()
        self._seed_photo(profile)
        self._seed_event(user, profile)
        self._seed_search(user)
        role = "admin" if is_admin else "member"
        self.stdout.write(f"{'Created' if created else 'Updated'} {role} grader: {email}")

    def _set_username(self, profile, wanted):
        if profile.username == wanted or (profile.username and profile.username not in OLD_SEEDED_USERNAMES):
            return  # already right, or deliberately changed: keep it
        taken = Profile.objects.filter(username__iexact=wanted).exclude(pk=profile.pk).exists()
        if taken or wanted in usernames.RESERVED:
            self.stderr.write(self.style.WARNING(
                f"Username '{wanted}' is not available; left '{profile.username or '(none)'}' as is."))
            return
        profile.username = wanted

    def _seed_photo(self, profile):
        """Give the profile a generated avatar unless it already has one. Needs photo storage."""
        if profile.photo_reference and ProfilePhoto.objects.filter(
                profile=profile, object_key=profile.photo_reference, archived_at=None).exists():
            return
        from PIL import Image, ImageDraw

        image = Image.new("RGB", (256, 256), "#00356B")  # Yale Blue
        draw = ImageDraw.Draw(image)
        draw.ellipse((88, 56, 168, 136), fill="#FFFFFF")
        draw.ellipse((48, 148, 208, 308), fill="#FFFFFF")
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        key = f"profiles/{profile.user_id}/{uuid4().hex}.png"
        try:
            photo_storage.upload(key, buffer.getvalue(), "image/png")
        except photo_storage.StorageUnavailable:
            self.stderr.write(self.style.WARNING(
                "Photo storage is not configured or unavailable: skipped the grader profile photo."))
            return
        ProfilePhoto.objects.filter(profile=profile, archived_at=None).update(archived_at=timezone.now())
        ProfilePhoto.objects.create(profile=profile, object_key=key, content_type="image/png")
        profile.photo_reference = key
        profile.save(update_fields=["photo_reference", "updated_at"])

    def _seed_event(self, user, profile):
        """One event hosted by the account, kept upcoming. Found by a fixed key, so re-runs
        and database resets never duplicate it (a reset leaves the event without a host)."""
        now = timezone.now()
        key = f"grader-{user.username}"
        event = Event.objects.filter(source="seed", external_id=key).first()
        if event and event.end_at >= now:
            if event.creator_id != user.pk:
                event.creator = user
                event.save(update_fields=["creator"])
            self._seed_event_cover(event)
            return
        start = (now + timedelta(days=14)).replace(hour=23, minute=0, second=0, microsecond=0)
        fields = dict(
            name="The Annual Yale SOM Party",
            description="Good times, music and friends. No case studies. Hosted by Prof. Kyle Jensen.",
            category=Event.Category.SOCIAL_COMMUNITY,
            start_at=start, end_at=start + timedelta(hours=2),
            location=f"Yale School of Management, 165 Whitney Ave ({user.username})",
            latitude="41.3166", longitude="-72.9216",
            creator=user, visibility=Event.Visibility.EVERYONE,
        )
        if event:  # keeps its cover image
            for name, value in fields.items():
                setattr(event, name, value)
            event.save()
        else:
            event = Event.objects.create(
                source="seed", external_id=key, image=DEFAULT_EVENT_IMAGE, **fields)
        self._seed_event_cover(event)

    def _seed_event_cover(self, event):
        """Upload the bundled cover once. Without storage the event keeps the default image."""
        if event.image != DEFAULT_EVENT_IMAGE:
            return
        key = f"events/{event.creator_id}/{uuid4().hex}.jpg"
        try:
            photo_storage.upload(key, COVER_PATH.read_bytes(), "image/jpeg",
                                 bucket=settings.SUPABASE_EVENT_PHOTO_BUCKET)
        except photo_storage.StorageUnavailable:
            self.stderr.write(self.style.WARNING(
                "Photo storage is not configured or unavailable: skipped the grader event cover."))
            return
        event.image = key
        event.save(update_fields=["image"])

    def _seed_search(self, user):
        """One recurring search (a saved Ask AI query, #37/#93) if the account has none."""
        if SavedSearch.objects.filter(user=user).exists():
            return
        save_search(user, {"q": "career", "category": ["career_networking"]},
                    label="Career and networking events")
