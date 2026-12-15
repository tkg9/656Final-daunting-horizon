import http.client
import json
import socket
import urllib.error
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from productions.breakdown import MAX_CHARS, MAX_REPLY_BYTES
from productions.models import AiCall, BreakdownSuggestion, Character, Membership, Production, ProductionItem, Scene
from productions.script import split_scenes

from .test_breakdown import URLOPEN, FakeResponse, RawResponse, llm_payload, model_reply, sent_prompt

SCRIPT = "SCENE 1. A room.\nANNA: Hi.\nBEN: Hello.\nSCENE 2. A street.\nCARL: Taxi!\nANNA: Wait."
ROLES = ["director", "executive_producer", "stage_manager", "actor", "crew"]


def scene_links():
    """Each link from a scene to a character as (scene number, name), in the order they were made."""
    return list(Scene.characters.through.objects.order_by("scene__number", "pk").values_list("scene__number", "character__name"))


def full_reply():
    return model_reply([
        {"number": 1, "characters": ["ANNA", "BEN"], "props": ["Teapot"], "costumes": ["Red coat"],
         "set_pieces": ["Sofa"], "cues": [{"kind": "lighting", "text": "Lights up"}, {"kind": "sound", "text": "Doorbell"}]},
        {"number": 2, "characters": ["CARL", "ANNA"], "props": ["Umbrella"],
         "cues": [{"kind": "set", "text": "Fly in streetlamp"}]},
    ])


@override_settings(OPENROUTER_API_KEY="", AI_DAILY_CALL_LIMIT=40)
class BreakdownPageTestCase(TestCase):
    def setUp(self):
        User = get_user_model()
        self.users = {role: User.objects.create_user(f"{role}@example.com") for role in ROLES}
        self.outsider = User.objects.create_user("outsider@example.com")
        self.production = Production.objects.create(title="Our Town", created_by=self.users["director"])
        for role, user in self.users.items():
            Membership.objects.create(production=self.production, user=user, role=role)
        self.pk = self.production.pk
        self.url = reverse("breakdown", args=[self.pk])
        self.add_script(SCRIPT)

    def add_script(self, text):
        for scene in split_scenes(text):
            Scene.objects.create(production=self.production, **scene)

    def as_role(self, role):
        self.client.force_login(self.users[role] if role in self.users else self.outsider)
        return self.client

    def draft(self, role="director", **data):
        return self.as_role(role).post(self.url, data)

    def page(self, role="actor"):
        return self.as_role(role).get(self.url)


class AccessTests(BreakdownPageTestCase):
    def test_every_member_can_open_the_page(self):
        for role in ROLES:
            with self.subTest(role=role):
                self.assertEqual(self.page(role).status_code, 200)

    def test_non_member_gets_404_and_logged_out_visitor_goes_to_login(self):
        self.assertEqual(self.page("outsider").status_code, 404)
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(reverse("login")))


