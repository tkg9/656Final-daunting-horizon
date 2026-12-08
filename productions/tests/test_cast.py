import re
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from productions.models import Character, Membership, Production, Scene, clean_text

from .test_workspace import WorkspaceTestCase, add_scenes, nav_links

SCRIPT = (
    "SCENE 1. The dock.\nANNA: Ready.\nBEN: Stand by.\n"
    "SCENE 2. The road.\nBEN: Go.\n"
    "SCENE 3. The house.\nCARA: Home."
)
ACUTE = "\N{COMBINING ACUTE ACCENT}"
E_ACUTE = "\N{LATIN SMALL LETTER E WITH ACUTE}"
ALL_ROLES = [role for role, _ in Membership.ROLES]
NON_DIRECTORS = [role for role in ALL_ROLES if role != "director"]
NON_ACTORS = [role for role in ALL_ROLES if role != "actor"]
REFUSED_ANNA = "Could not cast ANNA. Choose an actor in this company, or Not cast."


def speak(production, links):
    """Create characters and link each to the scene numbers where it speaks."""
    characters = {}
    for name, numbers in links.items():
        characters[name] = Character.objects.create(production=production, name=name)
        characters[name].scenes.set(production.scenes.filter(number__in=numbers))
    return characters


class CastingModelTests(TestCase):
    def setUp(self):
        User = get_user_model()
        director = User.objects.create_user("director@example.com")
        self.production = Production.objects.create(title="Our Town", created_by=director)
        self.actor = Membership.objects.create(production=self.production, user=User.objects.create_user("actor@example.com"), role="actor")
        add_scenes(self.production, SCRIPT)
        self.characters = speak(self.production, {"ANNA": [1], "BEN": [1, 2], "CARA": [3]})

    def test_deleting_the_membership_leaves_the_character_not_cast(self):
        Character.objects.filter(name="ANNA").update(actor=self.actor)
        self.actor.delete()
        anna = Character.objects.get(name="ANNA")
        self.assertIsNone(anna.actor)

    def test_scenes_for_an_actor_are_each_scene_once_in_order(self):
        Character.objects.filter(name__in=["ANNA", "BEN"]).update(actor=self.actor)
        scenes = Scene.objects.for_actor(self.actor)
        self.assertEqual([scene.number for scene in scenes], [1, 2])

    def test_scenes_for_an_actor_leave_out_other_actors_and_productions(self):
        other = Production.objects.create(title="Other", created_by=self.production.created_by)
        add_scenes(other, SCRIPT)
        elsewhere = Membership.objects.create(production=other, user=self.actor.user, role="actor")
        speak(other, {"ANNA": [1, 2, 3]})
        Character.objects.filter(production=other).update(actor=elsewhere)
        second = Membership.objects.create(production=self.production, user=get_user_model().objects.create_user("b@example.com"), role="actor")
        Character.objects.filter(production=self.production, name="BEN").update(actor=second)
        Character.objects.filter(production=self.production, name="CARA").update(actor=self.actor)
        self.assertEqual([(s.production_id, s.number) for s in Scene.objects.for_actor(self.actor)], [(self.production.pk, 3)])
        self.assertEqual([s.number for s in Scene.objects.for_actor(second)], [1, 2])
        self.assertEqual([s.production_id for s in Scene.objects.for_actor(elsewhere)], [other.pk] * 3)

    def test_one_actor_can_hold_several_characters_and_a_character_has_one_actor(self):
        second = Membership.objects.create(production=self.production, user=get_user_model().objects.create_user("b@example.com"), role="actor")
        Character.objects.filter(name__in=["ANNA", "CARA"]).update(actor=self.actor)
        self.assertEqual(sorted(self.actor.characters.values_list("name", flat=True)), ["ANNA", "CARA"])
        anna = Character.objects.get(name="ANNA")
        anna.actor = second
        anna.save()
        self.assertEqual(list(self.actor.characters.values_list("name", flat=True)), ["CARA"])
        self.assertEqual(list(second.characters.values_list("name", flat=True)), ["ANNA"])

    def test_clean_text_trims_collapses_composes_and_drops_control_characters(self):
        self.assertEqual(clean_text(f"  Jose{ACUTE} \t  de\n la  Cruz "), f"Jos{E_ACUTE} de la Cruz")
        self.assertEqual(clean_text(" \N{NO-BREAK SPACE} "), "")
        self.assertEqual(clean_text("Ann\x07a\x1b"), "Anna")
        self.assertEqual(clean_text("Ann\x0ba \ud800B"), "Ann a B")


