from datetime import timedelta
from io import StringIO

from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings

from accounts.management.commands.seed import (
    DEMO_EVENT_COUNT, DEMO_USERS, REMOVED_DEMO_EMAILS, REMOVED_DEMO_EVENT_KEYS,
)
from accounts.models import Profile
from core.models import Event, ProfilePhoto, SavedSearch
from core.photo_storage import StorageUnavailable

User = get_user_model()
# The two graders plus the AI chat's demo people and events (#172).
USERS = 2 + len(DEMO_USERS)
EVENTS = 2 + DEMO_EVENT_COUNT


def run_seed():
    """Seed with photo storage mocked: tests never touch the network."""
    out, err = StringIO(), StringIO()
    with mock.patch("accounts.management.commands.seed.photo_storage.upload"):
        call_command("seed", stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


def run_seed_with_storage():
    with mock.patch("accounts.management.commands.seed.photo_storage.upload") as upload:
        out, err = StringIO(), StringIO()
        call_command("seed", stdout=out, stderr=err)
    return (out.getvalue(), err.getvalue()), upload


@override_settings(GRADER_FIXED_OTP="135790")
class SeedCommandTests(TestCase):
    def test_creates_admin_and_member_graders_with_completed_profiles(self):
        out, _ = run_seed()
        admin = User.objects.get(username=settings.GRADER_ADMIN_EMAIL)
        member = User.objects.get(username=settings.GRADER_MEMBER_EMAIL)
        self.assertTrue(admin.is_staff and admin.is_superuser)
        self.assertFalse(member.is_staff or member.is_superuser)
        for user in (admin, member):
            self.assertFalse(user.has_usable_password())
            self.assertTrue(user.profile.onboarding_complete)
        self.assertIn("Seed complete.", out)

    def test_running_twice_creates_no_duplicates_and_no_errors(self):
        run_seed()
        out, err = run_seed()
        self.assertEqual(User.objects.count(), USERS)
        self.assertEqual(Profile.objects.count(), USERS)
        self.assertIn("Updated admin grader", out)
        self.assertEqual(err, "")

    def test_recreates_everything_after_a_database_reset(self):
        run_seed()
        ProfilePhoto.objects.all().delete()  # PROTECT on the profile FK, as account deletion does
        User.objects.all().delete()
        run_seed()
        self.assertEqual(User.objects.count(), USERS)
        self.assertEqual(Event.objects.filter(creator__isnull=False).count(), EVENTS)
        self.assertEqual(Event.objects.count(), EVENTS)
        self.assertEqual(Profile.objects.filter(onboarding_complete=True).count(), USERS)

    def test_restores_grader_roles_if_changed(self):
        run_seed()
        User.objects.filter(username=settings.GRADER_ADMIN_EMAIL).update(is_superuser=False)
        Profile.objects.update(onboarding_complete=False)
        run_seed()
        self.assertTrue(User.objects.get(username=settings.GRADER_ADMIN_EMAIL).is_superuser)
        self.assertEqual(Profile.objects.filter(onboarding_complete=True).count(), USERS)

    def test_admin_grader_is_named_kyle_jensen_and_member_keeps_demo_name(self):
        run_seed()
        self.assertEqual(Profile.objects.get(user__username=settings.GRADER_ADMIN_EMAIL).display_name,
                         "Kyle Jensen")
        self.assertEqual(Profile.objects.get(user__username=settings.GRADER_MEMBER_EMAIL).display_name,
                         "Demo student")

    def test_old_admin_default_name_is_replaced(self):
        run_seed()
        Profile.objects.filter(user__username=settings.GRADER_ADMIN_EMAIL).update(display_name="Demo administrator")
        run_seed()
        self.assertEqual(Profile.objects.get(user__username=settings.GRADER_ADMIN_EMAIL).display_name,
                         "Kyle Jensen")

    def test_a_name_the_admin_chose_is_kept(self):
        run_seed()
        Profile.objects.filter(user__username=settings.GRADER_ADMIN_EMAIL).update(display_name="Prof. Jensen")
        run_seed()
        self.assertEqual(Profile.objects.get(user__username=settings.GRADER_ADMIN_EMAIL).display_name,
                         "Prof. Jensen")

    def test_rerunning_seed_keeps_a_logged_in_grader_logged_in(self):
        """#184: every app start runs the seed; it must not end grader sessions."""
        run_seed()
        self.client.post("/login/", {"email": settings.GRADER_MEMBER_EMAIL})
        self.client.post("/login/code/", {"code": "135790"})
        self.assertEqual(self.client.get("/map/").status_code, 200)
        run_seed()
        self.assertEqual(self.client.get("/map/").status_code, 200)

    def test_rerunning_seed_keeps_the_existing_unusable_password_hash(self):
        run_seed()
        before = dict(User.objects.values_list("username", "password"))
        run_seed()
        self.assertEqual(dict(User.objects.values_list("username", "password")), before)

    def test_a_usable_grader_password_is_made_unusable(self):
        run_seed()
        member = User.objects.get(username=settings.GRADER_MEMBER_EMAIL)
        member.set_password("not-allowed-here")
        member.save()
        run_seed()
        member.refresh_from_db()
        self.assertFalse(member.has_usable_password())

    @override_settings(GRADER_FIXED_OTP="")
    def test_warns_when_fixed_code_is_missing(self):
        _, err = run_seed()
        self.assertIn("GRADER_FIXED_OTP is not set", err)


@override_settings(GRADER_FIXED_OTP="135790")
class SeedGraderAccountsCompleteTests(TestCase):
    """#164: both grader accounts have a username, photo, one event and one recurring search."""

    def setUp(self):
        run_seed_with_storage()
        self.kyle = User.objects.get(username=settings.GRADER_ADMIN_EMAIL)
        self.demo = User.objects.get(username=settings.GRADER_MEMBER_EMAIL)

    def test_usernames_are_kyle_and_demo(self):
        self.assertEqual(self.kyle.profile.username, "kyle")
        self.assertEqual(self.demo.profile.username, "demo")

    def test_each_account_has_a_photo_stored_and_referenced(self):
        for user in (self.kyle, self.demo):
            profile = user.profile
            self.assertTrue(profile.photo_reference)
            self.assertTrue(ProfilePhoto.objects.filter(
                profile=profile, object_key=profile.photo_reference, archived_at=None).exists())

    def test_each_account_has_one_upcoming_event_and_one_recurring_search(self):
        for user in (self.kyle, self.demo):
            self.assertEqual(Event.objects.filter(creator=user).count(), 1)
            self.assertEqual(SavedSearch.objects.filter(user=user).count(), 1)

    def test_running_again_adds_nothing_and_uploads_nothing(self):
        _, upload = run_seed_with_storage()
        upload.assert_not_called()
        self.assertEqual(Event.objects.count(), EVENTS)
        self.assertEqual(SavedSearch.objects.count(), 2)
        self.assertEqual(ProfilePhoto.objects.count(), 2)

    def test_a_username_changed_on_purpose_is_kept(self):
        Profile.objects.filter(pk=self.demo.profile.pk).update(username="grader.m")
        run_seed_with_storage()
        self.assertEqual(Profile.objects.get(pk=self.demo.profile.pk).username, "grader.m")

    def test_renames_old_usernames_from_earlier_seeds(self):
        Profile.objects.filter(pk=self.kyle.profile.pk).update(username="demo.admin")
        run_seed_with_storage()
        self.kyle.profile.refresh_from_db()
        self.assertEqual(self.kyle.profile.username, "kyle")

    def test_photo_storage_outage_does_not_fail_the_seed(self):
        ProfilePhoto.objects.all().delete()
        User.objects.all().delete()
        Event.objects.all().delete()
        with mock.patch("accounts.management.commands.seed.photo_storage.upload",
                        side_effect=StorageUnavailable):
            out, err = StringIO(), StringIO()
            call_command("seed", stdout=out, stderr=err)
            out, err = out.getvalue(), err.getvalue()
        self.assertIn("Seed complete.", out)
        self.assertIn("skipped the grader profile photo", err)
        self.assertEqual(Event.objects.count(), EVENTS)
        self.assertEqual(SavedSearch.objects.count(), 2)
        self.assertEqual(ProfilePhoto.objects.count(), 0)

    def test_warns_and_keeps_going_if_a_username_is_taken_by_someone_else(self):
        Profile.objects.filter(pk=self.kyle.profile.pk).update(username="demo.admin")
        other = User.objects.create_user(username="x@yale.edu")
        Profile.objects.create(user=other, username="kyle")
        (_, err), _ = run_seed_with_storage()
        self.assertIn("Username 'kyle' is not available", err)
        self.assertEqual(Profile.objects.get(user=other).username, "kyle")

    def test_events_get_the_bundled_cover_in_the_event_bucket(self):
        # The graders' events; the demo events (#172) keep the default image.
        for event in Event.objects.filter(creator__in=[self.kyle, self.demo]):
            self.assertRegex(event.image, r"^events/\d+/[0-9a-f]{32}\.jpg$")
            self.assertNotEqual(event.image_url, "/static/core/img/default-event.svg")

    def test_cover_is_uploaded_to_the_event_bucket_once(self):
        Event.objects.update(image="default")
        _, upload = run_seed_with_storage()
        buckets = [call.kwargs.get("bucket") for call in upload.call_args_list if call.args[2] == "image/jpeg"]
        self.assertEqual(buckets, [settings.SUPABASE_EVENT_PHOTO_BUCKET] * 2)

    def test_storage_outage_leaves_the_default_event_image(self):
        ProfilePhoto.objects.all().delete()
        User.objects.all().delete()
        Event.objects.all().delete()
        with mock.patch("accounts.management.commands.seed.photo_storage.upload",
                        side_effect=StorageUnavailable):
            out, err = StringIO(), StringIO()
            call_command("seed", stdout=out, stderr=err)
        self.assertIn("skipped the grader event cover", err.getvalue())
        self.assertEqual(set(Event.objects.values_list("image", flat=True)), {"default"})


@override_settings(GRADER_FIXED_OTP="135790")
class SeedDemoDataTests(TestCase):
    """#172: demo friends and "Demo:" events for the AI chat's suggestions."""

    def setUp(self):
        run_seed()
        self.member = User.objects.get(username=settings.GRADER_MEMBER_EMAIL)

    def demo_events(self):
        return Event.objects.filter(source="seed", external_id__startswith="demo-")

    def test_demo_people_have_profiles_but_cannot_log_in(self):
        for email, username, _ in DEMO_USERS.values():
            user = User.objects.get(username=email)
            self.assertFalse(user.has_usable_password())
            self.assertEqual(user.profile.username, username)
            self.assertTrue(user.profile.onboarding_complete)

    def test_member_has_no_demo_friends(self):
        """#188: the demo friends A and B are gone; the stranger is not a friend."""
        from core.friends import are_friends
        from core.models import FriendRequest

        self.assertFalse(User.objects.filter(username__in=REMOVED_DEMO_EMAILS).exists())
        stranger = User.objects.get(username=DEMO_USERS["demo-stranger"][0])
        self.assertFalse(are_friends(self.member, stranger))
        self.assertFalse(FriendRequest.objects.exists())

    def test_every_demo_event_is_marked_and_upcoming(self):
        from django.utils import timezone

        self.assertEqual(self.demo_events().count(), DEMO_EVENT_COUNT)
        for event in self.demo_events():
            self.assertTrue(event.name.startswith("Demo: "), event.name)
            self.assertGreater(event.end_at, timezone.now())

    def test_suggestions_have_something_to_show_for_the_member(self):
        from core import ai_assistant
        from core.search import EventSearchForm

        def search(when):
            form = EventSearchForm({"when": when})
            self.assertTrue(form.is_valid())
            return [e.name for e in form.search(user=self.member)]

        weekend = [name for name in search("weekend") if name.startswith("Demo: ")]
        self.assertGreaterEqual(len(weekend), 7)  # 7, plus today's event on a weekend day
        self.assertIn("Demo: Evening Trivia", search("today"))

        self.assertEqual(list(ai_assistant.friends_events(self.member)), [])  # no demo friends (#188)

    def test_strangers_friends_only_party_stays_hidden_from_the_member(self):
        from core.visibility import visible_events

        party = self.demo_events().get(external_id="demo-stranger-party")
        self.assertFalse(visible_events(Event.objects.filter(pk=party.pk), self.member).exists())

    def test_running_again_adds_no_demo_users_events_or_friendships(self):
        from core.models import EventAttendance, FriendRequest

        before = (User.objects.count(), self.demo_events().count(), FriendRequest.objects.count(),
                  EventAttendance.objects.count())
        run_seed()
        after = (User.objects.count(), self.demo_events().count(), FriendRequest.objects.count(),
                 EventAttendance.objects.count())
        self.assertEqual(before, after)
        self.assertEqual(before[2], 0)

    def test_old_demo_friends_and_their_events_are_removed(self):
        """#188: databases seeded before keep no trace of Demo Friend A and B."""
        from django.utils import timezone

        from core.models import EventAttendance, FriendRequest

        now = timezone.now()
        old = []
        for email in REMOVED_DEMO_EMAILS:
            user = User.objects.create(username=email, email=email)
            Profile.objects.create(user=user, display_name=email)
            FriendRequest.objects.create(sender=self.member, recipient=user,
                                         status=FriendRequest.Status.ACCEPTED, last_sent_at=now)
            old.append(user)
        for hours, key in enumerate(REMOVED_DEMO_EVENT_KEYS, start=1):
            start = now + timedelta(hours=hours)
            Event.objects.create(
                source="seed", external_id=key, name=f"Demo: {key}", creator=old[0],
                category=Event.Category.values[0], start_at=start, end_at=start + timedelta(hours=1),
                location="New Haven Green", latitude="41.308300", longitude="-72.927900")
        party = self.demo_events().get(external_id="demo-stranger-party")
        EventAttendance.objects.create(user=old[0], event=party, status=EventAttendance.Status.GOING)

        out, _ = run_seed()

        self.assertFalse(User.objects.filter(username__in=REMOVED_DEMO_EMAILS).exists())
        self.assertFalse(Event.objects.filter(external_id__in=REMOVED_DEMO_EVENT_KEYS).exists())
        self.assertFalse(FriendRequest.objects.exists())
        self.assertFalse(party.attendances.exists())
        self.assertEqual(self.demo_events().count(), DEMO_EVENT_COUNT)
        self.assertIn("Removed the old demo friends", out)
