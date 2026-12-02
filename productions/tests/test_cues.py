from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from productions.models import Cue, Membership, Production, Scene


class CueTests(TestCase):
    def setUp(self):
        self.manager = get_user_model().objects.create_user("manager")
        self.production = Production.objects.create(title="Our Town", created_by=self.manager)
        Membership.objects.create(production=self.production, user=self.manager, role="stage_manager")
        self.scene = Scene.objects.create(production=self.production, number=1, heading="Opening", text="Lights down\nANNA: Hello\nBEN: Bye")
        self.line = self.scene.lines.get(number=2)
        self.sheet = reverse("cue-sheet", args=[self.production.pk])
        self.create = reverse("cue-create", args=[self.production.pk])
        self.data = {"line": self.line.pk, "kind": "lighting", "label": "LX 1", "instruction": "Fade up over 5 seconds"}
        self.client.force_login(self.manager)

    def test_lines_are_persisted_with_source_numbers(self):
        self.assertEqual(list(self.scene.lines.values_list("number", "text")), [(1, "Lights down"), (2, "ANNA: Hello"), (3, "BEN: Bye")])

    def test_manager_can_add_edit_and_delete_all_cue_types(self):
        for kind in ["lighting", "sound", "set"]:
            self.assertRedirects(self.client.post(self.create, {**self.data, "kind": kind}), self.sheet)
        cue = Cue.objects.first()
        url = reverse("cue-edit", args=[self.production.pk, cue.pk])
        self.assertContains(self.client.get(url), "Fade up")
        self.assertRedirects(self.client.post(url, {**self.data, "instruction": "Blackout"}), self.sheet)
        cue.refresh_from_db()
        self.assertEqual(cue.instruction, "Blackout")
        self.assertRedirects(self.client.post(url, {"action": "delete"}), self.sheet)
        self.assertFalse(Cue.objects.filter(pk=cue.pk).exists())

    def test_sheet_orders_by_scene_then_line_with_stable_ties(self):
        later = Scene.objects.create(production=self.production, number=2, heading="Later", text="End")
        Cue.objects.create(line=later.lines.first(), kind="set", label="Last", instruction="Clear")
        Cue.objects.create(line=self.line, kind="sound", label="Middle", instruction="Bell")
        Cue.objects.create(line=self.scene.lines.first(), kind="lighting", label="First", instruction="Up")
        response = self.client.get(self.sheet)
        self.assertEqual([c.label for c in response.context["cues"]], ["First", "Middle", "Last"])
        self.assertContains(response, "Print cue sheet")
        self.assertContains(response, "@media print")
        self.assertContains(response, "ANNA: Hello")

    def test_actors_directors_and_crew_can_read_but_cannot_mutate(self):
        cue = Cue.objects.create(line=self.line, kind="lighting", label="LX", instruction="Up")
        url = reverse("cue-edit", args=[self.production.pk, cue.pk])
        for role in ["actor", "director", "crew"]:
            user = get_user_model().objects.create_user(role)
            Membership.objects.create(production=self.production, user=user, role=role)
            self.client.force_login(user)
            self.assertContains(self.client.get(self.sheet), "LX")
            self.assertNotContains(self.client.get(self.sheet), "Add cue")
            for target in [self.create, url]:
                self.assertEqual(self.client.get(target).status_code, 404)
                self.assertEqual(self.client.post(target, self.data).status_code, 404)
                self.assertEqual(self.client.post(target, {"action": "delete"}).status_code, 404)
        self.assertEqual(Cue.objects.count(), 1)

    def test_other_production_lines_and_cues_are_rejected(self):
        other = Production.objects.create(title="Other", created_by=self.manager)
        scene = Scene.objects.create(production=other, number=1, heading="Other", text="Secret")
        cue = Cue.objects.create(line=scene.lines.first(), kind="set", label="Other", instruction="Secret")
        response = self.client.post(self.create, {**self.data, "line": cue.line_id})
        self.assertTrue(response.context["form"].errors)
        url = reverse("cue-edit", args=[self.production.pk, cue.pk])
        self.assertEqual(self.client.post(url, self.data).status_code, 404)
        self.assertEqual(self.client.get(reverse("cue-sheet", args=[other.pk])).status_code, 404)

    def test_invalid_kind_and_blank_instruction_are_rejected(self):
        for changes in [{"kind": "invalid"}, {"instruction": ""}]:
            response = self.client.post(self.create, {**self.data, **changes})
            self.assertTrue(response.context["form"].errors)
        self.assertFalse(Cue.objects.exists())

    def test_script_replacement_preserves_cues_and_references(self):
        self.client.post(self.create, self.data)
        url = reverse("script-upload", args=[self.production.pk])
        response = self.client.post(url, {"script": "Replacement"})
        self.assertContains(response, "Remove its cues")
        self.line.refresh_from_db()
        self.assertEqual(self.line.text, "ANNA: Hello")
        Cue.objects.all().delete()
        self.assertEqual(self.client.post(url, {"script": "New\nLines"}).status_code, 302)
        self.assertEqual(list(self.production.scenes.get().lines.values_list("text", flat=True)), ["New", "Lines"])

    def test_nonmembers_and_anonymous_users_cannot_access(self):
        outsider = get_user_model().objects.create_user("outsider")
        self.client.force_login(outsider)
        for url in [self.sheet, self.create]:
            self.assertEqual(self.client.get(url).status_code, 404)
        self.client.logout()
        for url in [self.sheet, self.create]:
            self.assertEqual(self.client.get(url).status_code, 302)
            self.assertEqual(self.client.post(url, self.data).status_code, 302)
