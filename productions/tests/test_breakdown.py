import json
import threading
import unicodedata
import urllib.error
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings

from productions import breakdown
from productions.breakdown import MAX_CHARS, OPENROUTER_URL
from productions.models import AiCall, BreakdownSuggestion, Character, Production, Scene

URLOPEN = "productions.breakdown.urllib.request.urlopen"


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def body(self):
        return json.dumps(self.payload).encode()

    def read(self, amt=None):
        return self.body()[:amt]


class RawResponse(FakeResponse):
    """A response whose body is the given bytes, as sent."""

    def body(self):
        return self.payload


def llm_payload(content):
    return {"choices": [{"message": {"content": content}}]}


def model_reply(scenes):
    return FakeResponse(llm_payload(json.dumps({"scenes": scenes})))


def sent_prompt(urlopen, call=-1):
    return json.loads(urlopen.call_args_list[call].args[0].data.decode())["messages"][1]["content"]


class CharacterModelTests(TestCase):
    def test_character_names_are_unique_per_production_ignoring_case(self):
        user = get_user_model().objects.create_user("dir@example.com")
        production = Production.objects.create(title="Our Town", created_by=user)
        other = Production.objects.create(title="Hamlet", created_by=user)
        Character.objects.create(production=production, name="ANNA")
        Character.objects.create(production=other, name="ANNA")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Character.objects.create(production=production, name="anna")

    def test_names_match_with_the_same_rule_as_the_constraint(self):
        user = get_user_model().objects.create_user("dir@example.com")
        production = Production.objects.create(title="Our Town", created_by=user)
        anna = Character.objects.create(production=production, name="ANNA")
        self.assertEqual(breakdown.character(production, "anna", {}), anna)
        self.assertEqual(Character.objects.count(), 1)
        street = breakdown.character(production, "STRASSE", {})
        sharp_s = breakdown.character(production, "STRAßE", {"strasse": street})
        self.assertNotEqual(street, sharp_s)
        drafts = breakdown.validate({"scenes": [{"number": 1, "characters": ["STRASSE", "STRAßE", "strasse"]}]}, {1})
        self.assertEqual(drafts[1].characters, ["STRASSE", "STRAßE"])


class BatchTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("dir@example.com")
        self.production = Production.objects.create(title="Our Town", created_by=self.user)

    def scenes(self, *lengths):
        for number, length in enumerate(lengths, 1):
            Scene.objects.create(production=self.production, number=number, heading=f"SCENE {number}", text="x" * length)
        return list(self.production.scenes.all())

    def test_a_batch_is_consecutive_scenes_whose_text_fits_the_budget(self):
        scenes = self.scenes(5000, 5000, 2000, 1)
        self.assertEqual([s.number for s in breakdown.next_batch(scenes)], [1, 2, 3])
        self.assertEqual([s.number for s in breakdown.next_batch(scenes[3:])], [4])

    def test_a_scene_over_the_budget_goes_alone(self):
        scenes = self.scenes(MAX_CHARS + 500, 10)
        self.assertEqual([s.number for s in breakdown.next_batch(scenes)], [1])
        self.assertEqual(breakdown.next_batch([]), [])

    @override_settings(OPENROUTER_API_KEY="test-key")
    @patch(URLOPEN)
    def test_a_scene_over_the_budget_is_cut_to_the_budget(self, urlopen):
        Scene.objects.create(production=self.production, number=1, heading="SCENE 1", text="a" * MAX_CHARS + "TAIL")
        Scene.objects.create(production=self.production, number=2, heading="SCENE 2", text="SCENE 2\nBEN: Hi.")
        urlopen.return_value = model_reply([{"number": 1, "characters": ["ANNA"]}])
        result = breakdown.draft_next_batch(self.production, self.user)
        self.assertEqual(result.drafted, [1])
        prompt = sent_prompt(urlopen)
        self.assertIn("a" * MAX_CHARS, prompt)
        self.assertNotIn("TAIL", prompt)
        self.assertNotIn("--- scene 2", prompt)