class DraftOnDemandTests(BreakdownPageTestCase):
    @override_settings(OPENROUTER_API_KEY="test-key")
    @patch(URLOPEN)
    def test_opening_the_page_never_calls_the_model(self, urlopen):
        for role in ROLES:
            self.page(role)
        urlopen.assert_not_called()
        self.assertFalse(Scene.objects.filter(drafted_at__isnull=False).exists())
        self.assertEqual(AiCall.objects.count(), 0)

    def test_only_directors_and_stage_managers_see_the_draft_button(self):
        for role in ROLES:
            with self.subTest(role=role):
                response = self.page(role)
                if role in ("director", "stage_manager"):
                    self.assertContains(response, "Draft breakdown")
                    self.assertContains(response, "csrfmiddlewaretoken")
                else:
                    self.assertNotContains(response, "Draft breakdown")
                    self.assertNotContains(response, "<form method=\"post\">")

    @override_settings(OPENROUTER_API_KEY="test-key")
    @patch(URLOPEN)
    def test_a_draft_post_from_other_roles_or_outsiders_is_404(self, urlopen):
        for role in ("executive_producer", "actor", "crew", "outsider"):
            for data in ({}, {"action": "restart"}):
                with self.subTest(role=role, data=data):
                    self.assertEqual(self.draft(role, **data).status_code, 404)
        urlopen.assert_not_called()
        self.assertFalse(Scene.objects.filter(drafted_at__isnull=False).exists())
        self.client.logout()
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(reverse("login")))

    def test_drafting_needs_a_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users["director"])
        self.assertEqual(client.post(self.url).status_code, 403)
        self.assertFalse(Scene.objects.filter(drafted_at__isnull=False).exists())

    @override_settings(OPENROUTER_API_KEY="test-key")
    @patch(URLOPEN)
    def test_the_draft_is_saved_and_every_member_sees_it_without_another_request(self, urlopen):
        urlopen.return_value = full_reply()
        response = self.draft("stage_manager")
        self.assertRedirects(response, self.url)
        self.assertEqual(urlopen.call_count, 1)
        for role in ROLES:
            with self.subTest(role=role):
                response = self.page(role)
                self.assertContains(response, "Teapot")
                self.assertContains(response, "Drafted with the model")
        self.page("actor")
        self.assertEqual(urlopen.call_count, 1)
        self.assertEqual(AiCall.objects.count(), 1)

    @override_settings(OPENROUTER_API_KEY="test-key")
    @patch(URLOPEN)
    def test_draft_again_replaces_the_draft_and_keeps_characters(self, urlopen):
        urlopen.return_value = full_reply()
        self.draft()
        anna = Character.objects.get(name="ANNA")
        urlopen.return_value = model_reply([
            {"number": 1, "characters": ["anna", "DORA"], "props": ["Kettle"]},
            {"number": 2, "characters": ["CARL"]},
        ])
        self.assertContains(self.page("director"), "Draft again")
        self.draft("stage_manager", action="restart")
        self.assertEqual(urlopen.call_count, 2)
        scene = Scene.objects.get(number=1)
        self.assertEqual([c.name for c in scene.characters.order_by("pk")], ["ANNA", "DORA"])
        self.assertEqual(Character.objects.get(name="ANNA").pk, anna.pk)
        self.assertTrue(Character.objects.filter(name="BEN").exists())
        texts = set(BreakdownSuggestion.objects.values_list("text", flat=True))
        self.assertEqual(texts, {"Kettle"})
        self.assertNotContains(self.page(), "Teapot")

    @override_settings(OPENROUTER_API_KEY="test-key")
    def test_draft_again_with_a_good_reply_clears_every_scene_and_starts_from_the_first_batch(self):
        self.add_script_scenes(3, MAX_CHARS // 2 + 1, start=3)
        with override_settings(OPENROUTER_API_KEY=""):
            for _ in range(3):
                self.draft()
        self.assertEqual(set(Scene.objects.values_list("draft_source", flat=True)), {"rules"})
        with patch(URLOPEN, side_effect=reply_to_prompt) as urlopen:
            response = self.as_role("director").post(self.url, {"action": "restart"}, follow=True)
            self.assertEqual(urlopen.call_count, 1)
            self.assertContains(response, "Drafted scenes 1 to 3 with the model.")
            self.assertEqual(dict(Scene.objects.filter(drafted_at__isnull=False).values_list("number", "draft_source")),
                             {1: "llm", 2: "llm", 3: "llm"})
            self.assertContains(response, "Drafted 3 of 5 scenes")
            self.assertContains(response, ">Continue<")
            self.draft()
            self.draft()
        self.assertEqual(set(Scene.objects.values_list("draft_source", flat=True)), {"llm"})

    def add_script_scenes(self, count, length, start):
        for number in range(start, start + count):
            text = f"SCENE {number}.\nNAME{number}: " + "x" * length
            Scene.objects.create(production=self.production, number=number, heading=f"SCENE {number}.", text=text)


def reply_to_prompt(request, timeout):
    """A model reply covering exactly the scenes named in the request."""
    prompt = json.loads(request.data.decode())["messages"][1]["content"]
    numbers = [n for n in range(1, 50) if f"--- scene {n}:" in prompt]
    return model_reply([{"number": n, "characters": [f"NAME{n}"], "props": [f"Prop {n}"]} for n in numbers])


@override_settings(OPENROUTER_API_KEY="test-key", AI_DAILY_CALL_LIMIT=40)
class DraftAgainKeepsTheDraftTests(BreakdownPageTestCase):
    def setUp(self):
        super().setUp()
        with patch(URLOPEN, return_value=full_reply()):
            self.draft()
        self.before = self.snapshot()
        self.calls = AiCall.objects.count()

    def snapshot(self):
        links = Scene.characters.through.objects.order_by("pk").values_list("scene__number", "character__name")
        suggestions = BreakdownSuggestion.objects.order_by("pk").values_list("pk", "scene__number", "kind", "text", "item")
        scenes = Scene.objects.order_by("number").values_list("number", "drafted_at", "draft_source")
        return list(scenes), list(links), list(suggestions)

    def restart(self):
        return self.as_role("director").post(self.url, {"action": "restart"}, follow=True)

    def assert_kept(self, response, why, new_calls):
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, why)
        self.assertContains(response, "so the saved draft was kept.")
        self.assertEqual(self.snapshot(), self.before)
        self.assertEqual(AiCall.objects.count(), self.calls + new_calls)

    @override_settings(AI_DAILY_CALL_LIMIT=1)
    @patch(URLOPEN)
    def test_at_the_limit(self, urlopen):
        response = self.restart()
        urlopen.assert_not_called()
        self.assert_kept(response, "You have reached the limit of 1 model requests in 24 hours", 0)

    @override_settings(OPENROUTER_API_KEY="")
    @patch(URLOPEN)
    def test_with_no_key(self, urlopen):
        response = self.restart()
        urlopen.assert_not_called()
        self.assert_kept(response, "No model is set up", 0)

    @patch(URLOPEN, side_effect=urllib.error.URLError("down"))
    def test_after_a_network_error(self, urlopen):
        self.assert_kept(self.restart(), "The model could not be reached or did not return a usable breakdown", 1)

    def test_after_an_unusable_or_empty_reply(self):
        replies = {
            "not json": FakeResponse(llm_payload("Sure! Here is the breakdown.")),
            "no scenes": model_reply([]),
            "unknown scenes only": model_reply([{"number": 9, "characters": ["GHOST"]}]),
        }
        for calls, (name, reply) in enumerate(replies.items(), 1):
            with self.subTest(reply=name), patch(URLOPEN, return_value=reply):
                self.assert_kept(self.restart(), "did not return a usable breakdown", calls)

    def test_a_script_replaced_during_the_request_is_left_alone(self):
        def request(*args, **kwargs):
            self.production.scenes.all().delete()
            Scene.objects.create(production=self.production, number=1, heading="SCENE 1. New.", text="SCENE 1. New.\nDORA: Hi.")
            return full_reply()
        with patch(URLOPEN, side_effect=request):
            response = self.restart()
        self.assertContains(response, "nothing new was saved")
        scene = Scene.objects.get()
        self.assertIsNone(scene.drafted_at)
        self.assertFalse(scene.characters.exists())
        self.assertFalse(BreakdownSuggestion.objects.exists())

    def test_an_ordinary_draft_still_falls_back_to_the_script_text(self):
        Scene.objects.filter(number=2).update(drafted_at=None, draft_source="")
        with override_settings(OPENROUTER_API_KEY=""):
            response = self.as_role("director").post(self.url, follow=True)
        self.assertContains(response, "Drafted scene 2 from the script text, because no model is set up.")
        self.assertEqual(Scene.objects.get(number=2).draft_source, "rules")
        self.assertEqual(Scene.objects.get(number=1).draft_source, "llm")


