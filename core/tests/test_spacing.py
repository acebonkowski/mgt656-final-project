"""More padding and row spacing (#111): shared spacing tokens in theme.css.

The test client can't lay out pages, so these tests check that the tokens are
larger than the old hard-coded values and that each screen's rules use them.
The look and the 375px no-horizontal-scroll check are done in a real browser
(screenshots and measurements in the PR).
"""

import re
from pathlib import Path

from django.contrib.staticfiles import finders
from django.test import SimpleTestCase


def static_source(path):
    return Path(finders.find(path)).read_text()


def css_rule(css, selector):
    return css.split(selector + " {", 1)[1].split("}", 1)[0]


def rem(css, token, scope):
    return float(re.search(rf"--{token}: ([0-9.]+)rem", scope).group(1))


class SpacingTokenTests(SimpleTestCase):
    def setUp(self):
        self.css = static_source("core/theme.css")
        self.phone = css_rule(self.css, ":root")
        self.desktop = self.css.split("@media (min-width: 48rem) {", 1)[1]

    def test_panel_padding_is_larger_than_before(self):
        # Before: side panel 0.6rem, invitations box 0.9rem, event card 1rem / 1.5rem.
        self.assertGreaterEqual(rem(self.css, "space-panel-pad", self.phone), 1.25)
        self.assertGreaterEqual(rem(self.css, "space-panel-pad", self.desktop), 1.75)

    def test_row_gap_is_larger_than_before(self):
        # Before: side panel results 0.4rem, invitations 0.75rem, person rows 0.6rem.
        self.assertGreater(rem(self.css, "space-row-gap", self.phone), 0.75)
        self.assertGreater(rem(self.css, "space-row-gap", self.desktop), 0.75)

    def test_row_padding_is_larger_than_before(self):
        # Before: search results 0.55rem 0.7rem, person rows 0.7rem 0.8rem.
        self.assertIn("--space-row-pad: 0.85rem 1rem;", self.phone)


class SpacingUsageTests(SimpleTestCase):
    def assert_uses(self, path, selector, *tokens):
        rule = css_rule(static_source(path), selector)
        for token in tokens:
            with self.subTest(selector=selector, token=token):
                self.assertIn(f"var(--{token})", rule)

    def test_side_panel(self):
        self.assert_uses("core/search.css", ".search-panel", "space-panel-pad")
        self.assert_uses("core/search.css", ".search-results", "space-row-gap")
        self.assert_uses("core/search.css", ".search-result", "space-row-pad")
        desktop = static_source("core/search.css").split("@media (min-width: 768px) {", 1)[1]
        self.assertIn("var(--space-panel-pad)", css_rule(desktop, ".search-panel"))

    def test_invitations_box(self):
        self.assert_uses("core/map.css", ".invitations-box summary", "space-panel-pad")
        self.assert_uses("core/map.css", ".invitations-body", "space-panel-pad")
        self.assert_uses("core/map.css", ".invitation-list", "space-row-gap")
        self.assert_uses("core/map.css", ".invitation", "space-row-gap")

    def test_invitations_page_rows(self):
        self.assert_uses("core/friends.css", ".person-list", "space-row-gap")
        self.assert_uses("core/friends.css", ".person-row", "space-row-pad")

    def test_event_page(self):
        self.assert_uses("core/event.css", ".event-main .event-detail", "space-panel-pad")
        self.assert_uses("core/event.css", ".event-join", "space-panel-pad")
        # Since #119 the spacing sits on the detail rows and the headline gap.
        self.assert_uses("core/event.css", ".event-main .event-heading", "space-row-gap")
        self.assert_uses("core/map.css", ".event-detail .event-row", "space-row-pad")
