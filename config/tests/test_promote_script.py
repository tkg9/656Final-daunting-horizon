import os
import subprocess

from django.conf import settings
from django.test import SimpleTestCase

KEY = "not-a-real-key"


def promote(*args, **env):
    base = {"PATH": os.environ["PATH"]}
    return subprocess.run(
        [str(settings.BASE_DIR / "scripts" / "promote.sh"), *args],
        env={**base, **env}, capture_output=True, text=True, timeout=30,
    )


class PromoteRefusalTests(SimpleTestCase):
    """Each case stops before the script touches git or the network."""

    def refused(self, result, message):
        self.assertEqual(result.returncode, 1)
        self.assertIn(message, result.stderr)
        self.assertNotIn(KEY, result.stdout + result.stderr)

    def test_needs_a_commit(self):
        self.refused(promote(RENDER_API_KEY=KEY), "usage: scripts/promote.sh")

    def test_takes_one_commit(self):
        self.refused(promote("abc", "def", RENDER_API_KEY=KEY), "give one commit")

    def test_refuses_an_unknown_option(self):
        self.refused(promote("--force", "abc", RENDER_API_KEY=KEY), "unknown option --force")

    def test_needs_the_api_key(self):
        self.refused(promote("abc"), "RENDER_API_KEY is not set")

    def test_needs_the_production_service(self):
        self.refused(promote("abc", RENDER_API_KEY=KEY), "RENDER_PRODUCTION_SERVICE_ID is not set")

    def test_needs_the_staging_service_unless_rolling_back(self):
        result = promote("abc", RENDER_API_KEY=KEY, RENDER_PRODUCTION_SERVICE_ID="srv-x")
        self.refused(result, "RENDER_STAGING_SERVICE_ID is not set")
