import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from productions.script import split_scenes
from productions.models import Attendance, Cue, Membership, Production, Rehearsal, Scene

SCRIPT = "SCENE 1. Here.\nANNA: Hello there.\nSCENE 2. There.\nBEN: Goodbye now."
NAV_LINK = re.compile(r'<a href="([^"]+)"( aria-current="[^"]+")?>(?:<span[^>]*></span>)?([^<]+)</a>')


def nav_links(response):
    html = response.content.decode()
    nav = html.split('aria-label="Production sections"', 1)[1].split("</nav>", 1)[0]
    return [(href, label, current.split('"')[1] if current else None) for href, current, label in NAV_LINK.findall(nav)]


def add_scenes(production, text=SCRIPT):
    for scene in split_scenes(text):
        Scene.objects.create(production=production, **scene)


@override_settings(OPENROUTER_API_KEY="")
class WorkspaceTestCase(TestCase):
    ROLES = ["director", "stage_manager", "actor", "crew"]

    def setUp(self):
        User = get_user_model()
        self.users = {role: User.objects.create_user(f"{role}@example.com", password="pw-123456") for role in self.ROLES}
        self.production = Production.objects.create(title="Our Town", created_by=self.users["director"])
        for role, user in self.users.items():
            Membership.objects.create(production=self.production, user=user, role=role)
        self.pk = self.production.pk

    def get(self, role, url_name, *args):
        self.client.force_login(self.users[role])
        return self.client.get(reverse(url_name, args=[self.pk, *args]))


class WorkspaceNavTests(WorkspaceTestCase):
    def setUp(self):
        super().setUp()
        add_scenes(self.production)
        self.rehearsal = Rehearsal.objects.create(
            production=self.production, title="Table read", starts_at=timezone.now() + timedelta(days=1), created_by=self.users["director"])
        Attendance.objects.create(rehearsal=self.rehearsal, actor=self.users["actor"])
        self.cue = Cue.objects.create(line=Scene.objects.first().lines.first(), kind="sound", label="SQ 1", instruction="Bell")

    def test_every_workspace_page_shows_the_nav_with_its_section_current(self):
        base = f"/productions/{self.pk}/"
        pages = [
            (("production-detail",), base, "page"),
            (("production-info",), base + "info/", "page"),
            (("production-info-edit",), base + "info/", "true"),
            (("company",), base + "company/", "page"),
            (("company-remove", self.users["actor"].memberships.get().pk), base + "company/", "true"),
            (("script-upload",), base + "script/", "page"),
            (("breakdown",), base + "script/", "true"),
            (("rehearsal-list",), base + "rehearsals/", "page"),
            (("rehearsal-attendance", self.rehearsal.pk), base + "rehearsals/", "true"),
            (("cue-sheet",), base + "cues/", "page"),
            (("cue-create",), base + "cues/", "true"),
            (("cue-edit", self.cue.pk), base + "cues/", "true"),
        ]
        for args, section_href, value in pages:
            with self.subTest(page=args[0]):
                role = "director" if args[0] in ("production-info-edit", "company-remove") else "stage_manager"
                links = nav_links(self.get(role, *args))
                self.assertEqual([label for _, label, _ in links], ["Overview", "Info", "Script", "Cast", "Conflicts", "Rehearsals", "Reports", "Cue sheet", "Items &amp; tasks", "Program", "Company"])
                current = [(href, mark) for href, _, mark in links if mark]
                self.assertEqual(current, [(section_href, value)])

    def test_rehearsals_nav_item_is_only_for_directors_and_stage_managers(self):
        for role in self.ROLES:
            with self.subTest(role=role):
                labels = [label for _, label, _ in nav_links(self.get(role, "production-detail"))]
                expected = ["Overview", "Info", "Script", "Cast", "Conflicts", "Rehearsals", "Reports", "Cue sheet", "Items &amp; tasks", "Program", "Company"] if role in ("director", "stage_manager") else ["Overview", "Info", "Script", "Cast", "Conflicts", "Cue sheet", "Items &amp; tasks", "Company"]
                if role == "actor":
                    expected.insert(1, "My part")
                self.assertEqual(labels, expected)

    def test_non_editors_still_get_404_for_rehearsals(self):
        self.assertEqual(self.get("actor", "rehearsal-list").status_code, 404)

    def test_the_site_header_is_kept(self):
        self.assertContains(self.get("actor", "production-detail"), 'class="site-header"')