class CastTestCase(WorkspaceTestCase):
    ROLES = ALL_ROLES

    def setUp(self):
        super().setUp()
        add_scenes(self.production, SCRIPT)
        self.characters = speak(self.production, {"ANNA": [1], "BEN": [1, 2], "CARA": [3]})
        self.cast_url = reverse("cast", args=[self.pk])

    def member(self, role):
        return self.users[role].memberships.get(production=self.production)

    def post_as(self, role, url_name, *args, data=None, follow=False):
        self.client.force_login(self.users[role])
        return self.client.post(reverse(url_name, args=[self.pk, *args]), data or {}, follow=follow)

    def cast(self, name, membership):
        Character.objects.filter(production=self.production, name=name).update(actor=membership)

    def actor_of(self, name):
        return Character.objects.get(production=self.production, name=name).actor

    def snapshot(self):
        return list(Character.objects.order_by("pk").values_list("production", "name", "actor"))


class CastPageAccessTests(CastTestCase):
    def test_every_member_can_open_the_cast_page(self):
        for role in ALL_ROLES:
            with self.subTest(role=role):
                response = self.get(role, "cast")
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "productions/cast.html")

    def test_a_non_member_gets_404(self):
        self.client.force_login(get_user_model().objects.create_user("outsider@example.com"))
        self.assertEqual(self.client.get(self.cast_url).status_code, 404)

    def test_a_logged_out_visitor_is_sent_to_login(self):
        response = self.client.get(self.cast_url)
        self.assertRedirects(response, f"{reverse('login')}?next={self.cast_url}", fetch_redirect_response=False)

    def test_the_page_itself_takes_no_post(self):
        response = self.client.post(self.cast_url, {"name": "DAN"})
        self.assertRedirects(response, f"{reverse('login')}?next={self.cast_url}", fetch_redirect_response=False)
        outsider = get_user_model().objects.create_user("outsider@example.com")
        for user in [*self.users.values(), outsider]:
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.post(self.cast_url, {"name": "DAN"}).status_code, 405)
        self.assertFalse(Character.objects.filter(name="DAN").exists())

    def test_cast_is_in_the_nav_after_script_for_every_role(self):
        for role in ALL_ROLES:
            with self.subTest(role=role):
                labels = [label for _, label, _ in nav_links(self.get(role, "production-detail"))]
                self.assertEqual(labels[labels.index("Script") + 1], "Cast")

    def test_cast_is_the_current_section_on_its_page(self):
        links = nav_links(self.get("actor", "cast"))
        self.assertEqual([(href, mark) for href, _, mark in links if mark], [(self.cast_url, "page")])


class CastListTests(CastTestCase):
    def test_every_character_is_listed_with_its_actor_or_not_cast(self):
        self.cast("BEN", self.member("actor"))
        for role in ALL_ROLES:
            with self.subTest(role=role):
                rows = self.get(role, "cast").context["characters"]
                self.assertEqual([(c.name, c.actor) for c in rows], [("ANNA", None), ("BEN", self.member("actor")), ("CARA", None)])
        listing = self.get("crew", "cast").content.decode().split('id="characters"', 1)[1]
        self.assertRegex(listing, r'ANNA</strong>\s*<span class="tape">Not cast</span>')
        self.assertRegex(listing, r"BEN</strong>\s*<span>actor@example.com</span>")
        self.assertRegex(listing, r'CARA</strong>\s*<span class="tape">Not cast</span>')

    def test_characters_of_another_production_are_not_listed(self):
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        Character.objects.create(production=other, name="ZED")
        self.assertNotContains(self.get("director", "cast"), "ZED")

    def test_empty_state_for_a_director_links_to_the_breakdown(self):
        Character.objects.all().delete()
        response = self.get("director", "cast")
        self.assertContains(response, "No characters yet.")
        self.assertContains(response, "Draft the breakdown")
        self.assertContains(response, f'href="{reverse("breakdown", args=[self.pk])}"')
        self.assertContains(response, "Add character")

    def test_a_director_with_no_actors_is_pointed_to_the_company_page(self):
        Membership.objects.filter(role="actor").delete()
        response = self.get("director", "cast")
        self.assertContains(response, "No actors in the company yet.")
        self.assertContains(response, f'href="{reverse("company", args=[self.pk])}"')

    def test_empty_state_for_other_roles(self):
        Character.objects.all().delete()
        for role in NON_DIRECTORS:
            with self.subTest(role=role):
                response = self.get(role, "cast")
                self.assertContains(response, "No characters yet. A director adds them.")
                self.assertNotContains(response, "Add character")


