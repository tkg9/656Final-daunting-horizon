import re
import socket
import urllib.error
from datetime import timedelta
from unittest import mock
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.core import mail as django_mail
from django.db import connection
from django.test import Client, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from notices.models import CompanyNotice, MailLog, PendingInvitation
from productions.models import Membership, Production

from .base import KEY, OFF, RESEND, MailTestCase, accepted, patch_urlopen, provider_error, sent_payload

NEWCOMER = "newcomer@stagecraft.stream"
ADMINS = ["director", "producer"]
NON_ADMINS = ["sm", "anna", "crew"]


class InviteTestCase(MailTestCase):
    def setUp(self):
        super().setUp()
        self.invite_url = reverse("company-invite", args=[self.pk])
        self.company_url = reverse("company", args=[self.pk])
        self.client.force_login(self.users["director"])

    def invite(self, email, role="actor", as_user="director"):
        self.client.force_login(self.users[as_user])
        return self.client.post(self.invite_url, {"email": email, "role": role}, follow=True)

    def add_account(self, email, **extra):
        return get_user_model().objects.create_user(email, email=email, **extra)


class CompanyNoticeTests(InviteTestCase):
    def test_adding_an_existing_account_sends_it_one_plain_message_with_production_role_and_adder(self):
        for admin in ADMINS:
            with self.subTest(admin=admin):
                address = f"new-{admin}@stagecraft.stream"
                newcomer = self.add_account(address)
                django_mail.outbox.clear()
                response = self.invite(address.upper(), role="stage_manager", as_user=admin)
                self.assertContains(response, "Company member added.")
                self.assertContains(response, "They have been emailed to say so.")
                self.assertEqual(Membership.objects.get(user=newcomer).role, "stage_manager")
                [message] = django_mail.outbox
                self.assertEqual(message.to, [address])
                self.assertEqual(message.subject, "Our Town: you were added to the company")
                self.assertIn("Our Town", message.body)
                self.assertIn("Your role: Stage manager", message.body)
                self.assertIn(f"{admin}@stagecraft dot stream has added you", message.body)
                self.assertIn("StageCraft, at stagecraft dot stream", message.body)
                Membership.objects.filter(user=newcomer).delete()
        self.assertEqual(MailLog.objects.filter(kind="added").count(), 2)

    def test_an_account_at_a_reserved_address_is_added_but_not_emailed(self):
        demo = self.add_account("demo.member@example.com")
        response = self.invite("demo.member@example.com", role="crew")
        self.assertContains(response, "Company member added.")
        self.assertContains(response, "No email was sent because the address cannot receive email.")
        self.assertEqual(Membership.objects.get(user=demo).role, "crew")
        self.assertEqual(django_mail.outbox, [])
        self.assertFalse(MailLog.objects.exists())

    def test_an_account_already_in_the_company_is_not_emailed(self):
        self.invite(self.users["anna"].email, role="director")
        self.assertEqual(django_mail.outbox, [])
        self.assertEqual(Membership.objects.get(user=self.users["anna"]).role, "actor")

    @OFF
    def test_with_email_off_the_member_is_added_and_the_page_says_email_is_off(self):
        newcomer = self.add_account(NEWCOMER)
        response = self.invite(NEWCOMER)
        self.assertContains(response, "Company member added.")
        self.assertContains(response, "Email is off, so no email was sent.")
        self.assertTrue(Membership.objects.filter(user=newcomer).exists())
        self.assertEqual(django_mail.outbox, [])

    @RESEND
    def test_a_failure_timeout_or_provider_error_still_adds_the_member_and_says_the_email_was_not_sent(self):
        failures = {
            "failure": (urllib.error.URLError(ConnectionRefusedError("refused")), "The email may not have been sent."),
            "timeout": (urllib.error.URLError(socket.timeout("timed out")), "The email may not have been sent."),
            "provider error body": (provider_error(), "The email was not sent."),
        }
        for name, (error, said) in failures.items():
            with self.subTest(failure=name):
                newcomer = self.add_account(f"{name.replace(' ', '-')}@stagecraft.stream")
                with patch_urlopen(side_effect=error), self.assertLogs("notices.mail", "WARNING") as logs:
                    response = self.invite(newcomer.email)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, f"Company member added. They can now open this production from My productions. {said}")
                self.assertNotContains(response, "Try again")
                self.assertTrue(Membership.objects.filter(user=newcomer).exists())
                self.assertNotIn(KEY, "\n".join(logs.output))
        self.assertEqual(MailLog.objects.count(), 2)

    def test_an_address_is_told_it_joined_a_production_at_most_once_a_day(self):
        newcomer = self.add_account(NEWCOMER)
        self.invite(NEWCOMER)
        Membership.objects.filter(user=newcomer).delete()
        response = self.invite(NEWCOMER.upper(), role="crew")
        self.assertContains(response, "Company member added.")
        self.assertContains(response, "No email was sent: this address was told about this production in the last 24 hours.")
        self.assertEqual(Membership.objects.get(user=newcomer).role, "crew")
        self.assertEqual(len(django_mail.outbox), 1)
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        Membership.objects.create(production=other, user=self.users["director"], role="director")
        self.client.post(reverse("company-invite", args=[other.pk]), {"email": NEWCOMER, "role": "actor"})
        self.assertEqual(len(django_mail.outbox), 2)
        CompanyNotice.objects.update(emailed_at=timezone.now() - timedelta(hours=24, seconds=1))
        Membership.objects.filter(user=newcomer, production=self.production).delete()
        self.invite(NEWCOMER)
        self.assertEqual(len(django_mail.outbox), 3)

    @RESEND
    def test_with_sending_on_the_notice_goes_over_https(self):
        self.add_account(NEWCOMER)
        with patch_urlopen(return_value=accepted()) as urlopen:
            response = self.invite(NEWCOMER)
        self.assertContains(response, "They have been emailed to say so.")
        _, [item] = sent_payload(urlopen)
        self.assertEqual(item["to"], [NEWCOMER])

    @override_settings(MAIL_DAILY_PRODUCTION_LIMIT=1)
    def test_at_the_limit_the_member_is_still_added_and_the_page_names_the_limit(self):
        MailLog.objects.create(production=self.production, kind="added", recipient_count=1)
        newcomer = self.add_account(NEWCOMER)
        response = self.invite(NEWCOMER)
        self.assertContains(response, "Company member added.")
        self.assertContains(response, "this production has reached its limit of 1 emails today")
        self.assertTrue(Membership.objects.filter(user=newcomer).exists())
        self.assertEqual(django_mail.outbox, [])


