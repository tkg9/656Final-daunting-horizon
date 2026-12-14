from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from productions.models import Character, Membership, Production, Scene

from .helpers import ROLES, SEES_PROGRAM, PlaybillTestCase, jpeg


class AccessTests(PlaybillTestCase):
    def test_route(self):
        self.assertEqual(self.url, f"/productions/{self.production.pk}/program/playbill.pdf")

    def test_directors_executive_producers_and_stage_managers_download_it_others_get_404(self):
        for role in ROLES:
            with self.subTest(role=role):
                self.client.force_login(self.users[role])
                response = self.client.get(self.url)
                if role in SEES_PROGRAM:
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response["Content-Type"], "application/pdf")
                    self.assertEqual(response["Content-Disposition"], 'attachment; filename="lorem-ipsum-dolor-playbill.pdf"')
                    self.assertEqual(response["Cache-Control"], "private, no-store")
                    self.assertTrue(response.content.startswith(b"%PDF-"))
                else:
                    self.assertEqual(response.status_code, 404)

    def test_non_member_gets_404(self):
        outsider = get_user_model().objects.create_user("outsider@example.com")
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_signed_out_visitor_is_sent_to_sign_in(self):
        self.assertRedirects(self.client.get(self.url), f"{reverse('login')}?next={self.url}")

    def test_another_productions_id_gets_404(self):
        other = Production.objects.create(title="Other Show", created_by=self.users["crew"])
        Membership.objects.create(production=other, user=self.users["crew"], role="director")
        self.client.force_login(self.users["director"])
        self.assertEqual(self.client.get(reverse("playbill-pdf", args=[other.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("playbill-pdf", args=[other.pk + 1000])).status_code, 404)

    def test_get_only(self):
        self.client.force_login(self.users["director"])
        self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_head_answers_like_get_without_a_body(self):
        self.client.force_login(self.users["director"])
        response = self.client.head(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertEqual(response.content, b"")

    def test_filename_comes_from_the_title(self):
        self.production.title = "<Ünïcode> / Show!"
        self.production.save()
        self.client.force_login(self.users["director"])
        self.assertEqual(self.client.get(self.url)["Content-Disposition"], 'attachment; filename="unicode-show-playbill.pdf"')
        self.production.title = "???"
        self.production.save()
        self.assertEqual(self.client.get(self.url)["Content-Disposition"], 'attachment; filename="production-playbill.pdf"')


class ProgramPageActionTests(PlaybillTestCase):
    def test_program_page_offers_the_download(self):
        for role in sorted(SEES_PROGRAM):
            with self.subTest(role=role):
                self.client.force_login(self.users[role])
                html = self.client.get(reverse("program-book", args=[self.production.pk])).content.decode()
                self.assertInHTML(f'<a class="action" href="{self.url}">Download playbill (PDF)</a>', html)

    def test_the_action_stays_with_the_incomplete_filter(self):
        self.client.force_login(self.users["director"])
        html = self.client.get(reverse("program-book", args=[self.production.pk]) + "?show=incomplete").content.decode()
        self.assertInHTML(f'<a class="action" href="{self.url}">Download playbill (PDF)</a>', html)

    def test_the_page_says_which_is_the_playbill_and_what_printing_gives(self):
        self.client.force_login(self.users["director"])
        response = self.client.get(reverse("program-book", args=[self.production.pk]))
        self.assertContains(response, "Download playbill (PDF) gives the designed playbill; printing this page prints only this list.")


class QueryCountTests(PlaybillTestCase):
    def queries(self):
        self.client.force_login(self.users["director"])
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.client.get(self.url).status_code, 200)
        return len(queries)

    def test_query_count_does_not_grow_with_the_company(self):
        self.production.set_poster(jpeg(1200, 1800), self.users["director"])
        small = self.queries()
        scene = Scene.objects.create(production=self.production, number=1, heading="Scene 1", text="LOREM. Hello.")
        for i in range(30):
            member = self.add_member(f"member{i}@example.com", "actor", "Person", f"Number{i:02d}", bio="Lorem ipsum.", photo=jpeg(600, 600))
            character = Character.objects.create(production=self.production, name=f"Character {i}", actor=member)
            scene.characters.add(character)
        self.assertEqual(self.queries(), small)
        self.assertLessEqual(small, 8)
