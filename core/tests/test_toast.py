"""Success toast after deleting an event (#127)."""

import re

from django.contrib.messages import constants
from django.contrib.messages.storage.base import Message
from django.test import SimpleTestCase, TestCase

from core.models import Event
from core.templatetags.toast_tags import toasts, without_toasts
from core.tests.test_event_page import make_event, make_user
from core.tests.test_spacing import css_rule, static_source


def toast_texts(html):
    return re.findall(r'<span class="toast-text">([^<]*)</span>', html)


class DeleteToastTests(TestCase):
    def setUp(self):
        self.owner = make_user("owner@yale.edu")
        self.client.force_login(self.owner)
        self.event = make_event(creator=self.owner)

    def delete(self, event=None):
        return self.client.post(f"/events/{(event or self.event).pk}/delete/", follow=True)

    def test_a_delete_lands_on_the_map_with_an_event_deleted_toast(self):
        response = self.delete()
        self.assertEqual(response.redirect_chain[-1][0], "/map/")
        self.assertFalse(Event.objects.filter(pk=self.event.pk).exists())
        [message] = list(response.context["messages"])
        self.assertEqual(str(message), "Event deleted")
        self.assertEqual(message.level, constants.SUCCESS)
        self.assertIn("toast", message.extra_tags)

    def test_the_toast_is_a_status_with_a_check_mark(self):
        html = self.delete().content.decode()
        self.assertEqual(toast_texts(html), ["Event deleted"])
        region = html[html.index('<div class="toast-region"'):]
        self.assertTrue(region.startswith('<div class="toast-region" role="status" aria-live="polite">'))
        self.assertIn('class="toast toast--success" data-toast', region)
        self.assertIn('<polyline points="20 6 9 17 4 12"/>', region)  # the check mark
        self.assertIn("core/toast.css", html)
        self.assertIn("core/toast.js", html)

    def test_it_is_not_also_shown_in_the_invitations_box(self):
        html = self.delete().content.decode()
        self.assertEqual(html.count("Event deleted"), 1)
        self.assertNotIn('class="invitations-messages"', html)

    def test_it_shows_once(self):
        self.delete()
        self.assertEqual(toast_texts(self.client.get("/map/").content.decode()), [])

    def test_no_toast_when_someone_else_tries_to_delete(self):
        other = make_event(creator=make_user("other@yale.edu"), location="Elsewhere")
        response = self.client.post(f"/events/{other.pk}/delete/")
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Event.objects.filter(pk=other.pk).exists())
        self.assertEqual(toast_texts(self.client.get("/map/").content.decode()), [])

    def test_no_toast_for_a_missing_event_or_a_get(self):
        self.assertEqual(self.client.post("/events/99999/delete/").status_code, 404)
        self.assertEqual(self.client.get(f"/events/{self.event.pk}/delete/").status_code, 405)
        self.assertEqual(toast_texts(self.client.get("/map/").content.decode()), [])

    def test_no_toast_region_without_toast_messages(self):
        self.assertNotIn("toast-region", self.client.get("/map/").content.decode())

    def test_the_event_page_can_show_toasts_but_the_event_window_cannot(self):
        page = self.client.get(f"/events/{self.event.pk}/").content.decode()
        self.assertIn("core/toast.js", page)
        popup = self.client.get(f"/events/{self.event.pk}/popup/").content.decode()
        self.assertNotIn("toast", popup)


class ToastFilterTests(SimpleTestCase):
    def setUp(self):
        self.toast = Message(constants.SUCCESS, "Event deleted", extra_tags="toast")
        self.plain = Message(constants.SUCCESS, "Sent to Bea.")
        self.error = Message(constants.ERROR, "Nope", extra_tags="toasty")  # not the tag

    def test_toasts_and_the_rest_split_the_messages(self):
        messages = [self.toast, self.plain, self.error]
        self.assertEqual(toasts(messages), [self.toast])
        self.assertEqual(without_toasts(messages), [self.plain, self.error])


class ToastStyleAndScriptTests(SimpleTestCase):
    def setUp(self):
        self.css = static_source("core/toast.css")
        self.js = static_source("core/toast.js")

    def test_green_and_fixed_at_the_top_left(self):
        region = css_rule(self.css, ".toast-region")
        self.assertIn("position: fixed", region)
        self.assertIn("top: calc(0.75rem + env(safe-area-inset-top))", region)
        self.assertIn("left: calc(0.75rem + env(safe-area-inset-left))", region)
        self.assertIn("background: #1f9d55", css_rule(self.css, ".toast"))

    def test_it_leaves_after_about_three_seconds_or_on_click(self):
        self.assertIn("var TOAST_MS = 3000;", self.js)
        self.assertIn('toast.addEventListener("click"', self.js)

    def test_no_motion_for_people_who_ask_for_less(self):
        self.assertIn("@media (prefers-reduced-motion: reduce)", self.css)
        self.assertIn("prefers-reduced-motion: reduce", self.js)
