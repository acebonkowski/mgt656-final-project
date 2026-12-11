"""
Settings page (#83): attendance visibility, profile photo, username (#169), delete account.
Photo storage is mocked; nothing touches the network.
"""

import base64
import re
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile
from core.models import Event, EventAttendance, ProfilePhoto
from core.photo_storage import StorageUnavailable

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")


def make_event(creator, name, visibility=Event.Visibility.EVERYONE, days=1):
    start = timezone.now() + timedelta(days=days)
    return Event.objects.create(
        image="events/1/x.jpg", name=name, description="d", category="music_performance",
        start_at=start, end_at=start + timedelta(hours=1), location="Yale",
        latitude=41.3, longitude=-72.9, creator=creator, visibility=visibility,
    )


class SettingsBase(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="me@yale.edu")
        self.profile = Profile.objects.create(user=self.user)
        self.client.force_login(self.user)
        self.url = reverse("settings")


class AttendanceVisibilityTests(SettingsBase):
    def test_requires_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_default_is_everyone_and_selected(self):
        self.assertEqual(self.profile.attendance_visibility, "everyone")
        response = self.client.get(self.url)
        self.assertContains(response, 'value="everyone" selected')

    def test_offers_friends_program_school_everyone(self):
        response = self.client.get(self.url)
        for value in ("friends", "program", "school", "everyone"):
            self.assertContains(response, f'<option value="{value}"')

    def test_choice_is_saved_and_shown_again_on_reload(self):
        response = self.client.post(self.url, {"attendance_visibility": "program"})
        self.assertEqual(response.status_code, 302)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.attendance_visibility, "program")
        response = self.client.get(self.url)
        self.assertContains(response, 'value="program" selected')
        self.assertNotContains(response, 'value="everyone" selected')

    def test_invalid_choice_is_rejected_and_not_saved(self):
        response = self.client.post(self.url, {"attendance_visibility": "nobody"})
        self.assertEqual(response.status_code, 400)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.attendance_visibility, "everyone")

    def test_only_changes_own_profile(self):
        other = Profile.objects.create(user=get_user_model().objects.create_user(username="o@yale.edu"))
        self.client.post(self.url, {"attendance_visibility": "friends"})
        other.refresh_from_db()
        self.assertEqual(other.attendance_visibility, "everyone")


class SettingsPhotoTests(SettingsBase):
    def test_new_photo_replaces_old_and_shows_in_settings_and_header(self):
        with mock.patch("core.photo_views.photo_storage.upload"), \
                mock.patch("core.photo_views.validate_photo", return_value=(PNG, "image/png")):
            response = self.client.post(reverse("profile_photo"), {
                "photo": SimpleUploadedFile("p.png", PNG, content_type="image/png")})
        self.assertEqual(response.status_code, 200)
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.photo_reference)
        page = self.client.get(self.url)
        self.assertContains(page, f'src="{reverse("profile_photo")}"')
        self.assertContains(page, 'id="profile-menu-photo"')  # header avatar

    def test_page_posts_photos_to_existing_endpoint(self):
        self.assertContains(self.client.get(self.url), f'action="{reverse("profile_photo")}"')


