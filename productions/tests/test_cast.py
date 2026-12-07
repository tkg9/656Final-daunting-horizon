from django.contrib.auth import get_user_model
from django.test import TestCase

from productions.models import Character, Membership, Production, Scene, normalize_name

from .test_workspace import add_scenes

SCRIPT = (
    "SCENE 1. The dock.\nANNA: Ready.\nBEN: Stand by.\n"
    "SCENE 2. The road.\nBEN: Go.\n"
    "SCENE 3. The house.\nCARA: Home."
)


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

    def test_scenes_for_an_actor_leave_out_other_productions_and_uncast_actors(self):
        other = Production.objects.create(title="Other", created_by=self.production.created_by)
        add_scenes(other, SCRIPT)
        speak(other, {"ANNA": [1, 2, 3]})
        Character.objects.filter(production=other).update(actor=self.actor)
        self.assertEqual(list(Scene.objects.for_actor(self.actor).values_list("production", flat=True)), [other.pk] * 3)
        Character.objects.filter(production=other).update(actor=None)
        self.assertFalse(Scene.objects.for_actor(self.actor).exists())

    def test_one_actor_can_hold_several_characters_and_a_character_has_one_actor(self):
        second = Membership.objects.create(production=self.production, user=get_user_model().objects.create_user("b@example.com"), role="actor")
        Character.objects.filter(name__in=["ANNA", "CARA"]).update(actor=self.actor)
        self.assertEqual(sorted(self.actor.characters.values_list("name", flat=True)), ["ANNA", "CARA"])
        anna = Character.objects.get(name="ANNA")
        anna.actor = second
        anna.save()
        self.assertEqual(list(self.actor.characters.values_list("name", flat=True)), ["CARA"])
        self.assertEqual(list(second.characters.values_list("name", flat=True)), ["ANNA"])

    def test_normalize_name_trims_collapses_and_composes(self):
        self.assertEqual(normalize_name("  José \t  de\n la  Cruz "), "José de la Cruz")
        self.assertEqual(normalize_name("   "), "")
