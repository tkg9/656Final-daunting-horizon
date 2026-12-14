from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Value
from django.db.models.functions import Lower

from notices.mail import can_receive

from .importers import ACCEPT
from .models import ActorNote, Character, Cue, Membership, Production, ProductionItem, Rehearsal, Scene, ScriptLine, clean_paragraphs, clean_text


class ProductionForm(forms.ModelForm):
    class Meta:
        model = Production
        fields = ["title"]


class ProductionInfoForm(forms.ModelForm):
    class Meta:
        model = Production
        fields = ["tagline", "synopsis", "venue", "opening_date", "closing_date", "ticket_url"]
        widgets = {
            "synopsis": forms.Textarea(attrs={"rows": 8}),
            "opening_date": forms.DateInput(attrs={"type": "date"}),
            "closing_date": forms.DateInput(attrs={"type": "date"}),
        }

    def clean(self):
        cleaned = super().clean()
        opening, closing = cleaned.get("opening_date"), cleaned.get("closing_date")
        if opening and closing and closing < opening:
            self.add_error("closing_date", "The closing date can't be before the opening date.")
        return cleaned


class DirectorNoteForm(forms.ModelForm):
    LIMIT = Production.DIRECTOR_NOTE_MAX_LENGTH

    # Declared so the limit applies to the cleaned text, not the raw post with its \r\n line ends.
    director_note = forms.CharField(
        label="Director's note",
        required=False,
        widget=forms.Textarea(attrs={"rows": 12, "maxlength": LIMIT}),
        help_text=f"Plain text. Leave a blank line between paragraphs. Up to {LIMIT:,} characters.",
    )

    class Meta:
        model = Production
        fields = ["director_note"]

    def clean_director_note(self):
        note = clean_paragraphs(self.cleaned_data["director_note"])
        if len(note) > self.LIMIT:
            raise forms.ValidationError(f"Keep the director's note to {self.LIMIT:,} characters or fewer.")
        return note


class ScriptForm(forms.Form):
    script = forms.CharField(widget=forms.Textarea(attrs={"rows": 16}), max_length=500_000)


class ScriptFileForm(forms.Form):
    file = forms.FileField(
        label="Script file",
        help_text=".txt, .fountain, .docx or .pdf, up to 5 MB",
        widget=forms.ClearableFileInput(attrs={"accept": ACCEPT}),
    )


class RehearsalForm(forms.ModelForm):
    scenes = forms.ModelMultipleChoiceField(
        queryset=Scene.objects.none(),
        widget=forms.CheckboxSelectMultiple(attrs={"class": "checklist"}),
        required=False,
        help_text="Everyone cast in a character who speaks in these scenes is called.",
        error_messages={"invalid_choice": "Choose scenes from this production's script.", "invalid_pk_value": "Choose scenes from this production's script."},
    )
    called_actors = forms.ModelMultipleChoiceField(
        queryset=get_user_model().objects.none(),
        widget=forms.CheckboxSelectMultiple(attrs={"class": "checklist"}),
        required=False,
        label="Also call",
        help_text="Actors to call as well as those cast in the chosen scenes.",
        error_messages={"invalid_choice": "Choose actors in this company.", "invalid_pk_value": "Choose actors in this company."},
    )

    class Meta:
        model = Rehearsal
        fields = ["title", "starts_at", "scenes"]
        widgets = {"starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"})}
        labels = {"starts_at": "Start time (UTC)"}

    def __init__(self, *args, production, **kwargs):
        super().__init__(*args, **kwargs)
        scenes = self.fields["scenes"]
        scenes.queryset = production.scenes.defer("text").order_by("number")
        scenes.label_from_instance = lambda scene: f"{scene.number} · {scene.heading}"
        self.fields["called_actors"].queryset = get_user_model().objects.filter(
            memberships__production=production, memberships__role="actor"
        ).order_by("username")

    def clean(self):
        cleaned = super().clean()
        if "scenes" in cleaned and "called_actors" in cleaned and not cleaned["scenes"] and not cleaned["called_actors"]:
            raise forms.ValidationError("Choose at least one scene or one actor to call.")
        return cleaned