class ValidateTests(TestCase):
    def test_unknown_scene_numbers_and_wrong_types_are_dropped(self):
        drafts = breakdown.validate({"scenes": [
            {"number": 9, "characters": ["GHOST"]},
            {"number": True, "characters": ["BOOL"]},
            {"number": "1", "characters": ["TEXT"]},
            "not a scene",
            {"number": 1, "characters": "ANNA", "props": ["lamp", 7, None, {"x": 1}], "costumes": "hat",
             "set_pieces": [["door"]], "cues": [
                 {"kind": "lighting", "text": "Lights up"}, {"kind": "smell", "text": "Smoke"},
                 {"kind": "sound"}, "Bell", {"kind": "set", "text": 5}]},
            {"number": 1, "characters": ["SECOND COPY"]},
        ]}, {1, 2})
        self.assertEqual(set(drafts), {1})
        self.assertEqual(drafts[1].characters, [])
        self.assertEqual(drafts[1].suggestions, [("prop", "lamp"), ("lighting_cue", "Lights up")])

    def test_names_are_normalized_trimmed_deduplicated_and_capped(self):
        decomposed = unicodedata.normalize("NFD", "JOSÉ")
        drafts = breakdown.validate({"scenes": [{"number": 1, "characters": [
            "  ANNA  ", "anna", "MARY   ANN", decomposed, "JOSÉ", "", "   ", "N" * 100,
        ]}]}, {1})
        names = drafts[1].characters
        self.assertEqual(names, ["ANNA", "MARY ANN", "JOSÉ", "N" * 80])
        self.assertEqual(unicodedata.normalize("NFC", names[2]), names[2])

    def test_suggestions_are_capped_at_200_characters_and_lists_at_40(self):
        drafts = breakdown.validate({"scenes": [{
            "number": 1,
            "characters": [f"NAME {n}" for n in range(60)],
            "props": ["p" * 300] + [f"prop {n}" for n in range(60)],
            "cues": [{"kind": "sound", "text": f"cue {n}"} for n in range(60)],
        }]}, {1})
        draft = drafts[1]
        self.assertEqual(len(draft.characters), 40)
        props = [text for kind, text in draft.suggestions if kind == "prop"]
        cues = [text for kind, text in draft.suggestions if kind == "sound_cue"]
        self.assertEqual(len(props), 40)
        self.assertEqual(props[0], "p" * 200)
        self.assertEqual(len(cues), 40)

    def test_duplicate_suggestions_are_removed_ignoring_case(self):
        drafts = breakdown.validate({"scenes": [{"number": 1, "props": ["Lamp", "lamp ", "LAMP"], "cues": [
            {"kind": "sound", "text": "Bell"}, {"kind": "sound", "text": "bell"}, {"kind": "lighting", "text": "Bell"}]}]}, {1})
        self.assertEqual(drafts[1].suggestions, [("prop", "Lamp"), ("sound_cue", "Bell"), ("lighting_cue", "Bell")])

    def test_a_reply_of_the_wrong_shape_is_rejected(self):
        for parsed in [[], "text", {"characters": ["ANNA"]}, {"scenes": {"number": 1}}]:
            with self.subTest(parsed=parsed), self.assertRaises(ValueError):
                breakdown.validate(parsed, {1})


@override_settings(OPENROUTER_API_KEY="test-key", OPENROUTER_MODEL="test-model")
class ModelRequestTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("dir@example.com")
        self.production = Production.objects.create(title="Our Town", created_by=self.user)
        Scene.objects.create(production=self.production, number=1, heading="SCENE 1. A room.", text="SCENE 1. A room.\nANNA: Hi.")

    @patch(URLOPEN)
    def test_the_server_posts_to_openrouter_with_the_key_in_the_header_only(self, urlopen):
        urlopen.return_value = model_reply([{"number": 1, "characters": ["ANNA"]}])
        breakdown.draft_next_batch(self.production, self.user)
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, OPENROUTER_URL)
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 20)
        body = json.loads(request.data.decode())
        self.assertEqual(body["model"], "test-model")
        self.assertNotIn("test-key", request.data.decode())
        self.assertIn("JSON only", body["messages"][1]["content"])
        self.assertIn("--- scene 1: SCENE 1. A room.", body["messages"][1]["content"])

    @patch(URLOPEN)
    def test_fenced_json_is_accepted(self, urlopen):
        fenced = '```json\n{"scenes": [{"number": 1, "characters": ["ANNA"], "props": ["Lamp"]}]}\n```'
        urlopen.return_value = FakeResponse(llm_payload(fenced))
        result = breakdown.draft_next_batch(self.production, self.user)
        self.assertEqual(result.by_rules, [])
        self.assertEqual(Scene.objects.get().draft_source, "llm")

    @patch(URLOPEN)
    def test_every_request_sent_is_recorded_even_when_it_fails(self, urlopen):
        urlopen.side_effect = urllib.error.URLError("down")
        breakdown.draft_next_batch(self.production, self.user)
        self.assertEqual(AiCall.objects.filter(user=self.user, production=self.production).count(), 1)

    @override_settings(OPENROUTER_API_KEY="")
    @patch(URLOPEN)
    def test_no_request_and_no_record_without_a_key(self, urlopen):
        result = breakdown.draft_next_batch(self.production, self.user)
        urlopen.assert_not_called()
        self.assertEqual(AiCall.objects.count(), 0)
        self.assertEqual(result.reason, "no_key")


