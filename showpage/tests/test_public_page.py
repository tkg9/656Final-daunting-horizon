import io
import re
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.db import IntegrityError, connection
from django.test import Client, SimpleTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image

from productions.models import ActorNote, Membership, ProgramEntry, Production
from productions.tests.test_company import ADMINS, ALL_ROLES, NON_ADMINS
from productions.tests.test_info import InfoTestCase
from productions.tests.test_program_entry import image_bytes
from productions.tests.test_workspace import add_scenes
from showpage.models import PublicPage, new_slug
from showpage.views import PUBLIC_FIELDS

SLUG = re.compile(r"^our-town-[a-z0-9]{6}$")


class PublicPageTestCase(InfoTestCase):
    def setUp(self):
        super().setUp()
        self.switch_url = reverse("public-page-switch", args=[self.pk])
        self.visitor = Client()

    def switch(self, is_on, role="director", pk=None):
        self.client.force_login(self.users[role])
        url = reverse("public-page-switch", args=[pk or self.pk])
        return self.client.post(url, {"is_on": "1" if is_on else "0"}, follow=True)

    def turn_on(self, pk=None):
        self.switch(True, pk=pk)
        return PublicPage.objects.get(production_id=pk or self.pk)

    def public_url(self, page):
        return reverse("public-page", args=[page.slug])

    def public_poster(self, page):
        return reverse("public-poster", args=[page.slug])


class SwitchTests(PublicPageTestCase):
    def test_off_for_every_production_until_turned_on(self):
        self.assertFalse(PublicPage.objects.exists())
        response = self.get("director", "production-info-edit")
        self.assertContains(response, '<h2 id="public-page">Public page</h2>')
        self.assertContains(response, '<span class="tape">Off</span>')
        self.assertContains(response, "Turn on public page")
        self.assertNotContains(response, "/shows/")
        self.assertFalse(PublicPage.objects.exists(), "opening Edit info makes no public page")

    def test_admins_turn_the_page_on_and_off(self):
        for role in ADMINS:
            with self.subTest(role=role):
                response = self.switch(True, role)
                self.assertRedirects(response, self.edit_url)
                self.assertContains(response, "Public page is on.")
                page = PublicPage.objects.get(production=self.production)
                self.assertTrue(page.is_on)
                self.assertContains(response, '<span class="tape go">On</span>')
                self.assertContains(response, f'href="http://testserver{self.public_url(page)}"')
                self.assertContains(response, "Turn off public page")
                response = self.switch(False, role)
                self.assertRedirects(response, self.edit_url)
                self.assertContains(response, "Public page is off.")
                self.assertFalse(PublicPage.objects.get(production=self.production).is_on)
                self.assertContains(response, "Turning it back on brings back the same link.")
                self.assertNotContains(response, self.public_url(page))

    def test_the_button_posts_with_csrf_to_the_switch(self):
        page = self.get("director", "production-info-edit").content.decode()
        form = page.split('<h2 id="public-page">', 1)[1]
        self.assertIn(f'<form method="post" action="{self.switch_url}"', form)
        self.assertIn('name="csrfmiddlewaretoken"', form)
        self.assertIn('name="is_on" value="1"', form)

    def test_non_admins_get_404_and_nothing_changes(self):
        for role in NON_ADMINS:
            with self.subTest(role=role):
                self.assertEqual(self.switch(True, role).status_code, 404)
        self.assertFalse(PublicPage.objects.exists())
        self.turn_on()
        for role in NON_ADMINS:
            with self.subTest(role=role):
                self.assertEqual(self.switch(False, role).status_code, 404)
        self.assertTrue(PublicPage.objects.get().is_on)

    def test_permission_is_checked_before_the_method(self):
        for role in NON_ADMINS:
            with self.subTest(role=role):
                self.client.force_login(self.users[role])
                self.assertEqual(self.client.get(self.switch_url).status_code, 404)

    def test_nonmember_gets_404_and_anonymous_goes_to_sign_in(self):
        self.client.force_login(get_user_model().objects.create_user("outsider@example.com"))
        self.assertEqual(self.client.post(self.switch_url, {"is_on": "1"}).status_code, 404)
        self.assertEqual(self.visitor.post(self.switch_url, {"is_on": "1"}).status_code, 302)
        self.assertFalse(PublicPage.objects.exists())

    def test_admin_of_another_production_cannot_switch_this_one(self):
        other = Production.objects.create(title="Other", created_by=self.users["crew"])
        Membership.objects.create(production=other, user=self.users["crew"], role="director")
        self.assertEqual(self.switch(True, "crew").status_code, 404)
        self.assertFalse(PublicPage.objects.exists())

    def test_switch_needs_post_and_csrf(self):
        self.client.force_login(self.users["director"])
        self.assertEqual(self.client.get(self.switch_url).status_code, 405)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users["director"])
        self.assertEqual(client.post(self.switch_url, {"is_on": "1"}).status_code, 403)
        self.assertFalse(PublicPage.objects.exists())

    def test_turning_off_a_page_that_was_never_on_makes_no_page(self):
        self.switch(False)
        self.assertFalse(PublicPage.objects.exists())

    def test_edit_info_shows_only_this_productions_page(self):
        other = Production.objects.create(title="Hamlet", created_by=self.users["director"])
        Membership.objects.create(production=other, user=self.users["director"], role="director")
        page = self.turn_on(other.pk)
        response = self.get("director", "production-info-edit")
        self.assertNotContains(response, page.slug)
        self.assertNotContains(response, '<span class="tape go">On</span>')
        self.assertContains(response, '<span class="tape">Off</span>')
        self.assertContains(response, "Turn on public page")

    def test_a_slug_another_page_has_is_drawn_again(self):
        other = Production.objects.create(title="Our Town", created_by=self.users["crew"])
        PublicPage.objects.create(production=other, slug="our-town-aaaaaa")
        with mock.patch("showpage.views.new_slug", side_effect=["our-town-aaaaaa", "our-town-bbbbbb"]):
            response = self.switch(True)
        self.assertRedirects(response, self.edit_url)
        self.assertEqual(PublicPage.objects.get(production=self.production).slug, "our-town-bbbbbb")

    def test_edit_info_query_count_is_bounded(self):
        self.turn_on()
        self.get("director", "production-info-edit")
        with self.assertNumQueries(5):
            self.client.get(self.edit_url)


