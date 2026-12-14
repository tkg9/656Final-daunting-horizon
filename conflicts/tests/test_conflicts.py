from datetime import date

from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from conflicts.models import Conflict
from conflicts.views import LIMIT_REACHED
from productions.models import EDITOR_ROLES, Membership, Production
from productions.tests.test_cast import ALL_ROLES
from productions.tests.test_workspace import WorkspaceTestCase, nav_links

NON_EDITORS = [role for role in ALL_ROLES if role not in EDITOR_ROLES]


class ConflictTestCase(WorkspaceTestCase):
    ROLES = ALL_ROLES

    def setUp(self):
        super().setUp()
        self.url = reverse("conflicts", args=[self.pk])
        self.other = Production.objects.create(title="Other show", created_by=self.users["director"])

    def member(self, role, production=None):
        return Membership.objects.get(production=production or self.production, user=self.users[role])

    def give(self, role, first, last=None, note="", production=None):
        return Conflict.objects.create(membership=self.member(role, production), first_day=first, last_day=last or first, note=note)

    def post(self, role, data, url=None):
        self.client.force_login(self.users[role])
        return self.client.post(url or self.url, data)

    def remove_url(self, conflict, production=None):
        return reverse("conflict-remove", args=[(production or self.production).pk, conflict.pk])

    def page(self, role):
        self.client.force_login(self.users[role])
        return self.client.get(self.url)


