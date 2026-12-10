"""Event page action row (#118, #167): Calendar | Send to a Friend, and the heart-only favorite."""

import re
from datetime import datetime, timedelta

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from core.models import EventFavorite
from core.tests.test_event_page import NEW_YORK, make_event, make_user
from core.tests.test_spacing import css_rule, static_source


def footer(html):
    return html[html.index('<footer class="event-footer">'):html.index("</footer>")]


def article(html):
    return html[html.index('<article class="event-detail">'):html.index("</article>")]


def tag(html, element_id):
    """The opening tag of the element with this id."""
    return re.search(rf'<[a-z]+ id="{element_id}"[^>]*>', html).group(0)


class ActionRowTestCase(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)
        start = timezone.now() + timedelta(days=2)
        self.event = make_event(start_at=start, end_at=start + timedelta(hours=2))

    def page(self, event=None, suffix=""):
        return self.client.get(f"/events/{(event or self.event).pk}/{suffix}").content.decode()


class ButtonsSideBySideTests(ActionRowTestCase):
    def test_calendar_then_send_in_one_row_without_the_heart(self):
        row = footer(self.page())
        row = row[row.index('<div class="event-actions">'):row.index('id="action-status"')]
        self.assertLess(row.index('id="save-to-calendar"'), row.index('id="send-to-friend"'))
        self.assertNotIn("favorite-button", row)

    def test_calendar_is_the_outlined_secondary_button(self):
        calendar = tag(self.page(), "save-to-calendar")
        self.assertIn("event-action--secondary", calendar)
        self.assertIn(f'href="/events/{self.event.pk}/calendar.ics"', calendar)
        self.assertIn("download", calendar)
        self.assertIn('aria-label="Save to Calendar"', calendar)

    def test_send_to_a_friend_is_the_filled_primary_button(self):
        html = self.page()
        self.assertIn("event-action--primary", tag(html, "send-to-friend"))
        self.assertIn("Send to a Friend", footer(html))


    def test_the_event_page_loads_map_css_before_event_css_so_the_tokens_exist(self):
        html = self.client.get(f"/events/{self.event.pk}/").content.decode()
        self.assertLess(html.index("core/map.css"), html.index("core/event.css"))


class SendToFriendTests(ActionRowTestCase):
    def test_it_opens_the_invite_panel_below_the_row(self):
        html = self.page()
        button = tag(html, "send-to-friend")
        panel_id = f"invite-friends-{self.event.pk}"
        self.assertIn(f'data-opens="{panel_id}"', button)
        self.assertIn(f'aria-controls="{panel_id}"', button)
        self.assertIn('aria-expanded="false"', button)
        self.assertIn(f'id="{panel_id}"', footer(html))
        self.assertNotIn(f'id="{panel_id}"', article(html))

    def test_logged_out_it_falls_back_to_sharing_the_link(self):
        self.client.logout()
        button = tag(self.page(), "send-to-friend")
        self.assertIn("js-share", button)
        self.assertIn(f'data-share-url="http://testserver/events/{self.event.pk}/"', button)
        self.assertNotIn("data-opens", button)

    def test_after_the_event_ends_it_falls_back_to_sharing_the_link(self):
        ended = make_event(location="Past",
                           start_at=datetime(2020, 1, 1, 19, tzinfo=NEW_YORK),
                           end_at=datetime(2020, 1, 1, 21, tzinfo=NEW_YORK))
        button = tag(self.page(ended), "send-to-friend")
        self.assertIn("js-share", button)
        self.assertNotIn("data-opens", button)

    def test_the_event_window_keeps_its_own_invite_panel_and_no_action_row(self):
        popup = self.page(suffix="popup/")
        self.assertIn("Send to Friend", popup)
        self.assertNotIn('class="event-actions"', popup)


