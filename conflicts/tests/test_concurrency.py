import threading
from datetime import date
from unittest import mock, skipUnless

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, TransactionTestCase
from django.urls import reverse

from conflicts.models import Conflict
from productions.models import Membership, Production

ONE_DAY = {"first_day": "2027-02-01", "last_day": "2027-02-01"}


@skipUnless(connection.vendor == "postgresql", "Needs Postgres row locks; SQLite ignores select_for_update. Runs in CI.")
class ConflictAddLockTests(TransactionTestCase):
    def setUp(self):
        User = get_user_model()
        self.director = User.objects.create_user("dir@example.com")
        self.actor = User.objects.create_user("actor@example.com")
        self.production = Production.objects.create(title="Our Town", created_by=self.director)
        Membership.objects.create(production=self.production, user=self.director, role="director")
        self.membership = Membership.objects.create(production=self.production, user=self.actor, role="actor")
        self.url = reverse("conflicts", args=[self.production.pk])

    def post(self, user, url, data, statuses, key):
        try:
            client = Client(raise_request_exception=False)
            client.force_login(user)
            statuses[key] = client.post(url, data).status_code
        finally:
            connection.close()

    def test_two_adds_at_once_one_below_the_limit_save_exactly_one(self):
        Conflict.objects.bulk_create([Conflict(membership=self.membership, first_day=date(2027, 1, 1), last_day=date(2027, 1, 1)) for _ in range(49)])
        before_insert = threading.Barrier(2)
        statuses = {}
        real_save = Conflict.save

        def save_after_both_counted(conflict, *args, **kwargs):
            # Without the production lock both requests count 49, meet here, and both insert; with it the wait times out.
            try:
                before_insert.wait(timeout=2)
            except threading.BrokenBarrierError:
                pass
            return real_save(conflict, *args, **kwargs)

        with mock.patch.object(Conflict, "save", save_after_both_counted):
            threads = [threading.Thread(target=self.post, args=(self.actor, self.url, ONE_DAY, statuses, n)) for n in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=60)
        self.assertEqual(sorted(statuses.values()), [200, 302])
        self.assertEqual(self.membership.conflicts.count(), 50)

    def test_removing_a_member_while_they_add_a_conflict_removes_both(self):
        inserted, release = threading.Event(), threading.Event()
        statuses = {}
        real_save = Conflict.save

        def save_then_hold(conflict, *args, **kwargs):
            real_save(conflict, *args, **kwargs)
            inserted.set()
            release.wait(timeout=10)

        remove_url = reverse("company-remove", args=[self.production.pk, self.membership.pk])
        with mock.patch.object(Conflict, "save", save_then_hold):
            adder = threading.Thread(target=self.post, args=(self.actor, self.url, ONE_DAY, statuses, "add"))
            adder.start()
            self.assertTrue(inserted.wait(timeout=10))
            remover = threading.Thread(target=self.post, args=(self.director, remove_url, {}, statuses, "remove"))
            remover.start()
            remover.join(timeout=1.5)
            release.set()
            adder.join(timeout=30)
            remover.join(timeout=30)
        self.assertEqual(statuses, {"add": 302, "remove": 302})
        self.assertFalse(Membership.objects.filter(pk=self.membership.pk).exists())
        self.assertFalse(Conflict.objects.exists())

    def test_an_add_that_waits_for_a_removal_of_its_member_answers_404(self):
        deleted, release = threading.Event(), threading.Event()
        statuses = {}
        real_delete = Membership.delete

        def delete_then_hold(membership, *args, **kwargs):
            result = real_delete(membership, *args, **kwargs)
            deleted.set()
            release.wait(timeout=10)
            return result

        remove_url = reverse("company-remove", args=[self.production.pk, self.membership.pk])
        with mock.patch.object(Membership, "delete", delete_then_hold):
            remover = threading.Thread(target=self.post, args=(self.director, remove_url, {}, statuses, "remove"))
            remover.start()
            self.assertTrue(deleted.wait(timeout=10))
            adder = threading.Thread(target=self.post, args=(self.actor, self.url, ONE_DAY, statuses, "add"))
            adder.start()
            adder.join(timeout=1.5)
            release.set()
            remover.join(timeout=30)
            adder.join(timeout=30)
        self.assertEqual(statuses, {"remove": 302, "add": 404})
        self.assertFalse(Membership.objects.filter(pk=self.membership.pk).exists())
        self.assertFalse(Conflict.objects.exists())
