"""Landing page on the Welcome screen (#165).

The layout itself is CSS (split screen on desktop, one view at a time on mobile).
These tests cover what the server decides: the content, and whether this browser
gets the mobile intro first or goes straight to the login.
"""

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from accounts.models import Profile
from accounts.tests.helpers import STUDENT, last_code, send_code
from accounts.views import RETURNING_COOKIE

User = get_user_model()


@override_settings(EMAIL_DELIVERY_ENABLED=True)
class LandingContentTests(TestCase):
    def test_has_logo_headline_paragraph_and_discover_button(self):
        response = self.client.get("/login/")
        self.assertContains(response, 'class="landing-logo"')
        self.assertContains(response, 'id="landing-headline"')
        self.assertContains(response, "landing-copy")
        self.assertContains(response, ">Discover now</a>")

    def test_login_form_stays_on_the_page(self):
        response = self.client.get("/login/")
        self.assertContains(response, "<h1>Welcome to Yale Events</h1>", html=True)
        self.assertContains(response, "Your Yale Email Address")
        self.assertContains(response, ">Send Code</button>")


@override_settings(EMAIL_DELIVERY_ENABLED=True)
class MobileIntroTests(TestCase):
    def test_first_visit_shows_the_intro_first(self):
        response = self.client.get("/login/")
        self.assertContains(response, "landing--intro")
        self.assertNotContains(response, "landing--login")

    def test_discover_now_opens_the_login_and_remembers_the_visitor(self):
        response = self.client.get("/login/?start=1")
        self.assertRedirects(response, "/login/", fetch_redirect_response=False)
        self.assertIn(RETURNING_COOKIE, response.cookies)
        self.assertTrue(response.cookies[RETURNING_COOKIE]["httponly"])
        page = self.client.get("/login/")
        self.assertContains(page, "landing--login")
        self.assertNotContains(page, "landing--intro")

    def test_returning_visitor_goes_straight_to_login(self):
        self.client.cookies[RETURNING_COOKIE] = "1"
        response = self.client.get("/login/")
        self.assertContains(response, "landing--login")
        self.assertNotContains(response, "landing--intro")

    def test_a_returning_visitor_keeps_their_next_page(self):
        self.client.get("/login/?start=1")
        self.client.get("/login/?next=/my-events/")
        self.assertEqual(self.client.session["login_next"], "/my-events/")

    def test_logging_in_marks_the_visitor_as_returning(self):
        send_code(self.client, STUDENT)
        response = self.client.post("/login/code/", {"code": last_code()})
        self.assertEqual(response.status_code, 302)
        self.assertIn(RETURNING_COOKIE, response.cookies)

    def test_after_logout_the_login_is_shown_directly(self):
        send_code(self.client, STUDENT)
        self.client.post("/login/code/", {"code": last_code()})
        self.client.cookies.pop("sessionid", None)
        self.assertContains(self.client.get("/login/"), "landing--login")

    def test_failed_submit_shows_the_login_not_the_intro(self):
        response = self.client.post("/login/", {"email": "nobody@gmail.com"})
        self.assertContains(response, "landing--login", status_code=400)
        self.assertNotContains(response, "landing--intro", status_code=400)

    def test_signed_in_user_is_redirected_away_from_the_landing_page(self):
        user = User.objects.create_user(username="a@yale.edu")
        Profile.objects.create(user=user)
        self.client.force_login(user)
        self.assertEqual(self.client.get("/login/").status_code, 302)