class HeartOnlyFavoriteTests(ActionRowTestCase):
    def test_the_heart_has_no_visible_label_but_an_accessible_one(self):
        html = self.page()
        button = re.search(r'<button type="button" class="favorite-button".*?</button>', html, re.S).group(0)
        self.assertNotIn("favorite-label", button)
        visible = re.sub(r"<[^>]+>", "", button).strip()
        self.assertEqual(visible, "♡")
        self.assertIn('aria-label="Add to Favorites"', button)
        self.assertIn('aria-pressed="false"', button)

    def test_a_favorited_event_reads_remove_from_favorites(self):
        EventFavorite.objects.create(user=self.user, event=self.event)
        html = self.page()
        self.assertIn('aria-label="Remove from Favorites"', html)
        self.assertIn('aria-pressed="true"', html)
        self.assertIn(">♥<", html)

    def test_the_heart_sits_in_the_byline_under_the_image_not_the_action_row(self):
        html = self.page()
        self.assertNotIn("favorite-button", footer(html))
        heart = article(html).index('class="favorite-button"')
        self.assertGreater(heart, article(html).index('class="event-detail-image"'))
        self.assertLess(heart, article(html).index('id="event-detail-title"'))

    def test_logged_out_the_heart_links_to_login_with_a_label(self):
        self.client.logout()
        link = re.search(r'<a class="favorite-button"[^>]*>', self.page()).group(0)
        self.assertIn('aria-label="Log in to favorite this event"', link)

    def test_the_event_window_shows_the_heart_only_too(self):
        popup = self.page(suffix="popup/")
        self.assertIn('aria-label="Add to Favorites"', popup)
        self.assertNotIn("favorite-label", popup)


class ScriptAndStyleTests(SimpleTestCase):
    def test_toggling_updates_pressed_and_label(self):
        js = static_source("core/favorites.js")
        self.assertIn('button.setAttribute("aria-pressed", String(payload.favorited))', js)
        self.assertIn('"Remove from Favorites" : "Add to Favorites"', js)
        self.assertIn('button.setAttribute("aria-label", label)', js)
        self.assertNotIn("favorite-label", js)

    def test_share_binds_every_share_button_and_the_panel_opener_syncs_aria(self):
        js = static_source("core/event.js")
        self.assertIn("document.querySelectorAll('.js-share').forEach(bind)", js)
        self.assertIn("button.dataset.shareStatus", js)
        self.assertIn("document.querySelectorAll('[data-opens]')", js)
        self.assertIn("button.setAttribute('aria-expanded', String(panel.open))", js)

    def test_two_equal_columns(self):
        css = static_source("core/event.css")
        self.assertIn("grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);",
                      css_rule(css, ".event-actions"))
        self.assertNotIn(".event-actions .favorite-button", css)
        secondary = css_rule(css, ".event-action--secondary")
        primary = css_rule(css, ".event-action--primary")
        self.assertIn("background: transparent", secondary)
        self.assertIn("background: var(--create-bg)", primary)
        self.assertIn("border: 2px solid #4da3ff", css_rule(css, ".event-action"))

    def test_send_to_a_friend_wears_the_create_button_violet(self):
        css = static_source("core/event.css")
        primary = css_rule(css, ".event-action--primary")
        self.assertIn("border-color: var(--create-bg)", primary)
        self.assertIn("color: var(--create-text)", primary)
        hover = css_rule(css, ".event-action--primary:hover")
        self.assertIn("background: var(--create-bg-hover)", hover)
        self.assertIn("border-color: var(--create-bg-hover)", hover)
        self.assertNotIn("#79bbff", css)
        # It uses the very tokens the Create button uses, so the two cannot drift apart.
        map_css = static_source("core/map.css")
        create = css_rule(map_css, ".create-event-button")
        self.assertIn("background: var(--create-bg)", create)
        self.assertIn("color: var(--create-text)", create)
        self.assertIn("--create-bg: #7c3aed;", map_css)

    def test_targets_are_at_least_44px(self):
        css = static_source("core/event.css")
        self.assertIn("min-height: 3.25rem", css_rule(css, ".event-action"))
        self.assertIn("min-width: 44px", static_source("core/favorites.css"))