class AttendanceForm(forms.Form):
    def __init__(self, *args, records, **kwargs):
        super().__init__(*args, **kwargs)
        for record in records:
            self.fields[f"actor_{record.pk}"] = forms.ChoiceField(
                label=record.actor.username,
                choices=[("", "Not recorded"), ("present", "Present"), ("absent", "Absent")],
                required=False,
                initial=record.status,
            )


class CueForm(forms.ModelForm):
    class Meta:
        model = Cue
        fields = ["line", "kind", "label", "instruction"]
        widgets = {"instruction": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, production, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["line"].queryset = ScriptLine.objects.filter(
            scene__production=production
        ).select_related("scene")


class CompanyInviteForm(forms.Form):
    email = forms.EmailField(label="Email", max_length=254)
    role = forms.ChoiceField(choices=Membership.ROLES, initial="actor")

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        # Email is not unique on Django's default User model. Never guess an account.
        users = list(get_user_model().objects.filter(email__iexact=email)[:2])
        if len(users) > 1:
            raise forms.ValidationError("Enter the email of one existing active account. Contact the account owner if it cannot be found uniquely.")
        # No active account: the invitation is held until one signs in with this email.
        self.invited_user = users[0] if users and users[0].is_active else None
        if self.invited_user is None and not can_receive(email):
            raise forms.ValidationError("Enter an address that can receive email.")
        return email


class ItemFilterForm(forms.Form):
    kind = forms.ChoiceField(label="Type", choices=[("", "All types"), *ProductionItem.KINDS], required=False)


class ProductionItemForm(forms.ModelForm):
    class Meta:
        model = ProductionItem
        fields = ["name", "kind", "status", "responsible"]

    def __init__(self, *args, production, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.production = production
        field = self.fields["responsible"]
        field.queryset = production.memberships.select_related("user").order_by("user__username")
        field.label_from_instance = lambda member: f"{member.user.username} ({member.get_role_display()})"
        field.empty_label = "Unassigned"


class CharacterForm(forms.Form):
    DUPLICATE = "There is already a character called {}."

    name = forms.CharField(label="Character name")

    def __init__(self, *args, production, **kwargs):
        super().__init__(*args, **kwargs)
        self.production = production

    def existing(self, name):
        # Same comparison as the unique_character_name constraint.
        return self.production.characters.alias(lower_name=Lower("name")).filter(lower_name=Lower(Value(name))).first()

    def clean_name(self):
        name = clean_text(self.cleaned_data["name"])
        if not name:
            raise forms.ValidationError("Enter a name.")
        limit = Character._meta.get_field("name").max_length
        if len(name) > limit:
            raise forms.ValidationError(f"Keep the name to {limit} characters or fewer.")
        existing = self.existing(name)
        if existing:
            raise forms.ValidationError(self.DUPLICATE.format(existing.name))
        return name


class CastForm(forms.Form):
    actor = forms.ModelChoiceField(queryset=Membership.objects.none(), required=False, empty_label="Not cast")

    def __init__(self, *args, character, **kwargs):
        super().__init__(*args, auto_id=f"cast-{character.pk}-%s", **kwargs)
        field = self.fields["actor"]
        # The field formats this message with %, so a % in the name is doubled.
        name = character.name.replace("%", "%%")
        field.error_messages["invalid_choice"] = f"Could not cast {name}. Choose an actor in this company, or Not cast."
        field.queryset = character.production.memberships.filter(role="actor").select_related("user")


class ActorNoteForm(forms.Form):
    text = forms.CharField(label="Note", error_messages={"required": "Write a note first."})

    def clean_text(self):
        text = clean_paragraphs(self.cleaned_data["text"])
        if not text:
            raise forms.ValidationError("Write a note first.")
        if len(text) > ActorNote.MAX_LENGTH:
            raise forms.ValidationError(f"Keep the note to {ActorNote.MAX_LENGTH} characters or fewer.")
        return text
