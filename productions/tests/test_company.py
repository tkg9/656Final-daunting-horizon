from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import models
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from productions.models import ADMIN_ROLES, EDITOR_ROLES, Attendance, Membership, ProgramEntry, Production, Rehearsal

from .test_workspace import WorkspaceTestCase

ALL_ROLES = [role for role, _ in Membership.ROLES]
ADMINS = ["director", "executive_producer"]
NON_ADMINS = ["stage_manager", "actor", "crew"]


class CompanyTestCase(WorkspaceTestCase):
    ROLES = ALL_ROLES

    def setUp(self):
        super().setUp()
        get_user_model().objects.update(email=models.F("username"))

    def member(self, role):
        return self.users[role].memberships.get(production=self.production)

    def post_role(self, actor, target, role):
        self.client.force_login(self.users[actor])
        return self.client.post(reverse("company-role", args=[self.pk, self.member(target).pk]), {"role": role}, follow=True)

    def post_remove(self, actor, target):
        self.client.force_login(self.users[actor])
        return self.client.post(reverse("company-remove", args=[self.pk, self.member(target).pk]), follow=True)

    def role_of(self, target):
        return self.member(target).role


class RoleDefinitionTests(CompanyTestCase):
    def test_executive_producer_is_an_admin_but_not_an_editor(self):
        self.assertIn("executive_producer", ALL_ROLES)
        self.assertEqual(ADMIN_ROLES, ("director", "executive_producer"))
        self.assertNotIn("executive_producer", EDITOR_ROLES)
        self.assertTrue(self.member("executive_producer").is_admin)
        self.assertFalse(self.member("executive_producer").can_edit)
        self.assertFalse(self.member("stage_manager").is_admin)

    def test_executive_producer_cannot_edit_script_rehearsals_or_cues(self):
        self.client.force_login(self.users["executive_producer"])
        script = self.client.get(reverse("script-upload", args=[self.pk]))
        self.assertNotContains(script, "Save script")
        self.assertEqual(self.client.post(reverse("script-upload", args=[self.pk]), {"script": "SCENE 1. A\nX: hi"}).status_code, 404)
        self.assertEqual(self.client.get(reverse("rehearsal-list", args=[self.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("cue-create", args=[self.pk])).status_code, 404)
        self.assertEqual(self.production.scenes.count(), 0)


class CompanyViewTests(CompanyTestCase):
    def test_every_member_sees_the_company_list(self):
        for role in ALL_ROLES:
            with self.subTest(role=role):
                response = self.get(role, "company")
                self.assertEqual(response.status_code, 200)
                for user in self.users.values():
                    self.assertContains(response, user.username)
                self.assertContains(response, "Executive producer")

    def test_non_admins_get_a_read_only_list_with_a_note(self):
        for role in NON_ADMINS:
            with self.subTest(role=role):
                response = self.get(role, "company")
                self.assertContains(response, "Only directors and executive producers can change the company.")
                for text in ("<select", "Remove", "Add to company", "Save"):
                    self.assertNotContains(response, text)

    def test_admins_see_role_selects_remove_links_and_the_invite_form(self):
        for role in ADMINS:
            with self.subTest(role=role):
                response = self.get(role, "company")
                self.assertNotContains(response, "Only directors and executive producers can change the company.")
                self.assertContains(response, "<select", count=len(ALL_ROLES) + 1)
                self.assertContains(response, reverse("company-remove", args=[self.pk, self.member("actor").pk]))
                self.assertContains(response, "Add to company")

    def test_nonmember_gets_404_everywhere(self):
        outsider = get_user_model().objects.create_user("outsider@example.com")
        self.client.force_login(outsider)
        target = self.member("actor").pk
        for name, args in [("company", []), ("company-invite", []), ("company-role", [target]), ("company-remove", [target])]:
            url = reverse(name, args=[self.pk, *args])
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404 if name != "company-role" else 405)
                self.assertEqual(self.client.post(url, {"role": "crew"}).status_code, 404)
        self.assertEqual(self.role_of("actor"), "actor")

    def test_login_required_and_csrf_enforced(self):
        url = reverse("company-role", args=[self.pk, self.member("actor").pk])
        self.assertEqual(self.client.post(url, {"role": "crew"}).status_code, 302)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users["director"])
        self.assertEqual(client.post(url, {"role": "crew"}).status_code, 403)
        self.assertEqual(client.post(reverse("company-remove", args=[self.pk, self.member("actor").pk])).status_code, 403)
        self.assertEqual(self.role_of("actor"), "actor")

    def test_company_query_count_does_not_grow_with_the_company(self):
        for n in range(10):
            member = get_user_model().objects.create_user(f"extra{n}@example.com")
            Membership.objects.create(production=self.production, user=member, role="crew")
        self.get("director", "company")
        with self.assertNumQueries(5):
            self.client.get(reverse("company", args=[self.pk]))
        self.get("actor", "company")
        with self.assertNumQueries(5):
            self.client.get(reverse("company", args=[self.pk]))