class AddCharacterTests(CastTestCase):
    def test_director_adds_a_trimmed_collapsed_nfc_name(self):
        response = self.post_as("director", "cast-add", data={"name": f"  Jose{ACUTE}   de la\tCruz  "})
        self.assertRedirects(response, self.cast_url)
        self.assertTrue(Character.objects.filter(production=self.production, name=f"Jos{E_ACUTE} de la Cruz").exists())

    def test_eighty_characters_is_allowed_and_eighty_one_is_refused(self):
        self.post_as("director", "cast-add", data={"name": "A" * 80})
        self.assertTrue(Character.objects.filter(name="A" * 80).exists())
        before = self.snapshot()
        response = self.post_as("director", "cast-add", data={"name": "B" * 81})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'role="alert"')
        self.assertContains(response, "80 characters or fewer")
        self.assertEqual(self.snapshot(), before)

    def test_inner_spaces_do_not_count_against_the_limit(self):
        self.post_as("director", "cast-add", data={"name": "A" * 40 + "     " + "B" * 39})
        self.assertTrue(Character.objects.filter(name="A" * 40 + " " + "B" * 39).exists())

    def test_an_empty_name_is_refused(self):
        before = self.snapshot()
        for name in ["", "   ", "\N{NO-BREAK SPACE}\t"]:
            with self.subTest(name=name):
                response = self.post_as("director", "cast-add", data={"name": name})
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'role="alert"')
                self.assertContains(response, 'href="#id_name"')
        self.assertEqual(self.snapshot(), before)

    def test_a_duplicate_name_is_refused_ignoring_case_and_spaces(self):
        before = self.snapshot()
        for name in ["ANNA", "anna", "  Anna ", "aNNa"]:
            with self.subTest(name=name):
                response = self.post_as("director", "cast-add", data={"name": name})
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "There is already a character called ANNA.")
        self.assertEqual(self.snapshot(), before)

    def test_a_duplicate_in_decomposed_unicode_is_refused(self):
        Character.objects.create(production=self.production, name=f"Jos{E_ACUTE}")
        before = self.snapshot()
        response = self.post_as("director", "cast-add", data={"name": f"Jose{ACUTE}"})
        self.assertContains(response, f"There is already a character called Jos{E_ACUTE}.")
        self.assertEqual(self.snapshot(), before)

    def test_control_characters_are_dropped_as_the_breakdown_drops_them(self):
        self.post_as("director", "cast-add", data={"name": "Da\x07n"})
        self.assertTrue(Character.objects.filter(production=self.production, name="Dan").exists())
        self.assertFalse(Character.objects.filter(name__contains="\x07").exists())

    def test_a_name_that_is_empty_after_cleaning_is_refused(self):
        before = self.snapshot()
        response = self.post_as("director", "cast-add", data={"name": "\x07\x1b \x7f"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter a name.")
        self.assertEqual(self.snapshot(), before)

    def test_a_name_differing_only_by_a_control_character_is_a_duplicate(self):
        before = self.snapshot()
        response = self.post_as("director", "cast-add", data={"name": "An\x01na"})
        self.assertContains(response, "There is already a character called ANNA.")
        self.assertEqual(self.snapshot(), before)

    def test_a_duplicate_that_slips_past_the_check_is_refused_by_the_database(self):
        with patch("productions.forms.CharacterForm.existing", return_value=None):
            response = self.post_as("director", "cast-add", data={"name": "anna"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "There is already a character called anna.")
        self.assertEqual(Character.objects.filter(production=self.production, name__iexact="anna").count(), 1)

    def test_the_same_name_in_another_production_is_allowed(self):
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        Character.objects.create(production=other, name="DAN")
        self.post_as("director", "cast-add", data={"name": "Dan"})
        self.assertTrue(Character.objects.filter(production=self.production, name="Dan").exists())

    def test_the_added_character_shows_on_the_page(self):
        response = self.post_as("director", "cast-add", data={"name": "DAN"}, follow=True)
        self.assertContains(response, "Added DAN.")
        self.assertEqual([c.name for c in response.context["characters"]], ["ANNA", "BEN", "CARA", "DAN"])


class RemoveCharacterTests(CastTestCase):
    def test_director_removes_a_character_and_its_scene_links(self):
        ben = self.characters["BEN"]
        self.cast("BEN", self.member("actor"))
        response = self.post_as("director", "cast-remove", ben.pk, follow=True)
        self.assertContains(response, "Removed BEN.")
        self.assertFalse(Character.objects.filter(pk=ben.pk).exists())
        self.assertFalse(Scene.characters.through.objects.filter(character_id=ben.pk).exists())
        self.assertEqual(self.production.scenes.count(), 3)
        self.assertEqual(list(self.production.scenes.get(number=1).characters.values_list("name", flat=True)), ["ANNA"])

    def test_remove_button_names_the_character(self):
        response = self.get("director", "cast")
        for character in self.characters.values():
            self.assertContains(response, reverse("cast-remove", args=[self.pk, character.pk]))
            self.assertContains(response, f"Remove {character.name}</button>")


class CastCharacterTests(CastTestCase):
    def test_director_casts_an_actor_and_can_set_not_cast(self):
        actor = self.member("actor")
        response = self.post_as("director", "cast-actor", self.characters["ANNA"].pk, data={"actor": actor.pk}, follow=True)
        self.assertContains(response, "ANNA is now played by actor@example.com.")
        self.assertEqual(self.actor_of("ANNA"), actor)
        response = self.post_as("director", "cast-actor", self.characters["ANNA"].pk, data={"actor": ""}, follow=True)
        self.assertContains(response, "ANNA is now not cast.")
        self.assertIsNone(self.actor_of("ANNA"))

    def test_choices_are_only_this_productions_actors_and_not_cast(self):
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        Membership.objects.create(production=other, user=get_user_model().objects.create_user("elsewhere@example.com"), role="actor")
        html = self.get("director", "cast").content.decode()
        select = html.split(f'id="cast-{self.characters["ANNA"].pk}-actor"', 1)[1].split("</select>", 1)[0]
        options = re.findall(r'<option value="([^"]*)"[^>]*>([^<]*)</option>', select)
        self.assertEqual(options, [("", "Not cast"), (str(self.member("actor").pk), "actor@example.com")])

    def test_a_member_with_another_role_is_refused_on_a_direct_post(self):
        before = self.snapshot()
        for role in NON_ACTORS:
            with self.subTest(role=role):
                response = self.post_as("director", "cast-actor", self.characters["ANNA"].pk, data={"actor": self.member(role).pk})
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'role="alert"')
                self.assertContains(response, REFUSED_ANNA)
        self.assertEqual(self.snapshot(), before)

    def test_a_member_of_another_production_is_refused_on_a_direct_post(self):
        other = Production.objects.create(title="Elsewhere show", created_by=self.users["director"])
        foreign = Membership.objects.create(production=other, user=get_user_model().objects.create_user("elsewhere@example.com"), role="actor")
        before = self.snapshot()
        response = self.post_as("director", "cast-actor", self.characters["ANNA"].pk, data={"actor": foreign.pk})
        self.assertContains(response, REFUSED_ANNA)
        self.assertContains(response, f'href="#cast-{self.characters["ANNA"].pk}-actor"')
        self.assertNotContains(response, "elsewhere@example.com")
        self.assertNotContains(response, "Elsewhere show")
        self.assertEqual(self.snapshot(), before)

    def test_a_bad_value_is_refused(self):
        before = self.snapshot()
        for value in ["abc", "999999", "-1"]:
            with self.subTest(value=value):
                response = self.post_as("director", "cast-actor", self.characters["ANNA"].pk, data={"actor": value})
                self.assertContains(response, REFUSED_ANNA)
        self.assertEqual(self.snapshot(), before)

    def test_the_refusal_names_the_character_escaped(self):
        odd = Character.objects.create(production=self.production, name="<b>Ann & 100%")
        response = self.post_as("director", "cast-actor", odd.pk, data={"actor": self.member("crew").pk})
        self.assertContains(response, "Could not cast &lt;b&gt;Ann &amp; 100%. Choose an actor in this company, or Not cast.")
        self.assertNotContains(response, "<b>Ann")
        self.assertIsNone(Character.objects.get(pk=odd.pk).actor)

    def test_a_character_of_another_production_is_404(self):
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        Membership.objects.create(production=other, user=self.users["director"], role="director")
        foreign = Character.objects.create(production=other, name="ZED")
        before = self.snapshot()
        self.assertEqual(self.post_as("director", "cast-actor", foreign.pk, data={"actor": self.member("actor").pk}).status_code, 404)
        self.assertEqual(self.post_as("director", "cast-remove", foreign.pk).status_code, 404)
        self.assertEqual(self.snapshot(), before)

    def test_one_actor_holds_several_characters_and_recasting_replaces(self):
        first = self.member("actor")
        second = Membership.objects.create(production=self.production, user=get_user_model().objects.create_user("second@example.com"), role="actor")
        self.post_as("director", "cast-actor", self.characters["ANNA"].pk, data={"actor": first.pk})
        self.post_as("director", "cast-actor", self.characters["CARA"].pk, data={"actor": first.pk})
        self.assertEqual(sorted(first.characters.values_list("name", flat=True)), ["ANNA", "CARA"])
        self.post_as("director", "cast-actor", self.characters["ANNA"].pk, data={"actor": second.pk})
        self.assertEqual(self.actor_of("ANNA"), second)
        self.assertEqual(list(first.characters.values_list("name", flat=True)), ["CARA"])


class CastPermissionTests(CastTestCase):
    def write_routes(self):
        anna = self.characters["ANNA"].pk
        return [
            ("cast-add", [], {"name": "DAN"}),
            ("cast-remove", [anna], {}),
            ("cast-actor", [anna], {"actor": self.member("actor").pk}),
        ]

    def test_only_directors_see_the_controls(self):
        response = self.get("director", "cast")
        self.assertContains(response, "Add character")
        self.assertContains(response, "<select", count=len(self.characters))
        self.assertNotContains(response, "Only directors can change the cast.")
        for role in NON_DIRECTORS:
            with self.subTest(role=role):
                response = self.get(role, "cast")
                self.assertContains(response, "Only directors can change the cast.")
                main = response.content.decode().split('class="workspace-main"', 1)[1]
                for text in ("<form", "<select", "Add character", "Remove "):
                    self.assertNotIn(text, main)

    def test_every_other_role_gets_404_on_every_write_by_post_and_get(self):
        before = self.snapshot()
        for role in NON_DIRECTORS:
            for name, args, data in self.write_routes():
                with self.subTest(role=role, route=name):
                    self.assertEqual(self.post_as(role, name, *args, data=data).status_code, 404)
                    self.assertEqual(self.get(role, name, *args).status_code, 404)
        self.assertEqual(self.snapshot(), before)

    def test_a_non_member_gets_404_on_every_write(self):
        outsider = get_user_model().objects.create_user("outsider@example.com")
        before = self.snapshot()
        self.client.force_login(outsider)
        for name, args, data in self.write_routes():
            url = reverse(name, args=[self.pk, *args])
            with self.subTest(route=name):
                self.assertEqual(self.client.post(url, data).status_code, 404)
                self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.snapshot(), before)

    def test_a_director_of_another_production_gets_404(self):
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        outsider = get_user_model().objects.create_user("other-director@example.com")
        Membership.objects.create(production=other, user=outsider, role="director")
        before = self.snapshot()
        self.client.force_login(outsider)
        for name, args, data in self.write_routes():
            with self.subTest(route=name):
                self.assertEqual(self.client.post(reverse(name, args=[self.pk, *args]), data).status_code, 404)
        self.assertEqual(self.snapshot(), before)

    def test_a_logged_out_visitor_is_sent_to_login_and_nothing_changes(self):
        before = self.snapshot()
        for name, args, data in self.write_routes():
            url = reverse(name, args=[self.pk, *args])
            with self.subTest(route=name):
                for response in (self.client.post(url, data), self.client.get(url)):
                    self.assertRedirects(response, f"{reverse('login')}?next={url}", fetch_redirect_response=False)
        self.assertEqual(self.snapshot(), before)

    def test_a_director_get_on_a_write_route_changes_nothing(self):
        before = self.snapshot()
        for name, args, _ in self.write_routes():
            with self.subTest(route=name):
                self.assertRedirects(self.get("director", name, *args), self.cast_url)
        self.assertEqual(self.snapshot(), before)

    def test_writes_need_the_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users["director"])
        before = self.snapshot()
        for name, args, data in self.write_routes():
            with self.subTest(route=name):
                self.assertEqual(client.post(reverse(name, args=[self.pk, *args]), data).status_code, 403)
        self.assertEqual(self.snapshot(), before)

    def test_director_forms_post_to_the_write_routes_with_a_token(self):
        main = self.get("director", "cast").content.decode().split('class="workspace-main"', 1)[1]
        note_forms = self.production.memberships.filter(role="actor").count()
        self.assertEqual(main.count("csrfmiddlewaretoken"), len(self.characters) * 2 + 1 + note_forms)
        response = self.get("director", "cast")
        self.assertContains(response, f'action="{reverse("cast-add", args=[self.pk])}"')