WRONG_TYPES = [5, 1.5, True, None, "text", ["ANNA"], {"name": "ANNA"}]
EXPECTED = {
    "characters": ["ANNA", "BEN"],
    "props": ["Teapot", "Lamp"],
    "costumes": ["Red coat", "Hat"],
    "set_pieces": ["Sofa", "Door"],
    "cues": ["Lights up", "Bell"],
}


def valid_scene():
    return {"number": 1, "characters": ["ANNA", "BEN"], "props": ["Teapot", "Lamp"], "costumes": ["Red coat", "Hat"],
            "set_pieces": ["Sofa", "Door"], "cues": [{"kind": "lighting", "text": "Lights up"}, {"kind": "sound", "text": "Bell"}]}


def wrong_type_cases():
    """(label, scenes list for the reply, field expected to be empty) with one wrong type in each position."""
    for value in WRONG_TYPES:
        for field in EXPECTED:
            scene = valid_scene()
            if field == "cues":
                if not isinstance(value, dict):
                    scene[field].insert(1, value)
                    yield f"cue {value!r}", [scene], None
            elif not isinstance(value, str):
                scene[field].insert(1, value)
                yield f"{field} entry {value!r}", [scene], None
            if not isinstance(value, list):
                scene = valid_scene()
                scene[field] = value
                yield f"{field} as {value!r}", [scene], field
        for key in ("kind", "text"):
            if key == "text" and isinstance(value, str):
                continue
            scene = valid_scene()
            scene["cues"].insert(1, {"kind": "set", "text": "Fly in door", key: value})
            yield f"cue {key} {value!r}", [scene], None
        if not isinstance(value, dict):
            yield f"scene entry {value!r}", [value, valid_scene()], None
        if type(value) is not int:
            yield f"scene number {value!r}", [{"number": value, "characters": ["GHOST"]}, valid_scene()], None


@override_settings(OPENROUTER_API_KEY="test-key", AI_DAILY_CALL_LIMIT=1000)
class WrongTypeTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("dir@example.com")
        self.production = Production.objects.create(title="Our Town", created_by=self.user)
        Scene.objects.create(production=self.production, number=1, heading="SCENE 1", text="SCENE 1\nZED: Hi.")

    def saved(self):
        scene = Scene.objects.get()
        found = {field: [] for field in EXPECTED}
        found["characters"] = [c.name for c in scene.characters.order_by("pk")]
        fields = {"prop": "props", "costume": "costumes", "set": "set_pieces"}
        for suggestion in scene.suggestions.order_by("pk"):
            found[fields.get(suggestion.kind, "cues")].append(suggestion.text)
        return scene.draft_source, found

    def test_a_wrong_type_drops_that_entry_and_keeps_its_neighbours(self):
        cases = list(wrong_type_cases())
        self.assertGreater(len(cases), 60)
        for label, scenes, empty_field in cases:
            with self.subTest(case=label), patch(URLOPEN, return_value=model_reply(scenes)):
                breakdown.clear(self.production)
                breakdown.draft_next_batch(self.production, self.user)
                expected = {field: [] if field == empty_field else texts for field, texts in EXPECTED.items()}
                self.assertEqual(self.saved(), ("llm", expected))


