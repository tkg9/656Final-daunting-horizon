import re
import socket
import urllib.error
from datetime import datetime, timedelta, timezone as dt_timezone

from django.contrib.auth import get_user_model
from django.core import mail as django_mail
from django.db import connection
from django.test import Client, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from notices.models import MailLog
from notices.views import CALL_RESULT
from productions.models import Character, Membership, Rehearsal
from productions.tests.test_cast import SCRIPT, speak
from productions.tests.test_workspace import add_scenes

from .base import KEY, OFF, RESEND, MailTestCase, accepted, patch_urlopen, provider_error, sent_payload

EDITORS = ["director", "sm"]
NON_EDITORS = ["producer", "anna", "ben", "crew"]
STARTS = datetime(2027, 3, 4, 18, 30, tzinfo=dt_timezone.utc)


class CallTestCase(MailTestCase):
    """Scenes 1 to 3: ANNA speaks in 1 (cast to anna), BEN in 1 and 2 (cast to ben), CARA in 3. The rehearsal covers scenes 1 and 2."""

    def setUp(self):
        super().setUp()
        add_scenes(self.production, SCRIPT)
        speak(self.production, {"ANNA": [1], "BEN": [1, 2], "CARA": [3]})
        for name in ("anna", "ben"):
            Character.objects.filter(name=name.upper()).update(actor=self.users[name].memberships.get())
        self.rehearsal = self.make_rehearsal(STARTS)
        self.url = reverse("rehearsal-email-call", args=[self.pk, self.rehearsal.pk])
        self.list_url = reverse("rehearsal-list", args=[self.pk])

    def make_rehearsal(self, starts_at, also=()):
        rehearsal = Rehearsal.objects.create(production=self.production, title="Act one run", starts_at=starts_at, created_by=self.users["director"])
        rehearsal.scenes.set(self.production.scenes.filter(number__in=[1, 2]))
        rehearsal.call(also)
        return rehearsal

    def press(self, as_user="director", url=None, follow=True):
        self.client.force_login(self.users[as_user])
        return self.client.post(url or self.url, follow=follow)

    def by_address(self):
        return {message.to[0]: message for message in django_mail.outbox}


