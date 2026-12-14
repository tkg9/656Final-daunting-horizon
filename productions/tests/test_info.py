import io
import re
from datetime import date

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image

from productions.forms import ProductionInfoForm
from productions.models import Membership, Production

from .test_company import ADMINS, ALL_ROLES, NON_ADMINS, CompanyTestCase
from .test_program_entry import image_bytes, mpo_bytes, upload
from .test_workspace import nav_links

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


NOTE = "We open in winter.\n\nThe set is bare on purpose.\n\nTrust the text."


class DirectorNoteTestCase(InfoTestCase):
    def setUp(self):
        super().setUp()
        self.note_url = reverse("production-director-note", args=[self.pk])

    def save_note(self, note=NOTE, role="director"):
        self.client.force_login(self.users[role])
        return self.client.post(self.note_url, {"director_note": note}, follow=True)

    def note(self):
        return Production.objects.only("director_note").get(pk=self.pk).director_note


class DirectorNoteEditTests(DirectorNoteTestCase):
    def test_director_opens_the_form_and_saves_a_note(self):
        response = self.get("director", "production-director-note")
        self.assertContains(response, "Director&#x27;s note")
        self.assertContains(response, "Save director's note")
        self.assertContains(response, 'rows="12"')
        self.assertContains(response, "Up to 3,000 characters.")
        response = self.save_note()
        self.assertRedirects(response, self.info_url)
        self.assertContains(response, "Director&#x27;s note saved.")
        self.assertEqual(self.note(), NOTE)

    def test_the_info_nav_item_stays_current(self):
        links = nav_links(self.get("director", "production-director-note"))
        self.assertEqual([(href, mark) for href, _, mark in links if mark], [(self.info_url, "true")])

    def test_form_is_prefilled(self):
        self.save_note()
        self.assertContains(self.get("director", "production-director-note"), "We open in winter.\n\nThe set is bare on purpose.")

    def test_whitespace_and_blank_line_runs_are_cleaned(self):
        self.save_note("  We   open\tin winter.  \r\n\r\n\r\n \r\n  The set\u0007 is bare.\r\n\r\n")
        self.assertEqual(self.note(), "We open in winter.\n\nThe set is bare.")

    def test_a_note_over_the_limit_is_rejected_and_nothing_is_saved(self):
        self.save_note()
        response = self.save_note("x" * 3001)
        self.assertContains(response, "Keep the director&#x27;s note to 3,000 characters or fewer.")
        self.assertEqual(self.note(), NOTE)

    def test_the_limit_counts_the_cleaned_text(self):
        self.save_note("x" * 3000)
        self.assertEqual(self.note(), "x" * 3000)
        padded = "  " + "x" * 1000 + "\r\n" * 5 + "x" * 1998 + "  "
        self.assertRedirects(self.save_note(padded), self.info_url)
        self.assertEqual(len(self.note()), 3000)

    def test_an_empty_note_is_allowed(self):
        self.save_note()
        self.assertRedirects(self.save_note("  \r\n\r\n "), self.info_url)
        self.assertEqual(self.note(), "")

    def test_only_directors_can_open_or_submit_the_form(self):
        self.save_note()
        outsider = get_user_model().objects.create_user("outsider@example.com")
        for role in ["executive_producer", *NON_ADMINS, "outsider"]:
            with self.subTest(role=role):
                self.client.force_login(outsider if role == "outsider" else self.users[role])
                self.assertEqual(self.client.get(self.note_url).status_code, 404)
                self.assertEqual(self.client.post(self.note_url, {"director_note": "Changed."}).status_code, 404)
        self.assertEqual(self.note(), NOTE)

    def test_login_required(self):
        self.client.logout()
        login = reverse("login")
        response = self.client.get(self.note_url)
        self.assertRedirects(response, f"{login}?next={self.note_url}", fetch_redirect_response=False)
        response = self.client.post(self.note_url, {"director_note": "Changed."})
        self.assertRedirects(response, f"{login}?next={self.note_url}", fetch_redirect_response=False)
        self.assertEqual(self.note(), "")

    def test_csrf_is_enforced(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users["director"])
        self.assertEqual(client.post(self.note_url, {"director_note": "Changed."}).status_code, 403)
        self.assertEqual(self.note(), "")

    def test_saving_the_note_changes_no_other_field_and_keeps_the_poster(self):
        self.save_info()
        self.post_poster()
        before = Production.objects.get(pk=self.pk)
        self.save_note()
        after = Production.objects.get(pk=self.pk)
        self.assertEqual(after.director_note, NOTE)
        for field in ["title", *INFO, "info_updated_at", "info_updated_by", "poster_updated_at"]:
            with self.subTest(field=field):
                self.assertEqual(getattr(after, field), getattr(before, field))
        self.assertEqual(bytes(after.poster), bytes(before.poster))

    def test_the_note_write_sets_only_its_column(self):
        self.client.force_login(self.users["director"])
        with CaptureQueriesContext(connection) as queries:
            self.client.post(self.note_url, {"director_note": NOTE})
        updates = [q["sql"] for q in queries if q["sql"].startswith('UPDATE "productions_production"')]
        self.assertEqual(len(updates), 1)
        self.assertEqual(re.findall(r'"(\w+)" = ', updates[0].split(" WHERE ")[0]), ["director_note"])

    def test_saving_the_note_does_not_load_the_poster(self):
        self.post_poster()
        self.client.force_login(self.users["director"])
        for request in (lambda: self.client.get(self.note_url), lambda: self.client.post(self.note_url, {"director_note": NOTE})):
            with CaptureQueriesContext(connection) as queries:
                self.assertIn(request().status_code, (200, 302))
            self.assertFalse([q["sql"] for q in queries if '."poster"' in q["sql"]])

    def test_the_info_form_does_not_change_the_note(self):
        self.save_note()
        self.save_info("executive_producer", director_note="Changed by the info form.")
        self.assertEqual(self.note(), NOTE)
        self.assertNotIn("director_note", ProductionInfoForm.Meta.fields)


