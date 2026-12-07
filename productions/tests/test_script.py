from django.test import SimpleTestCase

from productions import script

SAMPLE = """SCENE 1. A kitchen.
ANNA: Morning.
BEN: Is it?

SCENE 2. A street.
ANNA: Wait for me.
"""


class SplitScenesTests(SimpleTestCase):
    def test_splits_on_scene_headings(self):
        scenes = script.split_scenes(SAMPLE)
        self.assertEqual([s["number"] for s in scenes], [1, 2])
        self.assertEqual(scenes[0]["heading"], "SCENE 1. A kitchen.")
        self.assertIn("BEN: Is it?", scenes[0]["text"])
        self.assertNotIn("Wait for me", scenes[0]["text"])

    def test_text_before_first_heading_becomes_scene_one(self):
        scenes = script.split_scenes("Prologue words.\nACT I\nANNA: Hi.")
        self.assertEqual(len(scenes), 2)
        self.assertEqual(scenes[0]["heading"], "Scene 1")
        self.assertEqual(scenes[1]["heading"], "ACT I")

    def test_no_headings_is_one_scene(self):
        self.assertEqual(len(script.split_scenes("ANNA: Hi.\nBEN: Bye.")), 1)

    def test_empty_script(self):
        self.assertEqual(script.split_scenes("   "), [])


class CharactersTests(SimpleTestCase):
    def test_finds_speakers_in_order_without_duplicates(self):
        self.assertEqual(script.characters(SAMPLE), ["ANNA", "BEN"])

    def test_ignores_headings_and_lowercase_lines(self):
        self.assertEqual(script.characters("SCENE 3\nnot a name: hi\nMRS. GRAY: Hello."), ["MRS. GRAY"])


class ScriptCompatibilityTests(SimpleTestCase):
    def test_line_endings_produce_identical_scenes_and_characters(self):
        from productions.script import characters, split_scenes
        for separator in ["\n", "\r\n", "\r"]:
            with self.subTest(separator=repr(separator)):
                text = SAMPLE.replace("\n", separator)
                self.assertEqual(split_scenes(text), split_scenes(SAMPLE))
                self.assertEqual(characters(text), ["ANNA", "BEN"])

    def test_uppercase_names_support_accents_and_typographic_apostrophes(self):
        text = "SCENE 1. Dock.\nJOSÉ: Ready.\nO’NEILL: Stand by.\nÉLODIE\nHello.\nJOSÉ: Go."
        self.assertEqual(script.characters(text), ["JOSÉ", "O’NEILL", "ÉLODIE"])

    def test_decomposed_accents_are_normalized_without_duplicate_characters(self):
        self.assertEqual(script.characters("JOSÉ: Ready.\nJOSE\u0301: Go."), ["JOSÉ"])

    def test_single_letter_names_are_valid_but_directions_and_lowercase_are_not(self):
        text = "A: Ready.\n[LIGHTS FADE]\nStage direction: Bell.\nSCENE II\nB: Go."
        self.assertEqual(script.characters(text), ["A", "B"])

    def test_names_are_bounded_at_41_characters(self):
        longest = "X" + "Y" * 40
        self.assertEqual(script.characters(f"{longest}: Hi.\n{longest}Z: Hi."), [longest])

    def test_long_runs_of_leading_spaces_do_not_slow_name_matching(self):
        padding = " " * 50_000
        self.assertEqual(script.characters(f"{padding}not a name\n{padding}ANNA: Hi."), ["ANNA"])


class SpeakersTests(SimpleTestCase):
    def test_each_line_gets_the_character_who_speaks_it(self):
        text = "SCENE 1. Dock.\nANNA: Ready.\nBEN: Stand by.\nANNA: Go."
        self.assertEqual(script.speakers(text), [None, "ANNA", "BEN", "ANNA"])

    def test_a_speech_runs_on_until_a_blank_line_heading_or_next_speaker(self):
        text = "ANNA\nReady when\nyou are.\n\nThe lights fade.\nBEN: Go.\nand again.\nSCENE 2. Road.\nStill dark."
        self.assertEqual(script.speakers(text), ["ANNA", "ANNA", "ANNA", None, None, "BEN", "BEN", None, None])

    def test_names_are_read_as_characters_reads_them(self):
        text = "JOSÉ: Ready.\nnot a name: hi\n[LIGHTS FADE]"
        self.assertEqual(script.speakers(text), ["JOSÉ", "JOSÉ", "JOSÉ"])

    def test_one_entry_per_stored_line(self):
        text = "ANNA: Hi.\r\n\r\nBEN: Bye."
        self.assertEqual(len(script.speakers(text)), len(text.splitlines()))
