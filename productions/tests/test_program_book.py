import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from productions.models import Membership, ProgramEntry, Production

from .test_workspace import nav_links

PHOTO = b"\xff\xd8jpeg-bytes"
ROLES = ["director", "executive_producer", "stage_manager", "actor", "crew"]
SEES_PROGRAM = {"director", "executive_producer", "stage_manager"}
ENTRY = re.compile(r'<li class="program-book-entry">(.*?)</li>', re.S)


def print_css():
    css = (Path(settings.BASE_DIR) / "static/stagecraft/site.css").read_text()
    blocks = []
    for match in re.finditer(r"@media print\s*{", css):
        depth, end = 1, match.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(css[end], 0)
            end += 1
        blocks.append(css[match.end():end - 1])
    return "\n".join(blocks)


class ProgramBookTestCase(TestCase):
    def setUp(self):
        User = get_user_model()
        self.users = {role: User.objects.create_user(f"{role}@example.com", password="pw-123456") for role in ROLES}
        self.production = Production.objects.create(title="Our Town", created_by=self.users["director"])
        self.members = {
            role: Membership.objects.create(production=self.production, user=user, role=role)
            for role, user in self.users.items()
        }
        self.url = reverse("program-book", args=[self.production.pk])

    def entry(self, role, bio="", photo=None):
        return ProgramEntry.objects.create(
            membership=self.members[role], bio=bio, photo=photo,
            photo_updated_at=timezone.now() if photo else None,
        )

    def get(self, role="director", url=None):
        self.client.force_login(self.users[role])
        return self.client.get(url or self.url)

    def entries(self, response):
        return dict(
            (re.search(r'<h3>([^<]+)</h3>', html).group(1), html)
            for html in ENTRY.findall(response.content.decode())
        )


class AccessTests(ProgramBookTestCase):
    def test_route(self):
        self.assertEqual(self.url, f"/productions/{self.production.pk}/program/")

    def test_directors_executive_producers_and_stage_managers_see_it_others_get_404(self):
        for role in ROLES:
            with self.subTest(role=role):
                self.assertEqual(self.get(role).status_code, 200 if role in SEES_PROGRAM else 404)

    def test_sees_program_rule(self):
        for role in ROLES:
            with self.subTest(role=role):
                self.assertEqual(Membership(role=role).sees_program, role in SEES_PROGRAM)

    def test_non_member_gets_404(self):
        outsider = get_user_model().objects.create_user("out@example.com", password="pw-123456")
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_logged_out_visitor_is_sent_to_login(self):
        self.assertRedirects(self.client.get(self.url), f"{reverse('login')}?next={self.url}")

    def test_program_is_in_the_nav_just_before_company_only_for_those_roles(self):
        for role in ROLES:
            with self.subTest(role=role):
                links = nav_links(self.get(role, reverse("production-detail", args=[self.production.pk])))
                labels = [label for _, label, _ in links]
                if role in SEES_PROGRAM:
                    self.assertEqual(labels[-2:], ["Program", "Company"])
                    self.assertIn((self.url, "Program", None), links)
                else:
                    self.assertNotIn("Program", labels)
                    self.assertNotIn(self.url, [href for href, _, _ in links])

    def test_program_is_the_current_section_on_its_page(self):
        current = [(href, mark) for href, _, mark in nav_links(self.get()) if mark]
        self.assertEqual(current, [(self.url, "page")])