class EmailTheCallTests(CallTestCase):
    def test_each_called_member_gets_one_message_with_their_own_call(self):
        response = self.press()
        self.assertContains(response, "Call emailed to 2 people, each separately.")
        messages = self.by_address()
        self.assertEqual(set(messages), {"anna@stagecraft.stream", "ben@stagecraft.stream"})
        for address, message in messages.items():
            with self.subTest(address=address):
                self.assertEqual(message.to, [address])
                self.assertEqual(message.cc + message.bcc, [])
                self.assertEqual(message.subject, "Our Town: rehearsal call")
                self.assertIn("director@stagecraft dot stream has called you to a rehearsal of Our Town", message.body)
                self.assertIn("Rehearsal: Act one run", message.body)
                self.assertIn("When: Mar 4, 2027 18:30 UTC", message.body)
                self.assertIn("  1 ", message.body)
                self.assertIn("  2 ", message.body)
                self.assertIn("StageCraft, at stagecraft dot stream", message.body)
        self.assertIn("Your characters in these scenes: ANNA\n", messages["anna@stagecraft.stream"].body)
        self.assertIn("Your characters in these scenes: BEN\n", messages["ben@stagecraft.stream"].body)
        log = MailLog.objects.get()
        self.assertEqual((log.kind, log.rehearsal, log.recipient_count, log.sender), ("call", self.rehearsal, 2, self.users["director"]))

    def test_the_page_then_shows_when_the_call_was_last_emailed_and_to_how_many(self):
        self.press(as_user="sm")
        MailLog.objects.update(created_at=datetime(2027, 3, 1, 9, 5, tzinfo=dt_timezone.utc))
        page = self.client.get(self.list_url)
        self.assertContains(page, "Call emailed Mar 1, 2027 09:05 UTC to 2 people")

    def test_the_redirect_lands_on_the_rehearsal_and_shows_the_result_once(self):
        response = self.press(follow=False)
        self.assertRedirects(response, f"{self.list_url}#email-call-{self.rehearsal.pk}", fetch_redirect_response=False)
        page = self.client.get(self.list_url)
        self.assertContains(page, f'id="email-call-{self.rehearsal.pk}"')
        self.assertContains(page, '<p role="status">Call emailed to 2 people, each separately.</p>', html=True)
        self.assertNotContains(self.client.get(self.list_url), "each separately")

    def test_an_also_called_actor_without_a_character_is_told_so(self):
        spare = get_user_model().objects.create_user("spare@stagecraft.stream", email="spare@stagecraft.stream")
        Membership.objects.create(production=self.production, user=spare, role="actor")
        rehearsal = self.make_rehearsal(STARTS, also=[spare])
        self.press(url=reverse("rehearsal-email-call", args=[self.pk, rehearsal.pk]))
        self.assertIn("You are called without a character in these scenes.", self.by_address()["spare@stagecraft.stream"].body)

    def test_members_without_an_email_inactive_accounts_and_former_members_are_skipped(self):
        User = get_user_model()
        no_email = User.objects.create_user("noemail")
        inactive = User.objects.create_user("inactive@stagecraft.stream", email="inactive@stagecraft.stream", is_active=False)
        former = User.objects.create_user("former@stagecraft.stream", email="former@stagecraft.stream")
        for user in (no_email, inactive, former):
            Membership.objects.create(production=self.production, user=user, role="actor")
        rehearsal = self.make_rehearsal(STARTS, also=[no_email, inactive, former])
        former.memberships.all().delete()
        response = self.press(url=reverse("rehearsal-email-call", args=[self.pk, rehearsal.pk]))
        self.assertContains(response, "Call emailed to 2 people")
        self.assertEqual(set(self.by_address()), {"anna@stagecraft.stream", "ben@stagecraft.stream"})

    def test_two_accounts_sharing_an_address_get_one_message(self):
        twin = get_user_model().objects.create_user("anna-twin", email="ANNA@StageCraft.stream")
        Membership.objects.create(production=self.production, user=twin, role="actor")
        rehearsal = self.make_rehearsal(STARTS, also=[twin])
        response = self.press(url=reverse("rehearsal-email-call", args=[self.pk, rehearsal.pk]))
        self.assertContains(response, "Call emailed to 2 people")
        self.assertEqual(sorted(message.to[0] for message in django_mail.outbox), ["anna@stagecraft.stream", "ben@stagecraft.stream"])

    def test_link_like_text_in_a_scene_heading_is_spelled_out(self):
        self.production.scenes.filter(number=1).update(heading="MEET AT evil.example.com OR www.bücher.de")
        self.press()
        body = self.by_address()["anna@stagecraft.stream"].body
        self.assertIn("MEET AT evil dot example dot com OR www dot bücher dot de", body)
        self.assertNotIn("evil.example", body)

    def test_the_result_is_escaped_on_the_page(self):
        self.client.force_login(self.users["director"])
        session = self.client.session
        session[CALL_RESULT] = {"rehearsal": self.rehearsal.pk, "text": "<script>alert(1)</script>"}
        session.save()
        page = self.client.get(self.list_url)
        self.assertContains(page, "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertNotContains(page, "<script>alert(1)</script>")

    def test_the_call_form_carries_its_csrf_token(self):
        self.client.force_login(self.users["director"])
        page = self.client.get(self.list_url).content.decode()
        form = re.search(rf'<form method="post" action="{re.escape(self.url)}">(.*?)</form>', page, re.S)
        self.assertIsNotNone(form)
        self.assertRegex(form.group(1), r'name="csrfmiddlewaretoken" value="[^"]+"')

    def test_a_call_with_nobody_to_email_sends_nothing(self):
        self.rehearsal.attendance.all().delete()
        response = self.press()
        self.assertContains(response, "Nobody on this call has an email address, so no email was sent.")
        self.assertFalse(MailLog.objects.exists())

    def test_a_second_press_within_10_minutes_is_refused(self):
        self.press()
        response = self.press(as_user="sm")
        self.assertContains(response, "No email was sent: this call was emailed less than 10 minutes ago.")
        self.assertEqual(len(django_mail.outbox), 2)
        MailLog.objects.update(created_at=timezone.now() - timedelta(minutes=11))
        self.assertContains(self.press(), "Call emailed to 2 people")

    def test_a_past_rehearsal_is_refused_and_has_no_button(self):
        past = self.make_rehearsal(timezone.now() - timedelta(minutes=1))
        url = reverse("rehearsal-email-call", args=[self.pk, past.pk])
        response = self.press(url=url)
        self.assertContains(response, "This rehearsal has started, so its call was not emailed.")
        self.assertEqual(django_mail.outbox, [])
        self.assertNotContains(response, f'action="{url}"')
        self.assertContains(response, f'action="{self.url}"')

    @override_settings(MAIL_DAILY_PRODUCTION_LIMIT=1)
    def test_a_call_that_would_pass_the_production_limit_sends_nothing(self):
        response = self.press()
        self.assertContains(response, "this production has reached its limit of 1 emails today")
        self.assertEqual(django_mail.outbox, [])

    @override_settings(MAIL_DAILY_SITE_LIMIT=1)
    def test_a_call_that_would_pass_the_site_limit_sends_nothing(self):
        response = self.press()
        self.assertContains(response, "StageCraft has reached its limit of 1 emails today")
        self.assertEqual(django_mail.outbox, [])

    @override_settings(MAIL_DAILY_PRODUCTION_LIMIT=500, MAIL_DAILY_SITE_LIMIT=500)
    def test_a_call_to_more_than_100_people_is_refused(self):
        User = get_user_model()
        extra = [User.objects.create_user(f"extra{n}@stagecraft.stream", email=f"extra{n}@stagecraft.stream") for n in range(100)]
        Membership.objects.bulk_create([Membership(production=self.production, user=user, role="actor") for user in extra])
        rehearsal = self.make_rehearsal(STARTS, also=extra)
        response = self.press(url=reverse("rehearsal-email-call", args=[self.pk, rehearsal.pk]))
        self.assertContains(response, "one send can go to at most 100 people")
        self.assertEqual(django_mail.outbox, [])

    @OFF
    def test_with_email_off_the_page_says_so(self):
        response = self.press()
        self.assertContains(response, "Email is off, so no email was sent.")
        self.assertFalse(MailLog.objects.exists())


@RESEND
class EmailTheCallOverHttpsTests(CallTestCase):
    def test_the_whole_call_is_one_https_request_with_one_address_per_message(self):
        with patch_urlopen(return_value=accepted(2)) as urlopen:
            response = self.press()
        self.assertContains(response, "Call emailed to 2 people")
        urlopen.assert_called_once()
        _, payload = sent_payload(urlopen)
        self.assertEqual(sorted(item["to"] for item in payload), [["anna@stagecraft.stream"], ["ben@stagecraft.stream"]])
        for item in payload:
            self.assertNotIn("html", item)
            self.assertIsNone(re.search(r"https?:|www\.|stagecraft\.stream", item["text"]))

    def test_a_provider_refusal_says_the_email_was_not_sent_and_allows_another_press(self):
        with patch_urlopen(side_effect=provider_error()), self.assertLogs("notices.mail", "WARNING") as logs:
            self.assertContains(self.press(), "The email was not sent.")
        self.assertNotIn(KEY, "\n".join(logs.output))
        self.assertNotIn("Act one run", "\n".join(logs.output))
        self.assertFalse(MailLog.objects.exists())
        with patch_urlopen(return_value=accepted(2)):
            self.assertContains(self.press(), "Call emailed to 2 people")

    def test_a_failure_or_timeout_says_the_email_may_not_have_been_sent_and_stays_counted(self):
        failures = {
            "failure": urllib.error.URLError(ConnectionRefusedError("refused")),
            "timeout": urllib.error.URLError(socket.timeout("timed out")),
        }
        for name, error in failures.items():
            MailLog.objects.all().delete()
            with self.subTest(failure=name), patch_urlopen(side_effect=error), self.assertLogs("notices.mail", "WARNING") as logs:
                self.assertContains(self.press(), "The email may not have been sent.")
                self.assertNotIn(KEY, "\n".join(logs.output))
                self.assertEqual(MailLog.objects.get().recipient_count, 2)
        with patch_urlopen(return_value=accepted(2)) as urlopen:
            self.assertContains(self.press(), "this call was emailed less than 10 minutes ago")
        urlopen.assert_not_called()


class EmailTheCallAccessTests(CallTestCase):
    def test_only_directors_and_stage_managers_may_press(self):
        for name in NON_EDITORS:
            with self.subTest(name=name):
                self.client.force_login(self.users[name])
                self.assertEqual(self.client.get(self.url).status_code, 404)
                self.assertEqual(self.client.post(self.url).status_code, 404)
        outsider = get_user_model().objects.create_user("outsider@stagecraft.stream", email="outsider@stagecraft.stream")
        self.client.force_login(outsider)
        self.assertEqual(self.client.post(self.url).status_code, 404)
        self.assertEqual(django_mail.outbox, [])
        self.assertFalse(MailLog.objects.exists())

    def test_get_does_not_send(self):
        self.client.force_login(self.users["director"])
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(django_mail.outbox, [])

    def test_another_productions_rehearsal_is_404(self):
        from productions.models import Production
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        foreign = Rehearsal.objects.create(production=other, title="Theirs", starts_at=STARTS, created_by=self.users["director"])
        self.client.force_login(self.users["director"])
        self.assertEqual(self.client.post(reverse("rehearsal-email-call", args=[self.pk, foreign.pk])).status_code, 404)

    def test_login_and_csrf_are_required(self):
        self.assertEqual(self.client.post(self.url).status_code, 302)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users["director"])
        self.assertEqual(client.post(self.url).status_code, 403)
        self.assertEqual(django_mail.outbox, [])