class ContentTests(BreakdownPageTestCase):
    @override_settings(OPENROUTER_API_KEY="test-key")
    @patch(URLOPEN)
    def test_each_scene_shows_characters_props_costumes_set_pieces_and_cues(self, urlopen):
        urlopen.return_value = full_reply()
        self.draft()
        response = self.page()
        for text in ["Teapot", "Red coat", "Sofa", "Lights up", "Doorbell", "Umbrella", "Fly in streetlamp",
                     "Prop", "Costume", "Set piece", "Lighting cue", "Sound cue", "Set cue"]:
            self.assertContains(response, text)
        scene_one = Scene.objects.get(number=1)
        self.assertEqual([c.name for c in scene_one.characters.order_by("pk")], ["ANNA", "BEN"])
        kinds = set(scene_one.suggestions.values_list("kind", flat=True))
        self.assertEqual(kinds, {"prop", "costume", "set", "lighting_cue", "sound_cue"})

    @override_settings(OPENROUTER_API_KEY="test-key")
    @patch(URLOPEN)
    def test_every_character_is_listed_once_in_order_of_first_appearance(self, urlopen):
        urlopen.return_value = full_reply()
        self.draft()
        response = self.page()
        self.assertEqual([c.name for c in response.context["characters"]], ["ANNA", "BEN", "CARL"])
        self.assertEqual(Character.objects.filter(production=self.production).count(), 3)

    @override_settings(OPENROUTER_API_KEY="test-key")
    @patch(URLOPEN)
    def test_text_from_the_model_is_escaped(self, urlopen):
        urlopen.return_value = model_reply([
            {"number": 1, "characters": ["<script>alert(1)</script>"], "props": ['<img src=x onerror="alert(2)">']},
        ])
        self.draft()
        response = self.page()
        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertNotContains(response, '<img src=x onerror="alert(2)">')
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")

    def test_page_without_a_draft_says_so(self):
        self.assertContains(self.page("actor"), "A director or stage manager drafts it.")
        self.assertContains(self.page("actor"), "Drafted 0 of 2 scenes")


class WholeScriptTests(BreakdownPageTestCase):
    def setUp(self):
        super().setUp()
        self.production.scenes.all().delete()
        # Seven scenes of about 5,000 characters: batches of two, so four batches.
        lines = []
        for number in range(1, 8):
            lines.append(f"SCENE {number}. Place {number}.")
            lines.append(f"SPEAKER{chr(64 + number)}: " + "word " * 1000)
        self.add_script("\n".join(lines))

    @override_settings(OPENROUTER_API_KEY="test-key")
    @patch(URLOPEN)
    def test_a_long_script_is_drafted_one_batch_per_post_until_every_scene_is_done(self, urlopen):
        def reply(request, timeout):
            prompt = json.loads(request.data.decode())["messages"][1]["content"]
            numbers = [n for n in range(1, 8) if f"--- scene {n}:" in prompt]
            return model_reply([{"number": n, "characters": [f"SPEAKER{chr(64 + n)}"]} for n in numbers])
        urlopen.side_effect = reply
        self.assertContains(self.page("director"), "Draft breakdown")
        seen = []
        for expected in (2, 4, 6, 7):
            self.draft()
            seen.append(Scene.objects.filter(drafted_at__isnull=False).count())
            self.assertLessEqual(len(sent_prompt(urlopen)), MAX_CHARS + 2000)
            response = self.page("director")
            self.assertContains(response, f"Drafted {expected} of 7 scenes")
            if expected < 7:
                self.assertContains(response, "Continue")
        self.assertEqual(seen, [2, 4, 6, 7])
        self.assertEqual(urlopen.call_count, 4)
        self.assertNotContains(response, ">Continue<")
        self.assertFalse(Scene.objects.filter(drafted_at__isnull=True).exists())
        self.assertEqual(set(Scene.objects.values_list("draft_source", flat=True)), {"llm"})
        self.assertEqual(len(response.context["characters"]), 7)

    @override_settings(OPENROUTER_API_KEY="test-key")
    @patch(URLOPEN)
    def test_a_post_after_every_scene_is_drafted_does_nothing(self, urlopen):
        for _ in range(4):
            self.draft()
        calls = urlopen.call_count
        response = self.as_role("director").post(self.url, follow=True)
        self.assertContains(response, "Every scene is already drafted.")
        self.assertEqual(urlopen.call_count, calls)


