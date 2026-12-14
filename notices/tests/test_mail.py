import os
import runpy
import socket
import urllib.error
from datetime import datetime, timedelta, timezone as dt_timezone
from unittest import mock

from django.conf import settings
from django.core import mail as django_mail
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from notices import mail
from notices.models import MailLog
from productions.models import Production, Rehearsal

from .base import ERROR_BODY, FROM, KEY, OFF, RESEND, MailTestCase, accepted, patch_urlopen, provider_error, sent_payload


class SendTestCase(MailTestCase):
    def send(self, count=1, kind="added", production=None, rehearsal=None, body="Hello,\n\nA plain message.\n"):
        messages = [(f"person{n}@stagecraft.stream", body) for n in range(count)]
        return mail.send(kind, production or self.production, "Our Town: rehearsal call", messages, sender=self.users["director"], rehearsal=rehearsal)


class ModeTests(SendTestCase):
    def test_sending_is_on_only_with_both_the_key_and_the_from_address(self):
        for key, sender, expected in [(KEY, FROM, "resend"), (KEY, "", "local"), ("", FROM, "local")]:
            with self.subTest(key=bool(key), sender=bool(sender)), override_settings(RESEND_API_KEY=key, MAIL_FROM=sender):
                self.assertEqual(mail.mode(), expected)

    @OFF
    def test_with_sending_off_nothing_is_sent_or_counted(self):
        with patch_urlopen() as urlopen:
            result = self.send()
        self.assertEqual(result.status, mail.OFF)
        self.assertEqual(result.problem, "Email is off, so no email was sent.")
        urlopen.assert_not_called()
        self.assertEqual(django_mail.outbox, [])
        self.assertFalse(MailLog.objects.exists())

    def test_local_outbox_gets_one_plain_text_message_per_address(self):
        with patch_urlopen() as urlopen:
            result = self.send(count=2)
        urlopen.assert_not_called()
        self.assertTrue(result.sent)
        self.assertEqual([m.to for m in django_mail.outbox], [["person0@stagecraft.stream"], ["person1@stagecraft.stream"]])
        for message in django_mail.outbox:
            self.assertEqual(message.message().get_content_type(), "text/plain")
            self.assertEqual(message.attachments, [])
            self.assertEqual(message.cc + message.bcc, [])
        log = MailLog.objects.get()
        self.assertEqual((log.kind, log.recipient_count, log.production, log.sender), ("added", 2, self.production, self.users["director"]))


