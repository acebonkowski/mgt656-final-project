"""Event page layout (#119): alternating detail rows, From and To rows, headline gap."""

import re
from datetime import datetime

from django.test import SimpleTestCase, TestCase

from core.tests.test_event_page import NEW_YORK, make_event, make_user
from core.tests.test_spacing import css_rule, static_source


def rows(html):
    """(label, data-field, value text) for each detail row, in order."""
    found = re.findall(
        r'<div class="event-row"><dt>([^<]+)</dt><dd data-field="([a-z]+)">(.*?)</dd></div>', html)
    return [(label, field, re.sub(r"<[^>]+>", "", value)) for label, field, value in found]


class DetailRowTests(TestCase):
    def setUp(self):
        self.client.force_login(make_user())
        self.event = make_event()

    def page(self, event=None, suffix=""):
        return self.client.get(f"/events/{(event or self.event).pk}/{suffix}").content.decode()

    def test_every_field_is_its_own_row(self):
        html = self.page()
        self.assertEqual([field for _, field, _ in rows(html)],
                         ["category", "start", "end", "location", "price", "link"])
        dl = html[html.index('<dl class="event-rows">'):html.index("</dl>")]
        self.assertEqual(dl.count("<dt>"), dl.count('<div class="event-row">'))

    def test_from_and_to_are_two_rows_with_one_label_each(self):
        labels = {field: label for label, field, _ in rows(self.page())}
        self.assertEqual(labels["start"], "From")
        self.assertEqual(labels["end"], "To")
        self.assertNotIn("Date &amp; Time", self.page())

    def test_from_is_the_start_and_to_is_the_end(self):
        values = {field: value for _, field, value in rows(self.page())}
        self.assertEqual(values["start"], "Fri, Nov 20, 2026 · 7:00 PM")
        self.assertEqual(values["end"], "9:00 PM")

    def test_an_overnight_event_shows_the_end_date_in_to(self):
        late = make_event(name="Late Show",
                          start_at=datetime(2026, 11, 20, 22, 0, tzinfo=NEW_YORK),
                          end_at=datetime(2026, 11, 21, 1, 0, tzinfo=NEW_YORK))
        values = {field: value for _, field, value in rows(self.page(late))}
        self.assertEqual(values["start"], "Fri, Nov 20, 2026 · 10:00 PM")
        self.assertEqual(values["end"], "Sat, Nov 21, 2026 · 1:00 AM")

    def test_times_are_machine_readable(self):
        html = self.page()
        self.assertIn('<time datetime="2026-11-20T19:00:00-05:00">', html)
        self.assertIn('<time datetime="2026-11-20T21:00:00-05:00">', html)

    def test_headline_and_subline_are_one_unit(self):
        html = self.page()
        heading = html[html.index('<header class="event-heading">'):]
        heading = heading[:heading.index("</header>")]
        self.assertIn('id="event-detail-title"', heading)
        self.assertIn('class="event-description"', heading)

    def test_the_event_window_uses_the_same_rows(self):
        self.assertEqual([f for _, f, _ in rows(self.page(suffix="popup/"))],
                         ["category", "start", "end", "location", "price", "link"])


class RowStyleTests(SimpleTestCase):
    def setUp(self):
        self.map_css = static_source("core/map.css")
        self.event_css = static_source("core/event.css")

    def test_rows_alternate_soft_backgrounds(self):
        odd = css_rule(self.map_css, ".event-detail .event-row")
        even = css_rule(self.map_css, ".event-detail .event-row:nth-child(even)")
        odd_bg = re.search(r"background: (rgba\([^)]+\))", odd).group(1)
        even_bg = re.search(r"background: (rgba\([^)]+\))", even).group(1)
        self.assertNotEqual(odd_bg, even_bg)
        for background in (odd_bg, even_bg):  # soft: low alpha
            self.assertLessEqual(float(background.rsplit(",", 1)[1].rstrip(")")), 0.1)

    def test_rows_have_padding_and_keep_two_aligned_columns(self):
        row = css_rule(self.map_css, ".event-detail .event-row")
        self.assertIn("padding: var(--space-row-pad", row)
        self.assertIn("grid-template-columns: subgrid", row)
        self.assertIn("grid-column: 1 / -1", row)

    def test_the_headline_gap_is_larger_than_before(self):
        # Before #119 the gap above the first row was the token once (dt margin-top).
        rule = css_rule(self.event_css, ".event-main .event-heading")
        factor = float(re.search(r"calc\(var\(--space-row-gap\) \* ([0-9.]+)\)", rule).group(1))
        self.assertGreaterEqual(factor, 2)