class PendingInvitationTests(InviteTestCase):
    def test_an_address_with_no_account_is_held_listed_and_emailed_once(self):
        response = self.invite("NewComer@StageCraft.Stream", role="crew")
        self.assertContains(response, f"Invitation held for {NEWCOMER} as crew.")
        self.assertContains(response, "They have been emailed to sign in with Google using that address.")
        invitation = PendingInvitation.objects.get()
        self.assertEqual((invitation.email, invitation.role, invitation.invited_by), (NEWCOMER, "crew", self.users["director"]))
        self.assertEqual(get_user_model().objects.filter(email__iexact=NEWCOMER).count(), 0)
        self.assertFalse(Membership.objects.filter(production=self.production).exclude(user__in=self.users.values()).exists())
        [message] = django_mail.outbox
        self.assertEqual(message.to, [NEWCOMER])
        self.assertEqual(message.subject, "Our Town: invitation to join the company")
        self.assertIn("director@stagecraft dot stream has invited you to join the company of Our Town", message.body)
        self.assertIn("Role offered: Crew", message.body)
        self.assertIn("sign in to StageCraft with Google using this email address", message.body)
        self.assertIn("signing in with Google creates one", message.body)
        page = self.client.get(self.company_url)
        self.assertContains(page, "Pending invitations")
        self.assertContains(page, NEWCOMER)
        self.assertContains(page, timezone.now().strftime("%b"))
        self.assertContains(page, reverse("invitation-cancel", args=[self.pk, invitation.pk]))

    def test_an_inactive_account_is_treated_like_no_account(self):
        self.add_account(NEWCOMER, is_active=False)
        response = self.invite(NEWCOMER)
        self.assertContains(response, "Invitation held for")
        self.assertTrue(PendingInvitation.objects.filter(email=NEWCOMER).exists())

    def test_an_address_that_can_never_receive_email_is_refused(self):
        for email in ["someone@example.com", "a@mail.example.org", "nobody@example.invalid", "a@b.test", "a@host.localhost", "a@x.example"]:
            with self.subTest(email=email):
                self.assertContains(self.invite(email), "Enter an address that can receive email.")
        self.assertFalse(PendingInvitation.objects.exists())
        self.assertEqual(django_mail.outbox, [])

    def test_two_accounts_with_the_address_keep_todays_error(self):
        self.add_account(NEWCOMER)
        get_user_model().objects.create_user("other", email=NEWCOMER.upper())
        response = self.invite(NEWCOMER)
        self.assertContains(response, "Enter the email of one existing active account.")
        self.assertFalse(PendingInvitation.objects.exists())
        self.assertEqual(django_mail.outbox, [])

    def test_pending_invitations_are_shown_only_to_directors_and_executive_producers(self):
        self.invite(NEWCOMER)
        for name in ADMINS:
            with self.subTest(name=name):
                self.client.force_login(self.users[name])
                self.assertContains(self.client.get(self.company_url), NEWCOMER)
        for name in NON_ADMINS:
            with self.subTest(name=name):
                self.client.force_login(self.users[name])
                page = self.client.get(self.company_url)
                self.assertNotContains(page, NEWCOMER)
                self.assertNotContains(page, "Pending invitations")
                self.assertEqual(list(page.context["pending"]), [])

    def test_the_same_address_is_not_invited_to_the_same_production_twice_in_24_hours(self):
        self.invite(NEWCOMER)
        response = self.invite(NEWCOMER.upper(), role="director", as_user="producer")
        self.assertContains(response, "This address was emailed an invitation to this production in the last 24 hours.")
        self.assertEqual(len(django_mail.outbox), 1)
        self.assertEqual(PendingInvitation.objects.get().role, "actor")

    def test_cancelling_does_not_reopen_the_24_hours(self):
        self.invite(NEWCOMER)
        invitation = PendingInvitation.objects.get()
        self.client.post(reverse("invitation-cancel", args=[self.pk, invitation.pk]))
        response = self.invite(NEWCOMER)
        self.assertContains(response, "emailed an invitation to this production in the last 24 hours")
        self.assertEqual(len(django_mail.outbox), 1)
        self.assertNotContains(self.client.get(self.company_url), "Pending invitations")

    def test_inviting_again_after_an_hour_is_refused(self):
        self.invite(NEWCOMER)
        an_hour_ago = timezone.now() - timedelta(hours=1)
        PendingInvitation.objects.update(created_at=an_hour_ago, emailed_at=an_hour_ago)
        self.assertContains(self.invite(NEWCOMER), "emailed an invitation to this production in the last 24 hours")
        self.assertEqual(len(django_mail.outbox), 1)

    def test_after_24_hours_the_address_can_be_invited_again(self):
        self.invite(NEWCOMER)
        a_day_ago = timezone.now() - timedelta(hours=24, seconds=1)
        PendingInvitation.objects.update(created_at=a_day_ago, emailed_at=a_day_ago, cancelled_at=timezone.now())
        response = self.invite(NEWCOMER, role="crew")
        self.assertContains(response, "Invitation held for")
        invitation = PendingInvitation.objects.get()
        self.assertEqual((invitation.role, invitation.cancelled_at), ("crew", None))
        self.assertEqual(len(django_mail.outbox), 2)

    def test_the_same_address_may_be_invited_to_another_production(self):
        self.invite(NEWCOMER)
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        Membership.objects.create(production=other, user=self.users["director"], role="director")
        self.client.post(reverse("company-invite", args=[other.pk]), {"email": NEWCOMER, "role": "actor"})
        self.assertEqual(PendingInvitation.objects.count(), 2)
        self.assertEqual(len(django_mail.outbox), 2)

    def test_an_invitation_older_than_30_days_is_not_listed(self):
        self.invite(NEWCOMER)
        PendingInvitation.objects.update(created_at=timezone.now() - timedelta(days=30, seconds=1))
        self.assertNotContains(self.client.get(self.company_url), NEWCOMER)

    @OFF
    def test_with_email_off_the_company_page_keeps_its_note(self):
        page = self.client.get(self.company_url)
        self.assertContains(page, "Email is off, so nobody is told by email.")
        self.assertNotContains(page, "they get one email saying so")

    @OFF
    def test_with_email_off_the_invitation_is_held_and_the_page_says_email_is_off(self):
        response = self.invite(NEWCOMER)
        self.assertContains(response, "Invitation held for")
        self.assertContains(response, "Email is off, so no email was sent.")
        self.assertContains(response, "Email is off, so nobody is told by email.")
        self.assertTrue(PendingInvitation.objects.exists())

    @RESEND
    def test_a_failure_timeout_or_provider_error_still_holds_the_invitation(self):
        failures = {
            "failure": (urllib.error.URLError(ConnectionRefusedError("refused")), "The email may not have been sent."),
            "timeout": (urllib.error.URLError(socket.timeout("timed out")), "The email may not have been sent."),
            "provider-error": (provider_error(), "The email was not sent."),
        }
        for name, (error, said) in failures.items():
            with self.subTest(failure=name):
                with patch_urlopen(side_effect=error), self.assertLogs("notices.mail", "WARNING"):
                    response = self.invite(f"{name}@stagecraft.stream")
                self.assertContains(response, "Invitation held for")
                self.assertContains(response, said)
                self.assertTrue(PendingInvitation.objects.filter(email=f"{name}@stagecraft.stream").exists())

    def test_the_invitation_records_when_its_email_went_out(self):
        self.invite(NEWCOMER)
        self.assertIsNotNone(PendingInvitation.objects.get().emailed_at)

    @RESEND
    def test_an_invitation_whose_email_was_refused_can_be_sent_again_at_once(self):
        with patch_urlopen(side_effect=provider_error()), self.assertLogs("notices.mail", "WARNING"):
            self.invite(NEWCOMER)
        self.assertIsNone(PendingInvitation.objects.get().emailed_at)
        with patch_urlopen(return_value=accepted()) as urlopen:
            response = self.invite(NEWCOMER, role="crew")
        self.assertContains(response, "They have been emailed to sign in with Google using that address.")
        urlopen.assert_called_once()
        invitation = PendingInvitation.objects.get()
        self.assertEqual(invitation.role, "crew")
        self.assertIsNotNone(invitation.emailed_at)

    @RESEND
    def test_an_invitation_that_may_have_been_emailed_is_not_emailed_again_within_24_hours(self):
        with patch_urlopen(side_effect=urllib.error.URLError(socket.timeout("timed out"))), self.assertLogs("notices.mail", "WARNING"):
            self.invite(NEWCOMER)
        with patch_urlopen(return_value=accepted()) as urlopen:
            response = self.invite(NEWCOMER)
        self.assertContains(response, "emailed an invitation to this production in the last 24 hours")
        urlopen.assert_not_called()

    def test_an_address_longer_than_254_characters_is_refused(self):
        address = "a" * 65 + "@" + ".".join(["b" * 60] * 3) + ".stream"
        self.assertEqual(len(address), 255)
        response = self.invite(address)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ensure this value has at most 254 characters")
        self.assertFalse(PendingInvitation.objects.exists())

    def test_an_address_with_markup_is_escaped_on_the_company_page(self):
        PendingInvitation.objects.create(production=self.production, email="<img/src=x>@stagecraft.stream", role="actor")
        page = self.client.get(self.company_url)
        self.assertContains(page, "&lt;img/src=x&gt;@stagecraft.stream")
        self.assertNotContains(page, "<img/src=x>")

    @override_settings(MAIL_DAILY_SITE_LIMIT=1)
    def test_at_the_site_limit_the_invitation_is_held_but_not_emailed(self):
        MailLog.objects.create(kind="invited", recipient_count=1)
        response = self.invite(NEWCOMER)
        self.assertContains(response, "StageCraft has reached its limit of 1 emails today")
        self.assertEqual(django_mail.outbox, [])

    @override_settings(MAIL_DAILY_PRODUCTION_LIMIT=3)
    def test_invitations_to_many_addresses_stop_at_the_production_limit(self):
        for n in range(5):
            self.invite(f"stranger{n}@stagecraft.stream")
        self.assertEqual(len(django_mail.outbox), 3)
        self.assertEqual(sum(MailLog.objects.values_list("recipient_count", flat=True)), 3)

    def test_the_mail_log_keeps_no_text_or_address(self):
        self.invite(NEWCOMER)
        fields = {field.name for field in MailLog._meta.get_fields()}
        self.assertEqual(fields, {"id", "production", "rehearsal", "kind", "sender", "recipient_count", "created_at"})
        self.assertNotIn(NEWCOMER, str(list(MailLog.objects.values())))