class SettingsUsernameTests(SettingsBase):
    EDIT_LINK = '<a class="settings-tertiary" href="/username/?next=/settings/">Edit username</a>'

    def setUp(self):
        super().setUp()
        self.profile.username = "ace"
        self.profile.onboarding_complete = True
        self.profile.save()

    def edit_href(self):
        html = self.client.get(self.url).content.decode()
        return re.search(r'<a class="settings-tertiary" href="([^"]+)"', html).group(1)

    def test_username_then_edit_button_sit_below_the_picture(self):
        response = self.client.get(self.url)
        self.assertContains(response, '<p class="settings-username" id="settings-username">@ace</p>', html=True)
        self.assertContains(response, self.EDIT_LINK, html=True)
        html = response.content.decode()
        order = [html.index(marker) for marker in
                 ('id="photo-form"', 'id="settings-photo"', 'id="photo-status"',
                  'id="settings-username"', "Edit username")]
        self.assertEqual(order, sorted(order))

    def test_editing_from_settings_saves_and_returns_to_settings(self):
        page = self.client.get(self.edit_href())
        self.assertContains(page, "Change Your Username.")
        self.assertContains(page, '<input type="hidden" name="next" value="/settings/">', html=True)
        response = self.client.post(reverse("username"), {
            "username": "Ace.B", "next": page.context["next"]}, follow=True)
        self.assertRedirects(response, "/settings/")
        self.assertContains(response, "@ace.b")
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.username, "ace.b")

    def test_a_refused_name_is_not_saved_and_a_retry_still_returns_to_settings(self):
        other = get_user_model().objects.create_user(username="o@yale.edu")
        Profile.objects.create(user=other, username="taken")
        response = self.client.post(reverse("username"), {"username": "taken", "next": "/settings/"})
        self.assertContains(response, "That username is taken.", status_code=400)
        self.assertEqual(response.context["next"], "/settings/")
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.username, "ace")

    def test_no_edit_button_before_a_username_exists(self):
        # Mid-onboarding: onboarding asks for the username, not Settings.
        Profile.objects.filter(pk=self.profile.pk).update(username="", onboarding_complete=False)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Edit username")
        self.assertNotContains(response, 'id="settings-username"')