class SlugTests(PublicPageTestCase):
    def test_slug_is_the_title_with_a_short_random_ending(self):
        page = self.turn_on()
        self.assertRegex(page.slug, SLUG)
        self.assertEqual(self.public_url(page), f"/shows/{page.slug}/")

    def test_slug_never_changes(self):
        slug = self.turn_on().slug
        Production.objects.filter(pk=self.pk).update(title="A New Title")
        self.switch(False)
        self.switch(True)
        self.switch(True)
        self.assertEqual(PublicPage.objects.get().slug, slug)
        response = self.visitor.get(f"/shows/{slug}/")
        self.assertContains(response, "A New Title")

    def test_two_pages_cannot_share_a_slug(self):
        page = self.turn_on()
        other = Production.objects.create(title="Hamlet", created_by=self.users["crew"])
        with self.assertRaises(IntegrityError):
            PublicPage.objects.create(production=other, slug=page.slug)

    def test_same_title_gets_different_slugs(self):
        other = Production.objects.create(title="Our Town", created_by=self.users["director"])
        Membership.objects.create(production=other, user=self.users["director"], role="director")
        self.assertNotEqual(self.turn_on().slug, self.turn_on(other.pk).slug)


class NewSlugTests(SimpleTestCase):
    def test_long_titles_are_cut(self):
        slug = new_slug("A very long title " * 20)
        self.assertLessEqual(len(slug), 47)
        self.assertRegex(slug, r"^[a-z0-9-]+-[a-z0-9]{6}$")
        self.assertNotIn("--", slug)

    def test_titles_that_make_no_slug_fall_back_to_a_word(self):
        for title in ("!!!", "", "東京物語"):
            with self.subTest(title=title):
                self.assertRegex(new_slug(title), r"^show-[a-z0-9]{6}$")

    def test_accents_are_kept_as_plain_letters(self):
        self.assertRegex(new_slug("Ödipus Rex"), r"^odipus-rex-[a-z0-9]{6}$")


