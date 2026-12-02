from django import forms
from django.contrib.auth import get_user_model

from .models import Cue, Production, Rehearsal, ScriptLine


class ProductionForm(forms.ModelForm):
    class Meta:
        model = Production
        fields = ["title"]


class ScriptForm(forms.Form):
    script = forms.CharField(widget=forms.Textarea(attrs={"rows": 16}), max_length=500_000)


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