@override_settings(OPENROUTER_API_KEY="test-key", AI_DAILY_CALL_LIMIT=40)
class RequestOutsideTransactionTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("dir@example.com")
        self.production = Production.objects.create(title="Our Town", created_by=self.user)
        for number, name in ((1, "ANNA"), (2, "BEN")):
            Scene.objects.create(production=self.production, number=number, heading=f"SCENE {number}", text=f"SCENE {number}\n{name}: Hi.")
        self.reply = model_reply([{"number": 1, "characters": ["ANNA"], "props": ["Teapot"]},
                                  {"number": 2, "characters": ["BEN"], "props": ["Lamp"]}])

    def test_no_transaction_is_open_during_the_request(self):
        outside = len(connection.atomic_blocks)
        during = []

        def request(*args, **kwargs):
            during.append(len(connection.atomic_blocks))
            return self.reply
        with patch(URLOPEN, side_effect=request):
            breakdown.draft_next_batch(self.production, self.user)
        self.assertEqual(during, [outside])
        self.assertEqual(set(Scene.objects.values_list("draft_source", flat=True)), {"llm"})

    def test_a_script_replaced_during_the_request_gets_nothing_stale(self):
        def request(*args, **kwargs):
            self.production.scenes.all().delete()
            Scene.objects.create(production=self.production, number=1, heading="SCENE 1. New.", text="SCENE 1. New.\nDORA: Hi.")
            return self.reply
        with patch(URLOPEN, side_effect=request):
            result = breakdown.draft_next_batch(self.production, self.user)
        self.assertEqual(result.drafted, [])
        self.assertIn("nothing new was saved", result.message)
        scene = Scene.objects.get()
        self.assertIsNone(scene.drafted_at)
        self.assertFalse(scene.characters.exists())
        self.assertFalse(scene.suggestions.exists())
        self.assertEqual(AiCall.objects.count(), 1)

    def test_scenes_drafted_by_someone_else_during_the_request_are_kept(self):
        def request(*args, **kwargs):
            breakdown.draft_from_script(self.production)
            return self.reply
        with patch(URLOPEN, side_effect=request):
            result = breakdown.draft_next_batch(self.production, self.user)
        self.assertEqual(result.drafted, [])
        self.assertEqual(set(Scene.objects.values_list("draft_source", flat=True)), {"rules"})
        self.assertFalse(BreakdownSuggestion.objects.exists())

    def test_only_scenes_still_undrafted_are_saved(self):
        def request(*args, **kwargs):
            breakdown.draft_from_script(self.production)
            Scene.objects.filter(number=2).update(drafted_at=None, draft_source="")
            return self.reply
        with patch(URLOPEN, side_effect=request):
            result = breakdown.draft_next_batch(self.production, self.user)
        self.assertEqual(result.drafted, [2])
        self.assertEqual(dict(Scene.objects.values_list("number", "draft_source")), {1: "rules", 2: "llm"})
        self.assertEqual(list(BreakdownSuggestion.objects.values_list("text", flat=True)), ["Lamp"])

    def test_an_error_while_saving_keeps_the_request_counted(self):
        with patch(URLOPEN, return_value=self.reply), patch("productions.breakdown._save", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                breakdown.draft_next_batch(self.production, self.user)
        self.assertEqual(AiCall.objects.filter(user=self.user).count(), 1)
        self.assertFalse(Scene.objects.filter(drafted_at__isnull=False).exists())

    @override_settings(AI_DAILY_CALL_LIMIT=1)
    @patch(URLOPEN)
    def test_a_user_at_the_limit_sends_no_request(self, urlopen):
        AiCall.objects.create(user=self.user, production=self.production)
        result = breakdown.draft_next_batch(self.production, self.user)
        urlopen.assert_not_called()
        self.assertEqual(result.reason, "limit")
        self.assertEqual(AiCall.objects.count(), 1)


@skipUnless(connection.vendor == "postgresql", "Needs Postgres row locks; SQLite ignores select_for_update. Runs in CI.")
@override_settings(AI_DAILY_CALL_LIMIT=3)
class DailyLimitConcurrencyTests(TransactionTestCase):
    def test_two_requests_at_once_one_below_the_limit_let_exactly_one_through(self):
        user = get_user_model().objects.create_user("dir@example.com")
        production = Production.objects.create(title="Our Town", created_by=user)
        for _ in range(2):
            AiCall.objects.create(user=user, production=production)
        start, before_insert = threading.Barrier(2), threading.Barrier(2)
        allowed, errors = [], []
        real_create = AiCall.objects.create

        def create_after_both_counted(**kwargs):
            # Without the user lock both threads count, meet here, and both insert; with it the wait times out.
            try:
                before_insert.wait(timeout=2)
            except threading.BrokenBarrierError:
                pass
            return real_create(**kwargs)

        def press():
            try:
                start.wait(timeout=30)
                allowed.append(breakdown._record_call(user, production))
            except Exception as exc:
                errors.append(exc)
            finally:
                connection.close()

        with patch.object(AiCall.objects, "create", side_effect=create_after_both_counted):
            threads = [threading.Thread(target=press) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=60)
        self.assertEqual(errors, [])
        self.assertEqual(sorted(allowed), [False, True])
        self.assertEqual(AiCall.objects.filter(user=user).count(), 3)