class CastClearedTests(CastTestCase):
    def test_removing_the_actor_from_the_company_leaves_their_characters_not_cast(self):
        self.cast("ANNA", self.member("actor"))
        self.cast("BEN", self.member("actor"))
        self.post_as("director", "company-remove", self.member("actor").pk)
        self.assertFalse(Membership.objects.filter(user=self.users["actor"]).exists())
        self.assertEqual(list(Character.objects.filter(production=self.production).values_list("actor", flat=True)), [None, None, None])

    def test_changing_the_actors_role_leaves_their_characters_not_cast(self):
        for role in NON_ACTORS:
            with self.subTest(role=role):
                self.cast("ANNA", self.member("actor"))
                self.cast("BEN", self.member("actor"))
                self.post_as("director", "company-role", self.member("actor").pk, data={"role": role})
                self.assertEqual(self.member("actor").role, role)
                self.assertIsNone(self.actor_of("ANNA"))
                self.assertIsNone(self.actor_of("BEN"))
                Membership.objects.filter(user=self.users["actor"]).update(role="actor")

    def test_other_role_changes_keep_the_casting(self):
        self.cast("ANNA", self.member("actor"))
        self.post_as("director", "company-role", self.member("crew").pk, data={"role": "stage_manager"})
        self.post_as("director", "company-role", self.member("actor").pk, data={"role": "actor"})
        self.assertEqual(self.actor_of("ANNA"), self.member("actor"))


