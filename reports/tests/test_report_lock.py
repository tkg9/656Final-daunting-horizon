import threading
import time
from unittest import mock, skipUnless

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from productions.models import Membership, Production, Rehearsal
from reports.forms import RehearsalReportForm
from reports.models import RehearsalReport

EMPTY = {name: "" for name in RehearsalReport.PARTS}


@skipUnless(connection.vendor == "postgresql", "Needs Postgres row locks; SQLite ignores select_for_update. Runs in CI.")
class ReportSaveLockTests(TransactionTestCase):
    def wait_for_a_lock_waiter(self, finished):
        """True once some query waits on a lock; False if `finished` is set first or nothing waits within 30 seconds."""
        with connection.cursor() as cursor:
            for _ in range(300):
                cursor.execute("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'")
                if cursor.fetchone()[0]:
                    return True
                if finished.is_set():
                    return False
                time.sleep(0.1)
        return False

    def test_two_first_saves_at_once_give_two_redirects_and_one_report(self):
        User = get_user_model()
        director = User.objects.create_user("director@example.com")
        manager = User.objects.create_user("manager@example.com")
        production = Production.objects.create(title="Our Town", created_by=director)
        Membership.objects.create(production=production, user=director, role="director")
        Membership.objects.create(production=production, user=manager, role="stage_manager")
        rehearsal = Rehearsal.objects.create(production=production, title="Act 1", starts_at=timezone.now(), created_by=director)
        url = reverse("rehearsal-report-edit", args=[production.pk, rehearsal.pk])
        paused, release = threading.Event(), threading.Event()
        done = {"first": threading.Event(), "second": threading.Event()}
        responses, errors = {}, []
        is_valid = RehearsalReportForm.is_valid

        def pause_the_first_save(form):
            # The first save stops here, inside the view's transaction, until the second one has arrived.
            if threading.current_thread().name == "first":
                paused.set()
                release.wait(timeout=30)
            return is_valid(form)

        def save(user, text):
            name = threading.current_thread().name
            try:
                client = Client()
                client.force_login(user)
                responses[name] = client.post(url, {**EMPTY, "worked": text})
            except Exception as exc:
                errors.append(exc)
            finally:
                done[name].set()
                connection.close()

        with mock.patch.object(RehearsalReportForm, "is_valid", pause_the_first_save):
            first = threading.Thread(target=save, name="first", args=(director, "From the director."))
            second = threading.Thread(target=save, name="second", args=(manager, "From the stage manager."))
            first.start()
            try:
                for _ in range(300):
                    if paused.is_set() or done["first"].is_set():
                        break
                    time.sleep(0.1)
                self.assertEqual(errors, [])
                self.assertTrue(paused.is_set())
                second.start()
                self.assertTrue(self.wait_for_a_lock_waiter(done["second"]))
                self.assertFalse(done["second"].is_set())
            finally:
                release.set()
                first.join(timeout=60)
                if second.is_alive() or done["second"].is_set():
                    second.join(timeout=60)
        self.assertEqual(errors, [])
        self.assertEqual([responses[name].status_code for name in ["first", "second"]], [302, 302])
        report = RehearsalReport.objects.get()
        self.assertEqual((report.worked, report.updated_by), ("From the stage manager.", manager))
