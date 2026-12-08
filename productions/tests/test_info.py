import io
from datetime import date

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image

from productions.models import Membership, Production

from .test_company import ADMINS, ALL_ROLES, NON_ADMINS, CompanyTestCase
from .test_program_entry import image_bytes, mpo_bytes, upload

INFO = {
    "tagline": "Small town, big questions.",
    "synopsis": "Life in Grover's Corners.\nThree acts.",
    "venue": "The Black Box",
    "opening_date": "2027-03-05",
    "closing_date": "2027-03-14",
    "ticket_url": "https://tickets.example.com/our-town",
}


class InfoTestCase(CompanyTestCase):
    def setUp(self):
        super().setUp()
        self.info_url = reverse("production-info", args=[self.pk])
        self.edit_url = reverse("production-info-edit", args=[self.pk])
        self.poster_url = reverse("production-poster", args=[self.pk])
        self.upload_url = reverse("production-poster-upload", args=[self.pk])
        self.remove_url = reverse("production-poster-remove", args=[self.pk])

    def save_info(self, role="director", **overrides):
        self.client.force_login(self.users[role])
        return self.client.post(self.edit_url, {**INFO, **overrides}, follow=True)

    def post_poster(self, role="director", data=None, name="poster.png"):
        self.client.force_login(self.users[role])
        return self.client.post(self.upload_url, {"poster": upload(data or image_bytes((800, 1200)), name)}, follow=True)


class InfoViewTests(InfoTestCase):
    def test_empty_state_for_members_and_admins(self):
        response = self.get("actor", "production-info")
        self.assertContains(response, "No production info yet.")
        self.assertContains(response, "A director or executive producer adds it.")
        self.assertNotContains(response, "Last updated")
        response = self.get("director", "production-info")
        self.assertContains(response, "No production info yet.")
        self.assertNotContains(response, "A director or executive producer adds it.")

    def test_every_member_sees_the_read_view_with_formatted_dates_and_ticket_link(self):
        self.save_info()
        for role in ALL_ROLES:
            with self.subTest(role=role):
                response = self.get(role, "production-info")
                self.assertContains(response, "Small town, big questions.")
                self.assertContains(response, "Life in Grover&#x27;s Corners.")
                self.assertContains(response, "The Black Box")
                self.assertContains(response, "Mar 5, 2027 to Mar 14, 2027")
                self.assertContains(response, 'href="https://tickets.example.com/our-town"')
                self.assertContains(response, "Last updated by director@example.com on")

    def test_dates_with_one_end_or_one_day(self):
        self.save_info(closing_date="")
        self.assertContains(self.get("actor", "production-info"), "Opens Mar 5, 2027")
        self.save_info(opening_date="", closing_date="2027-03-14")
        self.assertContains(self.get("actor", "production-info"), "Closes Mar 14, 2027")
        self.save_info(closing_date="2027-03-05")
        response = self.get("actor", "production-info")
        self.assertContains(response, "Mar 5, 2027<")
        self.assertNotContains(response, " to Mar 5")

    def test_only_admins_see_the_edit_action(self):
        for role in ALL_ROLES:
            with self.subTest(role=role):
                self.assertEqual(role in ADMINS, self.edit_url in self.get(role, "production-info").content.decode())

    def test_nonmember_gets_404(self):
        self.client.force_login(get_user_model().objects.create_user("outsider@example.com"))
        for url in (self.info_url, self.edit_url, self.poster_url):
            self.assertEqual(self.client.get(url).status_code, 404)
        for url in (self.edit_url, self.upload_url, self.remove_url):
            self.assertEqual(self.client.post(url, INFO).status_code, 404)

    def test_login_required(self):
        self.client.logout()
        for url in (self.info_url, self.edit_url, self.poster_url):
            self.assertEqual(self.client.get(url).status_code, 302)

    def test_query_count_is_bounded(self):
        self.save_info()
        self.post_poster()
        for role in ("actor", "director"):
            self.get(role, "production-info")
            with self.assertNumQueries(5):
                self.client.get(self.info_url)

    def test_overview_summarises_info_and_links_to_it(self):
        self.assertContains(self.get("actor", "production-detail"), "No production info yet.")
        self.save_info()
        self.post_poster()
        response = self.get("actor", "production-detail")
        self.assertContains(response, "Small town, big questions.")
        self.assertContains(response, self.info_url)
        self.assertContains(response, f"{self.poster_url}?v=")