class OverviewTests(WorkspaceTestCase):
    def test_program_entry_stays_at_the_top_of_the_overview(self):
        response = self.get("actor", "production-detail")
        html = response.content.decode()
        self.assertContains(response, 'id="program-entry"')
        self.assertContains(response, "program_entry.js")
        self.assertContains(response, reverse("program-entry-bio", args=[self.pk]))
        self.assertLess(html.index('id="program-entry"'), html.index('class="panels"'))

    def test_overview_lists_scenes_without_the_script_text(self):
        add_scenes(self.production, "SCENE 1. Here.\nANNA: Hello there.\nSCENE 2. There.\nBEN: Goodbye now.")
        response = self.get("actor", "production-detail")
        self.assertContains(response, "2 scenes")
        self.assertContains(response, "SCENE 1. Here.")
        self.assertNotContains(response, "<pre>")
        self.assertNotContains(response, "ANNA: Hello there.")
        self.assertContains(response, reverse("breakdown", args=[self.pk]))
        self.assertContains(response, "Read the script")
        self.assertNotContains(response, "Replace the script")

    def test_director_panels(self):
        add_scenes(self.production)
        response = self.get("director", "production-detail")
        self.assertContains(response, reverse("company", args=[self.pk]))
        self.assertContains(response, "Manage company")
        self.assertContains(response, "Replace the script")
        self.assertContains(response, "Only stage managers can edit cues.")
        self.assertContains(response, "4 members")

    def test_actor_sees_explanations_instead_of_unavailable_actions(self):
        rehearsal = Rehearsal.objects.create(
            production=self.production, title="Table read", starts_at=timezone.now() + timedelta(days=1), created_by=self.users["director"])
        response = self.get("actor", "production-detail")
        self.assertNotContains(response, "Manage company")
        self.assertContains(response, "Only directors and executive producers can change the company.")
        self.assertContains(response, "Rehearsal calls and attendance are visible to directors and stage managers only.")
        self.assertNotContains(response, rehearsal.title)
        self.assertContains(response, "Only stage managers can edit cues.")

    def test_stage_manager_sees_upcoming_rehearsals_and_can_edit_cues(self):
        now = timezone.now()
        Rehearsal.objects.create(production=self.production, title="Past run", starts_at=now - timedelta(days=1), created_by=self.users["director"])
        soon = Rehearsal.objects.create(production=self.production, title="Table read", starts_at=now + timedelta(days=1), created_by=self.users["director"])
        Attendance.objects.create(rehearsal=soon, actor=self.users["actor"])
        response = self.get("stage_manager", "production-detail")
        self.assertContains(response, "Table read")
        self.assertContains(response, "1 called")
        self.assertNotContains(response, "Past run")
        self.assertNotContains(response, "Only stage managers can edit cues.")

    def test_empty_overview_explains_each_panel(self):
        response = self.get("actor", "production-detail")
        self.assertContains(response, "No script yet. A director or stage manager adds the script.")
        self.assertContains(response, "No cues yet.")
        response = self.get("director", "production-detail")
        self.assertContains(response, "Paste in the script")
        self.assertContains(response, "No upcoming rehearsals.")

    def test_cue_panel_counts_cues(self):
        add_scenes(self.production)
        Cue.objects.create(line=Scene.objects.first().lines.first(), kind="sound", label="SQ 1", instruction="Bell")
        self.assertContains(self.get("actor", "production-detail"), "1 cue<")

    def test_overview_query_count_does_not_grow_with_the_company(self):
        User = get_user_model()
        add_scenes(self.production, "\n".join(f"SCENE {n}. Heading\nText" for n in range(1, 8)))
        for n in range(12):
            member = User.objects.create_user(f"extra{n}@example.com")
            Membership.objects.create(production=self.production, user=member, role="actor")
        for n in range(3):
            Rehearsal.objects.create(
                production=self.production, title=f"Run {n}", starts_at=timezone.now() + timedelta(days=n + 1), created_by=self.users["director"])
        self.get("director", "production-detail")
        with self.assertNumQueries(10):
            self.client.get(reverse("production-detail", args=[self.pk]))


class ScriptPageTests(WorkspaceTestCase):
    def test_non_editor_reads_scene_text_without_edit_forms(self):
        add_scenes(self.production)
        for role in ("actor", "crew"):
            with self.subTest(role=role):
                response = self.get(role, "script-upload")
                self.assertContains(response, "ANNA: Hello there.")
                self.assertContains(response, "BEN: Goodbye now.")
                self.assertContains(response, "Only directors and stage managers can edit the script.")
                self.assertNotContains(response, "Save script")
                self.assertNotContains(response, "<textarea")

    def test_non_editor_still_cannot_post_a_script(self):
        self.client.force_login(self.users["crew"])
        response = self.client.post(reverse("script-upload", args=[self.pk]), {"script": SCRIPT})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.production.scenes.count(), 0)

    def test_editor_sees_forms_above_the_current_scenes(self):
        add_scenes(self.production)
        html = self.get("stage_manager", "script-upload").content.decode()
        self.assertLess(html.index("Save script"), html.index("Current script"))
        self.assertLess(html.index("Current script"), html.index("ANNA: Hello there."))

    def test_empty_script_states(self):
        self.assertContains(self.get("actor", "script-upload"), "No script yet. A director or stage manager adds the script.")
        response = self.get("director", "script-upload")
        self.assertContains(response, "No script yet.")
        self.assertNotContains(response, "A director or stage manager adds the script.")

    def test_form_errors_get_an_alert_summary(self):
        self.client.force_login(self.users["director"])
        response = self.client.post(reverse("script-upload", args=[self.pk]), {"script": ""})
        self.assertContains(response, 'role="alert"')
        self.assertContains(response, 'href="#id_script"')