class DirectorNoteInfoPageTests(DirectorNoteTestCase):
    def test_every_member_sees_the_note_with_its_paragraphs_after_the_synopsis(self):
        self.save_info()
        self.save_note()
        for role in ALL_ROLES:
            with self.subTest(role=role):
                page = self.get(role, "production-info").content.decode()
                self.assertIn("<h2>Director's note</h2>", page)
                self.assertIn("<p>We open in winter.</p>\n\n<p>The set is bare on purpose.</p>\n\n<p>Trust the text.</p>", page)
                self.assertLess(page.index("<h2>Synopsis</h2>"), page.index("<h2>Director's note</h2>"))

    def test_markup_in_the_note_is_escaped(self):
        self.save_note("<script>alert(1)</script>\n\n<b>bold</b>")
        response = self.get("actor", "production-info")
        self.assertNotContains(response, "<script>alert")
        self.assertNotContains(response, "<b>bold</b>")
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")

    def test_an_empty_note_removes_the_section(self):
        self.save_info()
        self.save_note()
        self.save_note("")
        self.assertNotContains(self.get("actor", "production-info"), "Director's note")

    def test_only_directors_see_the_action_and_its_label_follows_the_note(self):
        for role in ALL_ROLES:
            with self.subTest(role=role):
                page = self.get(role, "production-info").content.decode()
                self.assertEqual(role == "director", self.note_url in page)
                self.assertEqual(role == "director", "Write director's note</a>" in page)
                self.assertNotIn("Edit director's note", page)
        self.save_note()
        for role in ALL_ROLES:
            with self.subTest(role=role):
                page = self.get(role, "production-info").content.decode()
                self.assertEqual(role == "director", self.note_url in page)
                self.assertEqual(role == "director", "Edit director's note</a>" in page)
                self.assertNotIn("Write director's note", page)

    def test_a_production_with_only_a_note_shows_it_and_not_the_empty_line(self):
        self.save_note()
        response = self.get("actor", "production-info")
        self.assertContains(response, "<h2>Director's note</h2>")
        self.assertNotContains(response, "No production info yet.")
        self.assertNotContains(self.get("actor", "production-detail"), "No production info yet.")

    def test_the_note_adds_no_query_to_the_info_page(self):
        self.save_info()
        self.post_poster()

        def counts():
            found = {}
            for role in ("actor", "director"):
                self.get(role, "production-info")
                with CaptureQueriesContext(connection) as queries:
                    self.client.get(self.info_url)
                found[role] = len(queries)
            return found

        without_note = counts()
        self.save_note()
        self.assertEqual(counts(), without_note)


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
