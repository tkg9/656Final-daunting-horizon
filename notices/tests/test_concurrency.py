import threading
import unittest
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TransactionTestCase, override_settings

from notices import mail
from notices.models import MailLog
from productions.models import Production


@unittest.skipUnless(connection.vendor == "postgresql", "needs Postgres row locking and separate connections")
@override_settings(RESEND_API_KEY="", MAIL_FROM="", MAIL_LOCAL_OUTBOX=True, MAIL_DAILY_SITE_LIMIT=1, MAIL_DAILY_PRODUCTION_LIMIT=40, MAIL_DAILY_SENDER_LIMIT=40)
class SiteLimitRaceTests(TransactionTestCase):
    def test_two_productions_sending_at_once_pass_the_site_limit_only_once(self):
        User = get_user_model()
        senders = [User.objects.create_user(f"sender{n}@stagecraft.stream", email=f"sender{n}@stagecraft.stream") for n in range(2)]
        productions = [Production.objects.create(title=f"Show {n}", created_by=sender) for n, sender in enumerate(senders)]
        # Each send waits here after taking the lock, so without the lock both would count before either is saved.
        both_counting = threading.Barrier(2, timeout=2)
        waited = threading.local()
        total = mail._total

        def total_after_the_other_starts(logs):
            if not getattr(waited, "done", False):
                waited.done = True
                try:
                    both_counting.wait()
                except threading.BrokenBarrierError:
                    pass
            return total(logs)

        results = []

        def send(production, sender):
            try:
                results.append(mail.send("added", production, "Show: notice", [(f"to-{production.pk}@stagecraft.stream", "Hello")], sender=sender))
            finally:
                connection.close()

        with mock.patch("notices.mail._total", total_after_the_other_starts):
            threads = [threading.Thread(target=send, args=pair) for pair in zip(productions, senders)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(10)
        self.assertEqual(sorted(result.status for result in results), [mail.LIMIT, mail.SENT])
        self.assertEqual(MailLog.objects.count(), 1)
