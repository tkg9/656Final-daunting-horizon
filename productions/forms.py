from django import forms
from django.contrib.auth import get_user_model

from .importers import ACCEPT
from .models import Cue, Membership, Production, ProductionItem, Rehearsal, ScriptLine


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


class ScriptForm(forms.Form):
    script = forms.CharField(widget=forms.Textarea(attrs={"rows": 16}), max_length=500_000)


class ScriptFileForm(forms.Form):
    file = forms.FileField(
        label="Script file",
        help_text=".txt, .fountain, .docx or .pdf, up to 5 MB",
        widget=forms.ClearableFileInput(attrs={"accept": ACCEPT}),
    )


class RehearsalForm(forms.ModelForm):
    called_actors = forms.ModelMultipleChoiceField(
        queryset=get_user_model().objects.none(),
        widget=forms.CheckboxSelectMultiple,
        help_text="Select the actors called to this rehearsal.",
    )

    class Meta:
        model = Rehearsal
        fields = ["title", "starts_at"]
        widgets = {"starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"})}
        labels = {"starts_at": "Start time (UTC)"}

    def __init__(self, *args, production, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["called_actors"].queryset = get_user_model().objects.filter(
            memberships__production=production, memberships__role="actor"
        ).order_by("username")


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
    email = forms.EmailField(label="Account email")
    role = forms.ChoiceField(choices=Membership.ROLES, initial="actor")

    def clean_email(self):
        email = self.cleaned_data["email"]
        # Email is not unique on Django's default User model. Never guess an account.
        users = list(get_user_model().objects.filter(email__iexact=email)[:2])
        if len(users) != 1 or not users[0].is_active:
            raise forms.ValidationError("Enter the email of one existing active account. Contact the account owner if it cannot be found uniquely.")
        self.invited_user = users[0]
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
