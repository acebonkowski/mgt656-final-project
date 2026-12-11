"""
`python manage.py seed`: demo data and the grader accounts.

Safe to run more than once: it creates or updates, never duplicates. Run it
after every database reset and after the first deploy of an environment.

#6 seeds the two grader accounts. They have no usable password: they log in on
the Welcome screen with the fixed code from GRADER_FIXED_OTP. #7 adds the Yale
schools/programs, fake student profiles and the graders' profile fields here.

#172 adds demo friends and "Demo:" events for the AI chat's suggestions, dated
relative to today in New Haven so "Today's events", "This weekend's events" and
"What are my friends doing?" always have something to show. The demo accounts
have no usable password and can't log in.
"""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts import usernames
from accounts.models import Profile
from core import photo_storage
from core.models import (
    DEFAULT_EVENT_IMAGE, Event, EventAttendance, FriendRequest, ProfilePhoto, Program, SavedSearch,
)
from core.saved_searches import save_search
from core.search import quick_pick_dates
from core.yale_catalog import seed_catalog

# What the graders see (#164). Usernames are fixed so Kyle can find the accounts.
ADMIN_USERNAME, MEMBER_USERNAME = "kyle", "demo"
COVER_PATH = Path(__file__).resolve().parents[3] / "core/static/core/img/seed-event-cover.jpg"
OLD_SEEDED_USERNAMES = ("demo.admin", "demo.student")  # from #95; replaced, anything else is kept

# Demo data for the AI chat (#172). Fake people at example.com; usernames use "_"
# because Profile.username allows no "-" (accounts/usernames.py).
NEW_YORK = ZoneInfo("America/New_York")
FRIEND_A, FRIEND_B, STRANGER = "demo-friend-a", "demo-friend-b", "demo-stranger"
DEMO_USERS = {  # key: (email, username, display name)
    FRIEND_A: ("demo-friend-a@example.com", "demo_friend_a", "Demo Friend A"),
    FRIEND_B: ("demo-friend-b@example.com", "demo_friend_b", "Demo Friend B"),
    STRANGER: ("demo-stranger@example.com", "demo_stranger", "Demo Stranger"),
}
WEEKEND_EVENTS = [
    "Demo: Jazz on the Green", "Demo: A Cappella Showcase", "Demo: Open Mic Night",
    "Demo: String Quartet", "Demo: Indie Band Night", "Demo: Choir Concert", "Demo: DJ Set at the Lot",
]
# (key, name, host, friends going, minutes after 10:00, visibility)
FRIEND_EVENTS = [
    ("demo-friends-1", "Demo: Coffee with Friend A", FRIEND_A, (), 0, Event.Visibility.FRIENDS),
    ("demo-friends-2", "Demo: Friend B's Study Group", FRIEND_B, (), 30, Event.Visibility.EVERYONE),
    ("demo-friends-3", "Demo: Career Panel", STRANGER, (FRIEND_A,), 60, Event.Visibility.EVERYONE),
    ("demo-friends-4", "Demo: Pickup Basketball", STRANGER, (FRIEND_B,), 90, Event.Visibility.EVERYONE),
    ("demo-friends-5", "Demo: Pizza Night", STRANGER, (FRIEND_A, FRIEND_B), 120, Event.Visibility.EVERYONE),
    ("demo-friends-6", "Demo: Friend A's Book Club", FRIEND_A, (), 150, Event.Visibility.EVERYONE),
]
DEMO_EVENT_COUNT = len(WEEKEND_EVENTS) + 1 + len(FRIEND_EVENTS) + 1  # + today + stranger's party


ADMIN_DISPLAY_NAME = "Kyle Jensen"
OLD_ADMIN_DISPLAY_NAME = "Demo administrator"


