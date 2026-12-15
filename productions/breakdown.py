"""Script breakdown, drafted one batch of scenes per request and saved.

draft_next_batch() drafts the next batch of undrafted scenes. When
OPENROUTER_API_KEY is set and the account is under AI_DAILY_CALL_LIMIT, the
batch goes to OpenRouter and the JSON reply is validated before it is saved.
Otherwise, and whenever that call or its reply fails, the batch is drafted from
the script parser in script.py, except on a restart (Draft again), where the
saved draft is kept instead. This is the only module that calls the model.
The request runs with no transaction open: the batch is chosen under a short
production lock, the request is counted under a short lock on the user's row,
and the result is saved under the production lock again, skipping scenes that
were replaced or drafted meanwhile. saved_draft() reads the saved breakdown back.
"""
import http.client
import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Value
from django.db.models.functions import Lower
from django.utils import timezone

from . import script
from .models import AiCall, BreakdownSuggestion, Character, Production, ProductionItem, Scene, clean_text

logger = logging.getLogger(__name__)

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-4o-mini"
MAX_CHARS = 12000
MAX_NAME_CHARS = 80
MAX_TEXT_CHARS = 200
MAX_ENTRIES = 40
MAX_REPLY_BYTES = 200_000
SUGGESTION_LISTS = {"props": "prop", "costumes": "costume", "set_pieces": "set"}
CUE_KINDS = {"lighting": "lighting_cue", "sound": "sound_cue", "set": "set_cue"}
NETWORK_FAILURES = (OSError, http.client.HTTPException)
SceneLink = Scene.characters.through
KEPT_BECAUSE = {
    "no_key": "No model is set up",
    "limit": "You have reached the limit of {limit} model requests in 24 hours",
    "failed": "The model could not be reached or did not return a usable breakdown",
}


@dataclass
class Draft:
    source: str
    characters: list
    suggestions: list = field(default_factory=list)


@dataclass
class BatchResult:
    drafted: list = field(default_factory=list)
    by_rules: list = field(default_factory=list)
    reason: str = ""
    kept: bool = False

    @property
    def message(self):
        if self.kept:
            return KEPT_BECAUSE[self.reason].format(limit=settings.AI_DAILY_CALL_LIMIT) + ", so the saved draft was kept."
        if self.reason == "stale":
            return "The script changed or someone else drafted these scenes during the request, so nothing new was saved."
        if not self.drafted:
            return "Every scene is already drafted."
        done = _scene_list(self.drafted)
        if not self.by_rules:
            return f"Drafted {done} with the model."
        if self.reason == "no_key":
            return f"Drafted {done} from the script text, because no model is set up."
        if self.reason == "limit":
            return (f"Drafted {done} from the script text, because you have reached the limit of "
                    f"{settings.AI_DAILY_CALL_LIMIT} model requests in 24 hours.")
        if self.reason == "failed":
            return f"Drafted {done} from the script text, because the model did not return a usable breakdown."
        return f"Drafted {done} with the model. Its reply left out {_scene_list(self.by_rules)}, so the script text was used there."


def draft_next_batch(production, user, restart=False):
    """Choose a batch, ask the model with no transaction open, then save the scenes that are still undrafted.

    On a restart the saved draft is cleared only once the model has given a usable reply for the first batch.
    """
    with transaction.atomic():
        _lock(production)
        restart = restart and production.scenes.filter(drafted_at__isnull=False).exists()
        batch = next_batch(production.scenes.all() if restart else production.scenes.filter(drafted_at__isnull=True))
    if not batch:
        return BatchResult()
    replies, reason = _ask_model(batch, production, user)
    if restart and reason:
        return BatchResult(reason=reason, kept=True)
    with transaction.atomic():
        _lock(production)
        still_there = production.scenes.filter(pk__in=[s.pk for s in batch])
        if restart and still_there.exists():
            clear(production)
            link_speakers(production)
        undrafted = set(still_there.filter(drafted_at__isnull=True).values_list("pk", flat=True))
        scenes = [scene for scene in batch if scene.pk in undrafted]
        drafts = {scene.number: replies.get(scene.number) or _from_rules(scene) for scene in scenes}
        _save(production, scenes, drafts)
    if not scenes:
        return BatchResult(reason="stale")
    return BatchResult(
        drafted=[scene.number for scene in scenes],
        by_rules=[number for number, draft in drafts.items() if draft.source == "rules"],
        reason=reason,
    )


def saved_draft(production):
    """Scenes with .cast and .suggestion_list, and every character, those in the draft first in order of first appearance."""
    scenes = list(production.scenes.defer("text"))
    by_pk = {scene.pk: scene for scene in scenes}
    for scene in scenes:
        scene.cast, scene.suggestion_list = [], []
    first_seen = {}
    # _save inserts links in reply order, so link order within a scene is order of appearance.
    for link in SceneLink.objects.filter(scene__production=production).select_related("character").order_by("scene__number", "pk"):
        by_pk[link.scene_id].cast.append(link.character.name)
        if by_pk[link.scene_id].drafted_at:
            first_seen.setdefault(link.character_id, len(first_seen))
    for suggestion in BreakdownSuggestion.objects.filter(scene__production=production):
        by_pk[suggestion.scene_id].suggestion_list.append(suggestion)
    characters = list(production.characters.all())
    for character in characters:
        character.in_draft = character.pk in first_seen
    characters.sort(key=lambda c: (not c.in_draft, first_seen.get(c.pk, 0), c.pk))
    return scenes, characters


