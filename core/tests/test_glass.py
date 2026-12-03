"""Heavy glassmorphism (#110): one shared glass style, used by every glass panel.

The test client can't render blur, so these tests check the rules the browser
relies on and that each panel carries the shared class; the look is checked
by hand at phone and desktop widths (screenshots in the PR).
"""

import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.test import SimpleTestCase, TestCase

THEME = "core/theme.css"
TEMPLATES = Path(settings.BASE_DIR) / "templates"
# Pages that don't use the app's look: the graded A/B page keeps its own
# inline styles, and home.html is an unused placeholder.
NOT_THEMED = {"abtest/page.html", "core/home.html"}


def static_source(path):
    return Path(finders.find(path)).read_text()


def page_templates():
    for path in sorted(TEMPLATES.rglob("*.html")):
        name = path.relative_to(TEMPLATES).as_posix()
        source = path.read_text()
        if "<head" in source and name not in NOT_THEMED:
            yield name, source


def css_rule(css, selector):
    return css.split(selector + " {", 1)[1].split("}", 1)[0]


class ThemeStylesheetTests(SimpleTestCase):
    def test_every_page_loads_theme_css_before_its_own_styles(self):
        pages = list(page_templates())
        self.assertGreaterEqual(len(pages), 13)
        for name, source in pages:
            with self.subTest(page=name):
                links = re.findall(r"<link rel=\"stylesheet\" href=\"\{% static '([^']+)' %\}", source)
                self.assertTrue(links, "page links no stylesheet")
                self.assertEqual(links[0], THEME)

    def test_glass_tokens_use_the_portfolio_values(self):
        css = static_source(THEME)
        self.assertIn("--glass-blur: 28px;", css)
        self.assertIn("--glass-saturate: 1.8;", css)
        self.assertIn("--glass-filter: blur(var(--glass-blur)) saturate(var(--glass-saturate));", css)
        self.assertIn("--glass-bg: rgba(255, 255, 255, 0.11);", css)  # low end of 0.11-0.26
        self.assertIn("inset 0 1px 0 rgba(255, 255, 255, 0.3)", css)
        self.assertIn("inset 0 -1px 0 rgba(255, 255, 255, 0.1)", css)
        self.assertIn("--glass-drop: 0 8px 32px rgba(0, 0, 0, 0.5);", css)
        self.assertIn("--glass-shadow: var(--glass-highlight), var(--glass-drop);", css)

    def test_glass_class_blurs_where_supported_and_falls_back_to_solid(self):
        css = static_source(THEME)
        base = css_rule(css, ".glass")
        self.assertIn("border: 0;", base)  # the portfolio has no solid border
        self.assertIn("background: var(--glass-bg-fallback);", base)
        self.assertIn("box-shadow: var(--glass-shadow);", base)
        supported = css.split("@supports", 1)[1]
        rule = css_rule(supported, ".glass")
        self.assertIn("background: var(--glass-bg);", rule)
        self.assertIn("-webkit-backdrop-filter: var(--glass-filter);", rule)
        self.assertIn("\n    backdrop-filter: var(--glass-filter);", rule)

    def test_no_stylesheet_has_its_own_copy_of_the_glass(self):
        roots = [Path(settings.BASE_DIR) / app / "static" for app in ("core", "accounts", "abtest")]
        sheets = [p for root in roots if root.exists() for p in root.rglob("*.css") if "vendor" not in p.parts]
        self.assertTrue(sheets)
        for sheet in sheets:
            if sheet.name == "theme.css":
                continue
            with self.subTest(sheet=sheet.name):
                self.assertNotIn("backdrop-filter", sheet.read_text())
        for name, source in page_templates():
            with self.subTest(page=name):
                self.assertNotIn("backdrop-filter", source)


class GlassPanelTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username="glass-user@yale.edu")
        self.client.force_login(user)
        self.html = self.client.get("/map/").content.decode()

    def test_map_panels_use_the_shared_glass_class(self):
        for needle in (
            'class="search-panel glass"',      # Home side panel
            'class="invitations-box glass"',   # invitations panel
            'class="profile-menu-panel glass"',
            'class="poi-legend glass"',
            'class="fallback glass"',
        ):
            with self.subTest(panel=needle):
                self.assertIn(needle, self.html)

    def test_panel_rules_leave_the_surface_to_glass(self):
        # A component rule loads after theme.css, so any background, border or
        # shadow it set would override .glass.
        for path, selector in (
            ("core/search.css", ".search-panel"),
            ("core/map.css", ".invitations-box"),
            ("core/map.css", ".invitations-header"),
            ("core/map.css", ".poi-legend"),
            ("accounts/auth.css", ".auth-card"),
        ):
            with self.subTest(selector=selector):
                rule = css_rule(static_source(path), selector)
                for prop in ("background", "border:", "box-shadow"):
                    self.assertNotIn(prop, rule)
        menu = css_rule(static_source("core/profile_menu.css"), ".profile-menu-panel")
        for prop in ("background", "border:", "box-shadow"):
            self.assertNotIn(prop, menu)

    def test_invitations_header_stays_put_while_the_list_scrolls(self):
        css = static_source("core/map.css")
        # #116: the header (title, chevron, View All) sits above the scrolling body.
        self.assertNotIn("sticky", css_rule(css, ".invitations-header"))
        self.assertIn("overflow-y: auto", css_rule(css, ".invitations-body"))
        markup = (TEMPLATES / "core/_invitations_box.html").read_text()
        self.assertLess(markup.index('class="invitations-header"'), markup.index('class="invitations-body"'))
