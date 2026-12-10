"""Send to Friend checkboxes have no white outline when checked (#129).

The outline came from the native light-theme checkbox and Chrome's default
focus ring (blue with a white halo) on the dark panel. The test client can't
render either, so these tests pin the CSS; the look at 375px and desktop is in
the PR's screenshots.
"""

from django.test import SimpleTestCase, TestCase

from core.tests.test_friend_profiles import befriend, make_event
from core.tests.test_friends import make_user
from core.tests.test_glass import css_rule, static_source


class ShareCheckboxCssTests(SimpleTestCase):
    def setUp(self):
        self.css = static_source("core/map.css")

    def test_checked_box_has_no_outline_and_uses_the_app_blue_on_dark(self):
        rule = css_rule(self.css, ".invite-friend-list input")
        self.assertIn("outline: none;", rule)
        self.assertIn("accent-color: #4da3ff;", rule)
        self.assertIn("color-scheme: dark;", rule)

    def test_keyboard_focus_keeps_a_visible_blue_ring(self):
        rule = css_rule(self.css, ".invite-friend-list input:focus-visible")
        self.assertIn("outline: 3px solid #4da3ff;", rule)
        self.assertNotIn("#fff", rule.lower())
        self.assertNotIn("white", rule)


class ShareFormStylesheetTests(TestCase):
    """The pages with the Send to Friend form load the fixed stylesheet."""

    def setUp(self):
        self.me = make_user("me", name="Me")
        befriend(self.me, make_user("alex", name="Alex"))
        self.event = make_event("Jazz Night", creator=self.me)
        self.client.force_login(self.me)

    def test_event_page_shows_the_checkboxes_with_the_new_css(self):
        response = self.client.get(f"/events/{self.event.pk}/")
        self.assertContains(response, 'class="invite-friend-list"')
        self.assertContains(response, 'type="checkbox" name="recipients"')
        self.assertContains(response, "core/map.css?v=overflow-125-envelope-115-checkbox-129-panel-116-sent-117-toast-127-going-167")

    def test_map_page_event_window_uses_the_new_css(self):
        self.assertContains(self.client.get("/map/"), "core/map.css?v=overflow-125-envelope-115-checkbox-129-panel-116-sent-117-toast-127-going-167")
