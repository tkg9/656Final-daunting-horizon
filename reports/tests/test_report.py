import re
from datetime import datetime, timezone as dt_timezone
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from brand.tests.test_brand import split_print_blocks
from productions.models import Attendance, Membership, Production, Rehearsal
from productions.tests.test_cast import ALL_ROLES, SCRIPT, speak
from productions.tests.test_workspace import WorkspaceTestCase, add_scenes, nav_links
from reports.models import RehearsalReport

READERS = ["director", "executive_producer", "stage_manager"]
WRITERS = ["director", "stage_manager"]
EMPTY = {name: "" for name in RehearsalReport.PARTS}


class ReportTestCase(WorkspaceTestCase):
    """Scenes 1 to 3; ANNA (scene 1) is cast to the actor. The rehearsal works scenes 1 and 2 and calls the actor and ben@."""

    ROLES = ALL_ROLES

    def setUp(self):
        super().setUp()
        add_scenes(self.production, SCRIPT)
        characters = speak(self.production, {"ANNA": [1], "BEN": [1, 2], "CARA": [3]})
        characters["ANNA"].actor = self.users["actor"].memberships.get()
        characters["ANNA"].save()
        self.ben = get_user_model().objects.create_user("ben@example.com")
        Membership.objects.create(production=self.production, user=self.ben, role="actor")
        self.rehearsal = self.make_rehearsal(self.production, "Act 1 blocking")
        self.rehearsal.scenes.set(self.production.scenes.filter(number__in=[1, 2]))
        self.records = {
            user.username: Attendance.objects.create(rehearsal=self.rehearsal, actor=user)
            for user in [self.users["actor"], self.ben]
        }
        self.url = self.report_url(self.pk, self.rehearsal.pk)
        self.edit_url = self.report_url(self.pk, self.rehearsal.pk, edit=True)

    def make_rehearsal(self, production, title):
        return Rehearsal.objects.create(
            production=production, title=title, starts_at=datetime(2026, 12, 3, 18, 30, tzinfo=dt_timezone.utc),
            created_by=self.users["director"])

    def report_url(self, pk, rehearsal_pk, edit=False):
        return reverse("rehearsal-report-edit" if edit else "rehearsal-report", args=[pk, rehearsal_pk])

    def as_role(self, role):
        self.client.force_login(self.users[role])

    def save(self, role="stage_manager", **parts):
        self.as_role(role)
        return self.client.post(self.edit_url, {**EMPTY, **parts})

    def main(self, response):
        return response.content.decode().split('class="workspace-main"', 1)[1]


class AttendanceLinkTests(ReportTestCase):
    def test_directors_and_stage_managers_open_the_report_from_attendance(self):
        for role in WRITERS:
            with self.subTest(role=role):
                response = self.get(role, "rehearsal-attendance", self.rehearsal.pk)
                self.assertContains(response, f'<a class="action" href="{self.url}">', html=False)
                self.assertContains(response, "Rehearsal report")


