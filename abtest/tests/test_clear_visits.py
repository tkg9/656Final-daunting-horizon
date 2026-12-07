from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.utils import timezone

from abtest.models import Visit

from .helpers import PAGE


def run_clear(*args):
    out = StringIO()
    call_command("clear_abtest_visits", *args, stdout=out)
    return out.getvalue()


class Rule11ClearVisitsTests(TestCase):
    def setUp(self):
        Visit.objects.create(variant="kudos", clicked_at=timezone.now())
        Visit.objects.create(variant="kudos")
        Visit.objects.create(variant="thanks")

    def test_without_yes_reports_counts_and_deletes_nothing(self):
        out = run_clear()
        self.assertIn("impressions: 3, clicks: 1", out)
        self.assertIn("Nothing deleted", out)
        self.assertEqual(Visit.objects.count(), 3)
        self.assertEqual(Visit.objects.filter(clicked_at__isnull=False).count(), 1)

    def test_with_yes_deletes_every_visit_and_reports_counts(self):
        out = run_clear("--yes")
        self.assertIn("Deleted every A/B visit (impressions: 3, clicks: 1)", out)
        self.assertEqual(Visit.objects.count(), 0)
        self.assertEqual(self.client.get(f"{PAGE}/stats").json()["kudos"], {"impressions": 0, "clicks": 0})

    def test_empty_database_reports_zero(self):
        Visit.objects.all().delete()
        self.assertIn("impressions: 0, clicks: 0", run_clear("--yes"))

    def test_visitor_from_before_the_clear_counts_again_as_new(self):
        Visit.objects.all().delete()
        self.client.get(PAGE)
        run_clear("--yes")
        self.client.get(PAGE)
        self.assertEqual(Visit.objects.count(), 1)
        self.assertEqual(self.client.post(f"{PAGE}/click").status_code, 302)
        self.assertIsNotNone(Visit.objects.get().clicked_at)

    def test_both_modes_name_the_database_before_the_counts(self):
        for args in ((), ("--yes",)):
            with self.subTest(args=args):
                lines = run_clear(*args).splitlines()
                self.assertTrue(lines[0].startswith("Database: sqlite3 file "), lines)
                self.assertIn("impressions:", lines[1])

    def test_remote_database_is_named_without_user_or_password(self):
        remote = {
            "ENGINE": "django.db.backends.postgresql",
            "HOST": "db.example.test",
            "NAME": "stagecraft_prod",
            "USER": "fakeuser42",
            "PASSWORD": "fake-pw-9c1e",
        }
        for args in ((), ("--yes",)):
            with self.subTest(args=args), mock.patch.dict(connection.settings_dict, remote):
                out = run_clear(*args)
            self.assertTrue(out.startswith("Database: postgresql on host db.example.test, name stagecraft_prod\n"), out)
            self.assertNotIn("fake-pw-9c1e", out)
            self.assertNotIn("fakeuser42", out)