class YourPartTests(CastTestCase):
    def your_part(self, response):
        return response.content.decode().split('id="your-part"', 1)[1].split("</section>", 1)[0]

    def test_a_cast_actor_sees_each_character_with_only_its_scenes(self):
        self.cast("ANNA", self.member("actor"))
        self.cast("CARA", self.member("actor"))
        part = self.your_part(self.get("actor", "cast"))
        script = reverse("script-upload", args=[self.pk])
        self.assertIn("Your part", part)
        anna, cara = part.split("CARA", 1)
        self.assertIn("ANNA", anna)
        self.assertIn(f'href="{script}#scene-1"', anna)
        self.assertIn("The dock.", anna)
        self.assertNotIn("#scene-3", anna)
        self.assertIn(f'href="{script}#scene-3"', cara)
        self.assertIn("The house.", cara)
        self.assertNotIn("#scene-1", cara)
        self.assertNotIn("#scene-2", part)
        self.assertNotIn("BEN", part)

    def test_a_character_in_two_scenes_lists_both_in_order(self):
        self.cast("BEN", self.member("actor"))
        part = self.get("actor", "cast").context["part"]
        self.assertEqual([(c.name, [s.number for s in c.part_scenes]) for c in part], [("BEN", [1, 2])])

    def test_your_part_is_at_the_top_of_the_page(self):
        self.cast("ANNA", self.member("actor"))
        html = self.get("actor", "cast").content.decode()
        self.assertLess(html.index('id="your-part"'), html.index('id="characters"'))

    def test_a_character_with_no_scenes_says_so(self):
        Character.objects.create(production=self.production, name="DAN", actor=self.member("actor"))
        self.assertIn("DAN does not speak in any scene yet.", self.your_part(self.get("actor", "cast")))

    def test_an_actor_who_is_not_cast_is_told_so(self):
        part = self.your_part(self.get("actor", "cast"))
        self.assertIn("Your part", part)
        self.assertIn("You have not been cast yet.", part)

    def test_other_roles_see_neither(self):
        self.cast("ANNA", self.member("actor"))
        for role in NON_ACTORS:
            with self.subTest(role=role):
                response = self.get(role, "cast")
                self.assertNotContains(response, "Your part")
                self.assertNotContains(response, "You have not been cast yet.")

    def test_another_actors_characters_are_not_in_your_part(self):
        other = Membership.objects.create(production=self.production, user=get_user_model().objects.create_user("other@example.com"), role="actor")
        self.cast("BEN", other)
        self.assertIn("You have not been cast yet.", self.your_part(self.get("actor", "cast")))
        self.client.force_login(other.user)
        self.assertEqual([c.name for c in self.client.get(self.cast_url).context["part"]], ["BEN"])

    def test_the_script_page_has_an_anchor_for_each_scene(self):
        response = self.get("actor", "script-upload")
        for number in (1, 2, 3):
            self.assertContains(response, f'id="scene-{number}"', count=1)