class ConflictPageTests(ConflictTestCase):
    def test_every_member_has_the_page_with_conflicts_current_in_the_nav_after_cast(self):
        for role in ALL_ROLES:
            with self.subTest(role=role):
                response = self.page(role)
                self.assertEqual(response.status_code, 200)
                links = nav_links(response)
                labels = [label for _, label, _ in links]
                self.assertEqual(labels[labels.index("Cast") + 1], "Conflicts")
                self.assertEqual([(href, mark) for href, _, mark in links if mark], [(self.url, "page")])
                self.assertContains(response, "You have not given any conflicts.")

    def test_conflicts_is_in_the_nav_for_every_role(self):
        for role in ALL_ROLES:
            with self.subTest(role=role):
                self.assertIn((self.url, "Conflicts", None), nav_links(self.get(role, "production-detail")))

    def test_a_member_adds_a_conflict_with_a_first_and_last_day_and_a_note(self):
        for role in ALL_ROLES:
            with self.subTest(role=role):
                response = self.post(role, {"first_day": "2027-01-04", "last_day": "2027-01-06", "note": f"Away for {role}"})
                self.assertRedirects(response, self.url, fetch_redirect_response=False)
                conflict = Conflict.objects.get(note=f"Away for {role}")
                self.assertEqual(conflict.membership, self.member(role))
                self.assertEqual((conflict.first_day, conflict.last_day), (date(2027, 1, 4), date(2027, 1, 6)))
                page = self.client.get(self.url)
                self.assertContains(page, "Conflict added: Jan 4, 2027 to Jan 6, 2027.")
                self.assertContains(page, f"Away for {role}")

    def test_the_same_day_is_allowed_and_the_note_is_optional(self):
        response = self.post("actor", {"first_day": "2027-01-04", "last_day": "2027-01-04", "note": ""})
        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        conflict = self.member("actor").conflicts.get()
        self.assertEqual((conflict.first_day, conflict.last_day, conflict.note), (date(2027, 1, 4), date(2027, 1, 4), ""))
        self.assertContains(self.client.get(self.url), "Conflict added: Jan 4, 2027.")

    def test_a_last_day_before_the_first_day_is_refused(self):
        response = self.post("actor", {"first_day": "2027-01-06", "last_day": "2027-01-05"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'role="alert"')
        self.assertContains(response, "The last day can&#x27;t be before the first day.")
        self.assertFalse(Conflict.objects.exists())

    def test_the_database_refuses_a_last_day_before_the_first_day(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.give("actor", date(2027, 1, 6), date(2027, 1, 5))

    def test_both_days_are_needed(self):
        for data in ({"first_day": "2027-01-04"}, {"last_day": "2027-01-04"}, {"first_day": "soon", "last_day": "2027-01-04"}):
            with self.subTest(data=data):
                self.assertEqual(self.post("actor", data).status_code, 200)
        self.assertFalse(Conflict.objects.exists())

    def test_a_note_over_200_characters_is_refused_and_a_note_is_cleaned(self):
        response = self.post("actor", {"first_day": "2027-01-04", "last_day": "2027-01-04", "note": "x" * 201})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Conflict.objects.exists())
        self.post("actor", {"first_day": "2027-01-04", "last_day": "2027-01-04", "note": "x" * 200})
        self.post("actor", {"first_day": "2027-01-05", "last_day": "2027-01-05", "note": "  Family \x07 wedding\t in   Ohio  "})
        self.assertEqual(list(self.member("actor").conflicts.values_list("note", flat=True)), ["x" * 200, "Family wedding in Ohio"])

    def test_a_member_adds_only_their_own_conflict_whatever_the_request_says(self):
        self.post("actor", {"first_day": "2027-01-04", "last_day": "2027-01-04", "membership": self.member("crew").pk})
        self.assertEqual(Conflict.objects.get().membership, self.member("actor"))

    def test_a_member_can_hold_50_conflicts_in_a_production_and_no_more(self):
        Membership.objects.create(production=self.other, user=self.users["actor"], role="actor")
        self.give("actor", date(2027, 3, 1), production=self.other)
        Conflict.objects.bulk_create([Conflict(membership=self.member("actor"), first_day=date(2027, 1, 1), last_day=date(2027, 1, 1)) for _ in range(49)])
        self.assertRedirects(self.post("actor", {"first_day": "2027-02-01", "last_day": "2027-02-01"}), self.url)
        self.assertEqual(self.member("actor").conflicts.count(), 50)
        response = self.post("actor", {"first_day": "2027-02-02", "last_day": "2027-02-02"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, LIMIT_REACHED)
        self.assertEqual(self.member("actor").conflicts.count(), 50)
        self.assertRedirects(self.post("crew", {"first_day": "2027-02-02", "last_day": "2027-02-02"}), self.url)

    def test_a_member_removes_their_own_conflict(self):
        conflict = self.give("actor", date(2027, 1, 4), date(2027, 1, 5))
        kept = self.give("actor", date(2027, 2, 4))
        response = self.post("actor", {}, url=self.remove_url(conflict))
        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        self.assertEqual(list(self.member("actor").conflicts.all()), [kept])
        self.assertContains(self.client.get(self.url), "Conflict removed: Jan 4, 2027 to Jan 5, 2027.")

    def test_removing_needs_a_post(self):
        conflict = self.give("actor", date(2027, 1, 4))
        self.client.force_login(self.users["actor"])
        self.assertEqual(self.client.get(self.remove_url(conflict)).status_code, 405)
        self.assertTrue(Conflict.objects.filter(pk=conflict.pk).exists())

    def test_removing_another_members_conflict_answers_404_for_every_role(self):
        conflict = self.give("crew", date(2027, 1, 4))
        for role in ALL_ROLES:
            if role == "crew":
                continue
            with self.subTest(role=role):
                self.assertEqual(self.post(role, {}, url=self.remove_url(conflict)).status_code, 404)
        self.assertTrue(Conflict.objects.filter(pk=conflict.pk).exists())

    def test_a_conflict_from_another_production_answers_404_on_remove(self):
        for role in ("director", "actor"):
            Membership.objects.create(production=self.other, user=self.users[role], role=role)
        own_elsewhere = self.give("actor", date(2027, 1, 4), production=self.other)
        theirs_elsewhere = self.give("director", date(2027, 1, 5), production=self.other)
        for conflict in (own_elsewhere, theirs_elsewhere):
            with self.subTest(conflict=conflict.pk):
                self.assertEqual(self.post("actor", {}, url=self.remove_url(conflict)).status_code, 404)
                self.assertEqual(self.post("director", {}, url=self.remove_url(conflict)).status_code, 404)
        self.assertEqual(Conflict.objects.count(), 2)

    def test_someone_not_in_the_company_gets_404_and_changes_nothing(self):
        conflict = self.give("actor", date(2027, 1, 4))
        outsider = get_user_model().objects.create_user("outsider@example.com")
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.post(self.url, {"first_day": "2027-01-04", "last_day": "2027-01-04"}).status_code, 404)
        self.assertEqual(self.client.post(self.remove_url(conflict)).status_code, 404)
        self.assertEqual(self.client.get(self.remove_url(conflict)).status_code, 404)
        self.assertEqual(list(Conflict.objects.all()), [conflict])

    def test_a_visitor_who_is_not_signed_in_is_sent_to_sign_in(self):
        conflict = self.give("actor", date(2027, 1, 4))
        for url, method in ((self.url, "get"), (self.url, "post"), (self.remove_url(conflict), "post")):
            with self.subTest(url=url, method=method):
                response = getattr(self.client, method)(url, {"first_day": "2027-01-04", "last_day": "2027-01-04"} if method == "post" else None)
                self.assertRedirects(response, f"{reverse('login')}?next={url}", fetch_redirect_response=False)
        self.assertEqual(list(Conflict.objects.all()), [conflict])

    def test_every_write_needs_the_csrf_token(self):
        conflict = self.give("actor", date(2027, 1, 4))
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users["actor"])
        self.assertEqual(client.post(self.url, {"first_day": "2027-01-05", "last_day": "2027-01-05"}).status_code, 403)
        self.assertEqual(client.post(self.remove_url(conflict)).status_code, 403)
        self.assertEqual(list(Conflict.objects.all()), [conflict])
        page = client.get(self.url)
        self.assertEqual(page.content.decode().count('name="csrfmiddlewaretoken"'), 3)

    def test_removing_a_member_from_the_company_removes_their_conflicts(self):
        self.give("actor", date(2027, 1, 4), note="Actor away")
        kept = self.give("crew", date(2027, 1, 4), note="Crew away")
        Membership.objects.create(production=self.other, user=self.users["actor"], role="actor")
        elsewhere = self.give("actor", date(2027, 1, 4), production=self.other)
        response = self.post("director", {}, url=reverse("company-remove", args=[self.pk, self.member("actor").pk]))
        self.assertRedirects(response, reverse("company", args=[self.pk]))
        self.assertEqual(sorted(Conflict.objects.values_list("pk", flat=True)), sorted([kept.pk, elsewhere.pk]))
        self.assertNotContains(self.page("director"), "Actor away")


