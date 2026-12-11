"""Backfill command for events without an image (#123).

OpenRouter (core.llm.OpenAI) and storage uploads are mocked in every test;
nothing leaves the process.
"""

from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from openai import OpenAIError

from core.event_images import EVENT_IMAGE_STYLE
from core.models import DEFAULT_EVENT_IMAGE, AIUsage, Event
from core.tests.test_event_image_style import image_response

CONFIGURED = dict(
    OPENROUTER_API_KEY="fake-key", OPENROUTER_MODEL="test/model",
    OPENROUTER_IMAGE_MODEL="test/image-model",
    SUPABASE_STORAGE_URL="https://storage.example.test", SUPABASE_STORAGE_KEY="fake-storage-key",
    AI_GLOBAL_DAILY_LIMIT=200,
)


def make_event(n, image=DEFAULT_EVENT_IMAGE, days=1):
    start = timezone.now() + timedelta(days=days, hours=n)
    return Event.objects.create(
        image=image, name=f"Event {n}", description=f"Description {n}",
        category=Event.Category.values[0], start_at=start, end_at=start + timedelta(hours=1),
        location=f"Hall {n}", latitude="41.311000", longitude="-72.925000",
    )


def images():
    return dict(Event.objects.values_list("pk", "image"))


@override_settings(**CONFIGURED)
class GenerateMissingEventImagesTests(TestCase):
    def setUp(self):
        openai_patcher = mock.patch("core.llm.OpenAI")
        self.openai_cls = openai_patcher.start()
        self.addCleanup(openai_patcher.stop)
        self.create = self.openai_cls.return_value.chat.completions.create
        self.create.side_effect = lambda **kwargs: image_response()
        upload_patcher = mock.patch("core.photo_storage.upload")
        self.upload = upload_patcher.start()
        self.addCleanup(upload_patcher.stop)

        self.default = make_event(1)
        self.empty = make_event(2, image="")
        self.existing = make_event(3, image="events/own/photo.png")
        self.past = make_event(4, days=-3)

    def run_command(self, *args):
        out = StringIO()
        call_command("generate_missing_event_images", *args, stdout=out)
        return out.getvalue()

    def test_every_listed_event_without_an_image_gets_one(self):
        output = self.run_command()
        self.default.refresh_from_db()
        self.empty.refresh_from_db()
        self.assertTrue(self.default.image.startswith("events/generated/"))
        self.assertTrue(self.empty.image.startswith("events/generated/"))
        self.assertEqual(self.create.call_count, 2)
        self.assertEqual(self.upload.call_count, 2)
        self.assertIn("generated=2", output)
        self.assertIn("still_without_image=0", output)

    def test_requests_use_the_yale_style(self):
        self.run_command()
        for call in self.create.call_args_list:
            self.assertTrue(call.kwargs["messages"][0]["content"].endswith(EVENT_IMAGE_STYLE))

    def test_existing_images_and_past_events_are_left_alone(self):
        self.run_command()
        self.existing.refresh_from_db()
        self.past.refresh_from_db()
        self.assertEqual(self.existing.image, "events/own/photo.png")
        self.assertEqual(self.past.image, DEFAULT_EVENT_IMAGE)
        prompts = " ".join(c.kwargs["messages"][0]["content"] for c in self.create.call_args_list)
        self.assertNotIn("Event 3", prompts)
        self.assertNotIn("Event 4", prompts)

    def test_second_run_changes_nothing(self):
        self.run_command()
        before, usage_before = images(), AIUsage.objects.count()
        self.create.reset_mock()
        self.upload.reset_mock()
        output = self.run_command()
        self.assertEqual(images(), before)
        self.assertEqual(AIUsage.objects.count(), usage_before)
        self.create.assert_not_called()
        self.upload.assert_not_called()
        self.assertIn("0 listed event(s) without an image", output)
        self.assertIn("ai_calls=0", output)

    def test_dry_run_makes_no_calls_and_changes_nothing(self):
        before = images()
        output = self.run_command("--dry-run")
        self.assertEqual(images(), before)
        self.assertEqual(AIUsage.objects.count(), 0)
        self.create.assert_not_called()
        self.upload.assert_not_called()
        self.assertIn("2 listed event(s) without an image", output)
        self.assertIn("App-wide AI calls left today: 200", output)
        self.assertIn(f"would generate: #{self.default.pk}", output)
        self.assertIn("Dry run", output)

    @override_settings(OPENROUTER_API_KEY="", SUPABASE_STORAGE_URL="")
    def test_dry_run_works_without_configuration(self):
        output = self.run_command("--dry-run")
        self.assertIn("Will generate up to 2", output)

    @override_settings(SUPABASE_EVENT_PHOTO_BUCKET="event-photos-check")
    def test_output_names_the_target_bucket_first(self):
        for args in ((), ("--dry-run",)):
            with self.subTest(args=args):
                output = self.run_command(*args)
                self.assertTrue(output.startswith("Target bucket: event-photos-check\n"), output)

    @override_settings(SUPABASE_EVENT_PHOTO_BUCKET="event-photos-check")
    def test_uploads_go_to_the_named_bucket(self):
        self.run_command()
        self.assertTrue(self.upload.called)
        for call in self.upload.call_args_list:
            self.assertEqual(call.kwargs.get("bucket"), "event-photos-check")

    def test_limit_caps_the_ai_calls(self):
        output = self.run_command("--limit", "1")
        self.assertEqual(self.create.call_count, 1)
        self.assertEqual(AIUsage.objects.count(), 1)
        self.default.refresh_from_db()
        self.assertTrue(self.default.image.startswith("events/generated/"))  # soonest first
        self.assertIn("still_without_image=1", output)

    def test_limit_must_be_positive(self):
        with self.assertRaises(CommandError):
            self.run_command("--limit", "0")

    @override_settings(AI_GLOBAL_DAILY_LIMIT=1)
    def test_stops_at_the_app_wide_daily_cap(self):
        output = self.run_command()
        self.assertEqual(self.create.call_count, 1)
        self.assertEqual(AIUsage.objects.count(), 1)
        self.assertIn("stopped_at_cap=True", output)

    @override_settings(AI_GLOBAL_DAILY_LIMIT=1)
    def test_cap_already_used_means_no_calls(self):
        AIUsage.objects.create(user=None, kind=AIUsage.Kind.SEARCH, created_at=timezone.now())
        output = self.run_command()
        self.create.assert_not_called()
        self.assertIn("App-wide AI calls left today: 0", output)

    def test_every_call_is_recorded_as_system_image_generation(self):
        self.run_command()
        usage = list(AIUsage.objects.values_list("user", "kind"))
        self.assertEqual(usage, [(None, AIUsage.Kind.IMAGE_GENERATION)] * 2)

    def test_image_added_during_generation_is_not_overwritten(self):
        def someone_adds_an_image(**kwargs):
            Event.objects.filter(pk=self.default.pk).update(image="events/own/added.png")
            return image_response()

        self.create.side_effect = someone_adds_an_image
        output = self.run_command("--limit", "1")
        self.default.refresh_from_db()
        self.assertEqual(self.default.image, "events/own/added.png")
        self.assertIn("skipped (got an image meanwhile)", output)

    def test_one_failure_does_not_stop_the_rest(self):
        responses = iter([OpenAIError("boom"), image_response()])

        def next_response(**kwargs):
            item = next(responses)
            if isinstance(item, Exception):
                raise item
            return item

        self.create.side_effect = next_response
        with self.assertLogs("core", "WARNING"):
            output = self.run_command()
        self.default.refresh_from_db()
        self.empty.refresh_from_db()
        self.assertEqual(self.default.image, DEFAULT_EVENT_IMAGE)
        self.assertTrue(self.empty.image.startswith("events/generated/"))
        self.assertIn("generated=1, failed=1", output)
        self.assertEqual(AIUsage.objects.count(), 2)  # the failed call still used credits

    @override_settings(OPENROUTER_IMAGE_MODEL="")
    def test_missing_ai_configuration_stops_before_any_call(self):
        with self.assertRaises(CommandError):
            self.run_command()
        self.assertEqual(AIUsage.objects.count(), 0)
        self.create.assert_not_called()

    @override_settings(SUPABASE_STORAGE_KEY="")
    def test_missing_storage_configuration_stops_before_any_call(self):
        with self.assertRaises(CommandError):
            self.run_command()
        self.assertEqual(AIUsage.objects.count(), 0)
        self.create.assert_not_called()