class WriteTests(ReportTestCase):
    def test_writers_write_then_edit_the_one_report_for_a_rehearsal(self):
        for role in WRITERS:
            with self.subTest(role=role):
                response = self.save(role, worked=f"Blocked scene 1 ({role}).")
                self.assertRedirects(response, self.url)
                self.assertEqual(RehearsalReport.objects.get().worked, f"Blocked scene 1 ({role}).")
                self.assertEqual(RehearsalReport.objects.get().updated_by, self.users[role])
        self.assertEqual(RehearsalReport.objects.count(), 1)

    def test_a_rehearsal_cannot_have_two_reports(self):
        RehearsalReport.objects.create(rehearsal=self.rehearsal)
        with self.assertRaises(IntegrityError), transaction.atomic():
            RehearsalReport.objects.create(rehearsal=self.rehearsal)

    def report_form(self, response):
        return re.search(r'<form method="post" class="info-form">.*?</form>', response.content.decode(), re.S).group()

    def test_the_csrf_token_is_inside_the_report_form(self):
        self.as_role("stage_manager")
        self.assertIn('name="csrfmiddlewaretoken"', self.report_form(self.client.get(self.edit_url)))

    def test_an_invalid_save_shows_the_error_summary(self):
        response = self.save(worked="x" * 2001)
        self.assertContains(response, '<div role="alert" class="error-summary">')
        self.assertContains(response, "Fix the 1 problem below.")
        self.assertContains(response, '<a href="#id_worked">What was worked</a>: Keep this part to 2000 characters or fewer.')
        self.assertFalse(RehearsalReport.objects.exists())

    def test_only_the_report_parts_can_be_posted(self):
        other = self.make_rehearsal(self.production, "Other call")
        self.save("director", worked="First.")
        first = RehearsalReport.objects.get()
        before = first.updated_at
        self.save("stage_manager", worked="Second.", id=first.pk + 100, rehearsal=other.pk,
                  updated_by=self.users["director"].pk, updated_at="2000-01-01T00:00")
        report = RehearsalReport.objects.get()
        self.assertEqual(report.pk, first.pk)
        self.assertEqual(report.rehearsal, self.rehearsal)
        self.assertEqual(report.updated_by, self.users["stage_manager"])
        self.assertGreaterEqual(report.updated_at, before)
        self.assertEqual(report.worked, "Second.")
        self.assertFalse(RehearsalReport.objects.filter(rehearsal=other).exists())

    def test_the_form_says_write_then_edit(self):
        self.as_role("stage_manager")
        self.assertContains(self.client.get(self.edit_url), "Write report")
        self.save(general_notes="Fine.")
        response = self.client.get(self.edit_url)
        self.assertContains(response, "Edit report")
        self.assertContains(response, "Fine.")

    def test_every_part_is_optional(self):
        response = self.save()
        self.assertRedirects(response, self.url)
        report = RehearsalReport.objects.get()
        self.assertEqual([getattr(report, name) for name in RehearsalReport.PARTS], [""] * 6)
        self.assertContains(self.client.get(self.url), "Nothing was written in this report.")

    def test_paragraphs_are_kept_and_cleaned(self):
        self.save(worked="  Scene 1 \t blocked.\r\n\r\n\r\n\r\nScene 2   run twice.  \n", props_notes="\n\nLantern\nRope\n")
        report = RehearsalReport.objects.get()
        self.assertEqual(report.worked, "Scene 1 blocked.\n\nScene 2 run twice.")
        self.assertEqual(report.props_notes, "Lantern\nRope")
        main = self.main(self.client.get(self.url))
        self.assertIn("<p>Scene 1 blocked.</p>\n\n<p>Scene 2 run twice.</p>", main)
        self.assertIn("<p>Lantern<br>Rope</p>", main)

    def test_limits_apply_to_the_cleaned_text(self):
        limits = {"worked": 2000, **{name: 1000 for name in RehearsalReport.PARTS[1:]}}
        for name, limit in limits.items():
            with self.subTest(part=name):
                padded = "  " + "x" * limit + "  \n\n\n"
                self.assertRedirects(self.save(**{name: padded}), self.url)
                self.assertEqual(len(getattr(RehearsalReport.objects.get(), name)), limit)
                response = self.save(**{name: "x" * (limit + 1)})
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, f"Keep this part to {limit} characters or fewer.")
                self.assertEqual(len(getattr(RehearsalReport.objects.get(), name)), limit)

    def test_markup_is_shown_as_text(self):
        self.save(general_notes='<script>alert("x")</script> & <b>bold</b>')
        main = self.main(self.client.get(self.url))
        self.assertNotIn("<script>alert", main)
        self.assertIn("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; &lt;b&gt;bold&lt;/b&gt;", main)


