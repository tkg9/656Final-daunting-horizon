"""Delete every stored A/B visit, so test traffic is not counted in the graded run.

Inputs: --yes to delete. Without it, the command only reports the counts.
Side effects: with --yes, deletes every Visit row (all impressions and clicks).
Run: DATABASE_URL=<production url> python manage.py clear_abtest_visits --yes
"""
from django.core.management.base import BaseCommand

from abtest.models import Visit


class Command(BaseCommand):
    help = "Delete every A/B visit (impressions and clicks). Reports the counts only, unless --yes is given."

    def add_arguments(self, parser):
        parser.add_argument("--yes", action="store_true", help="Delete the visits instead of only counting them.")

    def handle(self, *args, **options):
        impressions = Visit.objects.count()
        clicks = Visit.objects.filter(clicked_at__isnull=False).count()
        summary = f"impressions: {impressions}, clicks: {clicks}"
        if options["yes"]:
            Visit.objects.all().delete()
            self.stdout.write(f"Deleted every A/B visit ({summary}).")
        else:
            self.stdout.write(f"Found {summary}. Nothing deleted; run again with --yes to delete them.")