class PublicPageViewTests(PublicPageTestCase):
    def setUp(self):
        super().setUp()
        self.save_info()
        self.post_poster()
        self.page = self.turn_on()
        self.url = self.public_url(self.page)

    def test_visitor_with_no_account_sees_the_show(self):
        sessions = Session.objects.count()
        response = self.visitor.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "base.html")
        for text in ("Our Town", "Small town, big questions.", "The Black Box", "Mar 5, 2027 to Mar 14, 2027",
                     "Life in Grover&#x27;s Corners.", 'href="https://tickets.example.com/our-town"'):
            self.assertContains(response, text)
        self.assertContains(response, f'src="{self.public_poster(self.page)}?v=')
        self.assertContains(response, "Log in")
        self.assertFalse(response.cookies, "no session or CSRF cookie is set for a visitor")
        self.assertEqual(Session.objects.count(), sessions)

    def test_no_popup_and_no_script(self):
        html = self.visitor.get(self.url).content.decode().lower()
        for marker in ("<script", "<dialog", "<iframe", "javascript:", "modal"):
            self.assertNotIn(marker, html)
        self.assertIsNone(re.search(r"\son[a-z]+\s*=", html))

    def test_dates_are_formatted_like_the_info_page(self):
        self.save_info(closing_date="")
        self.assertContains(self.visitor.get(self.url), "Opens Mar 5, 2027")
        self.save_info(opening_date="", closing_date="2027-03-14")
        self.assertContains(self.visitor.get(self.url), "Closes Mar 14, 2027")
        self.save_info(closing_date="2027-03-05")
        response = self.visitor.get(self.url)
        self.assertContains(response, "Mar 5, 2027<")
        self.assertNotContains(response, " to Mar 5")

    def test_nothing_else_from_the_production_is_shown(self):
        add_scenes(self.production, "SCENE 1. Secret heading.\nEMILY: A secret line only the company reads.")
        entry = ProgramEntry.objects.create(membership=self.member("actor"), bio="A private bio for the program.")
        entry.set_photo(image_bytes((600, 600)))
        ActorNote.objects.create(actor=self.member("actor"), author=self.users["director"], text="A private note.")
        self.client.force_login(self.users["director"])
        for client, viewer in ((self.visitor, None), (self.client, self.users["director"])):
            with self.subTest(viewer=viewer):
                html = client.get(self.url).content.decode()
                for text in ("Secret heading", "secret line", "private bio", "private note", "program-entry", "Last updated"):
                    self.assertNotIn(text, html)
                for user in self.users.values():
                    if user != viewer:
                        self.assertNotIn(user.username, html)
                self.assertNotIn("Production sections", html)
                self.assertNotIn(f"/productions/{self.pk}/", html)

    def test_only_the_public_fields_are_read_with_full_or_empty_info(self):
        for state in ("full", "empty"):
            if state == "empty":
                self.client.post(self.remove_url)
                self.save_info(**{key: "" for key in ("tagline", "synopsis", "venue", "opening_date", "closing_date", "ticket_url")})
            with self.subTest(info=state), CaptureQueriesContext(connection) as queries:
                production = self.visitor.get(self.url).context["production"]
                self.assertEqual(len(queries), 1, "a deferred column was read")
                loaded = {f.attname for f in Production._meta.concrete_fields} - production.get_deferred_fields()
                self.assertEqual(loaded, {"id", *PUBLIC_FIELDS})

    def test_typed_text_is_escaped_everywhere(self):
        attack = '"><script>alert(1)</script>'
        self.save_info(tagline=attack, venue=attack, synopsis=attack, ticket_url='https://example.com/t?a="x"')
        Production.objects.filter(pk=self.pk).update(title=attack)
        html = self.visitor.get(self.url).content.decode()
        self.assertNotIn("<script", html)
        self.assertIn('<meta name="description" content="&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;">', html)
        self.assertIn('<meta property="og:title" content="&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;">', html)
        self.assertIn("<title>&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;</title>", html)
        self.assertIn('<a href="https://example.com/t?a=&quot;x&quot;" rel="noopener noreferrer nofollow">https://example.com/t?a=&quot;x&quot;</a>', html)

    def test_ticket_link_opens_without_referrer_or_follow(self):
        self.assertContains(
            self.visitor.get(self.url),
            '<a href="https://tickets.example.com/our-town" rel="noopener noreferrer nofollow">',
        )

    def test_link_preview_tags(self):
        html = self.visitor.get(self.url).content.decode()
        self.assertIn("<title>Our Town</title>", html)
        self.assertIn('<meta name="description" content="Small town, big questions.">', html)
        self.assertIn('<meta property="og:title" content="Our Town">', html)
        self.assertIn('<meta property="og:description" content="Small town, big questions.">', html)
        self.assertIn(f'<meta property="og:url" content="http://testserver{self.url}">', html)
        self.assertRegex(html, rf'<meta property="og:image" content="http://testserver{self.public_poster(self.page)}\?v=\d+">')
        self.assertIn('name="viewport"', html)

    def test_description_falls_back_to_the_start_of_the_synopsis_then_a_line(self):
        self.save_info(tagline="", synopsis="Word " * 100)
        html = self.visitor.get(self.url).content.decode()
        description = re.search(r'<meta name="description" content="([^"]*)">', html)[1]
        self.assertTrue(description.startswith("Word Word"))
        self.assertLessEqual(len(description), 160)
        self.save_info(tagline="", synopsis="")
        self.assertContains(self.visitor.get(self.url), '<meta name="description" content="Dates, venue and tickets for Our Town.">')

    def test_preview_image_without_a_poster_is_the_brand_icon(self):
        self.client.post(self.remove_url)
        html = self.visitor.get(self.url).content.decode()
        self.assertRegex(html, r'<meta property="og:image" content="http://testserver/static/brand/logo/icon-512\.png">')
        self.assertNotIn("<img class=\"info-poster\"", html)

    def test_empty_info_shows_a_short_line(self):
        self.client.post(self.remove_url)
        self.save_info(**{key: "" for key in ("tagline", "synopsis", "venue", "opening_date", "closing_date", "ticket_url")})
        self.assertContains(self.visitor.get(self.url), "More about this show soon.")

    def test_a_show_with_only_a_poster_shows_the_poster(self):
        self.save_info(**{key: "" for key in ("tagline", "synopsis", "venue", "opening_date", "closing_date", "ticket_url")})
        response = self.visitor.get(self.url)
        self.assertContains(response, f'<img class="info-poster" src="{self.public_poster(self.page)}?v=')
        self.assertNotContains(response, "More about this show soon.")

    def test_the_production_id_is_never_in_the_page(self):
        other = Production.objects.create(pk=48213, title="Hamlet", tagline="Something is rotten.", created_by=self.users["crew"])
        other.set_poster(image_bytes((400, 600), "JPEG"), self.users["crew"])
        page = PublicPage.objects.create(production=other, slug="hamlet-abc123", is_on=True)
        html = self.visitor.get(self.public_url(page)).content.decode()
        self.assertIn(self.public_poster(page), html)
        self.assertNotIn("48213", html)

    def test_head_answers_and_post_is_refused(self):
        for url in (self.url, self.public_poster(self.page)):
            with self.subTest(url=url):
                self.assertEqual(self.visitor.head(url).status_code, 200)
                self.assertEqual(self.visitor.post(url).status_code, 405)

    def test_signed_in_member_sees_no_workspace_nav(self):
        self.client.force_login(self.users["director"])
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Production sections")
        self.assertNotContains(response, "workspace_nav.js")

    def test_query_count_is_fixed_and_poster_bytes_are_not_loaded(self):
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.visitor.get(self.url).status_code, 200)
        self.assertEqual(len(queries), 1)
        self.assertFalse([q["sql"] for q in queries if '."poster"' in q["sql"]])
        self.client.force_login(self.users["director"])
        self.client.get(self.url)
        with CaptureQueriesContext(connection) as queries:
            self.client.get(self.url)
        self.assertEqual(len(queries), 3)
        self.assertFalse([q["sql"] for q in queries if '."poster"' in q["sql"]])