class ReservedAddressCallTests(CallTestCase):
    def use_reserved(self, *names):
        for name in names:
            get_user_model().objects.filter(pk=self.users[name].pk).update(email=f"{name}@example.com")

    def test_the_call_reports_only_the_people_actually_emailed(self):
        self.use_reserved("ben")
        response = self.press()
        self.assertContains(response, "Call emailed to 1 person, each separately.")
        self.assertEqual(set(self.by_address()), {"anna@stagecraft.stream"})
        self.assertEqual(MailLog.objects.get().recipient_count, 1)

    def test_a_call_where_nobody_can_receive_email_says_so_and_counts_nothing(self):
        self.use_reserved("anna", "ben")
        response = self.press()
        self.assertContains(response, "Nobody on this call can receive email, so no email was sent.")
        self.assertEqual(django_mail.outbox, [])
        self.assertFalse(MailLog.objects.exists())


class EmailOffRehearsalsPageTests(CallTestCase):
    def test_with_email_off_the_rows_have_no_button_or_email_line_and_one_query_less(self):
        MailLog.objects.create(production=self.production, rehearsal=self.rehearsal, kind="call", recipient_count=2)
        self.client.force_login(self.users["director"])
        self.client.get(self.list_url)
        with CaptureQueriesContext(connection) as on_queries:
            on = self.client.get(self.list_url)
        # The query log is cleared at the start of each request, so count before the next one.
        on_count = len(on_queries)
        self.assertContains(on, "Email the call")
        self.assertContains(on, "Call emailed")
        with OFF:
            self.client.get(self.list_url)
            with CaptureQueriesContext(connection) as off_queries:
                off = self.client.get(self.list_url)
            off_count = len(off_queries)
        for text in ("Email the call", "Call emailed", "email-call"):
            self.assertNotContains(off, text)
        self.assertEqual(off_count, on_count - 1)

    @OFF
    def test_with_email_off_a_press_still_answers_that_email_is_off(self):
        response = self.press()
        self.assertContains(response, "Email is off, so no email was sent.")
        self.assertNotContains(response, ">Email the call<")
        self.assertFalse(MailLog.objects.exists())


class RehearsalsPageQueryTests(CallTestCase):
    def count(self, name):
        self.client.force_login(self.users[name])
        self.client.get(self.list_url)
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.client.get(self.list_url).status_code, 200)
        return len(queries)

    def test_the_rehearsals_page_runs_one_more_query_however_many_rehearsals_were_emailed(self):
        small = {name: self.count(name) for name in EDITORS}
        for n in range(5):
            rehearsal = self.make_rehearsal(STARTS + timedelta(days=n))
            MailLog.objects.create(production=self.production, rehearsal=rehearsal, kind="call", recipient_count=2)
            MailLog.objects.create(production=self.production, rehearsal=rehearsal, kind="call", recipient_count=3)
        self.assertEqual({name: self.count(name) for name in EDITORS}, small)
        page = self.client.get(self.list_url)
        self.assertContains(page, "to 3 people", count=5)