class InfoEditTests(InfoTestCase):
    def test_admins_can_edit_and_it_records_who_and_when(self):
        for role in ADMINS:
            with self.subTest(role=role):
                response = self.save_info(role, tagline=f"By {role}")
                self.assertRedirects(response, self.info_url)
                self.assertContains(response, "Info saved.")
                self.production.refresh_from_db()
                self.assertEqual(self.production.tagline, f"By {role}")
                self.assertEqual(self.production.info_updated_by, self.users[role])
                self.assertIsNotNone(self.production.info_updated_at)
                self.assertEqual(self.production.opening_date, date(2027, 3, 5))
        self.assertEqual(self.production.title, "Our Town")

    def test_edit_form_is_prefilled(self):
        self.save_info()
        response = self.get("executive_producer", "production-info-edit")
        self.assertContains(response, 'value="Small town, big questions."')
        self.assertContains(response, 'value="2027-03-05"')

    def test_non_admins_cannot_open_or_submit_the_form(self):
        for role in NON_ADMINS:
            with self.subTest(role=role):
                self.client.force_login(self.users[role])
                self.assertEqual(self.client.get(self.edit_url).status_code, 404)
                self.assertEqual(self.client.post(self.edit_url, INFO).status_code, 404)
        self.production.refresh_from_db()
        self.assertEqual(self.production.tagline, "")
        self.assertIsNone(self.production.info_updated_by)

    def test_csrf_is_enforced(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users["director"])
        for url in (self.edit_url, self.upload_url, self.remove_url):
            self.assertEqual(client.post(url, INFO).status_code, 403)

    def test_all_fields_are_optional(self):
        response = self.save_info(**{key: "" for key in INFO})
        self.assertRedirects(response, self.info_url)

    def test_closing_before_opening_is_rejected(self):
        response = self.save_info(closing_date="2027-03-04")
        self.assertContains(response, "closing date can&#x27;t be before the opening date")
        self.production.refresh_from_db()
        self.assertEqual(self.production.tagline, "")

    def test_ticket_url_must_be_http_or_https(self):
        for bad in ["javascript:alert(1)", "ftp://example.com/x", "data:text/html,hi", "not a url"]:
            with self.subTest(url=bad):
                response = self.save_info(ticket_url=bad)
                self.assertTrue(response.context["form"].errors["ticket_url"])
        for good in ["http://example.com/t", "https://example.com/t?x=1"]:
            self.assertRedirects(self.save_info(ticket_url=good), self.info_url)

    def test_length_limits(self):
        for field, limit in [("tagline", 200), ("venue", 200), ("synopsis", 3000)]:
            with self.subTest(field=field):
                self.assertTrue(self.save_info(**{field: "x" * (limit + 1)}).context["form"].errors[field])
                self.assertRedirects(self.save_info(**{field: "x" * limit}), self.info_url)

    def test_markup_is_escaped_on_the_read_view(self):
        self.save_info(synopsis="<script>alert(1)</script>", tagline="<b>x</b>")
        response = self.get("actor", "production-info")
        self.assertNotContains(response, "<script>alert")
        self.assertNotContains(response, "<b>x</b>")

    def test_editing_info_keeps_the_poster(self):
        self.post_poster()
        self.save_info()
        self.production.refresh_from_db()
        self.assertTrue(self.production.has_poster)
        self.assertTrue(bytes(self.production.poster))


