from django.test import SimpleTestCase

from productions import script
from productions.models import clean_text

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

    def test_a_trailing_bracketed_direction_is_dropped_from_a_cue(self):
        self.assertEqual(script.speakers("THEO: Where is it?\nMAYA (whispering): Up there.\nOn the shelf."), ["THEO", "MAYA", "MAYA"])

    def test_a_voice_over_cue_with_a_colon(self):
        self.assertEqual(script.speakers("THEO: Hello?\nMAYA (V.O.): I am here."), ["THEO", "MAYA"])

    def test_a_voice_over_cue_alone_on_its_line(self):
        self.assertEqual(script.speakers("MAYA (V.O.)\nI am here."), ["MAYA", "MAYA"])

    def test_a_capitals_cue_that_is_not_a_name_ends_the_speech_and_belongs_to_nobody(self):
        self.assertEqual(script.speakers("THEO: Halt.\nGUARD 1: Who goes there?\nSpeak."), ["THEO", None, None])
        self.assertEqual(script.speakers("THEO: Halt.\nMAYA & THEO: Yes."), ["THEO", None])
        self.assertEqual(script.speakers("THEO: Halt.\nMAYA [ASIDE]: Yes."), ["THEO", None])

    def test_lower_case_before_a_colon_is_speech(self):
        self.assertEqual(script.speakers("MAYA: Listen: I told you.\nHe said: go."), ["MAYA", "MAYA"])

    def test_a_colon_inside_a_direction_never_gives_the_line_to_the_last_speaker(self):
        self.assertNotEqual(script.speakers("THEO: Hi.\nMAYA (to Theo: quietly): Now.")[1], "THEO")

    def test_inner_spaces_in_a_cue_are_collapsed(self):
        self.assertEqual(script.speakers("MAYA  ROSE: Hi."), ["MAYA ROSE"])

    def test_long_runs_inside_a_cue_line_stay_fast(self):
        self.assertEqual(script.speakers("MAYA " + "(" * 50_000 + ": hi"), [None])
        self.assertEqual(script.speakers("MAYA" + " " * 50_000 + "ROSE: hi"), ["MAYA ROSE"])


class CueNameTests(SimpleTestCase):
    def test_doubled_spaces_give_one_character(self):
        self.assertEqual(script.characters("MAYA  ROSE: a\nMAYA ROSE: b"), ["MAYA ROSE"])

    def test_a_bracketed_direction_is_not_part_of_the_name(self):
        self.assertEqual(script.characters("MAYA (WHISPERING): x"), ["MAYA"])

    def test_names_are_stored_unchanged_by_clean_text(self):
        names = script.characters("JOSE\u0301  LUIS: Hi.\nO’NEILL (aside): Yes.\nMARY-ANNE\t  O'HARA: No.\nÉLODIE\nHello.")
        self.assertEqual(names, ["JOSÉ LUIS", "O’NEILL", "MARY-ANNE O'HARA", "ÉLODIE"])
        for name in names:
            self.assertEqual(clean_text(name), name)