class SeedCastingTests(TestCase):
    def test_seed_casts_the_member_once_and_keeps_later_changes(self):
        call_command("seed", stdout=StringIO())
        production = Production.objects.get(title="Demo production")
        member = production.memberships.get(user__username="member@example.com")
        self.assertEqual([(c.name, c.actor) for c in production.characters.all()], [("MAYA", member), ("THEO", None), ("JUNE", None)])
        self.client.force_login(member.user)
        self.assertEqual([c.name for c in self.client.get(reverse("cast", args=[production.pk])).context["part"]], ["MAYA"])
        production.characters.filter(name="MAYA").update(actor=None)
        production.characters.filter(name="THEO").update(actor=member)
        call_command("seed", stdout=StringIO())
        self.assertEqual([(c.name, c.actor) for c in production.characters.all()], [("MAYA", None), ("THEO", member), ("JUNE", None)])


class CastQueryCountTests(CastTestCase):
    def query_count(self, role, total):
        Character.objects.filter(name__startswith="EXTRA").delete()
        for n in range(3, total):
            character = Character.objects.create(production=self.production, name=f"EXTRA {n}", actor=self.member("actor"))
            character.scenes.set(self.production.scenes.all())
        self.get(role, "cast")
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(self.cast_url)
        self.assertEqual(len(response.context["characters"]), total)
        return len(queries)

    def test_the_page_runs_the_same_queries_for_3_and_15_characters(self):
        self.cast("ANNA", self.member("actor"))
        Membership.objects.create(production=self.production, user=get_user_model().objects.create_user("second@example.com"), role="actor")
        for role in ("director", "actor"):
            with self.subTest(role=role):
                self.assertEqual(self.query_count(role, 3), self.query_count(role, 15))
