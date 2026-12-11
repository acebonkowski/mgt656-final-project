"""Public branding configuration and unchanged email identity."""
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings

from accounts.tests.helpers import last_code, send_code


@override_settings(APP_NAME="Campus Example", EMAIL_DELIVERY_ENABLED=True)
class BrandingTests(TestCase):
    def test_name_shared_by_heading_and_titles_without_changing_email(self):
        response = self.client.get('/login/')
        self.assertContains(response, '<h1>Welcome to Campus Example</h1>', html=True)
        self.assertContains(response, '<title>Welcome · Campus Example</title>', html=True)
        send_code(self.client)
        code = last_code()
        self.assertEqual(mail.outbox[0].subject, f'Your Yale Events login code: {code}')
        self.assertIn(f'Your login code is {code}.', mail.outbox[0].body)
        self.assertIn('works once', mail.outbox[0].body)
        self.assertContains(self.client.get('/login/code/'), '· Campus Example</title>')

    @override_settings(APP_LOGO_STATIC_PATH='branding/approved-logo.svg',
                       APP_FAVICON_STATIC_PATH='branding/approved-icon.svg')
    def test_configured_artwork_used_on_login_and_favicon_on_app_pages(self):
        response = self.client.get('/login/')
        self.assertContains(response, 'src="/static/branding/approved-logo.svg"')
        self.assertContains(response, 'alt="Campus Example logo"')
        self.assertContains(response, 'rel="icon" href="/static/branding/approved-icon.svg"')
        user = get_user_model().objects.create_user(username='branding@yale.edu')
        self.client.force_login(user)
        for url in ('/map/', '/my-events/', '/settings/', '/friends/'):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, 'rel="icon" href="/static/branding/approved-icon.svg"')
                self.assertContains(response, 'Campus Example</title>')

    @override_settings(APP_LOGO_STATIC_PATH='', APP_FAVICON_STATIC_PATH='')
    def test_pending_artwork_does_not_render_broken_images(self):
        response = self.client.get('/login/')
        self.assertNotContains(response, 'class="app-logo"')
        self.assertNotContains(response, 'rel="icon"')

    @override_settings(APP_NAME='Campus <Example> & Friends')
    def test_name_is_escaped_in_html(self):
        response = self.client.get('/login/')
        self.assertContains(response, 'Welcome to Campus &lt;Example&gt; &amp; Friends')
        self.assertNotContains(response, '<Example>')


class DefaultLogoTests(TestCase):
    """The party-hat bulldog SVG is the default logo and favicon (#162)."""

    def test_default_logo_and_favicon_are_the_bundled_svg(self):
        from django.conf import settings
        from django.contrib.staticfiles import finders

        self.assertEqual(settings.APP_LOGO_STATIC_PATH, 'accounts/branding/dans-plans-logo.svg')
        self.assertEqual(settings.APP_FAVICON_STATIC_PATH, settings.APP_LOGO_STATIC_PATH)
        path = finders.find(settings.APP_LOGO_STATIC_PATH)
        self.assertIsNotNone(path, 'logo file is missing from static files')
        with open(path, encoding='utf-8') as svg:
            content = svg.read()
        self.assertIn('<svg', content)
        self.assertIn('viewBox="0 0 680 1063"', content)  # matches the width/height in logo.html

    def test_login_page_shows_the_svg_logo_with_an_svg_favicon(self):
        response = self.client.get('/login/')
        self.assertContains(response, 'src="/static/accounts/branding/dans-plans-logo.svg"')
        self.assertContains(
            response,
            'rel="icon" href="/static/accounts/branding/dans-plans-logo.svg" type="image/svg+xml"',
        )

    @override_settings(APP_NAME='Campus Example')
    def test_landing_intro_shows_the_name_next_to_the_logo(self):
        response = self.client.get('/login/')
        self.assertContains(
            response,
            '<span>Campus Example</span>',
        )

    @override_settings(APP_FAVICON_STATIC_PATH='branding/icon.png')
    def test_png_favicon_gets_no_svg_type(self):
        response = self.client.get('/login/')
        self.assertContains(response, 'rel="icon" href="/static/branding/icon.png">')

    def test_landing_copy_invites_users_to_ask_dan(self):
        response = self.client.get('/login/')
        text = ' '.join(response.content.decode().split())
        self.assertIn('Ask Dan what is on, see what your friends are going to, and never miss the good stuff again.', text)
        self.assertNotIn('Ask our AI', text)
