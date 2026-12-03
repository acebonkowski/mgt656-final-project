"""
Stale import locks (#159): a worker killed mid-import (for example by a
redeploy) must not block every later import. A lock older than
runner.STALE_LOCK_AFTER is taken over; a fresh one is respected.
"""

from datetime import timedelta
from unittest import mock

from django.core.management import call_command
from django.db.models.query import QuerySet
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.event_import import runner
from core.models import EventImportLock


def hold_lock(token, age):
    EventImportLock.objects.update_or_create(
        name="events",
        defaults={"token": token, "started_at": None if age is None else timezone.now() - age},
    )


class StaleLockTests(TestCase):
    def test_fresh_lock_is_still_refused(self):
        hold_lock("live-run", runner.STALE_LOCK_AFTER - timedelta(minutes=1))
        self.assertIsNone(runner.acquire_lock())
        self.assertEqual(EventImportLock.objects.get().token, "live-run")

    def test_stale_lock_is_taken_over_and_logged(self):
        hold_lock("killed-run", runner.STALE_LOCK_AFTER + timedelta(minutes=1))
        with self.assertLogs("core.event_import.runner", "WARNING") as logs:
            token = runner.acquire_lock()
        self.assertIsNotNone(token)
        lock = EventImportLock.objects.get()
        self.assertEqual(lock.token, token)
        self.assertGreater(lock.started_at, timezone.now() - timedelta(minutes=1))
        self.assertIn("stale_lock_taken_over previous_run=killed-run", logs.output[0])

    def test_lock_without_start_time_is_stale(self):
        hold_lock("legacy-run", None)
        self.assertIsNotNone(runner.acquire_lock())

    def test_only_one_caller_wins_a_takeover(self):
        hold_lock("killed-run", timedelta(hours=1))
        first = runner.acquire_lock()
        second = runner.acquire_lock()
        self.assertIsNotNone(first)
        self.assertIsNone(second)
        self.assertEqual(EventImportLock.objects.get().token, first)

    def test_takeover_loses_if_the_lock_changed_meanwhile(self):
        hold_lock("killed-run", timedelta(hours=1))
        real_first = QuerySet.first

        def first_then_race(queryset):
            held = real_first(queryset)
            # Another caller takes the stale lock between the read and the update.
            EventImportLock.objects.filter(name="events").update(token="other-run", started_at=timezone.now())
            return held

        with mock.patch.object(QuerySet, "first", first_then_race):
            self.assertIsNone(runner.acquire_lock())
        self.assertEqual(EventImportLock.objects.get().token, "other-run")

    def test_old_worker_finishing_late_cannot_release_the_new_lock(self):
        hold_lock("killed-run", timedelta(hours=1))
        token = runner.acquire_lock()
        self.assertEqual(runner.release_lock("killed-run"), 0)
        self.assertEqual(EventImportLock.objects.get().token, token)

    @override_settings(AGGREGATOR_TOKEN="test-token")
    def test_webhook_accepts_after_a_stale_lock(self):
        hold_lock("killed-run", timedelta(hours=1))
        with mock.patch("core.event_import.views.Thread"):
            response = self.client.post(reverse("trigger_event_import"), HTTP_AUTHORIZATION="Bearer test-token")
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["status"], "accepted")

    @override_settings(AGGREGATOR_TOKEN="test-token")
    def test_webhook_still_reports_a_live_run(self):
        hold_lock("live-run", timedelta(minutes=2))
        response = self.client.post(reverse("trigger_event_import"), HTTP_AUTHORIZATION="Bearer test-token")
        self.assertEqual(response.json()["status"], "already_running")

    def test_startup_import_runs_after_a_stale_lock(self):
        from core.event_import import startup

        hold_lock("killed-run", timedelta(hours=1))
        # close_old_connections() would close the test's database connection.
        with mock.patch.object(startup, "close_old_connections"), \
                mock.patch.object(startup, "run_import") as run:
            startup.background_startup_import()
        run.assert_called_once()

    def test_cli_runs_after_a_stale_lock(self):
        hold_lock("killed-run", timedelta(hours=1))
        with mock.patch("core.management.commands.import_events.run_import", return_value={}) as run:
            call_command("import_events", "--tomorrow", stdout=mock.MagicMock())
        run.assert_called_once()
