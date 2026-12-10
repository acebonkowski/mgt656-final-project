"""Change-username page: roomier rows and a back arrow (#128), to Settings since #169.

Spacing is pinned through the CSS rules; how it looks at 375px and desktop is
in the PR's screenshots.
"""

import re

from django.test import SimpleTestCase, TestCase

from accounts.tests.test_usernames import USERNAME_URL, make_user
from core.tests.test_glass import css_rule, static_source

BACK_ARROW = re.compile(
    r'<a class="back" href="/settings/" aria-label="Back to Settings">&larr;</a>')


class BackArrowTests(TestCase):
    def test_change_page_has_the_arrow_at_the_top(self):
        self.client.force_login(make_user("ari@yale.edu", "ari"))
        html = self.client.get(USERNAME_URL).content.decode()
        card = html.split('<main class="auth-card glass">', 1)[1]
        self.assertRegex(card, BACK_ARROW)
        self.assertLess(card.index('class="back"'), card.index("<h1>"))

    def test_the_old_bottom_link_is_gone(self):
        self.client.force_login(make_user("ari@yale.edu", "ari"))
        html = self.client.get(USERNAME_URL).content.decode()
        self.assertNotIn("← Friends", html)
        self.assertNotIn('href="/friends/"', html)
        self.assertEqual(html.count('href="/settings/"'), 1)

    def test_the_arrow_lands_on_settings(self):
        self.client.force_login(make_user("ari@yale.edu", "ari"))
        html = self.client.get(USERNAME_URL).content.decode()
        href = re.search(r'<a class="back" href="([^"]+)"', html).group(1)
        response = self.client.get(href)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<title>Settings")

    def test_first_time_choosers_get_no_arrow(self):
        # The gate sends them here; they cannot open Settings yet.
        self.client.force_login(make_user("new@yale.edu", ""))
        response = self.client.get(USERNAME_URL)
        self.assertContains(response, "Choose a Username.")
        self.assertNotContains(response, 'class="back"')


class RowSpacingTests(TestCase):
    def test_page_uses_the_spaced_layout_and_fresh_stylesheet(self):
        self.client.force_login(make_user("ari@yale.edu", "ari"))
        response = self.client.get(USERNAME_URL)
        for marker in ('class="username-page"', 'class="username-form"',
                       'class="username-field"', "accounts/auth.css?v=username-128"):
            self.assertContains(response, marker)


class RowSpacingCssTests(SimpleTestCase):
    def setUp(self):
        self.css = static_source("accounts/auth.css")

    def test_rows_are_twice_the_shared_row_gap_apart(self):
        rule = css_rule(self.css, ".username-page,\n.username-form")
        self.assertIn("display: grid;", rule)
        self.assertIn("gap: calc(2 * var(--space-row-gap));", rule)

    def test_label_input_and_help_stay_together(self):
        self.assertIn("gap: calc(var(--space-row-gap) / 2);",
                      css_rule(self.css, ".username-field"))

    def test_the_gap_token_exists_and_is_larger_than_the_old_spacing(self):
        # Before #128 the rows were 0.4rem apart (label/hint margins).
        theme = static_source("core/theme.css")
        phone = float(re.search(r"--space-row-gap:\s*([\d.]+)rem", theme).group(1))
        self.assertGreaterEqual(2 * phone, 4 * 0.4)