class ChangeRoleTests(CompanyTestCase):
    def test_admins_can_assign_every_role(self):
        for admin in ADMINS:
            for role in ALL_ROLES:
                with self.subTest(admin=admin, role=role):
                    response = self.post_role(admin, "actor", role)
                    self.assertEqual(self.role_of("actor"), role)
                    if role != "actor":
                        self.assertContains(response, "is now")
                    self.post_role(admin, "actor", "actor")

    def test_promoted_member_gains_admin_powers_and_demoted_member_loses_them(self):
        self.post_role("director", "crew", "executive_producer")
        self.assertContains(self.get("crew", "company"), "Add to company")
        self.post_role("director", "crew", "crew")
        self.client.force_login(self.users["crew"])
        self.assertEqual(self.client.post(reverse("company-invite", args=[self.pk]), {}).status_code, 404)
        self.assertNotContains(self.get("crew", "company"), "Add to company")

    def test_non_admins_cannot_change_roles_or_remove(self):
        for role in NON_ADMINS:
            with self.subTest(role=role):
                self.client.force_login(self.users[role])
                target = self.member("crew").pk
                self.assertEqual(self.client.post(reverse("company-role", args=[self.pk, target]), {"role": "director"}).status_code, 404)
                self.assertEqual(self.client.post(reverse("company-remove", args=[self.pk, target])).status_code, 404)
                self.assertEqual(self.client.get(reverse("company-remove", args=[self.pk, target])).status_code, 404)
                self.assertEqual(self.client.post(reverse("company-invite", args=[self.pk]), {"email": "x@example.com", "role": "crew"}).status_code, 404)
        self.assertEqual(self.role_of("crew"), "crew")
        self.assertEqual(self.production.memberships.count(), len(ALL_ROLES))

    def test_get_is_not_allowed(self):
        self.client.force_login(self.users["director"])
        self.assertEqual(self.client.get(reverse("company-role", args=[self.pk, self.member("actor").pk])).status_code, 405)

    def test_unknown_role_is_rejected(self):
        for bad in ["superuser", "", "DIRECTOR"]:
            response = self.post_role("director", "actor", bad)
            self.assertContains(response, "Choose a role from the list.")
        self.assertEqual(self.role_of("actor"), "actor")

    def test_unchanged_role_says_so(self):
        self.assertContains(self.post_role("director", "actor", "actor"), "is already actor.")

    def test_membership_of_another_production_is_404(self):
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        foreign = Membership.objects.create(production=other, user=get_user_model().objects.create_user("f@example.com"), role="actor")
        self.client.force_login(self.users["director"])
        self.assertEqual(self.client.post(reverse("company-role", args=[self.pk, foreign.pk]), {"role": "crew"}).status_code, 404)
        self.assertEqual(self.client.post(reverse("company-remove", args=[self.pk, foreign.pk])).status_code, 404)
        foreign.refresh_from_db()
        self.assertEqual(foreign.role, "actor")


