"""The "more" link on cut scraped descriptions (#167)."""

from django.test import TestCase

from core.tests.test_event_page import make_event, make_user

CUT = "A long talk about campus life and more and more and..."
ORIGINAL = "https://example.com/original-event"


class MoreLinkTests(TestCase):
    def setUp(self):
        self.client.force_login(make_user())

    def pages(self, event):
        return {
            "page": self.client.get(f"/events/{event.pk}/").content.decode(),
            "popup": self.client.get(f"/events/{event.pk}/popup/").content.decode(),
        }

    def description(self, html):
        start = html.index('<p class="event-description">')
        return html[start:html.index("</p>", start)]

    def test_a_cut_scraped_description_ends_with_dots_and_a_more_link_to_the_original(self):
        event = make_event(description=CUT, source="som", external_id="1",
                           link=ORIGINAL, description_truncated=True)
        for where, html in self.pages(event).items():
            with self.subTest(where=where):
                text = self.description(html)
                self.assertIn(CUT + ' <a class="event-more"', text)
                self.assertIn(f'href="{ORIGINAL}"', text)
                self.assertIn('target="_blank" rel="noopener">more</a>', text)

    def test_a_scraped_description_that_fits_has_no_more_link(self):
        event = make_event(description="Short and whole", source="som", external_id="2",
                           link=ORIGINAL, description_truncated=False)
        for where, html in self.pages(event).items():
            with self.subTest(where=where):
                self.assertNotIn("event-more", html)

    def test_a_user_created_event_never_gets_a_more_link(self):
        event = make_event(description=CUT)  # no source: made by a user
        for where, html in self.pages(event).items():
            with self.subTest(where=where):
                self.assertNotIn("event-more", html)

    def test_no_more_link_without_an_original_to_open(self):
        event = make_event(description=CUT, source="som", external_id="3",
                           link="", description_truncated=True)
        self.assertNotIn("event-more", self.pages(event)["page"])

    def test_logged_out_visitors_see_the_link_too(self):
        event = make_event(description=CUT, source="som", external_id="4",
                           link=ORIGINAL, description_truncated=True)
        self.client.logout()
        html = self.client.get(f"/events/{event.pk}/").content.decode()
        self.assertIn(f'href="{ORIGINAL}"', self.description(html))