class ListTests(ProgramBookTestCase):
    def test_lists_every_member_with_name_and_role_in_company_order(self):
        response = self.get()
        names = list(self.entries(response))
        company = Membership.objects.filter(production=self.production).order_by("role", "user__username")
        self.assertEqual(names, [m.user.username for m in company])
        for role, html in zip([m.role for m in company], self.entries(response).values()):
            with self.subTest(role=role):
                self.assertIn(self.members[role].get_role_display(), html)

    def test_photo_and_bio_are_shown(self):
        self.entry("actor", bio="Plays Emily.", photo=PHOTO)
        html = self.entries(self.get())["actor@example.com"]
        self.assertIn("Plays Emily.", html)
        self.assertNotIn("No photo yet", html)
        self.assertNotIn("No bio yet", html)

    def test_missing_photo_and_bio_say_so(self):
        self.entry("crew", bio="   \n ")
        for name, html in self.entries(self.get()).items():
            with self.subTest(member=name):
                self.assertIn("No photo yet", html)
                self.assertIn("No bio yet", html)
                self.assertNotIn("<img", html)

    def test_bio_is_escaped_and_keeps_line_breaks(self):
        self.entry("actor", bio="Line one\n<script>alert(1)</script>")
        html = self.entries(self.get())["actor@example.com"]
        self.assertIn("Line one<br>&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn("<script>", html)


class CompletenessTests(ProgramBookTestCase):
    def setUp(self):
        super().setUp()
        self.entry("director", bio="Directs.", photo=PHOTO)
        self.entry("stage_manager", bio="Calls the show.", photo=PHOTO)
        self.entry("actor", bio="Plays Emily.")
        self.entry("crew", bio=" \n\t", photo=PHOTO)

    def test_each_member_is_marked_complete_or_incomplete(self):
        entries = self.entries(self.get())
        expected = {
            "director@example.com": True, "stage_manager@example.com": True,
            "actor@example.com": False, "crew@example.com": False, "executive_producer@example.com": False,
        }
        for name, complete in expected.items():
            with self.subTest(member=name):
                self.assertIn(">Complete<" if complete else ">Incomplete<", entries[name])
                self.assertNotIn(">Incomplete<" if complete else ">Complete<", entries[name])

    def test_marking_agrees_with_the_program_entry_rule(self):
        ProgramEntry.objects.create(
            membership=self.members["executive_producer"], bio="Produces.", photo=b"", photo_updated_at=timezone.now())
        entries = self.entries(self.get())
        for entry in ProgramEntry.objects.select_related("membership__user"):
            with self.subTest(member=entry.membership.user.username):
                self.assertEqual(">Complete<" in entries[entry.membership.user.username], entry.is_complete)

    def test_page_header_counts_complete_entries(self):
        self.assertContains(self.get(), '<p class="lead">2 of 5 complete</p>', html=True)

    def test_filter_shows_only_incomplete_entries(self):
        response = self.get(url=self.url + "?show=incomplete")
        self.assertEqual(
            sorted(self.entries(response)),
            ["actor@example.com", "crew@example.com", "executive_producer@example.com"],
        )
        self.assertContains(response, '<p class="lead">2 of 5 complete</p>', html=True)
        self.assertContains(response, f'href="{self.url}"')

    def test_filter_link_from_everyone(self):
        response = self.get()
        self.assertEqual(len(self.entries(response)), 5)
        self.assertContains(response, f'href="{self.url}?show=incomplete"')

    def test_filter_with_nothing_incomplete_shows_the_empty_state(self):
        self.entry("executive_producer", bio="Produces.", photo=PHOTO)
        ProgramEntry.objects.filter(membership=self.members["actor"]).update(photo=PHOTO, photo_updated_at=timezone.now())
        ProgramEntry.objects.filter(membership=self.members["crew"]).update(bio="Builds the set.")
        response = self.get(url=self.url + "?show=incomplete")
        self.assertEqual(self.entries(response), {})
        self.assertContains(response, 'class="empty"')
        self.assertContains(response, '<p class="lead">5 of 5 complete</p>', html=True)


class NoRowsTests(ProgramBookTestCase):
    def test_opening_the_page_creates_no_rows(self):
        self.entry("actor", bio="Plays Emily.", photo=PHOTO)
        before = ProgramEntry.objects.count()
        self.assertEqual(self.get().status_code, 200)
        self.assertEqual(ProgramEntry.objects.count(), before)

    def test_member_who_never_opened_their_entry_is_incomplete(self):
        self.assertFalse(ProgramEntry.objects.filter(membership=self.members["crew"]).exists())
        html = self.entries(self.get())["crew@example.com"]
        self.assertIn(">Incomplete<", html)
        self.assertFalse(ProgramEntry.objects.filter(membership=self.members["crew"]).exists())


class PhotoTests(ProgramBookTestCase):
    def setUp(self):
        super().setUp()
        self.entry("actor", bio="Plays Emily.", photo=PHOTO)
        self.photo_url = reverse("program-entry-photo", args=[self.production.pk, self.members["actor"].pk])

    def test_photos_come_from_the_private_photo_route(self):
        html = self.entries(self.get())["actor@example.com"]
        img = re.search(r"<img [^>]+>", html).group(0)
        self.assertIn(f'src="{self.photo_url}?v=', img)
        self.assertIn('alt="Photo of actor@example.com"', img)
        self.assertIn('loading="lazy"', img)
        self.assertIn('width="96" height="96"', img)

    def test_the_photo_route_still_serves_only_members(self):
        self.assertEqual(self.get("crew", self.photo_url).content, PHOTO)
        outsider = get_user_model().objects.create_user("out@example.com", password="pw-123456")
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(self.photo_url).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(self.photo_url).status_code, 302)

    def test_empty_photo_bytes_show_no_image(self):
        ProgramEntry.objects.create(
            membership=self.members["crew"], bio="Builds the set.", photo=b"", photo_updated_at=timezone.now())
        html = self.entries(self.get())["crew@example.com"]
        self.assertNotIn("<img", html)
        self.assertIn("No photo yet", html)
        self.assertIn(">Incomplete<", html)

    def test_photo_bytes_are_not_selected_to_build_the_page(self):
        self.client.force_login(self.users["director"])
        with CaptureQueriesContext(connection) as queries:
            self.client.get(self.url)
        sql = " ".join(q["sql"] for q in queries.captured_queries)
        photo_column = re.findall(r'"productions_programentry"\."photo"(\s+IS\s+NOT\s+NULL|\s*=)?', sql)
        self.assertTrue(photo_column)
        self.assertTrue(all(photo_column), sql)