class LastAdminTests(CompanyTestCase):
    ROLES = ["director", "actor"]

    def test_sole_admin_cannot_demote_themselves(self):
        for role in ("stage_manager", "actor", "crew"):
            response = self.post_role("director", "director", role)
            self.assertContains(response, "needs at least one director or executive producer")
        self.assertEqual(self.role_of("director"), "director")

    def test_sole_admin_cannot_remove_themselves(self):
        response = self.post_remove("director", "director")
        self.assertContains(response, "needs at least one director or executive producer")
        self.assertTrue(Membership.objects.filter(pk=self.member("director").pk).exists())

    def test_confirm_page_for_the_last_admin_has_no_remove_button(self):
        self.client.force_login(self.users["director"])
        response = self.client.get(reverse("company-remove", args=[self.pk, self.member("director").pk]))
        self.assertContains(response, "is the only director or executive producer")
        self.assertNotContains(response, "Remove from company")

    def test_admin_can_change_own_role_only_while_another_admin_remains(self):
        Membership.objects.filter(user=self.users["actor"]).update(role="executive_producer")
        self.assertContains(self.post_role("director", "director", "crew"), "is now crew")
        self.assertEqual(self.role_of("director"), "crew")
        response = self.post_role("actor", "actor", "crew")
        self.assertContains(response, "needs at least one director or executive producer")
        self.assertEqual(self.role_of("actor"), "executive_producer")

    def test_switching_between_admin_roles_is_allowed_for_the_last_admin(self):
        self.assertContains(self.post_role("director", "director", "executive_producer"), "is now executive producer")
        self.assertEqual(self.role_of("director"), "executive_producer")

    def test_demoting_another_admin_is_allowed_while_one_remains(self):
        Membership.objects.filter(user=self.users["actor"]).update(role="executive_producer")
        self.assertContains(self.post_role("director", "actor", "crew"), "is now crew")
        self.assertContains(self.post_remove("director", "actor"), "was removed")

    def test_admin_removing_themselves_with_another_admin_leaves_the_production(self):
        Membership.objects.filter(user=self.users["actor"]).update(role="executive_producer")
        response = self.post_remove("director", "director")
        self.assertRedirects(response, reverse("production-list"))
        self.assertContains(response, "was removed from the company")
        self.client.force_login(self.users["director"])
        self.assertEqual(self.client.get(reverse("production-detail", args=[self.pk])).status_code, 404)


class RemoveMemberTests(CompanyTestCase):
    def test_confirm_page_does_not_remove(self):
        self.client.force_login(self.users["director"])
        url = reverse("company-remove", args=[self.pk, self.member("actor").pk])
        response = self.client.get(url)
        self.assertContains(response, "Remove from company")
        self.assertContains(response, "program entry")
        self.assertTrue(Membership.objects.filter(user=self.users["actor"]).exists())

    def test_admins_can_remove_members_who_then_lose_access(self):
        for admin in ADMINS:
            with self.subTest(admin=admin):
                self.assertContains(self.post_remove(admin, "crew"), "was removed from the company")
                self.client.force_login(self.users["crew"])
                self.assertEqual(self.client.get(reverse("production-detail", args=[self.pk])).status_code, 404)
                self.assertEqual(self.client.get(reverse("production-poster", args=[self.pk])).status_code, 404)
                Membership.objects.create(production=self.production, user=self.users["crew"], role="crew")

    def test_removing_deletes_only_the_membership_and_program_entry(self):
        actor = self.users["actor"]
        entry = ProgramEntry.objects.create(membership=self.member("actor"), bio="Plays Emily.")
        rehearsal = Rehearsal.objects.create(production=self.production, title="Run", starts_at=timezone.now() - timedelta(days=1), created_by=self.users["director"])
        attendance = Attendance.objects.create(rehearsal=rehearsal, actor=actor, status="present", recorded_by=self.users["stage_manager"], recorded_at=timezone.now())
        self.post_remove("director", "actor")
        self.assertFalse(Membership.objects.filter(user=actor).exists())
        self.assertFalse(ProgramEntry.objects.filter(pk=entry.pk).exists())
        attendance.refresh_from_db()
        self.assertEqual((attendance.actor, attendance.status), (actor, "present"))
        self.assertTrue(Rehearsal.objects.filter(pk=rehearsal.pk).exists())
        self.assertTrue(get_user_model().objects.filter(pk=actor.pk).exists())
        self.client.force_login(self.users["stage_manager"])
        response = self.client.get(reverse("rehearsal-attendance", args=[self.pk, rehearsal.pk]))
        self.assertContains(response, actor.username)
        self.assertContains(response, "Present")

    def test_removed_member_can_be_added_again(self):
        self.post_remove("director", "actor")
        response = self.client.post(reverse("company-invite", args=[self.pk]), {"email": "actor@example.com", "role": "crew"}, follow=True)
        self.assertContains(response, "Company member added")
        self.assertEqual(self.role_of("actor"), "crew")


class InviteDefaultRoleTests(TestCase):
    def test_invite_form_defaults_to_actor(self):
        from productions.forms import CompanyInviteForm
        self.assertEqual(CompanyInviteForm().fields["role"].initial, "actor")
