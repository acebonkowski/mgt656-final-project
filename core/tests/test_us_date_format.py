"""
US date format everywhere (#121): every date reads like "Dec 1, 2026".

The clock is fixed at Nov 28, 2026 so an event on Dec 1, 2026 is upcoming and
shows on the map, in search, in invitations and in My Events.
"""

import re
from datetime import date, datetime, timedelta
from datetime import timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.template import Context, Template
from django.test import SimpleTestCase
from django.utils import timezone

from core.dates import US_DATE_FORMAT, us_date, us_datetime
from core.models import EventAttendance, EventInvitation
from core.tests.test_friend_profiles import make_event
from core.tests.test_friends import at
from core.tests.test_invitations import InvitationTestCase
from core.tests.test_spacing import static_source

NEW_YORK = ZoneInfo("America/New_York")
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=NEW_YORK)
START = datetime(2026, 12, 1, 19, 0, tzinfo=NEW_YORK)  # a Tuesday
DATE = "Dec 1, 2026"
DATE_TIME = "Dec 1, 2026 · 7:00 PM"
# The old formats this issue replaces: a weekday prefix, or no year.
OLD_FORMATS = re.compile(r"\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun), (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b"
                         r"|\bDec 1(?!, 2026)\b")


class HelperTests(SimpleTestCase):
    def test_the_format_is_month_day_year(self):
        self.assertEqual(US_DATE_FORMAT, "M j, Y")
        self.assertEqual(us_date(date(2026, 12, 1)), DATE)
        self.assertEqual(us_date(date(2026, 5, 9)), "May 9, 2026")

    def test_aware_datetimes_use_the_new_york_day(self):
        late = datetime(2026, 12, 2, 4, 30, tzinfo=dt_timezone.utc)  # 11:30 PM Dec 1 in New York
        self.assertEqual(us_date(late), DATE)
        self.assertEqual(us_datetime(late), "Dec 1, 2026 · 11:30 PM")

    def test_empty_values_render_nothing(self):
        self.assertEqual(us_date(None), "")
        self.assertEqual(us_datetime(""), "")

    def test_the_filter_respects_the_timezone_tag(self):
        template = Template('{% load tz date_tags %}{% timezone "America/New_York" %}'
                            '{{ value|us_date }}{% endtimezone %}|{{ missing|us_date }}')
        late = datetime(2026, 12, 2, 4, 30, tzinfo=dt_timezone.utc)
        self.assertEqual(template.render(Context({"value": late})), f"{DATE}|")

    def test_the_js_helper_formats_month_day_year(self):
        source = static_source("core/dates.js")
        self.assertIn("window.usDate", source)
        self.assertIn('month: "short", day: "numeric", year: "numeric"', source)
        self.assertIn('timeZone: "America/New_York"', source)


class PagesShowUsDatesTests(InvitationTestCase):
    """Alex is signed in. Bea hosts Jazz Night on Dec 1, 2026 and invited Alex."""

    def setUp(self):
        clock = at(NOW)
        clock.start()
        self.addCleanup(clock.stop)
        super().setUp()
        self.show = make_event("Dec Show", creator=self.bea, start_at=START,
                               end_at=START + timedelta(hours=2))
        EventInvitation.objects.create(sender=self.bea, recipient=self.alex, event=self.show,
                                       last_sent_at=timezone.now())

    def assertUsDates(self, html, expected=DATE_TIME):
        self.assertIn(expected, html)
        old = OLD_FORMATS.search(html)
        self.assertIsNone(old, f"old date format still shown: {old and old.group()!r}")

    def test_event_page(self):
        self.assertUsDates(self.client.get(f"/events/{self.show.pk}/").content.decode())

    def test_map_popup(self):
        self.assertUsDates(self.client.get(f"/events/{self.show.pk}/popup/").content.decode())

    def test_overnight_end_date_on_the_event_page(self):
        late = make_event("Late Show", creator=self.bea, start_at=START + timedelta(hours=3),
                          end_at=START + timedelta(hours=6))
        html = self.client.get(f"/events/{late.pk}/").content.decode()
        self.assertIn("Dec 1, 2026 · 10:00 PM", html)
        self.assertIn("Dec 2, 2026 · 1:00 AM", html)

    def test_search_results(self):
        events = self.client.get("/events/search/").json()["events"]
        result = next(event for event in events if event["id"] == self.show.pk)
        self.assertEqual(result["start_label"], DATE_TIME)
        self.assertEqual(result["start_at"], "2026-12-01T19:00:00-05:00")  # machine format unchanged

    def test_search_cards_and_chips_use_the_shared_formats(self):
        source = static_source("core/search.js")
        self.assertIn("when.textContent = event.start_label;", source)
        self.assertIn("window.usDate(f.date_from)", source)
        self.assertNotIn("toLocaleDateString", source)
        self.assertNotIn("weekday", source)
        html = self.client.get("/map/").content.decode()
        self.assertLess(html.index("core/dates.js"), html.index("core/search.js"))

    def test_invitations_box_on_the_map(self):
        self.assertUsDates(self.client.get("/map/").content.decode())

    def test_invitations_page_received_and_sent(self):
        EventInvitation.objects.create(sender=self.alex, recipient=self.cy, event=self.show,
                                       last_sent_at=timezone.now())
        received = self.client.get("/invitations/").content.decode()
        sent = self.client.get("/invitations/?tab=sent").content.decode()
        self.assertUsDates(received)
        self.assertUsDates(sent)

    def test_my_events(self):
        EventAttendance.objects.create(user=self.alex, event=self.show,
                                       status=EventAttendance.Status.GOING)
        html = self.client.get("/my-events/").content.decode()
        self.assertIn(f">{DATE}</time>", html)
        self.assertIn("7:00 PM", html)
        self.assertIsNone(OLD_FORMATS.search(html))

    def test_machine_readable_datetimes_are_unchanged(self):
        html = self.client.get(f"/events/{self.show.pk}/").content.decode()
        self.assertIn('<time datetime="2026-12-01T19:00:00-05:00">', html)
        ics = self.client.get(f"/events/{self.show.pk}/calendar.ics")
        self.assertEqual(ics.status_code, 200)
        self.assertIn(b"20261201T190000", ics.content)