@RESEND
class ResendRequestTests(SendTestCase):
    def test_one_https_request_carries_every_message_each_to_one_address(self):
        with patch_urlopen(return_value=accepted(3)) as urlopen:
            result = self.send(count=3)
        self.assertTrue(result.sent)
        self.assertEqual(result.count, 3)
        urlopen.assert_called_once()
        request, payload = sent_payload(urlopen)
        self.assertEqual(request.full_url, "https://api.resend.com/emails/batch")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), f"Bearer {KEY}")
        self.assertEqual(request.get_header("Content-type"), "application/json")
        self.assertTrue(request.get_header("User-agent"))
        self.assertLessEqual(urlopen.call_args.kwargs["timeout"], 10)
        self.assertEqual([p["to"] for p in payload], [["person0@stagecraft.stream"], ["person1@stagecraft.stream"], ["person2@stagecraft.stream"]])
        for item in payload:
            self.assertEqual(set(item), {"from", "to", "subject", "text"})
            self.assertEqual(item["from"], FROM)
        self.assertEqual(django_mail.outbox, [])
        self.assertEqual(MailLog.objects.get().recipient_count, 3)

    def test_url_error_timeout_and_provider_error_each_fail_without_raising_or_leaking(self):
        # Only a refusal from the provider is uncounted: after anything else the email may have gone out.
        failures = {
            "network": (urllib.error.URLError(ConnectionRefusedError("Connection refused")), True),
            "timeout": (urllib.error.URLError(socket.timeout("timed out")), True),
            "bare timeout": (TimeoutError("timed out"), True),
            "provider error body": (provider_error(), False),
        }
        body = "Hello,\n\nSECRET-BODY-TEXT\n"
        for name, (error, counted) in failures.items():
            MailLog.objects.all().delete()
            with self.subTest(failure=name), patch_urlopen(side_effect=error), self.assertLogs("notices.mail", "WARNING") as logs:
                result = self.send(body=body)
            self.assertEqual(result.status, mail.FAILED)
            self.assertEqual(result.problem, "The email may not have been sent." if counted else "The email was not sent.")
            self.assertEqual(MailLog.objects.exists(), counted, name)
            output = "\n".join(logs.output)
            for secret in (KEY, "Bearer", "Authorization", "SECRET-BODY-TEXT", "person0@stagecraft.stream"):
                self.assertNotIn(secret, output)

    def test_the_log_has_the_providers_status_and_reason(self):
        with patch_urlopen(side_effect=provider_error()), self.assertLogs("notices.mail", "WARNING") as logs:
            self.send()
        self.assertIn("HTTP 422", logs.output[0])
        self.assertIn(ERROR_BODY["name"], logs.output[0])
        self.assertIn(ERROR_BODY["message"], logs.output[0])

    def test_addresses_in_the_providers_reason_are_replaced_and_the_line_is_capped(self):
        body = {"name": "validation_error", "message": "Invalid `to` field: person0@stagecraft.stream. " + "x" * 600}
        with patch_urlopen(side_effect=provider_error(body=body)), self.assertLogs("notices.mail", "WARNING") as logs:
            self.send()
        self.assertIn("Invalid `to` field: [address]", logs.output[0])
        self.assertNotIn("person0", logs.output[0])
        self.assertNotIn("stagecraft.stream", logs.output[0])
        self.assertLess(len(logs.output[0]), 400)

    def test_timeout_is_named_in_the_log(self):
        with patch_urlopen(side_effect=urllib.error.URLError(socket.timeout("timed out"))), self.assertLogs("notices.mail", "WARNING") as logs:
            self.send()
        self.assertIn("timed out", logs.output[0])

    def test_an_unexpected_error_is_logged_by_type_only_never_raised_and_stays_counted(self):
        with patch_urlopen(side_effect=RuntimeError(f"boom {KEY}")), self.assertLogs("notices.mail", "WARNING") as logs:
            result = self.send()
        self.assertEqual(result.status, mail.FAILED)
        self.assertEqual(result.problem, "The email may not have been sent.")
        self.assertNotIn(KEY, "\n".join(logs.output))
        self.assertTrue(MailLog.objects.exists())