class CancelTests(InviteTestCase):
    def setUp(self):
        super().setUp()
        self.invite(NEWCOMER)
        self.invitation = PendingInvitation.objects.get()
        self.url = reverse("invitation-cancel", args=[self.pk, self.invitation.pk])

    def test_directors_and_executive_producers_can_cancel_with_a_post(self):
        self.client.force_login(self.users["producer"])
        response = self.client.post(self.url, follow=True)
        self.assertContains(response, f"The invitation for {NEWCOMER} is cancelled.")
        self.assertNotContains(response, "Pending invitations")
        self.invitation.refresh_from_db()
        self.assertIsNotNone(self.invitation.cancelled_at)

    def test_other_roles_and_outsiders_get_404_on_get_and_post(self):
        outsider = self.add_account("outsider@stagecraft.stream")
        for user in [*(self.users[name] for name in NON_ADMINS), outsider]:
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.url).status_code, 404)
                self.assertEqual(self.client.post(self.url).status_code, 404)
        self.invitation.refresh_from_db()
        self.assertIsNone(self.invitation.cancelled_at)

    def test_get_does_not_cancel(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.invitation.refresh_from_db()
        self.assertIsNone(self.invitation.cancelled_at)

    def test_another_productions_invitation_cannot_be_cancelled_from_here(self):
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        foreign = PendingInvitation.objects.create(production=other, email="x@stagecraft.stream", role="actor")
        self.assertEqual(self.client.post(reverse("invitation-cancel", args=[self.pk, foreign.pk])).status_code, 404)
        foreign.refresh_from_db()
        self.assertIsNone(foreign.cancelled_at)

    def test_cancelled_and_expired_invitations_cannot_be_cancelled(self):
        an_hour_ago = timezone.now() - timedelta(hours=1)
        PendingInvitation.objects.update(cancelled_at=an_hour_ago)
        self.assertEqual(self.client.post(self.url).status_code, 404)
        self.invitation.refresh_from_db()
        self.assertEqual(self.invitation.cancelled_at, an_hour_ago)
        PendingInvitation.objects.update(cancelled_at=None, created_at=timezone.now() - timedelta(days=30, seconds=1))
        self.assertEqual(self.client.post(self.url).status_code, 404)
        self.invitation.refresh_from_db()
        self.assertIsNone(self.invitation.cancelled_at)

    def test_an_invitation_claimed_before_the_cancel_is_404(self):
        PendingInvitation.objects.all().delete()
        self.assertEqual(self.client.post(self.url).status_code, 404)

    def test_the_cancel_form_carries_its_csrf_token(self):
        page = self.client.get(self.company_url).content.decode()
        form = re.search(rf'<form method="post" action="{re.escape(self.url)}">(.*?)</form>', page, re.S)
        self.assertIsNotNone(form)
        self.assertRegex(form.group(1), r'name="csrfmiddlewaretoken" value="[^"]+"')

    def test_login_and_csrf_are_required(self):
        self.client.logout()
        self.assertEqual(self.client.post(self.url).status_code, 302)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users["director"])
        self.assertEqual(client.post(self.url).status_code, 403)
        self.invitation.refresh_from_db()
        self.assertIsNone(self.invitation.cancelled_at)


