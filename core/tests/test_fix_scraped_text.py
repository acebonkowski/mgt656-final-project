"""Backfill for scraped text cut mid-word by old imports (#167).

The AI (core.llm, via enrichment.ai_headline) is mocked in every test.
"""

from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from core.event_import import enrichment
from core.models import AIUsage, Event

CONFIGURED = dict(OPENROUTER_API_KEY="fake-key", OPENROUTER_MODEL="test/model", AI_GLOBAL_DAILY_LIMIT=200)
OLD_TITLE = "Career networking evening with alumni and frien..."  # old cut: 47 characters + dots
OLD_DESCRIPTION = ("word " * 60)[:297] + "..."  # old cut at 300, inside a word


def make_event(n, days=1, **overrides):
    start = timezone.now() + timedelta(days=days, hours=n)
    values = dict(
        image="default", name=f"Event {n}", description=f"Description {n}",
        category=Event.Category.values[0], start_at=start, end_at=start + timedelta(hours=1),
        location=f"Hall {n}", latitude="41.311000", longitude="-72.925000",
        source="som", external_id=str(n), link=f"https://example.test/{n}",
    )
    values.update(overrides)
    return Event.objects.create(**values)


def run(*args):
    out = StringIO()
    call_command("fix_scraped_text", *args, stdout=out)
    return out.getvalue()


class DescriptionTests(TestCase):
    def test_an_old_cut_description_is_trimmed_to_a_whole_word_and_flagged(self):
        self.assertEqual(len(OLD_DESCRIPTION), 300)
        event = make_event(1, description=OLD_DESCRIPTION)
        run()
        event.refresh_from_db()
        self.assertTrue(event.description_truncated)
        self.assertTrue(event.description.endswith("word..."))
        self.assertLessEqual(len(event.description), 300)
        self.assertNotIn("wor...", event.description.replace("word...", ""))

    def test_other_descriptions_are_left_alone(self):
        natural = make_event(1, description="Bring a friend...")  # ends in dots, but not an old cut
        flagged = make_event(2, description=OLD_DESCRIPTION, description_truncated=True)
        by_user = make_event(3, description=OLD_DESCRIPTION, source="", external_id="")
        ended = make_event(4, description=OLD_DESCRIPTION, days=-3)
        run()
        self.assertEqual(natural.description_truncated, Event.objects.get(pk=natural.pk).description_truncated)
        for event, text in ((natural, "Bring a friend..."), (flagged, OLD_DESCRIPTION),
                            (by_user, OLD_DESCRIPTION), (ended, OLD_DESCRIPTION)):
            event.refresh_from_db()
            self.assertEqual(event.description, text)
        self.assertFalse(Event.objects.get(pk=natural.pk).description_truncated)
        self.assertFalse(Event.objects.get(pk=by_user.pk).description_truncated)
        self.assertFalse(Event.objects.get(pk=ended.pk).description_truncated)

    def test_running_it_again_changes_nothing(self):
        event = make_event(1, description=OLD_DESCRIPTION)
        run()
        event.refresh_from_db()
        first = event.description
        out = run()
        event.refresh_from_db()
        self.assertEqual(event.description, first)
        self.assertIn("0 description(s)", out)


@override_settings(**CONFIGURED)
class TitleTests(TestCase):
    def test_an_old_cut_title_gets_an_ai_headline_and_the_call_is_counted(self):
        event = make_event(1, name=OLD_TITLE)
        with mock.patch.object(enrichment, "ai_headline", return_value="Alumni Career Networking") as headline:
            out = run()
        event.refresh_from_db()
        self.assertEqual(event.name, "Alumni Career Networking")
        headline.assert_called_once()
        self.assertEqual(AIUsage.objects.filter(kind=AIUsage.Kind.HEADLINE_GENERATION, user=None).count(), 1)
        self.assertIn("headlines=1", out)

    def test_a_failed_headline_falls_back_to_a_whole_word_trim(self):
        event = make_event(1, name=OLD_TITLE)
        with mock.patch.object(enrichment, "ai_headline", side_effect=ValueError()):
            out = run()
        event.refresh_from_db()
        self.assertEqual(event.name, "Career networking evening with alumni and...")
        self.assertIn("failed=1", out)

    def test_limit_caps_ai_calls_and_the_rest_are_trimmed(self):
        first = make_event(1, name=OLD_TITLE)
        second = make_event(2, name=OLD_TITLE)
        with mock.patch.object(enrichment, "ai_headline", return_value="Alumni Networking") as headline:
            run("--limit", "1")
        headline.assert_called_once()
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.name, "Alumni Networking")
        self.assertEqual(second.name, "Career networking evening with alumni and...")

    @override_settings(AI_GLOBAL_DAILY_LIMIT=0)
    def test_the_daily_cap_stops_ai_calls_but_titles_are_still_trimmed(self):
        event = make_event(1, name=OLD_TITLE)
        with mock.patch.object(enrichment, "ai_headline") as headline:
            out = run()
        headline.assert_not_called()
        event.refresh_from_db()
        self.assertEqual(event.name, "Career networking evening with alumni and...")
        self.assertIn("stopped_at_cap=True", out)

    @override_settings(OPENROUTER_API_KEY="", OPENROUTER_MODEL="")
    def test_without_ai_configured_titles_are_only_trimmed(self):
        event = make_event(1, name=OLD_TITLE)
        with mock.patch.object(enrichment, "ai_headline") as headline:
            out = run()
        headline.assert_not_called()
        event.refresh_from_db()
        self.assertEqual(event.name, "Career networking evening with alumni and...")
        self.assertIn("AI is not configured", out)

    def test_user_events_and_short_titles_are_never_touched(self):
        by_user = make_event(1, name=OLD_TITLE, source="", external_id="")
        short = make_event(2, name="Jazz Night...")
        with mock.patch.object(enrichment, "ai_headline") as headline:
            run()
        headline.assert_not_called()
        by_user.refresh_from_db()
        short.refresh_from_db()
        self.assertEqual((by_user.name, short.name), (OLD_TITLE, "Jazz Night..."))

    def test_running_it_again_makes_no_more_calls(self):
        make_event(1, name=OLD_TITLE)
        with mock.patch.object(enrichment, "ai_headline", return_value="Alumni Networking") as headline:
            run()
            run()
        headline.assert_called_once()
        self.assertEqual(AIUsage.objects.count(), 1)


@override_settings(**CONFIGURED)
class DryRunTests(TestCase):
    def test_dry_run_lists_changes_but_makes_no_calls_and_changes_nothing(self):
        title = make_event(1, name=OLD_TITLE)
        desc = make_event(2, description=OLD_DESCRIPTION)
        with mock.patch.object(enrichment, "ai_headline") as headline:
            out = run("--dry-run")
        headline.assert_not_called()
        title.refresh_from_db()
        desc.refresh_from_db()
        self.assertEqual(title.name, OLD_TITLE)
        self.assertEqual(desc.description, OLD_DESCRIPTION)
        self.assertFalse(desc.description_truncated)
        self.assertEqual(AIUsage.objects.count(), 0)
        self.assertIn("Dry run", out)
        self.assertIn("1 description(s) and 1 title(s)", out)
