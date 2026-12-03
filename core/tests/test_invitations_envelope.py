"""The Invitations envelope at the top left of the map (#115)."""

import re
from datetime import timedelta

from django.utils import timezone

from core.models import EventAttendance, EventInvitation
from core.tests.test_friend_profiles import befriend, make_event
from core.tests.test_friends import make_user
from core.tests.test_glass import css_rule, static_source
from core.tests.test_invitations import InvitationTestCase


def toggle_tag(html):
    """The envelope's opening <button ...> tag."""
    return re.search(r'<button[^>]*class="invitations-toggle[^"]*"[^>]*>', html).group(0)


def box_tag(html):
    return re.search(r'<details[^>]*id="invitations"[^>]*>', html).group(0)


def envelope(html):
    """The envelope button, from its opening tag to its closing tag."""
    start = html.index(toggle_tag(html))
    return html[start:html.index("</button>", start)]


class EnvelopeTestCase(InvitationTestCase):
    """Bea is signed in; Alex and Cy are her friends."""

    def setUp(self):
        super().setUp()
        befriend(self.bea, self.cy)
        self.client.force_login(self.bea)

    def invite(self, sender, name, answered=None):
        start = timezone.now() + timedelta(days=1)
        event = make_event(name, start_at=start, end_at=start + timedelta(hours=2))
        EventInvitation.objects.create(sender=sender, recipient=self.bea, event=event,
                                       last_sent_at=timezone.now())
        if answered:
            EventAttendance.objects.create(user=self.bea, event=event, status=answered)
        return event

    def map_html(self):
        return self.client.get("/map/").content.decode()


class CounterTests(EnvelopeTestCase):
    def test_two_unanswered_show_a_closed_envelope_with_2(self):
        self.invite(self.alex, "Jazz Night")
        self.invite(self.cy, "Speaker Series")
        self.invite(self.alex, "Morning Run", answered=EventAttendance.Status.GOING)  # not counted
        html = self.map_html()
        tag = toggle_tag(html)
        self.assertIn('data-envelope="closed"', tag)
        self.assertIn('aria-label="Invitations, 2 Unanswered"', tag)
        self.assertRegex(envelope(html), r'class="friend-request-badge invitations-count"[^>]*>2</span>')

    def test_no_unanswered_shows_an_open_envelope_with_no_counter(self):
        self.invite(self.alex, "Morning Run", answered=EventAttendance.Status.MAYBE)
        html = self.map_html()
        tag = toggle_tag(html)
        self.assertIn('data-envelope="open"', tag)
        self.assertIn('aria-label="Invitations, None Unanswered"', tag)
        self.assertNotIn("invitations-count", envelope(html))

    def test_no_invitations_at_all_also_shows_the_open_envelope(self):
        self.client.force_login(make_user("newbie", name="Newbie"))
        self.assertIn('data-envelope="open"', toggle_tag(self.map_html()))

    def test_more_than_nine_shows_9_plus_and_the_full_count_for_screen_readers(self):
        for number in range(12):
            self.invite(self.alex, f"Event {number}")
        html = self.map_html()
        self.assertIn('aria-label="Invitations, 12 Unanswered"', toggle_tag(html))
        self.assertRegex(envelope(html), r"invitations-count[^>]*>9\+</span>")

    def test_the_old_header_badge_is_gone(self):
        self.invite(self.alex, "Jazz Night")
        html = self.map_html()
        summary = re.search(r"<summary>.*?</summary>", html, re.S).group(0)
        self.assertNotIn("friend-request-badge", summary)


class PanelTests(EnvelopeTestCase):
    def test_the_envelope_controls_the_invitations_panel(self):
        html = self.map_html()
        self.assertIn('aria-controls="invitations"', toggle_tag(html))
        self.assertIn('class="invitations-box glass"', box_tag(html))
        self.assertIn("core/invitations.js", html)

    def test_the_panel_opens_on_load_when_something_is_unanswered(self):
        self.invite(self.alex, "Jazz Night")
        html = self.map_html()
        self.assertIn('aria-expanded="true"', toggle_tag(html))
        self.assertIn(" open", box_tag(html))
        self.assertNotIn("hidden", box_tag(html))

    def test_the_panel_waits_for_a_click_when_nothing_is_unanswered(self):
        html = self.map_html()
        self.assertIn('aria-expanded="false"', toggle_tag(html))
        self.assertIn("hidden", box_tag(html))

    def test_the_script_toggles_the_panel_and_keeps_aria_expanded_in_sync(self):
        js = static_source("core/invitations.js")
        self.assertIn('getElementById("invitations")', js)
        self.assertIn('addEventListener("click"', js)
        self.assertIn('setAttribute("aria-expanded"', js)
        self.assertIn("location.hash", js)  # shown again after a reply redirect

    def test_the_script_runs_before_search_js_drops_the_hash(self):
        html = self.map_html()
        self.assertLess(html.index("core/invitations.js"), html.index("core/search.js"))


class PlacementTests(EnvelopeTestCase):
    def test_the_envelope_sits_top_left_and_right_of_the_side_panel_on_desktop(self):
        css = static_source("core/map.css")
        toggle = css_rule(css, ".invitations-toggle")
        self.assertIn("top: var(--invitations-top)", toggle)
        self.assertIn("left: var(--invitations-left)", toggle)
        self.assertIn("--invitations-left: calc(var(--search-panel-width) + 0.75rem)", css)

    def test_the_panel_is_no_longer_docked_at_the_bottom(self):
        box = css_rule(static_source("core/map.css"), ".invitations-box")
        self.assertNotIn("bottom:", box)
        self.assertIn("left: var(--invitations-left)", box)

    def test_the_envelope_uses_the_shared_glass_surface(self):
        rule = css_rule(static_source("core/map.css"), ".invitations-toggle")
        for prop in ("background", "box-shadow", "backdrop-filter"):
            self.assertNotIn(prop, rule)