class EmptyStateTests(WorkspaceTestCase):
    def test_cue_sheet_explains_permissions_and_empty_state(self):
        response = self.get("actor", "cue-sheet")
        self.assertContains(response, "No cues yet.")
        self.assertContains(response, "Only stage managers can edit cues.")
        self.assertContains(response, "script has to be added first")
        response = self.get("stage_manager", "cue-sheet")
        self.assertNotContains(response, "Only stage managers can edit cues.")
        self.assertContains(response, "Add cue")

    def test_cue_sheet_scrolls_and_keeps_print_rules(self):
        add_scenes(self.production)
        Cue.objects.create(line=Scene.objects.first().lines.first(), kind="sound", label="SQ 1", instruction="Bell")
        response = self.get("actor", "cue-sheet")
        self.assertContains(response, 'class="table-scroll"')
        self.assertContains(response, "thead { display:table-header-group; }")
        self.assertContains(response, "nav, .screen-only { display:none !important; }")

    def test_rehearsals_without_actors(self):
        Membership.objects.filter(role="actor").delete()
        response = self.get("director", "rehearsal-list")
        self.assertContains(response, "No rehearsals yet.")
        self.assertContains(response, "No actors in the company yet")
        self.assertContains(response, reverse("company", args=[self.pk]))
        self.assertNotContains(response, "Create rehearsal")

    def test_director_rehearsals_page_explains_attendance_permission(self):
        self.assertContains(self.get("director", "rehearsal-list"), "Only stage managers can record it.")

    def test_attendance_without_called_actors(self):
        rehearsal = Rehearsal.objects.create(production=self.production, title="Run", starts_at=timezone.now(), created_by=self.users["director"])
        response = self.get("director", "rehearsal-attendance", rehearsal.pk)
        self.assertContains(response, "Only stage managers can record attendance.")
        self.assertContains(response, "No actors were called to this rehearsal")

    def test_breakdown_without_script(self):
        self.assertContains(self.get("actor", "breakdown"), "There is no script to break down yet.")
        self.assertContains(self.get("director", "breakdown"), reverse("script-upload", args=[self.pk]))

    def test_invalid_invite_shows_error_summary(self):
        self.client.force_login(self.users["director"])
        response = self.client.post(reverse("company-invite", args=[self.pk]), {"email": "nobody@example.com", "role": "actor"})
        self.assertContains(response, 'role="alert"')
        self.assertContains(response, 'href="#id_email"')


class ProductionListTests(WorkspaceTestCase):
    def get_list(self, role="director"):
        self.client.force_login(self.users[role])
        return self.client.get(reverse("production-list"))

    def test_cards_show_title_role_scene_and_member_counts(self):
        add_scenes(self.production)
        response = self.get_list("actor")
        self.assertContains(response, 'class="card"')
        self.assertContains(response, "Our Town")
        self.assertContains(response, "Actor")
        self.assertContains(response, "2 scenes · 4 members")

    def test_singular_counts(self):
        solo = Production.objects.create(title="Solo", created_by=self.users["director"])
        Membership.objects.create(production=solo, user=self.users["director"], role="director")
        Scene.objects.create(production=solo, number=1, heading="Only", text="Only")
        self.assertContains(self.get_list(), "1 scene · 1 member")

    def test_search_markup_is_progressive_enhancement(self):
        response = self.get_list()
        html = response.content.decode()
        self.assertContains(response, '<label for="production-search">Search productions</label>')
        self.assertContains(response, 'id="production-search"')
        self.assertContains(response, 'type="search"')
        self.assertRegex(html, r'<p id="production-search-field" hidden>')
        self.assertContains(response, 'data-title="our town"')
        self.assertContains(response, "production_search.js")
        self.assertContains(response, 'id="production-no-match" hidden')
        self.assertNotRegex(html, r'class="card"[^>]*hidden')

    def test_new_production_action_and_empty_state(self):
        outsider = get_user_model().objects.create_user("new@example.com", password="pw-123456")
        self.client.force_login(outsider)
        response = self.client.get(reverse("production-list"))
        self.assertContains(response, reverse("production-create"))
        self.assertContains(response, "No productions yet.")
        self.assertNotContains(response, "production-search")

    def test_list_query_count_is_constant(self):
        User = get_user_model()
        for n in range(5):
            production = Production.objects.create(title=f"Show {n}", created_by=self.users["director"])
            Membership.objects.create(production=production, user=self.users["director"], role="director")
            add_scenes(production)
            for m in range(4):
                Membership.objects.create(production=production, user=User.objects.create_user(f"s{n}m{m}@example.com"), role="crew")
        self.get_list()
        with self.assertNumQueries(3):
            response = self.client.get(reverse("production-list"))
        self.assertContains(response, "Show 4")
