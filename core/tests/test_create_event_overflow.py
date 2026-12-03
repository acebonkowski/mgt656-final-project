"""Create-event dialog never scrolls sideways (#125).

Two causes, found with Playwright at 375px and desktop width:
- the hidden AM/PM radios inherited `.event-form input { width: 100% }` and
  stuck out past the dialog's right edge, every time it opened;
- the form's grid columns were `auto`, so long unbroken text (an error) or the
  native file input on the edit page widened the whole form.

The test client can't lay out a page, so these tests pin the CSS the fix relies
on; the browser check at both widths is in the PR.
"""

import re

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from core.tests.test_glass import css_rule, static_source

MAP_CSS = "core/map.css"


class OverflowCssTests(SimpleTestCase):
    def setUp(self):
        self.css = static_source(MAP_CSS)

    def test_hidden_am_pm_radios_take_no_width(self):
        rule = css_rule(self.css, ".time12-period input")
        for declaration in ("position: absolute;", "width: 1px;", "height: 1px;",
                            "min-height: 0;", "clip-path: inset(50%);"):
            self.assertIn(declaration, rule)
        self.assertNotIn("width: 100%", rule)

    def test_am_pm_switch_contains_its_radios(self):
        self.assertIn("position: relative;", css_rule(self.css, ".time12-period"))

    def test_form_and_field_columns_cannot_outgrow_their_box(self):
        for selector in (".event-form", ".event-field"):
            with self.subTest(selector=selector):
                self.assertIn("grid-template-columns: minmax(0, 1fr);",
                              css_rule(self.css, selector))

    def test_long_unbroken_error_text_wraps(self):
        rule = css_rule(self.css, ".event-form .errorlist,\n.form-errors,\n.image-error")
        self.assertIn("overflow-wrap: anywhere;", rule)

    def test_fix_does_not_hide_overflow_on_the_page_or_dialog(self):
        # The fix is at the source, not by clipping the page (#125).
        for selector in ("body", "html", ".event-form-dialog", ".map-screen"):
            for match in re.finditer(r"(^|\n|,)\s*" + re.escape(selector) + r"\s*[,{]", self.css):
                rule = self.css[match.end():].split("}", 1)[0]
                with self.subTest(selector=selector):
                    self.assertNotIn("overflow-x: hidden", rule)


class OverflowStylesheetVersionTests(TestCase):
    """Browsers must fetch the fixed map.css, not a cached copy."""

    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user(username="wide@yale.edu"))

    def test_create_dialog_page_loads_the_new_map_css(self):
        self.assertContains(self.client.get("/map/"), "core/map.css?v=overflow-125-envelope-115")