class PrintTests(ProgramBookTestCase):
    def test_print_rules_hide_navigation_and_controls_and_keep_entries_together(self):
        css = print_css()
        for selector in (".site-header", ".workspace-nav", ".screen-only"):
            with self.subTest(selector=selector):
                self.assertRegex(css, re.escape(selector) + r"[^{]*{[^}]*display:\s*none")
        self.assertRegex(css, r"\.program-book-entry\s*{[^}]*break-inside:\s*avoid")

    def test_page_marks_controls_and_entries_with_the_classes_the_rules_target(self):
        response = self.get()
        html = response.content.decode()
        self.assertEqual(html.count('<li class="program-book-entry">'), 5)
        controls = re.search(r'<div class="screen-only">(.*?)</div>', html, re.S).group(1)
        self.assertIn(f'{self.url}?show=incomplete', controls)


class QueryCountTests(TestCase):
    def render_with(self, count):
        User = get_user_model()
        director = User.objects.create_user(f"director{count}@example.com", password="pw-123456")
        production = Production.objects.create(title=f"Show {count}", created_by=director)
        Membership.objects.create(production=production, user=director, role="director")
        for i in range(count - 1):
            user = User.objects.create_user(f"member{count}-{i}@example.com", password="pw-123456")
            membership = Membership.objects.create(production=production, user=user, role="actor")
            if i % 2:
                ProgramEntry.objects.create(membership=membership, bio="Bio.", photo=PHOTO, photo_updated_at=timezone.now())
        self.client.force_login(director)
        url = reverse("program-book", args=[production.pk])
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.decode().count('<li class="program-book-entry">'), count)
        return len(queries.captured_queries)

    def test_query_count_does_not_grow_with_members(self):
        self.assertEqual(self.render_with(3), self.render_with(12))