class ReadTests(ReportTestCase):
    def test_the_page_shows_the_rehearsal_and_its_scenes(self):
        main = self.main(self.get("director", "rehearsal-report", self.rehearsal.pk))
        self.assertIn("Rehearsal report · Act 1 blocking", main)
        self.assertIn("Dec 3, 2026 18:30 UTC", main)
        self.assertIn("SCENE 1. The dock.", main)
        self.assertIn("SCENE 2. The road.", main)
        self.assertNotIn("SCENE 3. The house.", main)

    def groups(self, response):
        """Usernames listed under each attendance heading."""
        main = self.main(response).split("<h2>Attendance</h2>", 1)[1].split("<h2", 1)[0]
        groups = {}
        for heading, body in re.findall(r"<h3>(.+?) \(\d+\)</h3>(.*?)(?=<h3>|$)", main, re.S):
            groups[heading] = re.findall(r"<strong>(.+?)</strong>", body)
        return groups

    def test_attendance_is_read_live_from_the_records(self):
        self.save(worked="Blocked.")
        response = self.client.get(self.url)
        self.assertEqual(self.groups(response), {"Present": [], "Absent": [], "Not recorded": ["actor@example.com", "ben@example.com"]})
        self.assertContains(response, "ANNA")
        self.assertContains(response, "Also called")
        Attendance.objects.filter(pk=self.records["actor@example.com"].pk).update(status="present")
        Attendance.objects.filter(pk=self.records["ben@example.com"].pk).update(status="absent")
        self.assertEqual(self.groups(self.client.get(self.url)), {"Present": ["actor@example.com"], "Absent": ["ben@example.com"], "Not recorded": []})

    def test_a_rehearsal_with_nobody_called_says_so(self):
        Attendance.objects.all().delete()
        self.assertContains(self.get("director", "rehearsal-report", self.rehearsal.pk), "No actors were called to this rehearsal.")

    def test_only_written_parts_are_shown_under_their_headings(self):
        self.save(worked="Blocked.", lights_sound_notes="Cue 4 late.")
        main = self.main(self.client.get(self.url))
        self.assertIn("<h2>What was worked</h2>", main)
        self.assertIn("<h2>Lights and sound</h2>", main)
        for heading in ["Props", "Costumes", "Set", "General notes"]:
            self.assertNotIn(f"<h2>{heading}</h2>", main)

    def test_the_page_shows_who_last_saved_it_and_when(self):
        self.save("director", worked="First.")
        self.save("stage_manager", worked="Second.")
        RehearsalReport.objects.update(updated_at=datetime(2026, 12, 3, 22, 5, tzinfo=dt_timezone.utc))
        self.assertContains(self.client.get(self.url), "Last saved by stage_manager@example.com on Dec 3, 2026 22:05 UTC")

    def last_saved(self, role="director"):
        main = self.main(self.get(role, "rehearsal-report", self.rehearsal.pk))
        return main.split("Last saved by ", 1)[1].split("</small>", 1)[0]

    def test_the_report_stays_when_the_savers_account_is_deleted(self):
        self.save(worked="Blocked.")
        self.users["stage_manager"].delete()
        report = RehearsalReport.objects.get()
        self.assertEqual((report.worked, report.updated_by), ("Blocked.", None))
        self.assertTrue(self.last_saved().startswith("a former member on "))

    def test_a_saver_who_left_the_company_is_not_named(self):
        self.save(worked="Blocked.")
        self.assertTrue(self.last_saved().startswith("stage_manager@example.com on "))
        self.users["stage_manager"].memberships.get(production=self.production).delete()
        line = self.last_saved()
        self.assertTrue(line.startswith("a former member on "))
        self.assertNotIn("stage_manager@example.com", line)

    def test_deleting_a_rehearsal_deletes_its_report(self):
        self.save(worked="Blocked.")
        Attendance.objects.filter(rehearsal=self.rehearsal).delete()
        self.rehearsal.delete()
        self.assertFalse(RehearsalReport.objects.exists())

    def test_markup_in_names_and_titles_is_shown_as_text(self):
        Production.objects.filter(pk=self.pk).update(title="<i>Show</i>")
        Rehearsal.objects.filter(pk=self.rehearsal.pk).update(title="<em>Call</em>")
        self.production.scenes.filter(number=1).update(heading="<b>Dock</b>")
        self.production.characters.filter(name="ANNA").update(name="<u>Anna</u>")
        odd = get_user_model().objects.create_user("<s>odd</s>@example.com")
        Membership.objects.create(production=self.production, user=odd, role="stage_manager")
        Attendance.objects.create(rehearsal=self.rehearsal, actor=odd)
        self.client.force_login(odd)
        self.client.post(self.edit_url, {**EMPTY, "worked": "Blocked."})
        pages = {
            "report": (self.client.get(self.url), ["<i>Show</i>", "<em>Call</em>", "<b>Dock</b>", "<u>Anna</u>", "<s>odd</s>"]),
            "list": (self.client.get(reverse("rehearsal-report-list", args=[self.pk])), ["<i>Show</i>", "<em>Call</em>"]),
        }
        for name, (response, markups) in pages.items():
            html = response.content.decode()
            title = html.split("<title>", 1)[1].split("</title>", 1)[0]
            for markup in markups:
                with self.subTest(page=name, markup=markup):
                    self.assertNotIn(markup, html)
                    self.assertIn(markup.replace("<", "&lt;").replace(">", "&gt;"), html)
            with self.subTest(page=name, part="title tag"):
                self.assertNotIn("<", title)
                self.assertIn("&lt;", title)
        report = self.main(pages["report"][0])
        self.assertEqual(report.count("&lt;s&gt;odd&lt;/s&gt;@example.com"), 2)

    def test_before_a_report_the_page_says_so_and_offers_write(self):
        for role in WRITERS:
            with self.subTest(role=role):
                response = self.get(role, "rehearsal-report", self.rehearsal.pk)
                self.assertContains(response, "No report yet.")
                self.assertContains(response, "Write report")
                self.assertNotContains(response, "Edit report")
                self.assertNotContains(response, "Print report")
        self.save(worked="Blocked.")
        response = self.client.get(self.url)
        self.assertNotContains(response, "No report yet.")
        self.assertContains(response, "Edit report")
        self.assertNotContains(response, "Write report")


