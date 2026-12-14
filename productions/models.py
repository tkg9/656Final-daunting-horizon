import unicodedata

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import models, transaction
from django.db.models.functions import Lower
from django.utils import timezone

from . import script

EDITOR_ROLES = ("director", "stage_manager")
ADMIN_ROLES = ("director", "executive_producer")
PROGRAM_ROLES = ("director", "executive_producer", "stage_manager")


def clean_text(value):
    """Names and item text made storable: no surrogates or control characters, NFC, whitespace collapsed and trimmed."""
    value = "".join(c for c in value if c.isspace() or unicodedata.category(c) not in ("Cs", "Cc"))
    return " ".join(unicodedata.normalize("NFC", value).split())


def clean_paragraphs(value):
    """Longer typed text with its line breaks kept: each line as clean_text makes it, runs of blank lines made one, ends trimmed."""
    lines = []
    for line in value.splitlines():
        line = clean_text(line)
        if line or (lines and lines[-1]):
            lines.append(line)
    return "\n".join(lines).strip()


class Production(models.Model):
    DIRECTOR_NOTE_MAX_LENGTH = 3000

    title = models.CharField(max_length=200)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    tagline = models.CharField(max_length=200, blank=True)
    synopsis = models.TextField(max_length=3000, blank=True)
    venue = models.CharField(max_length=200, blank=True)
    opening_date = models.DateField(null=True, blank=True)
    closing_date = models.DateField(null=True, blank=True)
    ticket_url = models.URLField(max_length=200, blank=True, validators=[URLValidator(schemes=["http", "https"])])
    poster = models.BinaryField(null=True, blank=True)
    poster_updated_at = models.DateTimeField(null=True, blank=True)
    info_updated_at = models.DateTimeField(null=True, blank=True)
    info_updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    director_note = models.TextField(max_length=DIRECTOR_NOTE_MAX_LENGTH, blank=True)

    def __str__(self):
        return self.title

    @property
    def has_poster(self):
        return self.poster_updated_at is not None

    @property
    def has_info(self):
        return any([self.tagline, self.synopsis, self.venue, self.opening_date, self.closing_date, self.ticket_url, self.has_poster, self.director_note])

    def set_poster(self, jpeg_bytes, user):
        self.poster = jpeg_bytes
        self.poster_updated_at = None if jpeg_bytes is None else timezone.now()
        self.info_updated_at = timezone.now()
        self.info_updated_by = user
        self.save(update_fields=["poster", "poster_updated_at", "info_updated_at", "info_updated_by"])


class Membership(models.Model):
    ROLES = [
        ("director", "Director"),
        ("executive_producer", "Executive producer"),
        ("stage_manager", "Stage manager"),
        ("actor", "Actor"),
        ("crew", "Crew"),
    ]

    production = models.ForeignKey(Production, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=20, choices=ROLES)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["production", "user"], name="one_role_per_member")]

    @property
    def can_edit(self):
        return self.role in EDITOR_ROLES

    @property
    def is_admin(self):
        return self.role in ADMIN_ROLES

    @property
    def sees_program(self):
        return self.role in PROGRAM_ROLES


class CharacterQuerySet(models.QuerySet):
    def cast_in(self, scenes):
        """Characters who speak in any of these scenes and are cast to a member with the actor role, each once, with the actor loaded."""
        return self.filter(scenes__in=scenes, actor__role="actor").select_related("actor").distinct()


class Character(models.Model):
    production = models.ForeignKey(Production, on_delete=models.CASCADE, related_name="characters")
    name = models.CharField(max_length=80)
    actor = models.ForeignKey(Membership, on_delete=models.SET_NULL, null=True, blank=True, related_name="characters")

    objects = CharacterQuerySet.as_manager()

    class Meta:
        ordering = ["pk"]
        constraints = [models.UniqueConstraint(Lower("name"), "production", name="unique_character_name")]

    def __str__(self):
        return self.name


class SceneQuerySet(models.QuerySet):
    def for_actor(self, membership):
        """Scenes where a character cast to this membership speaks, each once, in scene order."""
        return self.filter(characters__actor=membership).distinct()

    def with_characters_of(self, membership):
        """Each scene with .own_characters: the characters cast to this membership who speak in it."""
        own = Character.objects.filter(actor=membership)
        return self.prefetch_related(models.Prefetch("characters", queryset=own, to_attr="own_characters"))