class DeleteAccountTests(SettingsBase):
    url_name = "delete_account"

    def setUp(self):
        super().setUp()
        self.delete_url = reverse(self.url_name)

    def test_get_asks_for_confirmation_and_deletes_nothing(self):
        response = self.client.get(self.delete_url)
        self.assertContains(response, "Type DELETE to confirm")
        self.assertTrue(get_user_model().objects.filter(pk=self.user.pk).exists())

    def test_wrong_confirmation_does_not_delete(self):
        response = self.client.post(self.delete_url, {"confirm": "nope"})
        self.assertEqual(response.status_code, 400)
        self.assertTrue(get_user_model().objects.filter(pk=self.user.pk).exists())

    def test_delete_requires_login(self):
        self.client.logout()
        response = self.client.post(self.delete_url, {"confirm": "DELETE"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(get_user_model().objects.filter(pk=self.user.pk).exists())

    def test_confirmed_delete_removes_account_and_logs_out(self):
        response = self.client.post(self.delete_url, {"confirm": "DELETE"})
        self.assertRedirects(response, "/login/", fetch_redirect_response=False)
        self.assertFalse(get_user_model().objects.filter(pk=self.user.pk).exists())
        self.assertFalse(Profile.objects.filter(pk=self.profile.pk).exists())
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.get(reverse("map")).status_code, 302)

    def test_removes_the_users_own_data_but_not_others(self):
        other = get_user_model().objects.create_user(username="o@yale.edu")
        event = make_event(other, "Other's")
        EventAttendance.objects.create(user=self.user, event=event, status="going")
        self.client.post(self.delete_url, {"confirm": "DELETE"})
        self.assertFalse(EventAttendance.objects.exists())
        self.assertTrue(Event.objects.filter(pk=event.pk).exists())

    def test_hosted_events_upcoming_and_non_public_are_deleted_past_public_kept_hostless(self):
        upcoming = make_event(self.user, "Upcoming")
        past_private = make_event(self.user, "Past private", Event.Visibility.SCHOOL, days=-3)
        past_public = make_event(self.user, "Past public", days=-3)
        self.client.post(self.delete_url, {"confirm": "DELETE"})
        self.assertFalse(Event.objects.filter(pk__in=[upcoming.pk, past_private.pk]).exists())
        past_public.refresh_from_db()
        self.assertIsNone(past_public.creator)

    def test_photo_history_does_not_block_deletion_and_objects_are_removed(self):
        ProfilePhoto.objects.create(profile=self.profile, object_key="profiles/1/a.png", content_type="image/png")
        with mock.patch("core.settings_views.photo_storage.delete") as delete:
            self.client.post(self.delete_url, {"confirm": "DELETE"})
        delete.assert_called_once_with("profiles/1/a.png")
        self.assertFalse(get_user_model().objects.filter(pk=self.user.pk).exists())

    def test_storage_outage_does_not_block_deletion(self):
        ProfilePhoto.objects.create(profile=self.profile, object_key="profiles/1/a.png", content_type="image/png")
        with mock.patch("core.settings_views.photo_storage.delete", side_effect=StorageUnavailable):
            response = self.client.post(self.delete_url, {"confirm": "DELETE"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(get_user_model().objects.filter(pk=self.user.pk).exists())


class SettingsControlsTests(SettingsBase):
    def test_empty_photo_has_add_control_and_no_manual_save(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'id="photo-add"')
        self.assertContains(response, 'id="photo-edit" aria-label="Edit Profile Picture" aria-expanded="false"\n                  aria-controls="photo-menu" hidden')
        self.assertContains(response, 'id="photo-menu" role="group" aria-label="Profile Picture Actions" hidden')
        self.assertNotContains(response, 'id="photo-save"')
        self.assertContains(response, 'id="photo-help" class="settings-photo-help">JPEG or PNG, maximum 5 MB')
        self.assertContains(response, 'type="file" id="photo-file" name="photo" accept="image/jpeg,image/png" hidden')

    def test_filled_photo_has_edit_replace_delete_controls(self):
        self.profile.photo_reference = 'profiles/old.png'
        self.profile.save()
        response = self.client.get(self.url)
        self.assertContains(response, 'data-has-photo="true"')
        self.assertContains(response, 'id="photo-replace">Replace</button>')
        self.assertContains(response, 'id="photo-remove">Delete</button>')
        self.assertContains(response, 'aria-describedby="photo-help"\n                  hidden')

    def test_visibility_dropdown_and_delete_account_confirmation_link(self):
        response = self.client.get(self.url)
        self.assertContains(response, '<select id="attendance-visibility" name="attendance_visibility">')
        self.assertNotContains(response, 'type="radio"')
        self.assertContains(response, '<button type="submit" class="settings-primary">Save</button>', html=True)
        self.assertContains(response, f'<a class="settings-delete-link settings-danger-button" href="{reverse("delete_account")}">Delete account</a>', html=True)
        self.assertTrue(get_user_model().objects.filter(pk=self.user.pk).exists())

    def test_photo_removal_archives_history_and_clears_header_on_reload(self):
        photo = ProfilePhoto.objects.create(profile=self.profile, object_key='profiles/old.png', content_type='image/png')
        self.profile.photo_reference = photo.object_key
        self.profile.save()
        response = self.client.post(reverse('profile_photo'), {'action': 'remove'})
        self.assertEqual(response.json(), {'has_photo': False, 'url': None})
        photo.refresh_from_db()
        self.assertIsNotNone(photo.archived_at)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.photo_reference, '')
        self.assertNotContains(self.client.get(self.url), 'id="profile-menu-photo"')

    def test_failed_replace_preserves_previous_photo(self):
        photo = ProfilePhoto.objects.create(profile=self.profile, object_key='profiles/old.png', content_type='image/png')
        self.profile.photo_reference = photo.object_key
        self.profile.save()
        with mock.patch('core.photo_views.validate_photo', return_value=(PNG, 'image/png')), \
                mock.patch('core.photo_views.photo_storage.upload', side_effect=StorageUnavailable):
            response = self.client.post(reverse('profile_photo'), {
                'action': 'upload', 'photo': SimpleUploadedFile('new.png', PNG, content_type='image/png')})
        self.assertEqual(response.status_code, 503)
        self.profile.refresh_from_db()
        photo.refresh_from_db()
        self.assertEqual(self.profile.photo_reference, photo.object_key)
        self.assertIsNone(photo.archived_at)