class PermissionTests(ReportTestCase):
    def test_readers_can_read(self):
        self.save(worked="Blocked.")
        for role in READERS:
            with self.subTest(role=role):
                response = self.get(role, "rehearsal-report", self.rehearsal.pk)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "Blocked.")

    def test_an_executive_producer_reads_but_cannot_write(self):
        self.save(worked="Blocked.")
        response = self.get("executive_producer", "rehearsal-report", self.rehearsal.pk)
        self.assertNotContains(response, self.edit_url)
        self.assertNotContains(response, "Edit report")
        self.assertEqual(self.client.get(self.edit_url).status_code, 404)
        self.assertEqual(self.client.post(self.edit_url, {**EMPTY, "worked": "Changed."}).status_code, 404)
        self.assertEqual(RehearsalReport.objects.get().worked, "Blocked.")

    def test_actors_crew_and_outsiders_get_404_on_both_routes(self):
        self.save(worked="Blocked.")
        outsider = get_user_model().objects.create_user("outsider@example.com")
        for user in [self.users["actor"], self.users["crew"], outsider]:
            self.client.force_login(user)
            with self.subTest(user=user.username):
                self.assertEqual(self.client.get(self.url).status_code, 404)
                self.assertEqual(self.client.get(self.edit_url).status_code, 404)
                self.assertEqual(self.client.post(self.edit_url, {**EMPTY, "worked": "Changed."}).status_code, 404)
        self.assertEqual(RehearsalReport.objects.get().worked, "Blocked.")

    def test_signed_out_visitors_are_sent_to_sign_in(self):
        for url in [self.url, self.edit_url]:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertRedirects(response, f"{reverse('login')}?next={url}", fetch_redirect_response=False)
        response = self.client.post(self.edit_url, {**EMPTY, "worked": "x"})
        self.assertRedirects(response, f"{reverse('login')}?next={self.edit_url}", fetch_redirect_response=False)
        self.assertFalse(RehearsalReport.objects.exists())

    def test_saving_needs_a_post_with_the_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users["stage_manager"])
        self.assertEqual(client.post(self.edit_url, {**EMPTY, "worked": "x"}).status_code, 403)
        self.assertFalse(RehearsalReport.objects.exists())
        token = client.get(self.edit_url).context["csrf_token"]
        response = client.post(self.edit_url, {**EMPTY, "worked": "x", "csrfmiddlewaretoken": str(token)})
        self.assertRedirects(response, self.url)
        self.as_role("stage_manager")
        self.assertEqual(self.client.post(self.url, {**EMPTY, "worked": "y"}).status_code, 405)
        self.assertEqual(self.client.put(self.edit_url).status_code, 405)
        self.assertEqual(RehearsalReport.objects.get().worked, "x")

    def test_a_report_cannot_be_reached_through_another_productions_address(self):
        self.save(worked="Secret.")
        other = Production.objects.create(title="Other show", created_by=self.users["director"])
        Membership.objects.create(production=other, user=self.users["stage_manager"], role="stage_manager")
        their_rehearsal = self.make_rehearsal(other, "Their call")
        self.as_role("stage_manager")
        for url, edit in [(self.report_url(other.pk, self.rehearsal.pk), False), (self.report_url(other.pk, self.rehearsal.pk, True), True),
                          (self.report_url(self.pk, their_rehearsal.pk), False), (self.report_url(self.pk, their_rehearsal.pk, True), True)]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)
                if edit:
                    self.assertEqual(self.client.post(url, {**EMPTY, "worked": "Changed."}).status_code, 404)
        self.assertEqual(RehearsalReport.objects.get().worked, "Secret.")
        self.assertFalse(RehearsalReport.objects.filter(rehearsal=their_rehearsal).exists())


