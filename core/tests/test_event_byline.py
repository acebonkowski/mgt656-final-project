"""Byline under the event image (#167): host or source on the left, heart far right."""

import re

from django.test import TestCase

from core.tests.test_event_page import make_event, make_user
from core.tests.test_spacing import css_rule, static_source


def byline(html):
    start = html.index('<div class="event-byline">')
    first = html.index("</div>", start)  # closes the favorite's own div
    return html[start:html.index("</div>", first + 1)]


class BylineTests(TestCase):
    def setUp(self):
        self.viewer = make_user("viewer@yale.edu")
        self.host = make_user("host@yale.edu")
        self.client.force_login(self.viewer)

    def page(self, event, suffix=""):
        return self.client.get(f"/events/{event.pk}/{suffix}").content.decode()

    def test_host_then_heart_in_one_row_between_the_image_and_the_title(self):
        event = make_event(creator=self.host)
        for suffix in ("", "popup/"):
            with self.subTest(suffix=suffix):
                html = self.page(event, suffix)
                row = byline(html)
                self.assertLess(row.index("Hosted by"), row.index('class="favorite-button"'))
                self.assertGreater(html.index('class="event-byline"'), html.index('class="event-detail-image"'))
                self.assertLess(html.index('class="event-byline"'), html.index('id="event-detail-title"'))
                self.assertEqual(html.count('class="favorite-button"'), 1)

    def test_an_imported_event_shows_its_source_on_the_left(self):
        event = make_event(source="som", external_id="1")
        row = byline(self.page(event))
        self.assertLess(row.index("From <strong>Yale SOM</strong>"), row.index('class="favorite-button"'))

    def test_logged_out_the_row_has_only_the_login_heart(self):
        event = make_event(creator=self.host)
        self.client.logout()
        row = byline(self.page(event))
        self.assertNotIn("Hosted by", row)
        self.assertNotIn("people-pill", row)
        self.assertIn("Log in to favorite this event", row)

    def test_an_event_with_no_host_or_source_keeps_just_the_heart(self):
        row = byline(self.page(make_event()))
        self.assertNotIn("people-pill", row)
        self.assertIn('class="favorite-button"', row)

    def test_the_host_pill_is_not_in_the_top_pills_block(self):
        event = make_event(creator=self.host)
        html = self.page(event)
        self.assertNotIn('class="event-people"', html)  # nobody is going, so no top block
        self.assertEqual(html.count("host-pill"), 1)


class BylineStyleTests(TestCase):
    css = static_source("core/event_people.css")
    own = css[css.index("/* Byline (#167)"):]  # the rules written for the row itself

    def test_a_flex_row_with_the_host_left_and_the_heart_pushed_right(self):
        row = css_rule(self.own, ".event-byline")
        self.assertIn("display: flex", row)
        self.assertIn("justify-content: space-between", row)
        heart = css_rule(self.own, ".event-byline .event-favorite")
        self.assertIn("margin: 0 0 0 auto", heart)
        self.assertIn("flex: none", heart)

    def test_the_pill_colours_apply_in_the_byline_too(self):
        self.assertTrue(re.search(r"\.event-people,\s*\.event-byline \{\s*--people-lilac", self.css))

    def test_a_long_host_name_shrinks_instead_of_pushing_the_heart_out(self):
        self.assertIn("min-width: 0", css_rule(self.own, ".event-byline .people-pill"))