class FallbackTests(BreakdownPageTestCase):
    def assert_drafted_from_script(self, response, reason):
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "from the script text")
        self.assertContains(response, reason)
        for name in ["ANNA", "BEN", "CARL"]:
            self.assertContains(response, name)
        self.assertEqual(set(Scene.objects.values_list("draft_source", flat=True)), {"rules"})
        self.assertFalse(BreakdownSuggestion.objects.exists())

    @patch(URLOPEN)
    def test_without_a_key_the_batch_is_drafted_from_the_script(self, urlopen):
        response = self.as_role("director").post(self.url, follow=True)
        urlopen.assert_not_called()
        self.assert_drafted_from_script(response, "no model is set up")

    @override_settings(OPENROUTER_API_KEY="test-key")
    def test_a_failed_or_unusable_reply_is_drafted_from_the_script(self):
        failures = {
            "network": urllib.error.URLError("down"),
            "http error": urllib.error.HTTPError("u", 500, "err", {}, None),
            "timeout": socket.timeout("slow"),
            "not json": FakeResponse(llm_payload("Sure! Here is the breakdown.")),
            "wrong shape": FakeResponse(llm_payload(json.dumps({"characters": ["ANNA"]}))),
            "no choices": FakeResponse({"error": "busy"}),
            "null content": FakeResponse(llm_payload(None)),
        }
        for name, outcome in failures.items():
            with self.subTest(failure=name), patch(URLOPEN) as urlopen:
                Scene.objects.update(drafted_at=None, draft_source="")
                if isinstance(outcome, Exception):
                    urlopen.side_effect = outcome
                else:
                    urlopen.return_value = outcome
                response = self.as_role("director").post(self.url, follow=True)
                urlopen.assert_called_once()
                self.assert_drafted_from_script(response, "the model did not return a usable breakdown")

    def test_a_key_that_cannot_be_sent_as_a_header_is_drafted_from_the_script(self):
        for key in ("abc\ndef", "abc\rdef", "key€"):
            with self.subTest(key=repr(key)), override_settings(OPENROUTER_API_KEY=key), patch(URLOPEN) as urlopen:
                Scene.objects.update(drafted_at=None, draft_source="")
                AiCall.objects.all().delete()
                response = self.draft()
                urlopen.assert_not_called()
                self.assertRedirects(response, self.url)
                self.assertEqual(set(Scene.objects.values_list("draft_source", flat=True)), {"rules"})
                self.assertEqual(AiCall.objects.count(), 1)

    @override_settings(OPENROUTER_API_KEY="test-key")
    def test_a_dropped_connection_is_drafted_from_the_script(self):
        for error in (http.client.RemoteDisconnected("closed"), http.client.IncompleteRead(b"")):
            with self.subTest(error=type(error).__name__), patch(URLOPEN, side_effect=error):
                Scene.objects.update(drafted_at=None, draft_source="")
                AiCall.objects.all().delete()
                response = self.draft()
                self.assertRedirects(response, self.url)
                self.assertEqual(set(Scene.objects.values_list("draft_source", flat=True)), {"rules"})
                self.assertEqual(AiCall.objects.count(), 1)

    @override_settings(OPENROUTER_API_KEY="test-key")
    def test_a_reply_with_no_scene_from_the_batch_is_a_failure(self):
        for name, scenes in {"no scenes": [], "unknown scenes only": [{"number": 7, "characters": ["GHOST"]}]}.items():
            with self.subTest(reply=name), patch(URLOPEN, return_value=model_reply(scenes)):
                Scene.objects.update(drafted_at=None, draft_source="")
                response = self.as_role("director").post(self.url, follow=True)
                self.assertNotContains(response, "with the model")
                self.assert_drafted_from_script(response, "the model did not return a usable breakdown")

    @override_settings(OPENROUTER_API_KEY="test-key")
    def test_no_reply_body_gives_an_error_page(self):
        good = json.dumps({"scenes": [{"number": 1, "characters": ["ANNA"]}, {"number": 2, "characters": ["CARL"]}]})
        padding = MAX_REPLY_BYTES + 1 - len(json.dumps(llm_payload(good)).encode())
        too_long = json.dumps(llm_payload(good + " " * padding)).encode()
        self.assertEqual(len(too_long), MAX_REPLY_BYTES + 1)
        bodies = {
            "nested content": json.dumps(llm_payload("[" * 100000)).encode(),
            "nested envelope": b"[" * 100000,
            "not utf-8": b"\xff\xfe\xfa",
            "content is a number": json.dumps(llm_payload(7)).encode(),
            "valid but one byte over the size cap": too_long,
        }
        for name, body in bodies.items():
            with self.subTest(body=name), patch(URLOPEN, return_value=RawResponse(body)):
                Scene.objects.update(drafted_at=None, draft_source="")
                AiCall.objects.all().delete()
                response = self.draft()
                self.assertRedirects(response, self.url)
                self.assertEqual(set(Scene.objects.values_list("draft_source", flat=True)), {"rules"})
                self.assertEqual(AiCall.objects.count(), 1)

    @override_settings(OPENROUTER_API_KEY="test-key")
    @patch(URLOPEN)
    def test_a_scene_left_out_of_the_reply_is_drafted_from_the_script(self, urlopen):
        urlopen.return_value = model_reply([{"number": 1, "characters": ["ANNA", "BEN"], "props": ["Teapot"]}])
        response = self.as_role("director").post(self.url, follow=True)
        self.assertContains(response, "Its reply left out scene 2")
        self.assertEqual(Scene.objects.get(number=1).draft_source, "llm")
        scene_two = Scene.objects.get(number=2)
        self.assertEqual(scene_two.draft_source, "rules")
        self.assertEqual(sorted(c.name for c in scene_two.characters.all()), ["ANNA", "CARL"])


