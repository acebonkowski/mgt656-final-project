"""Friends going on the map pin: avatars and count in lilac (#114)."""

import re

from django.contrib.auth.models import AnonymousUser
from django.contrib.staticfiles import finders
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from core.friends import PIN_FRIENDS_LIMIT, friends_going_people
from core.models import Event, FriendRequest, ProfilePhoto
from core.tests.test_friend_profiles import befriend, going, make_event
from core.tests.test_friends import make_user


class PinFriendsTestCase(TestCase):
    def setUp(self):
        self.alex = make_user("alex", name="Alex Kim")
        self.friends = [
            make_user(username, name=name)
            for username, name in (("bea", "Bea Lund"), ("cy", "Cy Ortiz"), ("dee", "Dee Park"),
                                   ("eli", "Eli Ross"), ("fay", "Fay Shaw"))
        ]
        for friend in self.friends:
            befriend(self.alex, friend)
        self.event = make_event("Jazz Night")
        self.client.force_login(self.alex)

    def pin(self, event=None):
        event = event or self.event
        pins = self.client.get("/map/").context["map_config"]["events"]
        return {pin["id"]: pin for pin in pins}.get(event.pk)

    def search_pin(self, event=None):
        event = event or self.event
        results = self.client.get("/events/search/").json()["events"]
        return {result["id"]: result for result in results}.get(event.pk)


class PinFriendsDataTests(PinFriendsTestCase):
    def test_three_friends_going_gives_three_avatars_and_the_number_three(self):
        for friend in self.friends[:3]:
            going(friend, self.event)
        for pin in (self.pin(), self.search_pin()):
            self.assertEqual(pin["friends_going"], 3)
            self.assertEqual([p["name"] for p in pin["friends_going_people"]],
                             ["Bea Lund", "Cy Ortiz", "Dee Park"])
            self.assertEqual([p["initials"] for p in pin["friends_going_people"]], ["BL", "CO", "DP"])

    def test_more_than_three_friends_shows_three_avatars_and_the_full_count(self):
        self.assertEqual(PIN_FRIENDS_LIMIT, 3)
        for friend in self.friends:
            going(friend, self.event)
        for pin in (self.pin(), self.search_pin()):
            self.assertEqual(pin["friends_going"], 5)
            self.assertEqual(len(pin["friends_going_people"]), 3)

    def test_avatars_match_the_count_rule(self):
        going(self.friends[0], self.event)
        going(self.friends[1], self.event, "maybe")
        going(self.friends[2], self.event, "not_going")
        stranger = make_user("gus", name="Gus Stranger")
        going(stranger, self.event)
        pending = make_user("hal", name="Hal Pending")
        FriendRequest.objects.create(sender=self.alex, recipient=pending, last_sent_at=timezone.now())
        going(pending, self.event)
        hosted = make_event("Friend's Party", creator=self.friends[3])  # hosts count as going
        going(self.alex, self.event)  # the viewer never counts
        pin = self.pin()
        self.assertEqual(pin["friends_going"], 1)
        self.assertEqual([p["name"] for p in pin["friends_going_people"]], ["Bea Lund"])
        self.assertEqual([p["name"] for p in self.pin(hosted)["friends_going_people"]], ["Eli Ross"])

    def test_no_friends_going_gives_an_empty_list(self):
        self.assertEqual(self.pin()["friends_going_people"], [])
        self.assertEqual(self.search_pin()["friends_going_people"], [])

    def test_logged_out_viewers_get_no_friends(self):
        going(self.friends[0], self.event)
        self.assertEqual(friends_going_people([self.event.pk], AnonymousUser()), {})
        self.assertEqual(friends_going_people([self.event.pk], None), {})

    def test_photo_link_only_for_friends_with_a_photo(self):
        bea, cy = self.friends[:2]
        profile = bea.profile
        ProfilePhoto.objects.create(profile=profile, object_key="profiles/bea.png", content_type="image/png")
        profile.photo_reference = "profiles/bea.png"
        profile.save()
        going(bea, self.event)
        going(cy, self.event)
        people = {p["name"]: p for p in self.pin()["friends_going_people"]}
        self.assertRegex(people["Bea Lund"]["photo_url"], r"^/.+/")
        self.assertIsNone(people["Cy Ortiz"]["photo_url"])  # initials instead
        self.assertEqual(people["Cy Ortiz"]["initials"], "CO")

    def test_initials_fall_back_to_the_username_or_email(self):
        no_name = make_user("zoe.q")
        befriend(self.alex, no_name)
        going(no_name, self.event)
        self.assertEqual(self.pin()["friends_going_people"][0]["initials"], "ZQ")


