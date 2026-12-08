from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings

from productions.models import Membership, Production

SCRIPT = "SCENE 1. Here.\nANNA: Hi.\nSCENE 2. There.\nBEN: Bye."


@override_settings(OPENROUTER_API_KEY="")
class ProductionTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.director = User.objects.create_user("dir@example.com", password="pw-dir-123")
        self.outsider = User.objects.create_user("out@example.com", password="pw-out-123")
        self.client.login(username="dir@example.com", password="pw-dir-123")

    def create(self, title="Our Town"):
        self.client.post("/productions/new/", {"title": title})
        return Production.objects.get(title=title)

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get("/productions/").status_code, 302)

    def test_creator_becomes_director(self):
        production = self.create()
        self.assertEqual(Membership.objects.get(production=production).role, "director")
        self.assertContains(self.client.get("/productions/"), "Our Town")

    def test_non_members_cannot_see_a_production(self):
        production = self.create()
        self.client.login(username="out@example.com", password="pw-out-123")
        self.assertEqual(self.client.get(f"/productions/{production.pk}/").status_code, 404)

    def test_director_pastes_script_and_gets_scenes(self):
        production = self.create()
        self.client.post(f"/productions/{production.pk}/script/", {"script": SCRIPT})
        self.assertEqual(production.scenes.count(), 2)
        self.client.post(f"/productions/{production.pk}/breakdown/")
        r = self.client.get(f"/productions/{production.pk}/breakdown/")
        self.assertContains(r, "ANNA")
        self.assertContains(r, "BEN")

    def test_replacing_the_script_replaces_scenes(self):
        production = self.create()
        url = f"/productions/{production.pk}/script/"
        self.client.post(url, {"script": SCRIPT})
        self.client.post(url, {"script": "ANNA: Only one scene."})
        self.assertEqual(production.scenes.count(), 1)

    def test_actors_cannot_edit_the_script(self):
        production = self.create()
        Membership.objects.create(production=production, user=self.outsider, role="actor")
        self.client.login(username="out@example.com", password="pw-out-123")
        self.assertEqual(self.client.get(f"/productions/{production.pk}/").status_code, 200)
        self.assertEqual(self.client.post(f"/productions/{production.pk}/script/", {"script": SCRIPT}).status_code, 404)


class SeedDemoTests(TestCase):
    def test_seed_creates_demo_production_once(self):
        call_command("seed")
        call_command("seed")
        production = Production.objects.get(title="Demo production")
        self.assertEqual(production.scenes.count(), 2)
        self.assertEqual(set(production.memberships.values_list("role", flat=True)), {"director", "actor"})

    @override_settings(OPENROUTER_API_KEY="test-key")
    def test_seed_drafts_the_demo_breakdown_from_the_script_once(self):
        from unittest.mock import patch
        with patch("productions.breakdown.urllib.request.urlopen") as urlopen:
            call_command("seed")
            production = Production.objects.get(title="Demo production")
            self.assertFalse(production.scenes.filter(drafted_at__isnull=True).exists())
            self.assertEqual(set(production.scenes.values_list("draft_source", flat=True)), {"rules"})
            self.assertEqual(list(production.characters.values_list("name", flat=True)), ["MAYA", "THEO", "JUNE"])
            drafted_at = list(production.scenes.values_list("drafted_at", flat=True))
            call_command("seed")
            self.assertEqual(list(production.scenes.values_list("drafted_at", flat=True)), drafted_at)
            self.assertEqual(production.characters.count(), 3)
        urlopen.assert_not_called()

    def test_seed_gives_the_demo_production_info_and_keeps_later_edits(self):
        call_command("seed")
        production = Production.objects.get(title="Demo production")
        self.assertTrue(production.tagline and production.synopsis and production.venue)
        self.assertLessEqual(production.opening_date, production.closing_date)
        self.assertEqual(production.info_updated_by.username, "admin@example.com")
        self.assertEqual(production.memberships.get(user__username="admin@example.com").role, "director")
        production.tagline = "Edited by the company"
        production.save()
        call_command("seed")
        production.refresh_from_db()
        self.assertEqual(production.tagline, "Edited by the company")
        self.assertEqual(production.memberships.count(), 2)


class ScriptCompatibilityPageTests(TestCase):
    @override_settings(OPENROUTER_API_KEY="")
    def test_carriage_return_script_saves_both_scenes_lines_and_unicode_characters(self):
        from productions.models import Scene
        user = get_user_model().objects.create_user("qa-director")
        production = Production.objects.create(title="QA show", created_by=user)
        Membership.objects.create(production=production, user=user, role="director")
        self.client.force_login(user)
        text = "SCENE 1. Dock.\rJOSÉ: Ready.\rO’NEILL: Stand by.\rSCENE 2. Stage.\rMAYA: Go."
        response = self.client.post(f"/productions/{production.pk}/script/", {"script": text})
        self.assertEqual(response.status_code, 302)
        scenes = list(Scene.objects.filter(production=production))
        self.assertEqual(len(scenes), 2)
        self.assertEqual(scenes[0].lines.count(), 3)
        self.assertEqual(scenes[1].lines.count(), 2)
        self.client.post(f"/productions/{production.pk}/breakdown/")
        response = self.client.get(f"/productions/{production.pk}/breakdown/")
        names = [character.name for character in response.context["characters"]]
        for name in ["JOSÉ", "O’NEILL", "MAYA"]:
            self.assertIn(name, names)