@override_settings(OPENROUTER_API_KEY="test-key", AI_DAILY_CALL_LIMIT=2)
class DailyLimitTests(BreakdownPageTestCase):
    def reset(self):
        Scene.objects.update(drafted_at=None, draft_source="")

    @patch(URLOPEN)
    def test_the_request_at_the_limit_goes_to_the_model_and_the_next_does_not(self, urlopen):
        urlopen.return_value = full_reply()
        AiCall.objects.create(user=self.users["director"], production=self.production)
        self.draft()
        self.assertEqual(urlopen.call_count, 1)
        self.assertEqual(Scene.objects.get(number=1).draft_source, "llm")
        self.reset()
        response = self.as_role("director").post(self.url, follow=True)
        self.assertEqual(urlopen.call_count, 1)
        self.assertContains(response, "you have reached the limit of 2 model requests in 24 hours")
        self.assertEqual(set(Scene.objects.values_list("draft_source", flat=True)), {"rules"})
        self.assertEqual(AiCall.objects.filter(user=self.users["director"]).count(), 2)

    @patch(URLOPEN)
    def test_the_limit_is_per_account_and_counts_only_the_last_24_hours(self, urlopen):
        urlopen.return_value = full_reply()
        for _ in range(2):
            AiCall.objects.create(user=self.users["director"], production=self.production)
        old = AiCall.objects.create(user=self.users["stage_manager"], production=self.production)
        AiCall.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(hours=25))
        AiCall.objects.create(user=self.users["stage_manager"], production=self.production)
        self.draft("director")
        self.assertEqual(urlopen.call_count, 0)
        self.reset()
        self.draft("stage_manager")
        self.assertEqual(urlopen.call_count, 1)

    @patch(URLOPEN)
    def test_failed_requests_count_toward_the_limit(self, urlopen):
        urlopen.side_effect = urllib.error.URLError("down")
        self.draft()
        self.reset()
        self.draft()
        self.reset()
        self.draft()
        self.assertEqual(urlopen.call_count, 2)

    def test_the_limit_defaults_to_40(self):
        import importlib
        import os
        from config import settings as config_settings
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AI_DAILY_CALL_LIMIT", None)
            self.assertEqual(importlib.reload(config_settings).AI_DAILY_CALL_LIMIT, 40)
            os.environ["AI_DAILY_CALL_LIMIT"] = "5"
            self.assertEqual(importlib.reload(config_settings).AI_DAILY_CALL_LIMIT, 5)
        importlib.reload(config_settings)


UNSTORABLE = ["\ud800", "\udfff"] + [chr(n) for n in range(0x20)] + ["\x7f"]


@override_settings(OPENROUTER_API_KEY="test-key", AI_DAILY_CALL_LIMIT=1000)
class UnstorableCharacterTests(BreakdownPageTestCase):
    def reply_with(self, bad):
        return model_reply([
            {"number": 1, "characters": [f"AN{bad}NA", bad, "BEN"], "props": [f"Tea{bad}pot", "Lamp"],
             "costumes": [f"Red{bad}coat", "Hat"], "set_pieces": [f"So{bad}fa", "Door"],
             "cues": [{"kind": "sound", "text": f"Bell{bad}rings"}, {"kind": "lighting", "text": "Lights up"}]},
            {"number": 2, "characters": ["CARL"]},
        ])

    def test_surrogates_and_control_characters_are_removed_from_every_text_position(self):
        for bad in UNSTORABLE:
            with self.subTest(character=hex(ord(bad))), patch(URLOPEN, return_value=self.reply_with(bad)):
                Scene.objects.update(drafted_at=None, draft_source="")
                response = self.draft()
                self.assertRedirects(response, self.url)
                scene = Scene.objects.get(number=1)
                self.assertEqual(scene.draft_source, "llm")
                joined = "" if not bad.isspace() else " "
                names = list(Scene.characters.through.objects.filter(scene=scene).order_by("pk").values_list("character__name", flat=True))
                texts = list(scene.suggestions.order_by("pk").values_list("text", flat=True))
                self.assertEqual(names, [f"AN{joined}NA", "BEN"])
                self.assertEqual(texts, [f"Tea{joined}pot", "Lamp", f"Red{joined}coat", "Hat", f"So{joined}fa", "Door",
                                         f"Bell{joined}rings", "Lights up"])
                for text in names + texts:
                    self.assertNotIn(bad, text)


