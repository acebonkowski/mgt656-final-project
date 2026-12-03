"""
The daily import workflow (#156) calls the webhook from #33 on a schedule.
GitHub runs the workflow, so these tests guard its contract: schedule, URL,
secrets and the retry on "already_running".
"""

import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import reverse

WORKFLOW = Path(settings.BASE_DIR) / ".github" / "workflows" / "daily-import.yml"


class DailyImportWorkflowTests(SimpleTestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text()

    def test_runs_daily_at_six_pm_eastern_and_by_hand(self):
        self.assertIn('cron: "0 23 * * *"', self.text)
        self.assertIn("workflow_dispatch:", self.text)

    def test_posts_to_the_import_webhook_with_a_bearer_token(self):
        self.assertIn(reverse("trigger_event_import"), self.text)
        self.assertIn("-X POST", self.text)
        self.assertIn('-H "Authorization: Bearer $AGGREGATOR_TOKEN"', self.text)

    def test_calls_staging_and_production_with_their_own_secrets(self):
        for host, secret in (
            ("mgt656-final-project-staging.onrender.com", "AGGREGATOR_TOKEN_STAGING"),
            ("mgt656-final-project-y89o.onrender.com", "AGGREGATOR_TOKEN_PRODUCTION"),
        ):
            self.assertRegex(self.text, rf"url: https://{re.escape(host)}\s+secret: {secret}\b")
        self.assertIn("AGGREGATOR_TOKEN: ${{ secrets[matrix.secret] }}", self.text)
        self.assertIn("fail-fast: false", self.text)

    def test_never_puts_a_token_in_the_file_or_the_url(self):
        self.assertNotRegex(self.text, r"Bearer [A-Za-z0-9_-]{16,}")
        self.assertNotIn("?token", self.text)
        self.assertNotRegex(self.text, r"echo[^\n]*\$AGGREGATOR_TOKEN")

    def test_waits_for_health_and_retries_until_accepted(self):
        self.assertIn("/healthz", self.text)
        self.assertIn("grep -q '\"accepted\"'", self.text)
        self.assertIn('if [ "$status" = "403" ]', self.text)
