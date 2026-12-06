from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from abtest.models import Visit

from .test_abtest import PAGE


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
