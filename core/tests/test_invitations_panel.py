"""The restyled Invitations panel and its collapse chevron (#116)."""

import re

from core.models import EventAttendance
from core.tests.test_glass import css_rule, static_source
from core.tests.test_invitations_envelope import EnvelopeTestCase


def tag(html, pattern):
    return re.search(pattern, html).group(0)


def chevron(html):
    return tag(html, r'<button[^>]*class="invitations-chevron"[^>]*>')


def body(html):
    return tag(html, r'<div[^>]*id="invitations-body"[^>]*>')


def panel(html):
    start = html.index('id="invitations"')
    return html[start:html.index("</section>", start)]


class RowTests(EnvelopeTestCase):
    def test_date_and_time_come_before_the_title(self):
        self.invite(self.alex, "Jazz Night")
        row = tag(panel(self.map_html()), r'<li class="invitation"[\s\S]*?</li>')
        self.assertLess(row.index('class="invitation-when"'), row.index('class="invitation-event"'))

    def test_no_answer_yet_is_not_shown(self):
        self.invite(self.alex, "Jazz Night")
        self.assertNotIn("No answer yet", panel(self.map_html()))

    def test_an_answer_is_still_shown_with_add_to_calendar(self):
        self.invite(self.alex, "Jazz Night")
        self.invite(self.cy, "Morning Run", answered=EventAttendance.Status.GOING)
        html = panel(self.map_html())
        self.assertRegex(html, r'class="invitation-status">Going · <a id="add-to-calendar-')

    def test_view_all_is_kept(self):
        self.invite(self.alex, "Jazz Night")
        self.assertIn('class="invitations-view-all" href="/invitations/"', panel(self.map_html()))


class ChevronTests(EnvelopeTestCase):
    def test_the_chevron_sits_next_to_the_title_and_controls_the_list(self):
        self.invite(self.alex, "Jazz Night")
        html = panel(self.map_html())
        header = tag(html, r'class="invitations-header">[\s\S]*?</div>')
        self.assertLess(header.index("invitations-title"), header.index("invitations-chevron"))
        self.assertLess(header.index("invitations-chevron"), header.index("invitations-view-all"))
        self.assertIn('aria-controls="invitations-body"', chevron(html))

    def test_expanded_while_something_is_unanswered(self):
        self.invite(self.alex, "Jazz Night")
        html = self.map_html()
        self.assertIn('aria-expanded="true"', chevron(html))
        self.assertIn('aria-label="Collapse Invitations"', chevron(html))
        self.assertNotIn("hidden", body(html))

    def test_auto_collapsed_once_everything_is_answered(self):
        self.invite(self.alex, "Jazz Night", answered=EventAttendance.Status.MAYBE)
        html = self.map_html()
        self.assertIn('aria-expanded="false"', chevron(html))
        self.assertIn('aria-label="Expand Invitations"', chevron(html))
        self.assertIn("hidden", body(html))

    def test_answering_the_last_one_collapses_the_panel(self):
        event = self.invite(self.alex, "Jazz Night")
        invitation = event.invitations.get()
        response = self.reply(invitation, "going")
        self.assertTrue(response.url.startswith("/map/#invitation"))  # invitations.js shows the box
        self.assertIn('aria-expanded="false"', chevron(self.map_html()))

    def test_the_chevron_direction_follows_aria_expanded(self):
        css = static_source("core/map.css")
        self.assertIn("rotate(180deg)", css_rule(css, '.invitations-chevron[aria-expanded="true"] svg'))

    def test_the_script_toggles_the_list_and_aria_expanded(self):
        js = static_source("core/invitations.js")
        self.assertIn('document.getElementById("invitations-body")', js)
        self.assertIn('chevron.setAttribute("aria-expanded"', js)
        self.assertIn("body.hidden = !expanded", js)

    def test_the_header_uses_the_spacing_tokens_and_no_new_glass(self):
        css = static_source("core/map.css")
        self.assertIn("var(--space-panel-pad)", css_rule(css, ".invitations-header"))
        for selector in (".invitations-header", ".invitations-chevron"):
            self.assertNotIn("backdrop-filter", css_rule(css, selector))
