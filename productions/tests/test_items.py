from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from productions.models import Membership, Production, ProductionItem


class ProductionItemTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.users = {role: get_user_model().objects.create_user(role) for role, _ in Membership.ROLES}
        cls.production = Production.objects.create(title="Our Town", created_by=cls.users["director"])
        cls.members = {role: Membership.objects.create(production=cls.production, user=user, role=role)
                       for role, user in cls.users.items()}
        cls.other = Production.objects.create(title="Other show", created_by=cls.users["director"])
        cls.outside_member = Membership.objects.create(production=cls.other, user=cls.users["director"], role="director")
        cls.secret = ProductionItem.objects.create(production=cls.other, name="Private item", kind="prop")
        cls.item = ProductionItem.objects.create(production=cls.production, name="Opening bell", kind="prop")

    def setUp(self):
        self.client.force_login(self.users["stage_manager"])
        self.list_url = reverse("item-list", args=[self.production.pk])
        self.create_url = reverse("item-create", args=[self.production.pk])
        self.edit_url = reverse("item-edit", args=[self.production.pk, self.item.pk])
        self.data = {"name": "Velvet coat", "kind": "costume", "status": "needed", "responsible": self.members["crew"].pk}

    def test_manager_can_add_every_type_and_update_status_and_responsibility(self):
        for kind, _ in ProductionItem.KINDS:
            with self.subTest(kind=kind):
                response = self.client.post(self.create_url, {**self.data, "kind": kind})
                self.assertRedirects(response, self.list_url)
                item = self.production.items.latest("pk")
                self.assertEqual((item.kind, item.status, item.responsible_id), (kind, "needed", self.members["crew"].pk))
        response = self.client.post(self.edit_url, {**self.data, "status": "ready", "responsible": ""})
        self.assertRedirects(response, self.list_url)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, "ready")
        self.assertIsNone(self.item.responsible)

    def test_all_members_can_view_and_filter_without_other_production_items(self):
        costume = ProductionItem.objects.create(production=self.production, name="Blue jacket", kind="costume")
        for role, user in self.users.items():
            self.client.force_login(user)
            with self.subTest(role=role):
                response = self.client.get(self.list_url)
                self.assertContains(response, "Opening bell")
                self.assertNotContains(response, "Private item")
                self.assertEqual("Add item" in response.content.decode(), role == "stage_manager")
                for kind, _ in ProductionItem.KINDS:
                    filtered = self.client.get(self.list_url, {"kind": kind})
                    self.assertEqual(list(filtered.context["items"]), list(self.production.items.filter(kind=kind)))
                self.assertContains(self.client.get(self.list_url, {"kind": "costume"}), costume.name)

    def test_non_managers_cannot_create_or_edit_even_with_direct_post(self):
        for role, user in self.users.items():
            if role == "stage_manager":
                continue
            self.client.force_login(user)
            for url in [self.create_url, self.edit_url]:
                for method in [self.client.get, self.client.post]:
                    with self.subTest(role=role, url=url, method=method.__name__):
                        self.assertEqual(method(url, self.data).status_code, 404)
        self.item.refresh_from_db()
        self.assertEqual(self.item.name, "Opening bell")
        self.assertEqual(self.production.items.count(), 1)

    def test_nonmembers_and_anonymous_users_have_no_access(self):
        urls = [self.list_url, self.create_url, self.edit_url]
        outsider = get_user_model().objects.create_user("outsider")
        self.client.force_login(outsider)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.post(url, self.data).status_code, 404 if url != self.list_url else 405)
        self.client.logout()
        response = self.client.get(self.list_url, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.resolver_match.url_name, "login")
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 302)
            self.assertEqual(self.client.post(url, self.data).status_code, 302)

    def test_cross_production_edit_and_assignment_are_rejected(self):
        foreign_url = reverse("item-edit", args=[self.production.pk, self.secret.pk])
        self.assertEqual(self.client.get(foreign_url).status_code, 404)
        self.assertEqual(self.client.post(foreign_url, self.data).status_code, 404)
        response = self.client.post(self.create_url, {**self.data, "responsible": self.outside_member.pk})
        self.assertIn("responsible", response.context["form"].errors)
        invalid = ProductionItem(production=self.production, responsible=self.outside_member, name="Bad", kind="prop")
        with self.assertRaises(ValidationError):
            invalid.full_clean()
        self.assertEqual(self.production.items.count(), 1)

    def test_invalid_and_empty_forms_do_not_write(self):
        for data in [{}, {**self.data, "name": "  "}, {**self.data, "name": "x" * 201},
                     {**self.data, "kind": "bad"}, {**self.data, "status": "bad"}]:
            with self.subTest(data=data):
                response = self.client.post(self.create_url, data)
                self.assertTrue(response.context["form"].errors)
        self.assertEqual(self.production.items.count(), 1)
        response = self.client.get(self.list_url, {"kind": "bad"})
        self.assertIn("kind", response.context["form"].errors)

    def test_gets_do_not_create_items_and_list_is_read_only(self):
        self.assertEqual(self.client.get(self.create_url).status_code, 200)
        self.assertEqual(self.client.get(self.edit_url).status_code, 200)
        self.assertEqual(self.client.post(self.list_url, self.data).status_code, 405)
        self.assertEqual(self.production.items.count(), 1)

    def test_removing_responsible_membership_keeps_item(self):
        self.item.responsible = self.members["crew"]
        self.item.save()
        self.members["crew"].delete()
        self.item.refresh_from_db()
        self.assertIsNone(self.item.responsible)

    def test_items_section_is_current_on_list_and_edit_pages(self):
        for url, mark in [(self.list_url, "page"), (self.create_url, "true"), (self.edit_url, "true")]:
            response = self.client.get(url)
            self.assertContains(response, f'href="{self.list_url}" aria-current="{mark}"')