class PrintTests(ReportTestCase):
    def test_navigation_buttons_and_messages_are_screen_only(self):
        self.save(worked="Blocked.")
        main = self.main(self.client.get(self.url))
        self.assertIn("Report saved.", main)
        self.assertIn('id="print-cues"', main)
        self.assertIn("productions/cue_sheet.js", main)
        printed = re.sub(r'<div class="screen-only">.*?</div>', "", main, flags=re.S)
        for marker in ["<button", 'class="action"', 'class="back"', 'role="status"', "<form"]:
            self.assertNotIn(marker, printed)
        self.assertIn("Blocked.", printed)

    def test_the_site_print_styles_hide_screen_only_parts_and_the_nav(self):
        css = (Path(settings.BASE_DIR) / "static/stagecraft/site.css").read_text()
        _, printed = split_print_blocks(css)
        self.assertRegex(printed, r"\.screen-only\s*{\s*display:\s*none")
        self.assertRegex(printed, r"\.site-header, \.workspace-nav\s*{\s*display:\s*none")
        self.assertRegex(printed, r"h1, h3, strong[^{]*{\s*color: #000")

    def test_empty_state_lines_print_dark(self):
        _, printed = split_print_blocks((Path(settings.BASE_DIR) / "static/stagecraft/site.css").read_text())
        rules = re.findall(r"([^{}]+)\{[^}]*?(?<![\w-])color\s*:\s*([^;}]+)", printed)
        colours = [colour.strip() for selectors, colour in rules if ".empty" in [s.strip() for s in selectors.split(",")]]
        self.assertIn(colours[-1:], [["#000"], ["#333"]])


class QueryCountTests(ReportTestCase):
    def count(self):
        self.as_role("director")
        self.client.get(self.url)
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return len(queries), response

    def test_the_page_costs_the_same_queries_for_few_and_many_called(self):
        self.save(worked="Blocked.")
        few, _ = self.count()
        for n in range(12):
            user = get_user_model().objects.create_user(f"extra{n}@example.com")
            Membership.objects.create(production=self.production, user=user, role="actor")
            Attendance.objects.create(rehearsal=self.rehearsal, actor=user, status=["present", "absent", ""][n % 3])
        many, response = self.count()
        self.assertEqual(sum(len(records) for _, records in response.context["groups"]), 14)
        self.assertEqual(few, many)
        self.assertEqual(many, 8)

    def test_the_edit_page_costs_the_same_queries_for_few_and_many_scenes_and_called(self):
        def count():
            self.as_role("stage_manager")
            self.client.get(self.edit_url)
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get(self.edit_url)
            self.assertEqual(response.status_code, 200)
            return len(queries)
        self.save(worked="Blocked.")
        few = count()
        start = self.production.scenes.count() + 1
        for n in range(start, start + 8):
            scene = self.production.scenes.create(number=n, heading=f"SCENE {n}.", text=f"SCENE {n}.\nANNA: Line.")
            self.rehearsal.scenes.add(scene)
            user = get_user_model().objects.create_user(f"extra{n}@example.com")
            Membership.objects.create(production=self.production, user=user, role="actor")
            Attendance.objects.create(rehearsal=self.rehearsal, actor=user)
        self.assertEqual(self.rehearsal.scenes.count(), 10)
        many = count()
        self.assertEqual(few, many)
        self.assertEqual(many, 8)