class LimitTests(SendTestCase):
    def log(self, count, production=None, when=None):
        return MailLog.objects.create(production=production or self.production, kind="added", recipient_count=count, created_at=when or timezone.now())

    @override_settings(MAIL_DAILY_PRODUCTION_LIMIT=5, MAIL_DAILY_SITE_LIMIT=80)
    def test_a_send_that_would_pass_the_production_limit_sends_nothing(self):
        self.log(3)
        result = self.send(count=3)
        self.assertEqual((result.status, result.limit), (mail.LIMIT, "production"))
        self.assertIn("this production has reached its limit of 5 emails today", result.problem)
        self.assertEqual(django_mail.outbox, [])
        self.assertTrue(self.send(count=2).sent)
        self.assertEqual(self.send(count=1).limit, "production")

    @override_settings(MAIL_DAILY_PRODUCTION_LIMIT=40, MAIL_DAILY_SITE_LIMIT=5)
    def test_the_site_limit_counts_every_production(self):
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        self.log(4, production=other)
        result = self.send(count=2)
        self.assertEqual((result.status, result.limit), (mail.LIMIT, "site"))
        self.assertIn("StageCraft has reached its limit of 5 emails today", result.problem)
        self.assertEqual(django_mail.outbox, [])

    @override_settings(MAIL_DAILY_PRODUCTION_LIMIT=5, MAIL_DAILY_SITE_LIMIT=5)
    def test_sends_before_today_utc_do_not_count(self):
        midnight = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
        self.log(5, when=midnight - timedelta(seconds=1))
        self.assertTrue(self.send(count=5).sent)

    @override_settings(MAIL_DAILY_PRODUCTION_LIMIT=5, MAIL_DAILY_SITE_LIMIT=5)
    def test_sends_of_a_deleted_production_still_count_for_the_site(self):
        doomed = Production.objects.create(title="Doomed", created_by=self.users["director"])
        self.log(5, production=doomed)
        doomed.delete()
        self.assertEqual(self.send().limit, "site")

    @RESEND
    @override_settings(MAIL_DAILY_PRODUCTION_LIMIT=2)
    def test_a_failed_send_is_not_counted(self):
        with patch_urlopen(side_effect=provider_error()), self.assertLogs("notices.mail", "WARNING"):
            self.send(count=2)
        with patch_urlopen(return_value=accepted(2)):
            self.assertTrue(self.send(count=2).sent)

    def test_more_than_100_recipients_are_refused(self):
        result = self.send(count=101)
        self.assertEqual((result.status, result.limit), (mail.LIMIT, "size"))
        self.assertEqual(django_mail.outbox, [])

    def test_a_second_send_for_the_same_rehearsal_within_10_minutes_is_refused(self):
        rehearsal = Rehearsal.objects.create(production=self.production, title="Run", starts_at=timezone.now() + timedelta(days=1), created_by=self.users["director"])
        self.assertTrue(self.send(kind="call", rehearsal=rehearsal).sent)
        result = self.send(kind="call", rehearsal=rehearsal)
        self.assertEqual(result.limit, "repeat")
        self.assertEqual(result.problem, "No email was sent: this call was emailed less than 10 minutes ago.")
        MailLog.objects.update(created_at=timezone.now() - timedelta(minutes=10, seconds=1))
        self.assertTrue(self.send(kind="call", rehearsal=rehearsal).sent)

    def test_the_default_limits_are_below_the_providers_free_allowance_of_100_a_day(self):
        from config import settings as defaults
        self.assertEqual((defaults.MAIL_DAILY_PRODUCTION_LIMIT, defaults.MAIL_DAILY_SITE_LIMIT), (40, 80))

    @override_settings(MAIL_DAILY_PRODUCTION_LIMIT=5, MAIL_DAILY_SITE_LIMIT=80)
    def test_today_is_the_utc_day_so_two_hours_ago_counts_and_yesterday_does_not(self):
        noon = datetime(2027, 3, 4, 12, 0, tzinfo=dt_timezone.utc)
        self.log(3, when=noon - timedelta(hours=2))
        self.log(5, when=noon - timedelta(days=1))
        with mock.patch("django.utils.timezone.now", return_value=noon):
            self.assertEqual(self.send(count=3).limit, "production")
            self.assertTrue(self.send(count=2).sent)

    @override_settings(MAIL_DAILY_SENDER_LIMIT=3, MAIL_DAILY_PRODUCTION_LIMIT=40, MAIL_DAILY_SITE_LIMIT=80)
    def test_one_sender_is_limited_across_all_their_productions(self):
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        MailLog.objects.create(production=other, kind="added", sender=self.users["director"], recipient_count=2)
        result = self.send(count=2)
        self.assertEqual((result.status, result.limit), (mail.LIMIT, "sender"))
        self.assertEqual(result.problem, "No email was sent: you have reached your limit of 3 emails today (UTC).")
        self.assertEqual(django_mail.outbox, [])
        self.assertTrue(self.send(count=1).sent)
        producer = mail.send("added", self.production, "Our Town: notice", [("someone@stagecraft.stream", "Hello")], sender=self.users["producer"])
        self.assertTrue(producer.sent)