class PosterEndpointTests(InfoTestCase):
    def test_admins_can_upload_replace_and_remove(self):
        for role in ADMINS:
            with self.subTest(role=role):
                response = self.post_poster(role, image_bytes((800, 1200)))
                self.assertContains(response, "Poster saved.")
                self.production.refresh_from_db()
                self.assertTrue(self.production.has_poster)
                self.assertEqual(self.production.info_updated_by, self.users[role])
                self.assertContains(self.get(role, "production-info-edit"), "Remove poster")
                self.assertContains(self.client.post(self.remove_url, follow=True), "Poster removed.")
                self.production.refresh_from_db()
                self.assertFalse(self.production.has_poster)
                self.assertIsNone(self.production.poster)

    def test_replacing_changes_the_cache_busting_version(self):
        self.post_poster()
        first = self.production.__class__.objects.get(pk=self.pk).poster_updated_at
        Production.objects.filter(pk=self.pk).update(poster_updated_at=first.replace(year=first.year - 1))
        self.post_poster(data=image_bytes((400, 600), color=(0, 0, 200)))
        page = self.get("actor", "production-info").content.decode()
        version = Production.objects.get(pk=self.pk).poster_updated_at.strftime("%s")
        self.assertIn(f"{self.poster_url}?v={version}", page)

    def test_non_admins_cannot_upload_or_remove(self):
        self.post_poster()
        before = bytes(Production.objects.get(pk=self.pk).poster)
        for role in NON_ADMINS:
            with self.subTest(role=role):
                self.client.force_login(self.users[role])
                self.assertEqual(self.client.post(self.upload_url, {"poster": upload(image_bytes())}).status_code, 404)
                self.assertEqual(self.client.post(self.remove_url).status_code, 404)
        self.assertEqual(bytes(Production.objects.get(pk=self.pk).poster), before)

    def test_upload_and_remove_require_post(self):
        self.client.force_login(self.users["director"])
        self.assertEqual(self.client.get(self.upload_url).status_code, 405)
        self.assertEqual(self.client.get(self.remove_url).status_code, 405)

    def test_bad_uploads_are_rejected_without_changing_the_poster(self):
        self.post_poster()
        before = bytes(Production.objects.get(pk=self.pk).poster)
        self.client.force_login(self.users["director"])
        cases = [
            ({"poster": upload(b"not an image at all", "poster.txt")}, "could not be read as an image"),
            ({"poster": upload(image_bytes((100, 100), "BMP"), "poster.bmp")}, "That poster is not a JPEG, PNG, WebP or GIF. Export it as a JPEG or PNG and try again."),
            ({"poster": upload(image_bytes((400, 400), "PNG")[:200])}, "could not be read as an image"),
            ({}, "Choose a poster to upload."),
        ]
        for data, message in cases:
            with self.subTest(message=message):
                self.assertContains(self.client.post(self.upload_url, data, follow=True), message)
        self.assertEqual(bytes(Production.objects.get(pk=self.pk).poster), before)

    def test_phone_jpeg_with_a_second_picture_is_accepted(self):
        response = self.post_poster(data=mpo_bytes(Image.new("RGB", (800, 1200), (255, 0, 0))), name="poster.jpg")
        self.assertContains(response, "Poster saved.")
        poster = Image.open(io.BytesIO(bytes(Production.objects.get(pk=self.pk).poster)))
        self.assertEqual((poster.format, poster.size), ("JPEG", (800, 1200)))
        r, g, b = poster.getpixel((400, 600))
        self.assertTrue(r > 200 and g < 60, "the main red picture is saved, not the green second one")

    def test_refusal_is_at_the_top_of_the_edit_page_with_no_anchor_past_it(self):
        response = self.post_poster(data=image_bytes((100, 100), "TIFF"), name="poster.tiff")
        self.assertEqual(response.redirect_chain[-1][0], self.edit_url)
        page = response.content.decode()
        top = page[:page.index("<h2>Details</h2>")]
        self.assertIn('<p role="status">That poster is not a JPEG, PNG, WebP or GIF. Export it as a JPEG or PNG and try again.</p>', top)

    @override_settings(POSTER_MAX_BYTES=2000)
    def test_oversize_upload_is_rejected(self):
        response = self.post_poster(data=image_bytes((800, 800), "PNG", color=(1, 2, 3)) + b"\0" * 3000)
        self.assertContains(response, "larger than 0 MB")
        self.production.refresh_from_db()
        self.assertFalse(self.production.has_poster)

    def test_members_can_load_the_poster_privately(self):
        self.post_poster()
        for role in ALL_ROLES:
            with self.subTest(role=role):
                self.client.force_login(self.users[role])
                response = self.client.get(self.poster_url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Type"], "image/jpeg")
                self.assertIn("private", response["Cache-Control"])
                self.assertNotIn("public", response["Cache-Control"])
                self.assertEqual(Image.open(io.BytesIO(response.content)).format, "JPEG")

    def test_nonmembers_and_anonymous_cannot_load_the_poster(self):
        self.post_poster()
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        Membership.objects.create(production=other, user=self.users["actor"], role="director")
        outsider = get_user_model().objects.create_user("outsider@example.com")
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(self.poster_url).status_code, 404)
        self.client.force_login(self.users["crew"])
        self.assertEqual(self.client.get(reverse("production-poster", args=[other.pk])).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(self.poster_url).status_code, 302)

    def test_no_poster_is_404(self):
        self.assertEqual(self.get("actor", "production-poster").status_code, 404)

    def test_poster_bytes_are_never_loaded_by_other_pages(self):
        self.post_poster()
        self.save_info()
        names = ["production-detail", "production-info", "company", "script-upload", "cue-sheet", "production-info-edit"]
        for name in names:
            with self.subTest(page=name), CaptureQueriesContext(connection) as queries:
                self.assertEqual(self.get("director", name).status_code, 200)
            self.assertFalse([q["sql"] for q in queries if '."poster"' in q["sql"]])
        with CaptureQueriesContext(connection) as queries:
            self.client.get(reverse("production-list"))
        self.assertFalse([q["sql"] for q in queries if '."poster"' in q["sql"]])
