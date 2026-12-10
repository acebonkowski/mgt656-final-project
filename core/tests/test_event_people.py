"""Host and attendees pills at the top of the event page (#120)."""

from pathlib import Path
from unittest import mock

from django.conf import settings
from django.db import connection
from django.db.models import Q
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from core.event_people import attendees_of
from core.tests.test_friend_profiles import befriend, going, make_event
from core.tests.test_friends import make_user

CSS = Path(settings.BASE_DIR, "core/static/core/event_people.css").read_text()


class EventPeopleTestCase(TestCase):
    def setUp(self):
        self.viewer = make_user("vic", name="Vic")
        self.host = make_user("hana", name="Hana")
        self.bea = make_user("bea", name="Bea")      # friend, going
        self.zed = make_user("zed", name="Zed")      # friend, going
        self.ann = make_user("ann", name="Ann")      # not a friend, going
        self.mo = make_user("mo", name="Mo")         # friend, maybe
        self.nat = make_user("nat", name="Nat")      # friend, not going
        for friend in (self.bea, self.zed, self.mo, self.nat):
            befriend(self.viewer, friend)
        self.event = make_event("Jazz Night", creator=self.host)
        going(self.bea, self.event)
        going(self.zed, self.event)
        going(self.ann, self.event)
        going(self.mo, self.event, "maybe")
        going(self.nat, self.event, "not_going")
        self.client.force_login(self.viewer)

    def page(self, suffix=""):
        return self.client.get(f"/events/{self.event.pk}/{suffix}")

    def names(self, response):
        return [p["name"] for p in response.context["attendees"]]


class PillsAtTheTopTests(EventPeopleTestCase):
    def test_the_attendees_pill_renders_above_the_image_and_the_host_below_it(self):
        html = self.page().content.decode()
        self.assertIn('class="event-people"', html)
        self.assertIn('id="attendees-%d"' % self.event.pk, html)
        top = html.index('class="event-people"')
        self.assertLess(top, html.index('class="event-detail-image"'))
        self.assertLess(top, html.index('id="event-detail-title"'))
        # The host moved under the image (#167).
        host = html.index("Hosted by <strong>Hana</strong>")
        self.assertGreater(host, html.index('class="event-detail-image"'))
        self.assertLess(host, html.index('id="event-detail-title"'))
        self.assertNotIn("Hosted by", html[top:html.index('class="event-detail-image"')])

    def test_pills_show_profile_pictures(self):
        response = self.page()
        html = response.content.decode()
        self.assertIn(f'<img class="people-pill-avatar" src="{response.context["event_host"]["photo_url"]}"', html)
        for attendee in response.context["attendee_avatars"]:
            self.assertIn(f'src="{attendee["photo_url"]}"', html)

    def test_the_attendees_pill_shows_the_count_and_friends(self):
        response = self.page()
        self.assertContains(response, "3 going")
        self.assertContains(response, "· 2 friends")

    def test_at_most_three_avatars_in_the_pill(self):
        for name in ("p1", "p2"):
            going(make_user(name, name=name.upper()), self.event)
        response = self.page()
        self.assertEqual(len(response.context["attendees"]), 5)
        self.assertEqual(len(response.context["attendee_avatars"]), 3)

    def test_friends_come_first_then_by_name(self):
        self.assertEqual(self.names(self.page()), ["Bea", "Zed", "Ann"])

    def test_only_friends_link_to_a_profile(self):
        response = self.page()
        self.assertContains(response, 'href="/people/bea/"')
        self.assertNotContains(response, 'href="/people/ann/"')

    def test_the_host_links_only_when_the_viewer_may_see_their_profile(self):
        self.assertNotContains(self.page(), 'href="/people/hana/"')
        befriend(self.viewer, self.host)
        self.assertContains(self.page(), 'href="/people/hana/"')

    def test_the_event_window_shows_the_same_pills(self):
        response = self.page("popup/")
        self.assertContains(response, "Hosted by <strong>Hana</strong>")
        self.assertEqual(self.names(response), ["Bea", "Zed", "Ann"])

    def test_the_map_loads_the_pill_styles_for_the_event_window(self):
        self.assertContains(self.client.get("/map/"), "core/event_people.css")
        self.assertContains(self.page(), "core/event_people.css")