class PinFriendsVisibilityTests(PinFriendsTestCase):
    """Avatars never reveal an event the viewer may not see (core/visibility.py)."""

    def test_a_friends_only_event_of_a_non_friend_never_appears(self):
        stranger = make_user("ivy", name="Ivy Stranger")
        hidden = make_event("Private Dinner", creator=stranger, visibility=Event.Visibility.FRIENDS)
        going(self.friends[0], hidden)
        self.assertIsNone(self.pin(hidden))
        self.assertIsNone(self.search_pin(hidden))

    def test_a_friends_only_event_of_a_friend_shows_its_friends(self):
        host = self.friends[0]
        dinner = make_event("Small Dinner", creator=host, visibility=Event.Visibility.FRIENDS)
        going(self.friends[1], dinner)
        self.assertEqual([p["name"] for p in self.pin(dinner)["friends_going_people"]],
                         ["Bea Lund", "Cy Ortiz"])


class PinFriendsQueryTests(PinFriendsTestCase):
    def queries_for_search(self):
        self.client.get("/events/search/")  # warm the session
        with CaptureQueriesContext(connection) as queries:
            self.client.get("/events/search/")
        return len(queries)

    def test_query_count_does_not_grow_with_friends_or_events(self):
        going(self.friends[0], self.event)
        few = self.queries_for_search()
        for number in range(5):
            event = make_event(f"Gig {number}")
            for friend in self.friends:
                going(friend, event)
        self.assertEqual(self.queries_for_search(), few)

    def test_no_extra_queries_when_no_friend_is_going(self):
        with_nobody = self.queries_for_search()
        going(self.friends[0], self.event)
        self.assertEqual(self.queries_for_search(), with_nobody + 2)


class PinBadgeStyleTests(TestCase):
    def read(self, path):
        with open(finders.find(path), encoding="utf-8") as f:
            return f.read()

    def badge_css(self):
        css = self.read("core/map.css")
        start = css.index("/* Friends going (#85, #114)")
        end = css.index("/* Send to Friend on the event page")  # next section since #120
        return css[start:end]

    def test_badge_is_lilac_with_no_yellow(self):
        css = self.badge_css()
        self.assertIn("--pin-lilac: #b98cff", css)
        self.assertIn("background: var(--pin-lilac)", css)
        self.assertNotIn("#f5b83d", css.lower())
        self.assertNotIn("245, 184, 61", css)

    def test_badge_sits_at_the_bottom_of_the_pin_with_stacked_avatars(self):
        css = self.badge_css()
        self.assertRegex(css, r"\.marker-friends \{[^}]*top: calc\(100% - [^}]*left: 50%")
        self.assertRegex(css, r"\.marker-friend \+ \.marker-friend \{\s*margin-left: -")
        self.assertIn("border-radius: 50%", css)

    def test_provider_shows_at_most_three_avatars_and_never_injects_names_as_html(self):
        js = self.read("core/map_provider.js")
        self.assertIn("var MAX_PIN_FRIENDS = 3;", js)
        self.assertIn(".slice(0, MAX_PIN_FRIENDS)", js)
        badge = js[js.index("function friendAvatar"):js.index("function eventMarker")]
        self.assertNotIn("innerHTML", badge)
        self.assertIn("initials.textContent", badge)
        self.assertTrue(re.search(r'image\.addEventListener\("error"', badge))