class ReportListTests(ReportTestCase):
    def setUp(self):
        super().setUp()
        self.list_url = reverse("rehearsal-report-list", args=[self.pk])
        self.later = Rehearsal.objects.create(
            production=self.production, title="Act 2 table read", starts_at=datetime(2026, 12, 5, 9, 0, tzinfo=dt_timezone.utc),
            created_by=self.users["director"])

    def rows(self, response):
        """(title, report url, rest of the row) for each listed rehearsal, in page order."""
        return re.findall(r'<li><span><a href="([^"]+)">([^<]+)</a>(.*?)</li>', self.main(response), re.S)

    def test_readers_see_every_rehearsal_newest_first_with_its_report_status(self):
        self.save(worked="Blocked.")
        RehearsalReport.objects.update(updated_at=datetime(2026, 12, 3, 22, 5, tzinfo=dt_timezone.utc))
        for role in READERS:
            with self.subTest(role=role):
                rows = self.rows(self.get(role, "rehearsal-report-list"))
                self.assertEqual([(url, title) for url, title, _ in rows], [
                    (self.report_url(self.pk, self.later.pk), "Act 2 table read"),
                    (self.url, "Act 1 blocking"),
                ])
                self.assertIn("Dec 5, 2026 09:00 UTC", rows[0][2])
                self.assertIn("No report yet", rows[0][2])
                self.assertIn("Dec 3, 2026 18:30 UTC", rows[1][2])
                self.assertIn("Report saved Dec 3, 2026 22:05 UTC", rows[1][2])

    def test_an_empty_production_says_so(self):
        Rehearsal.objects.all().delete()
        self.assertContains(self.get("executive_producer", "rehearsal-report-list"), "No rehearsals yet, so there are no reports.")

    def test_other_productions_rehearsals_are_not_listed(self):
        other = Production.objects.create(title="Other show", created_by=self.users["director"])
        Membership.objects.create(production=other, user=self.users["director"], role="director")
        theirs = self.make_rehearsal(other, "Their call")
        RehearsalReport.objects.create(rehearsal=theirs, worked="Theirs.")
        response = self.get("director", "rehearsal-report-list")
        self.assertNotContains(response, "Their call")
        self.assertNotContains(response, self.report_url(other.pk, theirs.pk))
        self.assertEqual(len(self.rows(response)), 2)

    def test_actors_crew_and_outsiders_get_404(self):
        outsider = get_user_model().objects.create_user("outsider@example.com")
        for user in [self.users["actor"], self.users["crew"], outsider]:
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.list_url).status_code, 404)

    def test_signed_out_visitors_are_sent_to_sign_in_and_only_get_is_allowed(self):
        self.assertRedirects(self.client.get(self.list_url), f"{reverse('login')}?next={self.list_url}", fetch_redirect_response=False)
        self.as_role("director")
        self.assertEqual(self.client.post(self.list_url).status_code, 405)

    def test_the_list_costs_the_same_queries_for_few_and_many_rehearsals(self):
        def count():
            self.as_role("executive_producer")
            self.client.get(self.list_url)
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get(self.list_url)
            return len(queries), response
        self.save(worked="Blocked.")
        few, _ = count()
        for n in range(10):
            rehearsal = self.make_rehearsal(self.production, f"Call {n}")
            if n % 2:
                RehearsalReport.objects.create(rehearsal=rehearsal, worked=f"Report {n}.")
        many, response = count()
        self.assertEqual(len(response.context["rehearsals"]), 12)
        self.assertEqual(few, many)
        self.assertEqual(many, 5)


class ReportNavTests(ReportTestCase):
    def reports_link(self, response):
        links = [link for link in nav_links(response) if link[1] == "Reports"]
        return links[0] if links else None

    def test_the_nav_shows_reports_after_rehearsals_to_readers_only(self):
        list_url = reverse("rehearsal-report-list", args=[self.pk])
        for role in ALL_ROLES:
            with self.subTest(role=role):
                links = nav_links(self.get(role, "production-detail"))
                labels = [label for _, label, _ in links]
                start = labels.index("Cast")
                if role in READERS:
                    self.assertIn((list_url, "Reports", None), links)
                    middle = ["Rehearsals"] if role in WRITERS else []
                    self.assertEqual(labels[start:start + len(middle) + 3], ["Cast", "Conflicts", *middle, "Reports"])
                else:
                    self.assertNotIn("Reports", labels)

    def test_reports_is_the_current_section_on_the_list_report_and_edit_pages(self):
        list_url = reverse("rehearsal-report-list", args=[self.pk])
        for name, args, mark in [("rehearsal-report-list", [], "page"), ("rehearsal-report", [self.rehearsal.pk], "true"), ("rehearsal-report-edit", [self.rehearsal.pk], "true")]:
            with self.subTest(page=name):
                links = nav_links(self.get("stage_manager", name, *args))
                self.assertEqual([(href, current) for href, _, current in links if current], [(list_url, mark)])

    def test_back_links_on_the_report_page(self):
        list_url = reverse("rehearsal-report-list", args=[self.pk])
        attendance_url = reverse("rehearsal-attendance", args=[self.pk, self.rehearsal.pk])
        self.assertContains(self.get("executive_producer", "rehearsal-report", self.rehearsal.pk), f'<p class="back"><a href="{list_url}">')
        for role in WRITERS:
            with self.subTest(role=role):
                self.assertContains(self.get(role, "rehearsal-report", self.rehearsal.pk), f'<p class="back"><a href="{attendance_url}">')