class WhoIsListedTests(EventPeopleTestCase):
    def test_maybe_and_not_going_are_not_listed(self):
        names = self.names(self.page())
        self.assertNotIn("Mo", names)
        self.assertNotIn("Nat", names)

    def test_attendees_the_viewer_may_not_see_are_neither_listed_nor_counted(self):
        hidden = Q(pk__in=[self.bea.pk, self.zed.pk, self.ann.pk]) & ~Q(pk=self.ann.pk)
        with mock.patch("core.friends.attendance_visible_q", return_value=hidden):
            response = self.page()
        self.assertEqual(self.names(response), ["Bea", "Zed"])
        self.assertContains(response, "2 going")
        self.assertNotContains(response, "Ann")

    def test_nobody_visible_means_no_attendees_pill(self):
        with mock.patch("core.friends.attendance_visible_q", return_value=Q(pk__in=[])):
            response = self.page()
        self.assertEqual(response.context["attendees"], [])
        self.assertNotContains(response, "attendees-pill")
        self.assertContains(response, "Hosted by")  # the host pill stays

    def test_the_host_is_not_listed_as_an_attendee(self):
        going(self.host, self.event)  # old data: hosts count as going (#84)
        self.assertNotIn("Hana", self.names(self.page()))

    def test_the_viewer_is_listed_as_you(self):
        going(self.viewer, self.event)
        response = self.page()
        self.assertIn("Vic", self.names(response))
        self.assertContains(response, "Vic (you)")

    def test_the_host_viewing_their_own_event_sees_hosted_by_you(self):
        self.client.force_login(self.host)
        self.assertContains(self.page(), "Hosted by <strong>you</strong>")

    def test_inactive_users_are_not_listed(self):
        self.ann.is_active = False
        self.ann.save()
        self.assertNotIn("Ann", self.names(self.page()))

    def test_helper_returns_nobody_for_logged_out_viewers(self):
        from django.contrib.auth.models import AnonymousUser
        self.assertEqual(attendees_of(self.event, AnonymousUser()), [])


class LoggedOutAndImportedTests(EventPeopleTestCase):
    def test_logged_out_viewers_see_neither_pill(self):
        self.client.logout()
        response = self.page()
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'class="event-people"')
        for name in ("Hana", "Bea", "Ann"):
            self.assertNotContains(response, name)

    def test_an_imported_event_shows_its_source_as_host(self):
        imported = make_event("Lecture", source="yale_connect")
        response = self.client.get(f"/events/{imported.pk}/")
        self.assertIsNone(response.context["event_host"])
        self.assertContains(response, "From <strong>Yale Connect</strong>")

    def test_an_event_without_host_or_source_or_attendees_shows_no_pills(self):
        quiet = make_event("Quiet")
        response = self.client.get(f"/events/{quiet.pk}/")
        self.assertNotContains(response, 'class="event-people"')
        self.assertNotContains(response, "host-pill")


class QueryCountTests(EventPeopleTestCase):
    def queries(self):
        with CaptureQueriesContext(connection) as captured:
            self.page()
        return len(captured)

    def test_queries_do_not_grow_with_attendees(self):
        self.page()
        few = self.queries()
        # Non-friends, so the Send to Friend list (#86) stays the same size.
        for number in range(6):
            going(make_user(f"p{number}", name=f"P{number}"), self.event)
        self.assertEqual(self.queries(), few)


class StyleTests(TestCase):
    def test_pills_use_the_spacing_token_and_wrap(self):
        self.assertIn("var(--space-row-gap", CSS)
        self.assertIn("flex-wrap: wrap", CSS)
        self.assertIn("border-radius: 999px", CSS)

    def test_pill_targets_are_at_least_44px(self):
        self.assertIn("min-height: 2.75rem", CSS)