class ConflictVisibilityTests(ConflictTestCase):
    def setUp(self):
        super().setUp()
        for role in ALL_ROLES:
            self.give(role, date(2027, 1, 10), date(2027, 1, 12), note=f"Note from {role}")
        Membership.objects.create(production=self.other, user=self.users["director"], role="director")
        Membership.objects.create(production=self.other, user=self.users["actor"], role="actor")
        self.give("actor", date(2027, 5, 1), note="Other show note", production=self.other)

    def test_a_member_without_an_editor_role_sees_only_their_own_conflicts(self):
        for role in NON_EDITORS:
            with self.subTest(role=role):
                response = self.page(role)
                self.assertContains(response, f"Note from {role}")
                for other in ALL_ROLES:
                    if other != role:
                        self.assertNotContains(response, f"Note from {other}")
                self.assertNotContains(response, "Other show note")
                self.assertNotContains(response, "Company conflicts")
                self.assertIsNone(response.context["company_conflicts"])
                self.assertEqual(list(response.context["conflicts"]), list(self.member(role).conflicts.all()))

    def test_directors_and_stage_managers_see_every_members_conflicts_grouped_by_member(self):
        for role in EDITOR_ROLES:
            with self.subTest(role=role):
                response = self.page(role)
                html = response.content.decode()
                company = html.split("Company conflicts", 1)[1]
                for other in ALL_ROLES:
                    self.assertIn(f"Note from {other}", company)
                    self.assertIn(f"{other}@example.com", company)
                self.assertNotIn("Other show note", html)
                headings = sorted(f"{r}@example.com" for r in ALL_ROLES)
                positions = [company.index(f"<h3>{user} ") for user in headings]
                self.assertEqual(positions, sorted(positions))
                for user in headings:
                    section = company.split(f"<h3>{user} ", 1)[1].split("<h3>", 1)[0]
                    self.assertIn(f"Note from {user.split('@')[0]}", section)
                    self.assertEqual(section.count("Note from"), 1)

    def test_another_productions_conflicts_are_never_listed(self):
        self.client.force_login(self.users["actor"])
        other_page = self.client.get(reverse("conflicts", args=[self.other.pk]))
        self.assertContains(other_page, "Other show note")
        self.assertNotContains(other_page, "Note from actor")
        self.client.force_login(self.users["director"])
        other_page = self.client.get(reverse("conflicts", args=[self.other.pk]))
        self.assertContains(other_page, "Other show note")
        self.assertNotContains(other_page, "Note from")


class ConflictQueryCountTests(ConflictTestCase):
    def count(self, role):
        self.page(role)
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.client.get(self.url).status_code, 200)
        return len(queries)

    def test_the_page_runs_the_same_queries_however_many_conflicts_and_members(self):
        self.give("actor", date(2027, 1, 4))
        small = {role: self.count(role) for role in ALL_ROLES}
        for n in range(6):
            user = get_user_model().objects.create_user(f"extra{n}@example.com")
            membership = Membership.objects.create(production=self.production, user=user, role="actor")
            Conflict.objects.bulk_create([Conflict(membership=membership, first_day=date(2027, 1, d), last_day=date(2027, 1, d), note=f"n{d}") for d in range(1, 5)])
        for role in ALL_ROLES:
            for d in range(1, 8):
                self.give(role, date(2027, 2, d), note="more")
        self.assertEqual({role: self.count(role) for role in ALL_ROLES}, small)
        self.assertLessEqual(max(small.values()), 6)