class Scene(models.Model):
    DRAFT_SOURCES = [("llm", "Model"), ("rules", "Script text")]

    production = models.ForeignKey(Production, on_delete=models.CASCADE, related_name="scenes")
    number = models.PositiveIntegerField()
    heading = models.CharField(max_length=200)
    text = models.TextField()
    characters = models.ManyToManyField(Character, related_name="scenes", blank=True)
    drafted_at = models.DateTimeField(null=True, blank=True)
    draft_source = models.CharField(max_length=5, choices=DRAFT_SOURCES, blank=True)

    objects = SceneQuerySet.as_manager()

    @transaction.atomic
    def save(self, *args, **kwargs):
        creating = self._state.adding
        super().save(*args, **kwargs)
        if creating:
            ScriptLine.objects.bulk_create([
                ScriptLine(scene=self, number=i, text=text)
                for i, text in enumerate(self.text.splitlines(), 1)
            ])

    def marked_lines(self, names):
        """Each stored line's text, paired with whether a character with one of these names speaks it."""
        names = {name.casefold() for name in names}
        speakers = script.speakers(self.text)
        return [(text, bool(speaker) and speaker.casefold() in names) for text, speaker in zip(self.text.splitlines(), speakers)]

    class Meta:
        ordering = ["number"]
        constraints = [
            models.UniqueConstraint(fields=["production", "number"], name="unique_scene_number"),
            models.CheckConstraint(condition=models.Q(draft_source__in=["", "llm", "rules"]), name="valid_draft_source"),
        ]


class RehearsalQuerySet(models.QuerySet):
    def with_scenes(self):
        return self.prefetch_related(models.Prefetch("scenes", queryset=Scene.objects.defer("text").order_by("number")))

    def upcoming_for(self, user):
        """Rehearsals from now on that this user has an attendance row for and whose production they are still in, soonest first, with their scenes."""
        return self.filter(
            attendance__actor=user, production__memberships__user=user, starts_at__gte=timezone.now(),
        ).order_by("starts_at", "pk").with_scenes()


class Rehearsal(models.Model):
    production = models.ForeignKey(Production, on_delete=models.CASCADE, related_name="rehearsals")
    title = models.CharField(max_length=200)
    starts_at = models.DateTimeField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    scenes = models.ManyToManyField(Scene, related_name="rehearsals", blank=True)

    objects = RehearsalQuerySet.as_manager()

    class Meta:
        ordering = ["-starts_at", "-pk"]

    def __str__(self):
        return self.title

    def characters_by_actor(self):
        """Map each user cast in this rehearsal's scenes, under current casting, to the names of their characters there."""
        by_actor = {}
        for character in Character.objects.cast_in(self.scenes.all()):
            by_actor.setdefault(character.actor.user_id, []).append(character.name)
        return by_actor

    def call(self, also_called=()):
        """Create one attendance row for each actor cast in this rehearsal's scenes and each also-called user, once each."""
        user_ids = set(self.characters_by_actor()) | {user.pk for user in also_called}
        Attendance.objects.bulk_create([Attendance(rehearsal=self, actor_id=pk) for pk in sorted(user_ids)])


class Attendance(models.Model):
    rehearsal = models.ForeignKey(Rehearsal, on_delete=models.CASCADE, related_name="attendance")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="rehearsal_attendance")
    status = models.CharField(max_length=10, choices=[("", "Not recorded"), ("present", "Present"), ("absent", "Absent")], blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    recorded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["actor__username", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["rehearsal", "actor"], name="unique_rehearsal_actor"),
            models.CheckConstraint(condition=models.Q(status__in=["", "present", "absent"]), name="valid_attendance_status"),
        ]


class ScriptLine(models.Model):
    scene = models.ForeignKey(Scene, on_delete=models.CASCADE, related_name="lines")
    number = models.PositiveIntegerField()
    text = models.TextField(blank=True)

    class Meta:
        ordering = ["scene__number", "number", "pk"]
        constraints = [models.UniqueConstraint(fields=["scene", "number"], name="unique_script_line")]

    def __str__(self):
        return f"Scene {self.scene.number}, line {self.number}: {self.text[:100]}"


