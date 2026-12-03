"""Edit and Delete on one line for the event's creator (#126)."""

from django.test import SimpleTestCase, TestCase

from core.tests.test_event_page import make_event, make_user
from core.tests.test_spacing import css_rule, static_source


class OwnerActionsMarkupTests(TestCase):
    def test_edit_and_delete_sit_side_by_side_in_one_flex_row(self):
        user = make_user()
        self.client.force_login(user)
        event = make_event(creator=user)
        html = self.client.get(f"/events/{event.pk}/").content.decode()
        nav = html[html.index('<nav class="event-owner-actions"'):]
        nav = nav[:nav.index("</nav>")]
        self.assertIn("Edit</a>", nav)
        self.assertIn('<button type="submit">Delete</button>', nav)


class OwnerActionsStyleTests(SimpleTestCase):
    def setUp(self):
        self.css = static_source("core/map.css")

    def test_both_controls_centre_their_labels_the_same_way(self):
        # A link puts its text at the top of its box, a button centres it; the
        # labels were 4px apart in Chrome before this rule.
        rule = css_rule(self.css, ".event-owner-actions a,\n.event-owner-actions button")
        self.assertIn("display: inline-flex", rule)
        self.assertIn("align-items: center", rule)
        self.assertIn("box-sizing: border-box", rule)

    def test_the_rule_comes_after_the_shared_button_style(self):
        shared = self.css.index(".event-owner-actions a,\n.event-owner-actions button,\n.event-edit-form button")
        fix = self.css.index("Edit is a link and Delete a button (#126)")
        self.assertLess(shared, fix)

    def test_the_delete_form_is_a_flex_box_too(self):
        self.assertIn("display: flex", css_rule(self.css, ".event-owner-actions form"))
        self.assertIn("align-items: center", css_rule(self.css, ".event-owner-actions"))
