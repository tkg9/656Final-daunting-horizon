"""Delete every stored A/B visit, so test traffic is not counted in the graded run.

Inputs: --yes to delete. Without it, the command only reports the counts.
Output: first the database it is using (engine, host and name; never the user or
password), then the counts.
Side effects: with --yes, deletes every Visit row (all impressions and clicks).
Run: DATABASE_URL="$(pbpaste)" python manage.py clear_abtest_visits --yes
"""
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import connection

from abtest.models import Visit


def describe_database(settings_dict):
    engine = settings_dict["ENGINE"].rsplit(".", 1)[-1]
    if engine == "sqlite3":
        return f"Database: sqlite3 file {Path(str(settings_dict['NAME'])).name}"
    return f"Database: {engine} on host {settings_dict['HOST'] or 'localhost'}, name {settings_dict['NAME']}"


class Command(BaseCommand):
    help = "Delete every A/B visit (impressions and clicks). Reports the counts only, unless --yes is given."

    def add_arguments(self, parser):
        parser.add_argument("--yes", action="store_true", help="Delete the visits instead of only counting them.")

    def handle(self, *args, **options):
        self.stdout.write(describe_database(connection.settings_dict))
        impressions = Visit.objects.count()
        clicks = Visit.objects.filter(clicked_at__isnull=False).count()
        summary = f"impressions: {impressions}, clicks: {clicks}"
        if options["yes"]:
            Visit.objects.all().delete()
            self.stdout.write(f"Deleted every A/B visit ({summary}).")
        else:
            self.stdout.write(f"Found {summary}. Nothing deleted; run again with --yes to delete them.")
