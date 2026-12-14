from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from productions.models import Membership, Production


class CompanyInviteTests(TestCase):
    def setUp(self):
        self.director = get_user_model().objects.create_user("director", email="director@example.com")
        self.invitee = get_user_model().objects.create_user("invitee", email="actor@example.com")
        self.production = Production.objects.create(title="Our Town", created_by=self.director)
        Membership.objects.create(production=self.production, user=self.director, role="director")
        self.url = reverse("company-invite", args=[self.production.pk])
        self.detail = reverse("production-detail", args=[self.production.pk])
        self.data = {"email": "actor@example.com", "role": "actor"}
        self.client.force_login(self.director)

    def test_director_can_invite_every_role_and_invitee_gains_access(self):
        for role, _ in Membership.ROLES:
            with self.subTest(role=role):
                self.client.force_login(self.invitee)
                self.assertEqual(self.client.get(self.detail).status_code, 404)
                self.client.force_login(self.director)
                response = self.client.post(self.url, {**self.data, "role": role}, follow=True)
                self.assertContains(response, "Company member added")
                membership = Membership.objects.get(production=self.production, user=self.invitee)
                self.assertEqual(membership.role, role)
                self.client.force_login(self.invitee)
                self.assertContains(self.client.get(reverse("production-list")), "Our Town")
                self.assertContains(self.client.get(self.detail), membership.get_role_display())
                self.invitee.refresh_from_db()
                self.assertFalse(self.invitee.is_staff)
                self.assertFalse(self.invitee.is_superuser)
                membership.delete()

    def test_email_lookup_is_case_insensitive_and_trims_whitespace(self):
        self.client.post(self.url, {**self.data, "email": " ACTOR@EXAMPLE.COM "})
        self.assertTrue(Membership.objects.filter(user=self.invitee, production=self.production).exists())

    def test_actor_crew_and_stage_manager_cannot_invite(self):
        for role in ["actor", "crew", "stage_manager"]:
            member = get_user_model().objects.create_user(role)
            Membership.objects.create(production=self.production, user=member, role=role)
            self.client.force_login(member)
            self.assertEqual(self.client.get(self.url).status_code, 404)
            self.assertEqual(self.client.post(self.url, self.data).status_code, 404)
            self.assertNotContains(self.client.get(self.detail), "Manage company")
        self.assertFalse(Membership.objects.filter(user=self.invitee).exists())

    def test_nonmember_including_another_productions_director_is_blocked(self):
        other = Production.objects.create(title="Other", created_by=self.invitee)
        Membership.objects.create(production=other, user=self.invitee, role="director")
        self.client.force_login(self.invitee)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.post(self.url, self.data).status_code, 404)

    def test_login_and_csrf_required(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.assertEqual(self.client.post(self.url, self.data).status_code, 302)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.director)
        self.assertEqual(client.post(self.url, self.data).status_code, 403)

    def test_malformed_email_is_rejected(self):
        for email in ["not-an-email", ""]:
            response = self.client.post(self.url, {**self.data, "email": email})
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors)
        self.assertEqual(Membership.objects.count(), 1)

    def test_unknown_or_inactive_email_is_held_without_creating_account_or_membership(self):
        self.invitee.email = "invitee@stagecraft.stream"
        self.invitee.is_active = False
        self.invitee.save()
        for email in ["missing@stagecraft.stream", self.invitee.email]:
            response = self.client.post(self.url, {**self.data, "email": email}, follow=True)
            self.assertContains(response, "Invitation held for")
        self.assertEqual(get_user_model().objects.count(), 2)
        self.assertEqual(Membership.objects.count(), 1)

    def test_ambiguous_email_does_not_choose_an_account(self):
        get_user_model().objects.create_user("duplicate", email="ACTOR@example.com")
        response = self.client.post(self.url, self.data)
        self.assertTrue(response.context["form"].errors)
        self.assertEqual(Membership.objects.count(), 1)

    def test_invalid_role_and_empty_post_are_rejected(self):
        for data in [{**self.data, "role": "superuser"}, {}]:
            response = self.client.post(self.url, data)
            self.assertTrue(response.context["form"].errors)
        self.assertEqual(Membership.objects.count(), 1)

    def test_repeat_invitation_does_not_change_existing_role(self):
        self.client.post(self.url, self.data)
        response = self.client.post(self.url, {**self.data, "role": "director"})
        self.assertContains(response, "already in the company")
        self.assertEqual(Membership.objects.get(user=self.invitee).role, "actor")
        self.assertEqual(Membership.objects.count(), 2)

    def test_self_invitation_cannot_demote_director(self):
        response = self.client.post(self.url, {"email": self.director.email, "role": "crew"})
        self.assertContains(response, "already in the company")
        self.assertEqual(Membership.objects.get(user=self.director).role, "director")

    def test_get_redirects_to_company_page_without_adding_a_member(self):
        self.assertRedirects(self.client.get(self.url), reverse("company", args=[self.production.pk]))
        self.assertContains(self.client.get(self.detail), "Manage company")
        self.assertEqual(Membership.objects.count(), 1)

    def test_executive_producer_can_invite(self):
        producer = get_user_model().objects.create_user("producer", email="producer@example.com")
        Membership.objects.create(production=self.production, user=producer, role="executive_producer")
        self.client.force_login(producer)
        self.client.post(self.url, self.data)
        self.assertEqual(Membership.objects.get(user=self.invitee).role, "actor")