class ReservedAddressTests(SendTestCase):
    RESERVED = [
        "demo@example.com", "Demo@EXAMPLE.COM", "a@mail.example.org", "a@example.net", "a@example.com.",
        "a@host.test", "a@host.example", "nobody@example.invalid", "a@localhost", "a@host.localhost",
    ]

    def send_to(self, addresses):
        return mail.send("added", self.production, "Our Town: you were added to the company", [(a, "Hello,\n") for a in addresses], sender=self.users["director"])

    def test_reserved_names_cannot_receive_and_real_looking_ones_can(self):
        for address in self.RESERVED:
            with self.subTest(address=address):
                self.assertFalse(mail.can_receive(address))
        for address in ["actor.one@stagecraft.stream", "a@notexample.com", "a@example.co", "a@example.com.au", "a@test.org"]:
            with self.subTest(address=address):
                self.assertTrue(mail.can_receive(address))

    def test_only_reserved_addresses_sends_and_counts_nothing(self):
        result = self.send_to(["demo@example.com"])
        self.assertEqual(result.status, mail.UNREACHABLE)
        self.assertEqual(result.problem, "No email was sent because the address cannot receive email.")
        self.assertEqual(self.send_to(self.RESERVED).problem, "No email was sent because the addresses cannot receive email.")
        self.assertEqual(django_mail.outbox, [])
        self.assertFalse(MailLog.objects.exists())

    @RESEND
    def test_reserved_addresses_never_reach_the_provider(self):
        with patch_urlopen(return_value=accepted()) as urlopen:
            self.assertEqual(self.send_to(["demo@example.com", "member@example.com"]).status, mail.UNREACHABLE)
            urlopen.assert_not_called()
            self.assertTrue(self.send_to(["demo@example.com", "actor.one@stagecraft.stream"]).sent)
        _, payload = sent_payload(urlopen)
        self.assertEqual([item["to"] for item in payload], [["actor.one@stagecraft.stream"]])

    @override_settings(MAIL_DAILY_PRODUCTION_LIMIT=1)
    def test_reserved_addresses_are_dropped_before_the_limits_and_not_counted(self):
        result = self.send_to(["demo@example.com", "a@host.test", "actor.one@stagecraft.stream"])
        self.assertTrue(result.sent)
        self.assertEqual((result.count, result.skipped), (1, 2))
        self.assertEqual([m.to for m in django_mail.outbox], [["actor.one@stagecraft.stream"]])
        self.assertEqual(MailLog.objects.get().recipient_count, 1)

class RepeatTests(SendTestCase):
    def rehearsal(self, title):
        return Rehearsal.objects.create(production=self.production, title=title, starts_at=timezone.now() + timedelta(days=1), created_by=self.users["director"])

    def test_a_call_emailed_9_minutes_ago_is_not_emailed_again_but_one_11_minutes_ago_is(self):
        rehearsal = self.rehearsal("Act one")
        log = MailLog.objects.create(production=self.production, rehearsal=rehearsal, kind="call", recipient_count=1, created_at=timezone.now() - timedelta(minutes=9))
        self.assertEqual(self.send(kind="call", rehearsal=rehearsal).limit, "repeat")
        MailLog.objects.filter(pk=log.pk).update(created_at=timezone.now() - timedelta(minutes=11))
        self.assertTrue(self.send(kind="call", rehearsal=rehearsal).sent)

    def test_the_10_minute_rule_is_for_each_rehearsal(self):
        first, second = self.rehearsal("Act one"), self.rehearsal("Act two")
        self.assertTrue(self.send(kind="call", rehearsal=first).sent)
        self.assertTrue(self.send(kind="call", rehearsal=second).sent)
        self.assertEqual(self.send(kind="call", rehearsal=first).limit, "repeat")


class MailSettingsTests(SimpleTestCase):
    def load(self, **env):
        clean = {k: v for k, v in os.environ.items() if k not in ("DEBUG", "SECRET_KEY", "RESEND_API_KEY", "MAIL_FROM")}
        with mock.patch.dict(os.environ, {**clean, **env}, clear=True):
            return runpy.run_path(str(settings.BASE_DIR / "config" / "settings.py"))

    def test_production_has_no_local_outbox_and_development_writes_files(self):
        production = self.load(DEBUG="0", SECRET_KEY="a-test-only-secret-key-for-settings")
        self.assertFalse(production["MAIL_LOCAL_OUTBOX"])
        self.assertEqual(production["EMAIL_BACKEND"], "django.core.mail.backends.dummy.EmailBackend")
        development = self.load(DEBUG="1")
        self.assertTrue(development["MAIL_LOCAL_OUTBOX"])
        self.assertEqual(development["EMAIL_BACKEND"], "django.core.mail.backends.filebased.EmailBackend")
        self.assertEqual(development["EMAIL_FILE_PATH"], settings.BASE_DIR / "dev-mail")

    def test_the_sender_limit_defaults_to_the_production_limit(self):
        self.assertEqual(self.load(DEBUG="1", MAIL_DAILY_PRODUCTION_LIMIT="17")["MAIL_DAILY_SENDER_LIMIT"], 17)
