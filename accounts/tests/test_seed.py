from io import StringIO

from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings

from accounts.models import Profile
from core.models import Event, ProfilePhoto, SavedSearch
from core.photo_storage import StorageUnavailable

User = get_user_model()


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
        self.assertEqual(User.objects.count(), 2)
        self.assertEqual(Profile.objects.count(), 2)
        self.assertIn("Updated admin grader", out)
        self.assertEqual(err, "")

    def test_recreates_everything_after_a_database_reset(self):
        run_seed()
        ProfilePhoto.objects.all().delete()  # PROTECT on the profile FK, as account deletion does
        User.objects.all().delete()
        run_seed()
        self.assertEqual(User.objects.count(), 2)
        self.assertEqual(Event.objects.filter(creator__isnull=False).count(), 2)
        self.assertEqual(Event.objects.count(), 2)
        self.assertEqual(Profile.objects.filter(onboarding_complete=True).count(), 2)

    def test_restores_grader_roles_if_changed(self):
        run_seed()
        User.objects.filter(username=settings.GRADER_ADMIN_EMAIL).update(is_superuser=False)
        Profile.objects.update(onboarding_complete=False)
        run_seed()
        self.assertTrue(User.objects.get(username=settings.GRADER_ADMIN_EMAIL).is_superuser)
        self.assertEqual(Profile.objects.filter(onboarding_complete=True).count(), 2)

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
        self.assertEqual(Event.objects.count(), 2)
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
        self.assertEqual(Event.objects.count(), 2)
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
        for event in Event.objects.all():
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