def _keep_password_unusable(user):
    """Make the password unusable without replacing a hash that already is (#184).

    `set_unusable_password()` writes a new random hash each time, and Django ties
    every session to that hash. The seed runs on every app start, so calling it
    unconditionally logged out everyone using the grader accounts.
    """
    if user.has_usable_password():
        user.set_unusable_password()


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
        self._seed_demo(get_user_model().objects.get(username=settings.GRADER_MEMBER_EMAIL.strip().lower()))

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
        _keep_password_unusable(user)
        user.save()
        profile, _ = Profile.objects.get_or_create(user=user)
        if is_admin:
            # Real name (#186): replaces the old default but keeps a name chosen in the app.
            if profile.display_name in ("", OLD_ADMIN_DISPLAY_NAME):
                profile.display_name = ADMIN_DISPLAY_NAME
        elif not profile.display_name:
            profile.display_name = "Demo student"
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

    # --- Demo friends and events for the AI chat (#172) -------------------------------

    def _seed_demo(self, member):
        now = timezone.now()
        users = {key: self._seed_demo_user(*values) for key, values in DEMO_USERS.items()}
        self._befriend(member, users[FRIEND_A], now)
        self._befriend(member, users[FRIEND_B], now)
        self._befriend(users[STRANGER], users[FRIEND_A], now)  # not the member's friend

        today = now.astimezone(NEW_YORK).date()

        def at(day, hour, minute=0):
            return datetime.combine(day, time(hour, minute), tzinfo=NEW_YORK)

        # Seven music events this weekend: more than the five the chat lists.
        saturday, sunday = quick_pick_dates("weekend", today)  # Sunday: only today
        for index, name in enumerate(WEEKEND_EVENTS):
            day = saturday if index < 4 or saturday == sunday else sunday
            start = at(day, 18) + timedelta(minutes=15 * index)
            self._demo_event(f"demo-weekend-{index + 1}", name, users[STRANGER], start, at(day, 23, 30),
                             category=Event.Category.MUSIC_PERFORMANCE)

        # One event later today.
        start = max(min(now + timedelta(hours=1), at(today, 22)), now + timedelta(minutes=5))
        self._demo_event("demo-today", "Demo: Evening Trivia", users[STRANGER], start,
                         max(at(today, 23, 59), start + timedelta(minutes=30)),
                         category=Event.Category.SOCIAL_COMMUNITY)

        # The friends' events, on a weekday at least two days ahead (not this weekend).
        day = today + timedelta(days=2)
        while day.weekday() >= 5:
            day += timedelta(days=1)
        for key, name, host, going, minutes, visibility in FRIEND_EVENTS:
            start = at(day, 10) + timedelta(minutes=minutes)
            event = self._demo_event(key, name, users[host], start, start + timedelta(hours=1),
                                     category=Event.Category.SOCIAL_COMMUNITY, visibility=visibility)
            for friend in going:
                self._going(users[friend], event)

        # Friends-only event of a non-friend with friend A going: the member never sees it.
        party = self._demo_event(
            "demo-stranger-party", "Demo: Demo Stranger's Friends-Only Party", users[STRANGER],
            at(day, 9), at(day, 11), category=Event.Category.SOCIAL_COMMUNITY,
            visibility=Event.Visibility.FRIENDS)
        self._going(users[FRIEND_A], party)
        self.stdout.write(f"Seeded {len(DEMO_USERS)} demo users and {DEMO_EVENT_COUNT} demo events.")

    def _seed_demo_user(self, email, username, display_name):
        user, _ = get_user_model().objects.get_or_create(username=email, defaults={"email": email})
        user.email = email
        user.is_active = True
        _keep_password_unusable(user)  # demo people only, never logged in
        user.save()
        profile, _ = Profile.objects.get_or_create(user=user)
        profile.display_name = profile.display_name or display_name
        if not profile.username:
            self._set_username(profile, username)
        if not profile.program_id:
            profile.program = Program.objects.get(
                school__name="School of Management", name="Master of Business Administration (M.B.A.)")
        profile.onboarding_complete = True
        profile.save()
        return user

    def _befriend(self, a, b, now):
        """An accepted request between a and b, reusing the one that exists."""
        request = FriendRequest.objects.filter(
            Q(sender=a, recipient=b) | Q(sender=b, recipient=a)).first()
        if request is None:
            FriendRequest.objects.create(sender=a, recipient=b, status=FriendRequest.Status.ACCEPTED,
                                         last_sent_at=now, responded_at=now)
        elif request.status != FriendRequest.Status.ACCEPTED:
            request.status = FriendRequest.Status.ACCEPTED
            request.responded_at = now
            request.save(update_fields=["status", "responded_at"])

    def _demo_event(self, key, name, host, start, end, category, visibility=Event.Visibility.EVERYONE):
        """Created or moved to its new dates, found by a fixed key so re-runs never duplicate it."""
        event, _ = Event.objects.update_or_create(
            source="seed", external_id=key,
            defaults=dict(
                name=name,
                description="Demo data for the AI chat's suggestions. Not a real event.",
                category=category, start_at=start, end_at=end,
                location="New Haven Green, New Haven, CT", latitude="41.308300", longitude="-72.927900",
                price=0, creator=host, visibility=visibility, image=DEFAULT_EVENT_IMAGE,
            ),
        )
        return event

    def _going(self, user, event):
        EventAttendance.objects.update_or_create(
            user=user, event=event, defaults={"status": EventAttendance.Status.GOING})