def draft_from_script(production):
    """Draft every undrafted scene from the script text. Never calls the model."""
    with transaction.atomic():
        _lock(production)
        scenes = list(production.scenes.filter(drafted_at__isnull=True))
        _save(production, scenes, {scene.number: _from_rules(scene) for scene in scenes})


def link_speakers(production):
    """Link each scene to the characters its text cues, creating them. The scenes stay undrafted. Never calls the model."""
    speakers = [(scene.pk, name) for scene in production.scenes.all() for name in _from_rules(scene).characters]
    known = {c.name.lower() for c in production.characters.all()}
    new = {}
    for _, name in speakers:
        if name.lower() not in known:
            new.setdefault(name.lower(), name)
    Character.objects.bulk_create([Character(production=production, name=name) for name in new.values()], ignore_conflicts=True)
    by_name = {c.name.lower(): c.pk for c in production.characters.all()}
    SceneLink.objects.bulk_create([SceneLink(scene_id=pk, character_id=by_name[name.lower()]) for pk, name in speakers])


def _lock(production):
    # Serialize drafting per production, as script replacement does.
    Production.objects.select_for_update().only("pk").get(pk=production.pk)


def clear(production):
    SceneLink.objects.filter(scene__production=production).delete()
    BreakdownSuggestion.objects.filter(scene__production=production).delete()
    production.scenes.update(drafted_at=None, draft_source="")


def next_batch(scenes):
    batch, size = [], 0
    for scene in scenes:
        if batch and size + len(scene.text) > MAX_CHARS:
            break
        batch.append(scene)
        size += len(scene.text)
    return batch


def calls_in_last_day(user):
    return AiCall.objects.filter(user=user, created_at__gte=timezone.now() - timedelta(hours=24)).count()


def validate(parsed, numbers):
    """Turn the model's parsed JSON into drafts for known scene numbers. Raises ValueError on the wrong shape."""
    if not isinstance(parsed, dict) or not isinstance(parsed.get("scenes"), list):
        raise ValueError("model JSON must be an object with a scenes list")
    drafts = {}
    for item in parsed["scenes"]:
        if not isinstance(item, dict):
            continue
        number = item.get("number")
        if type(number) is not int or number not in numbers or number in drafts:
            continue
        suggestions = []
        for key, kind in SUGGESTION_LISTS.items():
            suggestions += [(kind, text) for text in _unique(item.get(key), MAX_TEXT_CHARS)]
        drafts[number] = Draft("llm", _unique(item.get("characters"), MAX_NAME_CHARS), suggestions + _cues(item.get("cues")))
    return drafts


def _cues(values):
    found, seen = [], set()
    for cue in _as_list(values):
        kind = cue.get("kind") if isinstance(cue, dict) else None
        if not isinstance(kind, str) or kind not in CUE_KINDS:
            continue
        text = _clean(cue.get("text"), MAX_TEXT_CHARS)
        if text and (kind, text.lower()) not in seen:
            seen.add((kind, text.lower()))
            found.append((CUE_KINDS[kind], text))
        if len(found) == MAX_ENTRIES:
            break
    return found


def _ask_model(batch, production, user):
    key = (settings.OPENROUTER_API_KEY or "").strip()
    if not key:
        return {}, "no_key"
    if not _record_call(user, production):
        return {}, "limit"
    try:
        body = _chat(key, _prompt(batch))
    except (*NETWORK_FAILURES, ValueError) as exc:
        logger.warning("Breakdown model request failed for production %s: %s", production.pk, type(exc).__name__)
        return {}, "failed"
    replies = _read_reply(body, {scene.number for scene in batch})
    return (replies, "") if replies else ({}, "failed")


def _record_call(user, production):
    """Record one model request if the user is under the daily limit. The user's row lock serializes the count."""
    with transaction.atomic():
        get_user_model().objects.select_for_update().only("pk").get(pk=user.pk)
        if calls_in_last_day(user) >= settings.AI_DAILY_CALL_LIMIT:
            return False
        AiCall.objects.create(user=user, production=production)
    return True


def _from_rules(scene):
    return Draft("rules", _unique(script.characters(scene.text), MAX_NAME_CHARS))


def character(production, name, known):
    """The production's character with this name, matched as the unique constraint does (lower case); known caches them."""
    if name.lower() not in known:
        try:
            with transaction.atomic():
                known[name.lower()] = Character.objects.create(production=production, name=name)
        except IntegrityError:
            known[name.lower()] = production.characters.alias(lower_name=Lower("name")).get(lower_name=Lower(Value(name)))
    return known[name.lower()]