class PublicPosterTests(PublicPageTestCase):
    def setUp(self):
        super().setUp()
        self.post_poster()
        self.page = self.turn_on()

    def test_visitor_loads_the_poster_with_short_public_caching(self):
        response = self.visitor.get(self.public_poster(self.page))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertEqual(response["Cache-Control"], "public, max-age=300")
        self.assertEqual(response.content, bytes(Production.objects.get(pk=self.pk).poster))
        self.assertEqual(Image.open(io.BytesIO(response.content)).format, "JPEG")

    def test_no_poster_is_404(self):
        self.client.post(self.remove_url)
        self.assertEqual(self.visitor.get(self.public_poster(self.page)).status_code, 404)
        self.assertEqual(self.visitor.get(self.public_url(self.page)).status_code, 200)


class OffAndIsolationTests(PublicPageTestCase):
    def setUp(self):
        super().setUp()
        self.post_poster()
        self.page = self.turn_on()

    def test_off_means_404_for_everyone_and_on_again_restores_the_address(self):
        self.switch(False)
        for role in (None, "director", "actor"):
            client = self.visitor
            if role:
                client = Client()
                client.force_login(self.users[role])
            with self.subTest(role=role):
                self.assertEqual(client.get(self.public_url(self.page)).status_code, 404)
                self.assertEqual(client.get(self.public_poster(self.page)).status_code, 404)
        self.switch(True)
        self.assertEqual(self.visitor.get(self.public_url(self.page)).status_code, 200)
        self.assertEqual(self.visitor.get(self.public_poster(self.page)).status_code, 200)

    def test_slug_with_its_letter_case_swapped_is_404(self):
        swapped = self.page.slug.swapcase()
        self.assertNotEqual(swapped, self.page.slug)
        for path in (f"/shows/{swapped}/", f"/shows/{swapped}/poster/"):
            with self.subTest(path=path):
                self.assertEqual(self.visitor.get(path).status_code, 404)
                self.assertEqual(self.visitor.get(path.replace(swapped, self.page.slug)).status_code, 200)

    def test_wrong_slug_is_404(self):
        for slug in ("our-town", self.page.slug + "x", "our-town-zzzzzz"):
            with self.subTest(slug=slug):
                self.assertEqual(self.visitor.get(f"/shows/{slug}/").status_code, 404)
                self.assertEqual(self.visitor.get(f"/shows/{slug}/poster/").status_code, 404)

    def test_each_slug_shows_only_its_own_production(self):
        other = Production.objects.create(title="Hamlet", tagline="Something is rotten.", created_by=self.users["crew"])
        Membership.objects.create(production=other, user=self.users["crew"], role="director")
        other.set_poster(image_bytes((400, 600), "JPEG", color=(0, 0, 200)), self.users["crew"])
        other_page = PublicPage.objects.create(production=other, slug="hamlet-abc123", is_on=True)
        response = self.visitor.get(self.public_url(other_page))
        self.assertContains(response, "Hamlet")
        self.assertContains(response, "Something is rotten.")
        self.assertNotContains(response, "Our Town")
        self.assertEqual(self.visitor.get(self.public_poster(other_page)).content, bytes(Production.objects.get(pk=other.pk).poster))
        self.assertNotEqual(self.visitor.get(self.public_poster(self.page)).content, bytes(Production.objects.get(pk=other.pk).poster))
        self.switch(False)
        self.assertEqual(self.visitor.get(self.public_url(other_page)).status_code, 200)

    def test_a_production_never_turned_on_has_no_public_address(self):
        other = Production.objects.create(title="Hamlet", created_by=self.users["crew"])
        self.assertFalse(PublicPage.objects.filter(production=other).exists())
        self.assertEqual(self.visitor.get(f"/shows/hamlet-{other.pk}/").status_code, 404)

    def test_deleting_the_production_deletes_its_page(self):
        Production.objects.filter(pk=self.pk).delete()
        self.assertFalse(PublicPage.objects.exists())
        self.assertEqual(self.visitor.get(self.public_url(self.page)).status_code, 404)


class InfoPageLinkTests(PublicPageTestCase):
    def test_every_member_sees_the_link_only_while_the_page_is_on(self):
        for role in ALL_ROLES:
            self.assertNotContains(self.get(role, "production-info"), "Public page:")
        page = self.turn_on()
        link = f'<p>Public page: <a href="http://testserver{self.public_url(page)}">http://testserver{self.public_url(page)}</a></p>'
        for role in ALL_ROLES:
            with self.subTest(role=role):
                self.assertContains(self.get(role, "production-info"), link, html=True)
        self.switch(False)
        for role in ALL_ROLES:
            self.assertNotContains(self.get(role, "production-info"), "Public page:")

    def test_another_productions_page_is_not_linked(self):
        other = Production.objects.create(title="Hamlet", created_by=self.users["crew"])
        PublicPage.objects.create(production=other, slug="hamlet-abc123", is_on=True)
        self.assertNotContains(self.get("actor", "production-info"), "hamlet-abc123")