class ScriptReplacementTests(BreakdownPageTestCase):
    def test_replacing_the_script_removes_the_draft_and_keeps_characters(self):
        self.draft()
        anna = Character.objects.get(name="ANNA")
        scene = Scene.objects.get(number=1)
        BreakdownSuggestion.objects.create(scene=scene, kind="prop", text="Teapot")
        self.as_role("director").post(reverse("script-upload", args=[self.pk]), {"script": "SCENE 1. New.\nDORA: Hi."})
        self.assertFalse(BreakdownSuggestion.objects.exists())
        self.assertFalse(Scene.objects.filter(drafted_at__isnull=False).exists())
        self.assertEqual(scene_links(), [(1, "DORA")])
        self.assertTrue(Character.objects.filter(pk=anna.pk).exists())
        response = self.page()
        self.assertContains(response, "Drafted 0 of 1 scene")
        self.draft()
        self.assertEqual([c.name for c in self.page().context["characters"]], ["DORA", "ANNA", "BEN", "CARL"])


class SpeakersOnSaveTests(BreakdownPageTestCase):
    """Saving a script makes its speaking characters at once, so the Cast page is filled before any draft."""

    def save(self, text):
        return self.as_role("director").post(reverse("script-upload", args=[self.pk]), {"script": text})

    @override_settings(OPENROUTER_API_KEY="test-key")
    def test_saving_a_script_links_each_scene_to_its_speakers_without_the_model(self):
        with patch(URLOPEN) as urlopen:
            self.save("SCENE 1. Here.\nDORA: Hi.\n\nEVE\nHello.\nSCENE 2. There.\nDORA: Bye.")
        urlopen.assert_not_called()
        self.assertEqual(scene_links(), [(1, "DORA"), (1, "EVE"), (2, "DORA")])
        self.assertEqual(list(Character.objects.order_by("pk").values_list("name", flat=True)), ["DORA", "EVE"])

    def test_the_scenes_stay_undrafted_so_a_draft_can_still_be_made(self):
        self.save("SCENE 1. Here.\nDORA: Hi.")
        self.assertFalse(Scene.objects.filter(drafted_at__isnull=False).exists())
        self.assertContains(self.page(), "Drafted 0 of 1 scene")
        self.draft()
        self.assertEqual(scene_links(), [(1, "DORA")])
        self.assertEqual(Scene.objects.get().draft_source, "rules")

    def test_the_cast_page_lists_them_and_an_actor_can_be_cast_at_once(self):
        cast = reverse("cast", args=[self.pk])
        self.assertContains(self.as_role("director").get(cast), "No characters yet.")
        self.save("SCENE 1. Here.\nDORA: Hi.")
        response = self.as_role("director").get(cast)
        self.assertNotContains(response, "No characters yet.")
        self.assertContains(response, "DORA")

    def test_a_name_still_in_the_new_script_keeps_its_actor(self):
        self.save("SCENE 1. Here.\nDORA: Hi.")
        actor = Membership.objects.get(production=self.production, role="actor")
        Character.objects.filter(name="DORA").update(actor=actor)
        self.save("SCENE 1. Again.\nEVE: Hi.\nDora: not a cue.\nDORA: Hello again.")
        self.assertEqual(scene_links(), [(1, "EVE"), (1, "DORA")])
        self.assertEqual(Character.objects.get(name="DORA").actor, actor)

    def test_linking_speakers_runs_the_same_queries_however_many_speakers(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from productions.breakdown import link_speakers
        counts = []
        for size, tag in ((3, "X"), (60, "Y")):
            self.production.scenes.all().delete()
            self.add_script("\n".join(f"SCENE {n}. Here.\nNAME{chr(65 + n % 26)}{chr(65 + n // 26)}{tag}: Hi." for n in range(size)))
            with CaptureQueriesContext(connection) as queries:
                link_speakers(self.production)
            counts.append(len(queries.captured_queries))
            self.assertEqual(Character.objects.filter(name__endswith=tag).count(), size)
        self.assertEqual(counts[0], counts[1])

    def test_drafting_again_keeps_the_speakers_of_scenes_not_yet_redrafted(self):
        self.save("SCENE 1. Here.\nDORA: Hi.\nSCENE 2. There.\nEVE: Bye.")
        self.draft()
        with patch("productions.breakdown.next_batch", side_effect=lambda scenes: scenes[:1]), patch(URLOPEN, return_value=model_reply([{"number": 1, "characters": ["DORA"]}])), \
                override_settings(OPENROUTER_API_KEY="test-key"):
            self.as_role("director").post(self.url, {"action": "restart"})
        self.assertEqual(scene_links(), [(1, "DORA"), (2, "EVE")])

    def test_a_script_with_no_cues_makes_no_characters(self):
        self.save("SCENE 1. Here.\nA quiet room. Nobody speaks.")
        self.assertFalse(Character.objects.exists())
        self.assertEqual(scene_links(), [])

    def test_a_character_only_in_a_scene_not_yet_drafted_is_marked_so(self):
        self.save("SCENE 1. Here.\nDORA: Hi.\nSCENE 2. There.\nEVE: Bye.")
        Scene.objects.filter(number=1).update(drafted_at=timezone.now(), draft_source="rules")
        characters = {c.name: c.in_draft for c in self.page().context["characters"]}
        self.assertEqual(characters, {"DORA": True, "EVE": False})


class QueryCountTests(BreakdownPageTestCase):
    def test_the_page_makes_a_fixed_number_of_queries(self):
        self.production.scenes.all().delete()
        self.add_script("\n".join(f"SCENE {n}.\nANNA{chr(65 + n)}: Hi.\nBEN: Yo." for n in range(1, 13)))
        self.draft()
        for scene in Scene.objects.all():
            BreakdownSuggestion.objects.create(scene=scene, kind="prop", text=f"Prop {scene.number}")
            BreakdownSuggestion.objects.create(scene=scene, kind="sound_cue", text=f"Cue {scene.number}")
        item = ProductionItem.objects.create(production=self.production, name="Prop 1", kind="prop")
        BreakdownSuggestion.objects.filter(text="Prop 1").update(item=item)
        self.page("stage_manager")
        with self.assertNumQueries(8):
            response = self.client.get(self.url)
        self.assertContains(response, "In tracker")


class SuggestionTests(BreakdownPageTestCase):
    def setUp(self):
        super().setUp()
        with override_settings(OPENROUTER_API_KEY="test-key"), patch(URLOPEN, return_value=full_reply()):
            self.draft()
        self.prop = BreakdownSuggestion.objects.get(text="Teapot")
        self.costume = BreakdownSuggestion.objects.get(text="Red coat")
        self.set_piece = BreakdownSuggestion.objects.get(text="Sofa")
        self.cue = BreakdownSuggestion.objects.get(text="Lights up")

    def remove_url(self, suggestion):
        return reverse("breakdown-suggestion-remove", args=[self.pk, suggestion.pk])

    def track_url(self, suggestion):
        return reverse("breakdown-suggestion-track", args=[self.pk, suggestion.pk])

    def test_directors_and_stage_managers_can_remove_any_suggestion(self):
        for role, suggestion in (("director", self.prop), ("stage_manager", self.cue)):
            with self.subTest(role=role):
                response = self.as_role(role).post(self.remove_url(suggestion))
                self.assertRedirects(response, self.url + "#scene-1")
                self.assertFalse(BreakdownSuggestion.objects.filter(pk=suggestion.pk).exists())
        response = self.page("director")
        self.assertNotContains(response, "Teapot")
        self.assertNotContains(response, "Lights up")
        self.assertContains(response, "Red coat")

    def test_only_editors_see_remove_buttons(self):
        self.assertContains(self.page("director"), self.remove_url(self.prop))
        for role in ("executive_producer", "actor", "crew"):
            with self.subTest(role=role):
                self.assertNotContains(self.page(role), self.remove_url(self.prop))

    def test_a_stage_manager_adds_a_prop_costume_or_set_piece_to_items_and_tasks(self):
        for suggestion, kind in ((self.prop, "prop"), (self.costume, "costume"), (self.set_piece, "set")):
            with self.subTest(kind=kind):
                response = self.as_role("stage_manager").post(self.track_url(suggestion))
                self.assertRedirects(response, self.url + "#scene-1")
                suggestion.refresh_from_db()
                item = suggestion.item
                self.assertEqual((item.production, item.name, item.kind, item.status), (self.production, suggestion.text, kind, "needed"))
        response = self.page("actor")
        self.assertContains(response, "In tracker", count=3)
        items = self.as_role("actor").get(reverse("item-list", args=[self.pk]))
        for name in ("Teapot", "Red coat", "Sofa"):
            self.assertContains(items, name)
        self.assertContains(items, "Needed", count=3)

    def test_pressing_add_again_creates_nothing(self):
        self.as_role("stage_manager").post(self.track_url(self.prop))
        response = self.as_role("stage_manager").post(self.track_url(self.prop), follow=True)
        self.assertEqual(ProductionItem.objects.count(), 1)
        self.assertContains(response, "Teapot is already in Items &amp; tasks.")
        self.assertNotContains(response, self.track_url(self.prop))

    def redraft(self):
        with override_settings(OPENROUTER_API_KEY="test-key"), patch(URLOPEN, return_value=full_reply()):
            self.draft("director", action="restart")
        return BreakdownSuggestion.objects.get(text="Teapot")

    def test_draft_again_keeps_the_tracker_link(self):
        self.as_role("stage_manager").post(self.track_url(self.prop))
        item = ProductionItem.objects.get()
        teapot = self.redraft()
        self.assertNotEqual(teapot.pk, self.prop.pk)
        self.assertEqual(teapot.item, item)
        response = self.page("stage_manager")
        self.assertContains(response, "In tracker", count=1)
        self.assertNotContains(response, self.track_url(teapot))
        self.as_role("stage_manager").post(self.track_url(teapot))
        self.assertEqual(ProductionItem.objects.filter(name="Teapot").count(), 1)

    def test_an_item_made_in_the_tracker_is_linked_by_kind_and_name(self):
        teapot = ProductionItem.objects.create(production=self.production, name="  teapot ", kind="prop")
        ProductionItem.objects.create(production=self.production, name="Sofa", kind="prop")
        other = Production.objects.create(title="Hamlet", created_by=self.users["director"])
        ProductionItem.objects.create(production=other, name="Red coat", kind="costume")
        suggestion = self.redraft()
        self.assertEqual(suggestion.item, teapot)
        self.assertIsNone(BreakdownSuggestion.objects.get(text="Sofa").item)
        self.assertIsNone(BreakdownSuggestion.objects.get(text="Red coat").item)

    def test_add_reuses_a_matching_item_instead_of_creating_one(self):
        teapot = ProductionItem.objects.create(production=self.production, name="TEAPOT", kind="prop")
        response = self.as_role("stage_manager").post(self.track_url(self.prop), follow=True)
        self.prop.refresh_from_db()
        self.assertEqual(self.prop.item, teapot)
        self.assertEqual(ProductionItem.objects.count(), 1)
        self.assertContains(response, "Teapot is already in Items &amp; tasks.")
        self.assertContains(response, "In tracker", count=1)

    def test_item_names_are_normalised_like_suggestion_text(self):
        coat = ProductionItem.objects.create(production=self.production, name=" red   COAT ", kind="costume")
        cafe = ProductionItem.objects.create(production=self.production, name="Café\ttable", kind="set")
        self.as_role("stage_manager").post(self.track_url(self.costume))
        self.costume.refresh_from_db()
        self.assertEqual(self.costume.item, coat)
        reply = model_reply([{"number": 1, "characters": ["ANNA"], "set_pieces": ["Café table"]}])
        with override_settings(OPENROUTER_API_KEY="test-key"), patch(URLOPEN, return_value=reply):
            self.draft("director", action="restart")
        self.assertEqual(BreakdownSuggestion.objects.get(text="Café table").item, cafe)
        self.assertEqual(ProductionItem.objects.count(), 2)

    def test_the_oldest_of_two_matching_items_is_linked(self):
        oldest = ProductionItem.objects.create(production=self.production, name="Teapot", kind="prop")
        ProductionItem.objects.create(production=self.production, name="teapot", kind="prop")
        self.as_role("stage_manager").post(self.track_url(self.prop))
        self.prop.refresh_from_db()
        self.assertEqual(self.prop.item, oldest)
        self.assertEqual(self.redraft().item, oldest)
        self.assertEqual(ProductionItem.objects.count(), 2)

    def test_only_stage_managers_see_and_use_the_add_button(self):
        self.assertContains(self.page("stage_manager"), self.track_url(self.prop))
        for role in ("director", "executive_producer", "actor", "crew", "outsider"):
            with self.subTest(role=role):
                if role != "outsider":
                    self.assertNotContains(self.page(role), self.track_url(self.prop))
                self.assertEqual(self.as_role(role).post(self.track_url(self.prop)).status_code, 404)
        self.assertEqual(ProductionItem.objects.count(), 0)

    def test_cue_suggestions_have_no_add_button_and_cannot_be_added(self):
        self.assertNotContains(self.page("stage_manager"), self.track_url(self.cue))
        self.assertEqual(self.as_role("stage_manager").post(self.track_url(self.cue)).status_code, 404)
        self.assertEqual(ProductionItem.objects.count(), 0)

    def test_other_roles_and_outsiders_cannot_remove(self):
        for role in ("executive_producer", "actor", "crew", "outsider"):
            with self.subTest(role=role):
                self.assertEqual(self.as_role(role).post(self.remove_url(self.prop)).status_code, 404)
        self.assertTrue(BreakdownSuggestion.objects.filter(pk=self.prop.pk).exists())

    def test_logged_out_visitors_go_to_login_and_get_is_refused(self):
        for url in (self.remove_url(self.prop), self.track_url(self.prop)):
            with self.subTest(url=url):
                self.client.logout()
                response = self.client.post(url)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response["Location"].startswith(reverse("login")))
                self.assertEqual(self.as_role("stage_manager").get(url).status_code, 405)
        self.assertTrue(BreakdownSuggestion.objects.filter(pk=self.prop.pk, item__isnull=True).exists())

    def test_a_suggestion_from_another_production_is_404(self):
        other = Production.objects.create(title="Hamlet", created_by=self.users["director"])
        scene = Scene.objects.create(production=other, number=1, heading="SCENE 1", text="SCENE 1")
        foreign = BreakdownSuggestion.objects.create(scene=scene, kind="prop", text="Skull")
        for url in (self.remove_url(foreign), self.track_url(foreign)):
            with self.subTest(url=url):
                self.assertEqual(self.as_role("stage_manager").post(url).status_code, 404)
        self.assertTrue(BreakdownSuggestion.objects.filter(pk=foreign.pk, item__isnull=True).exists())
        self.assertEqual(ProductionItem.objects.count(), 0)

    def test_suggestion_writes_need_a_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users["stage_manager"])
        self.assertEqual(client.post(self.track_url(self.prop)).status_code, 403)
        self.assertEqual(client.post(self.remove_url(self.prop)).status_code, 403)
        self.assertTrue(BreakdownSuggestion.objects.filter(pk=self.prop.pk, item__isnull=True).exists())