def tracker_items(production):
    """The production's props, costumes and set items, keyed the way a suggestion is matched to one; the oldest wins."""
    items = {}
    for item in production.items.filter(kind__in=BreakdownSuggestion.TRACKABLE_KINDS).order_by("pk"):
        items.setdefault(_item_key(item.kind, item.name), item)
    return items


def matching_item(items, kind, text):
    return items.get(_item_key(kind, text))


def _item_key(kind, name):
    return kind, _clean(name, MAX_TEXT_CHARS).lower()


def add_to_tracker(production, suggestion):
    """Link the suggestion to a matching item, creating one as Needed if there is none. Call with the production locked."""
    item = matching_item(tracker_items(production), suggestion.kind, suggestion.text)
    created = item is None
    if created:
        item = ProductionItem.objects.create(production=production, name=suggestion.text, kind=suggestion.kind, status="needed")
    suggestion.item = item
    suggestion.save(update_fields=["item"])
    return created


def _save(production, scenes, drafts):
    known = {c.name.lower(): c for c in production.characters.all()}
    items = tracker_items(production)
    links, suggestions, now = [], [], timezone.now()
    for scene in scenes:
        draft = drafts[scene.number]
        for name in draft.characters:
            links.append(SceneLink(scene_id=scene.pk, character_id=character(production, name, known).pk))
        suggestions += [
            BreakdownSuggestion(scene=scene, kind=kind, text=text, item=matching_item(items, kind, text))
            for kind, text in draft.suggestions
        ]
        scene.drafted_at = now
        scene.draft_source = draft.source
    SceneLink.objects.filter(scene__in=scenes).delete()
    BreakdownSuggestion.objects.filter(scene__in=scenes).delete()
    SceneLink.objects.bulk_create(links)
    BreakdownSuggestion.objects.bulk_create(suggestions)
    Scene.objects.bulk_update(scenes, ["drafted_at", "draft_source"])


def _as_list(value):
    return value if isinstance(value, list) else []


def _clean(value, limit):
    """Model or script text made storable by clean_text, then cut to limit: nobody is there to correct it, unlike a typed name, which is refused."""
    if not isinstance(value, str):
        return ""
    return clean_text(value)[:limit].strip()


def _unique(values, limit):
    found, seen = [], set()
    for value in _as_list(values):
        text = _clean(value, limit)
        if text and text.lower() not in seen:
            seen.add(text.lower())
            found.append(text)
        if len(found) == MAX_ENTRIES:
            break
    return found


def _scene_list(numbers):
    if len(numbers) == 1:
        return f"scene {numbers[0]}"
    if numbers == list(range(numbers[0], numbers[-1] + 1)):
        return f"scenes {numbers[0]} to {numbers[-1]}"
    return "scenes " + ", ".join(str(n) for n in numbers)


def _prompt(scenes):
    chunks = [f"--- scene {scene.number}: {scene.heading}\n{scene.text[:MAX_CHARS]}" for scene in scenes]
    return (
        "Break down these scenes from a play script. Reply with JSON only, in this shape: "
        '{"scenes": [{"number": 1, "characters": ["NAME"], "props": ["..."], "costumes": ["..."], '
        '"set_pieces": ["..."], "cues": [{"kind": "lighting|sound|set", "text": "..."}]}]}. '
        "Include every scene number given and no others. characters lists who speaks in the scene, "
        "with names as written in the script. props, costumes and set_pieces list what the scene needs. "
        "Each cue has a kind of lighting, sound or set and a short text. Keep every entry short.\n\n"
        + "\n\n".join(chunks)
    )


def _chat(key, prompt):
    payload = {
        "model": settings.OPENROUTER_MODEL or DEFAULT_MODEL,
        "messages": [
            {"role": "system", "content": "You break down play scripts for a stage manager. You reply with JSON only."},
            {"role": "user", "content": prompt},
        ],
    }
    request = urllib.request.Request(
        OPENROUTER_URL,
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": _header_value(f"Bearer {key}"),
            "Content-Type": "application/json",
        },
        method="POST",
    )
    # The timeout applies to each connect and read, not to the whole request.
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read(MAX_REPLY_BYTES + 1)


def _header_value(value):
    """The value, if http.client can send it as a header; otherwise ValueError."""
    if "\r" in value or "\n" in value:
        raise ValueError("header value contains a line break")
    value.encode("latin-1")
    return value


def _read_reply(body, numbers):
    """Validated drafts from the raw response body, or None if any step fails. The body is untrusted."""
    try:
        if len(body) > MAX_REPLY_BYTES:
            raise ValueError("reply longer than MAX_REPLY_BYTES")
        text = json.loads(body.decode())["choices"][0]["message"]["content"].strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[-1]
            text = text.rsplit("```", 1)[0]
        return validate(json.loads(text), numbers)
    except Exception as exc:
        logger.warning("Breakdown model reply was not usable: %s", type(exc).__name__)
        return None