class Cue(models.Model):
    line = models.ForeignKey(ScriptLine, on_delete=models.PROTECT, related_name="cues")
    kind = models.CharField(max_length=10, choices=[("lighting", "Lighting"), ("sound", "Sound"), ("set", "Set")])
    label = models.CharField(max_length=80, help_text="For example: LX 12 or Sound 4")
    instruction = models.TextField(max_length=4000)

    class Meta:
        ordering = ["line__scene__number", "line__number", "pk"]
        constraints = [models.CheckConstraint(condition=models.Q(kind__in=["lighting", "sound", "set"]), name="valid_cue_kind")]


class ActorNoteQuerySet(models.QuerySet):
    def with_author(self):
        """Notes with the author loaded and .author_is_member: whether the author is still in the actor's production."""
        in_company = Membership.objects.filter(production=models.OuterRef("actor__production"), user=models.OuterRef("author"))
        return self.select_related("author").annotate(author_is_member=models.Exists(in_company))


class ActorNote(models.Model):
    MAX_LENGTH = 2000

    actor = models.ForeignKey(Membership, on_delete=models.CASCADE, related_name="notes")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    text = models.TextField(max_length=MAX_LENGTH)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = ActorNoteQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return self.text[:100]


class ProgramEntry(models.Model):
    BIO_MAX_LENGTH = 500

    membership = models.OneToOneField(Membership, on_delete=models.CASCADE, related_name="program_entry")
    bio = models.TextField(max_length=BIO_MAX_LENGTH, blank=True)
    photo = models.BinaryField(null=True, blank=True)
    photo_updated_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def has_photo(self):
        return bool(self.photo)

    @staticmethod
    def counts_as_complete(has_photo, bio):
        return has_photo and bool(bio.strip())

    @property
    def is_complete(self):
        return self.counts_as_complete(self.has_photo, self.bio)

    @property
    def missing(self):
        parts = [("a photo", self.has_photo), ("a bio", bool(self.bio.strip()))]
        return " and ".join(name for name, present in parts if not present)

    def set_photo(self, jpeg_bytes):
        self.photo = jpeg_bytes
        self.photo_updated_at = timezone.now()
        self.save(update_fields=["photo", "photo_updated_at", "updated_at"])


class ProductionItem(models.Model):
    KINDS = [("prop", "Prop"), ("costume", "Costume"), ("set", "Set"), ("task", "Task")]
    STATUSES = [("needed", "Needed"), ("in_progress", "In progress"), ("ready", "Ready")]

    production = models.ForeignKey(Production, on_delete=models.CASCADE, related_name="items")
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=10, choices=KINDS, verbose_name="type")
    status = models.CharField(max_length=20, choices=STATUSES, default="needed")
    responsible = models.ForeignKey(
        Membership, on_delete=models.SET_NULL, null=True, blank=True, related_name="assigned_items",
        verbose_name="responsible company member",
    )

    class Meta:
        ordering = ["name", "pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(kind__in=["prop", "costume", "set", "task"]), name="valid_item_kind"),
            models.CheckConstraint(condition=models.Q(status__in=["needed", "in_progress", "ready"]), name="valid_item_status"),
        ]

    def clean(self):
        super().clean()
        if self.responsible_id and self.responsible.production_id != self.production_id:
            raise ValidationError({"responsible": "Choose a member of this production."})

    def __str__(self):
        return self.name


class BreakdownSuggestion(models.Model):
    KINDS = [
        ("prop", "Prop"), ("costume", "Costume"), ("set", "Set piece"),
        ("lighting_cue", "Lighting cue"), ("sound_cue", "Sound cue"), ("set_cue", "Set cue"),
    ]
    TRACKABLE_KINDS = ("prop", "costume", "set")

    scene = models.ForeignKey(Scene, on_delete=models.CASCADE, related_name="suggestions")
    kind = models.CharField(max_length=20, choices=KINDS)
    text = models.CharField(max_length=200)
    item = models.ForeignKey(ProductionItem, on_delete=models.SET_NULL, null=True, blank=True, related_name="suggestions")

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(kind__in=["prop", "costume", "set", "lighting_cue", "sound_cue", "set_cue"]), name="valid_suggestion_kind"),
        ]

    @property
    def trackable(self):
        return self.kind in self.TRACKABLE_KINDS

    def __str__(self):
        return self.text


class AiCall(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_calls")
    production = models.ForeignKey(Production, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["user", "created_at"], name="ai_call_user_time")]
