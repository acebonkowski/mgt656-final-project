"""Received / Sent switch in the Invitations box, and the View All tabs (#117)."""

import re
from datetime import timedelta

from django.utils import timezone

from core import invitations
from core.models import EventAttendance, EventInvitation
from core.tests.test_friend_profiles import befriend, make_event
from core.tests.test_glass import css_rule, static_source
from core.tests.test_invitations import InvitationTestCase


class SentTestCase(InvitationTestCase):
    """Alex is signed in; Bea and Cy are his friends."""

    def soon(self, name, days=1, hours=2):
        start = timezone.now() + timedelta(days=days)
        return make_event(name, start_at=start, end_at=start + timedelta(hours=hours))

    def invite(self, recipient, event, sender=None):
        return EventInvitation.objects.create(sender=sender or self.alex, recipient=recipient,
                                              event=event, last_sent_at=timezone.now())

    def answer(self, user, event, status=EventAttendance.Status.GOING):
        EventAttendance.objects.create(user=user, event=event, status=status)

    def map_html(self):
        return self.client.get("/map/").content.decode()

    def sent_list(self):
        html = self.map_html()
        start = html.index('id="invitations-sent"')
        return html[start:html.index("</section>", start)]


class OpenSentTests(SentTestCase):
    def test_open_sent_invitations_are_grouped_per_event_soonest_first(self):
        later, sooner = self.soon("Late Show", days=3), self.soon("Jazz Night", days=1)
        self.invite(self.bea, later)
        self.invite(self.bea, sooner)
        self.invite(self.cy, sooner)
        groups = invitations.open_sent(self.alex)
        self.assertEqual([group["event"].name for group in groups], ["Jazz Night", "Late Show"])
        self.assertEqual([user.profile.display_name for user in groups[0]["recipients"]], ["Bea", "Cy"])

    def test_answered_invitations_are_not_open(self):
        event = self.soon("Jazz Night")
        self.invite(self.bea, event)
        self.invite(self.cy, event)
        self.answer(self.cy, event, EventAttendance.Status.NOT_GOING)
        [group] = invitations.open_sent(self.alex)
        self.assertEqual([user.profile.display_name for user in group["recipients"]], ["Bea"])

    def test_an_event_everyone_answered_drops_out(self):
        event = self.soon("Jazz Night")
        self.invite(self.bea, event)
        self.answer(self.bea, event, EventAttendance.Status.MAYBE)
        self.assertEqual(invitations.open_sent(self.alex), [])

    def test_ended_events_are_not_open(self):
        start = timezone.now() - timedelta(days=1)
        self.invite(self.bea, make_event("Old Show", start_at=start, end_at=start + timedelta(hours=2)))
        self.assertEqual(invitations.open_sent(self.alex), [])

    def test_only_my_own_sent_invitations(self):
        befriend(self.bea, self.cy)
        self.invite(self.cy, self.soon("Jazz Night"), sender=self.bea)
        self.assertEqual(invitations.open_sent(self.alex), [])
        self.invite(self.alex, self.soon("Brunch"), sender=self.bea)  # received, not sent
        self.assertEqual(invitations.open_sent(self.alex), [])


class PanelSentModeTests(SentTestCase):
    def test_sent_rows_use_the_date_above_title_layout(self):
        event = self.soon("Jazz Night")
        self.invite(self.bea, event)
        self.invite(self.cy, event)
        html = self.sent_list()
        self.assertLess(html.index('class="invitation-when"'), html.index('class="invitation-event"'))
        self.assertIn(">Jazz Night</a>", html)
        self.assertIn("Waiting on Bea and Cy", html)

    def test_answered_sent_invitations_are_not_listed(self):
        event = self.soon("Jazz Night")
        self.invite(self.bea, event)
        self.answer(self.bea, event)
        self.assertNotIn("Jazz Night", self.sent_list())

    def test_empty_message_when_nothing_is_open(self):
        self.assertIn("No open invitations sent.", self.sent_list())

    def test_the_switch_starts_on_received(self):
        html = self.map_html()
        switch = re.search(r'class="invitations-switch"[\s\S]*?</div>', html).group(0)
        self.assertRegex(switch, r'data-mode="received" aria-pressed="true"')
        self.assertRegex(switch, r'data-mode="sent" aria-pressed="false"')
        self.assertRegex(html, r'id="invitations-received">')
        self.assertRegex(html, r'id="invitations-sent" hidden>')

    def test_view_all_links_for_each_mode(self):
        html = self.map_html()
        self.assertIn('class="invitations-view-all" href="/invitations/"', html)
        self.assertRegex(html, r'data-mode="received"[^>]*data-view-all="/invitations/"')
        self.assertRegex(html, r'data-mode="sent"[^>]*data-view-all="/invitations/\?tab=sent"')

    def test_the_script_switches_lists_and_view_all(self):
        js = static_source("core/invitations.js")
        self.assertIn('setAttribute("aria-pressed"', js)
        self.assertIn('viewAll.setAttribute("href", button.getAttribute("data-view-all"))', js)

    def test_the_counter_still_counts_received_only(self):
        self.invite(self.bea, self.soon("Jazz Night"))  # sent by Alex, unanswered
        self.assertIn('aria-label="Invitations, None Unanswered"', self.map_html())

    def test_the_switch_adds_no_glass_of_its_own(self):
        rule = css_rule(static_source("core/map.css"), ".invitations-switch")
        self.assertNotIn("backdrop-filter", rule)
        self.assertIn("var(--space-row-gap)", rule)


class ViewAllTabTests(SentTestCase):
    def test_received_is_the_default_tab(self):
        event = self.soon("Brunch")
        self.invite(self.alex, event, sender=self.bea)
        response = self.client.get("/invitations/")
        self.assertEqual(response.context["tab"], "received")
        [item] = response.context["received_items"]
        self.assertEqual((item["event"], item["person"]["name"], item["status_label"]),
                         (event, "Bea", "No answer yet"))
        self.assertContains(response, 'href="/invitations/" aria-current="page"')

    def test_received_tab_includes_answered_invitations(self):
        event = self.soon("Brunch")
        self.invite(self.alex, event, sender=self.bea)
        self.answer(self.alex, event, EventAttendance.Status.MAYBE)
        [item] = self.client.get("/invitations/").context["received_items"]
        self.assertEqual(item["status_label"], "Maybe")

    def test_received_tab_empty_state(self):
        self.assertContains(self.client.get("/invitations/"), "No invitations yet.")

    def test_sent_tab_is_the_full_sent_list_with_answers(self):
        event = self.soon("Jazz Night")
        self.invite(self.bea, event)
        self.invite(self.cy, event)
        self.answer(self.cy, event)
        response = self.client.get("/invitations/?tab=sent")
        self.assertEqual(response.context["tab"], "sent")
        [group] = response.context["groups"]
        self.assertEqual([i["status_label"] for i in group["items"]], ["No answer yet", "Going"])
        self.assertContains(response, 'href="/invitations/?tab=sent" aria-current="page"')

    def test_an_unknown_tab_falls_back_to_received(self):
        self.assertEqual(self.client.get("/invitations/?tab=nope").context["tab"], "received")

    def test_resend_returns_to_the_sent_tab(self):
        invitation = self.invite(self.bea, self.soon("Jazz Night"))
        response = self.client.post(f"/invitations/{invitation.pk}/resend/")
        self.assertRedirects(response, "/invitations/?tab=sent", fetch_redirect_response=False)