class ClaimTests(InviteTestCase):
    def sign_in(self, user):
        self.client.logout()
        self.client.force_login(user)

    def test_signing_in_joins_the_company_with_the_invited_role_and_removes_the_row(self):
        self.invite(NEWCOMER, role="stage_manager")
        newcomer = self.add_account("NewComer@stagecraft.stream")
        self.sign_in(newcomer)
        self.assertEqual(Membership.objects.get(user=newcomer, production=self.production).role, "stage_manager")
        self.assertFalse(PendingInvitation.objects.exists())
        self.assertContains(self.client.get(reverse("production-list")), "Our Town")

    def test_password_sign_in_claims_too(self):
        self.invite(NEWCOMER)
        newcomer = get_user_model().objects.create_user("newcomer", email=NEWCOMER, password="pw-123-abc")
        self.client.logout()
        self.client.post(reverse("login"), {"username": "newcomer", "password": "pw-123-abc"})
        self.assertTrue(Membership.objects.filter(user=newcomer, production=self.production).exists())

    @override_settings(GOOGLE_CLIENT_ID="cid", GOOGLE_CLIENT_SECRET="secret")
    def test_first_google_sign_in_creates_the_account_and_claims(self):
        self.invite(NEWCOMER, role="crew")
        self.client.logout()
        state = parse_qs(urlparse(self.client.get("/auth/google/")["Location"]).query)["state"][0]
        info = {"email": "NewComer@StageCraft.Stream", "email_verified": True, "given_name": "New", "family_name": "Comer"}
        with mock.patch("accounts.views._fetch_userinfo", return_value=info):
            self.client.get("/auth/google/callback/", {"state": state, "code": "abc"})
        newcomer = get_user_model().objects.get(username=NEWCOMER)
        self.assertEqual(Membership.objects.get(user=newcomer).role, "crew")
        self.assertFalse(PendingInvitation.objects.exists())

    def test_an_existing_members_role_is_not_changed(self):
        anna = self.users["anna"]
        PendingInvitation.objects.create(production=self.production, email=anna.email, role="director")
        self.sign_in(anna)
        self.assertEqual(Membership.objects.get(user=anna, production=self.production).role, "actor")
        self.assertFalse(PendingInvitation.objects.exists())

    def test_an_expired_invitation_is_not_claimed_and_is_removed(self):
        self.invite(NEWCOMER)
        PendingInvitation.objects.update(created_at=timezone.now() - timedelta(days=30, seconds=1))
        newcomer = self.add_account(NEWCOMER)
        self.sign_in(newcomer)
        self.assertFalse(Membership.objects.filter(user=newcomer).exists())
        self.assertFalse(PendingInvitation.objects.exists())

    def test_an_inactive_user_does_not_claim(self):
        self.invite(NEWCOMER)
        newcomer = self.add_account(NEWCOMER, is_active=False)
        self.sign_in(newcomer)
        self.assertFalse(Membership.objects.filter(user=newcomer).exists())
        self.assertTrue(PendingInvitation.objects.exists())

    def test_a_cancelled_invitation_is_not_claimed(self):
        self.invite(NEWCOMER)
        PendingInvitation.objects.update(cancelled_at=timezone.now())
        newcomer = self.add_account(NEWCOMER)
        self.sign_in(newcomer)
        self.assertFalse(Membership.objects.filter(user=newcomer).exists())

    def test_the_same_name_at_another_domain_does_not_claim(self):
        self.invite(NEWCOMER)
        namesake = self.add_account("newcomer@elsewhere.org")
        self.sign_in(namesake)
        self.assertFalse(Membership.objects.filter(user=namesake).exists())
        self.assertTrue(PendingInvitation.objects.exists())

    def test_an_invitation_still_claims_after_29_days(self):
        self.invite(NEWCOMER)
        PendingInvitation.objects.update(created_at=timezone.now() - timedelta(days=29))
        newcomer = self.add_account(NEWCOMER)
        self.sign_in(newcomer)
        self.assertTrue(Membership.objects.filter(user=newcomer, production=self.production).exists())

    def test_another_address_does_not_claim(self):
        self.invite(NEWCOMER)
        stranger = self.add_account("stranger@stagecraft.stream")
        self.sign_in(stranger)
        self.assertFalse(Membership.objects.filter(user=stranger).exists())
        self.assertTrue(PendingInvitation.objects.exists())

    def test_an_account_without_an_email_signs_in_normally(self):
        nameless = get_user_model().objects.create_user("nameless")
        self.sign_in(nameless)
        self.assertEqual(int(self.client.session["_auth_user_id"]), nameless.pk)


class CompanyPageQueryTests(InviteTestCase):
    def count(self, name):
        self.client.force_login(self.users[name])
        self.client.get(self.company_url)
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.client.get(self.company_url).status_code, 200)
        return len(queries)

    def test_the_company_page_runs_the_same_queries_for_more_pending_invitations(self):
        self.invite("first@stagecraft.stream")
        small = {name: self.count(name) for name in ("director", "anna")}
        for n in range(8):
            PendingInvitation.objects.create(production=self.production, email=f"more{n}@stagecraft.stream", role="crew")
        self.assertEqual({name: self.count(name) for name in ("director", "anna")}, small)
        self.assertEqual(small, {"director": 6, "anna": 5})
