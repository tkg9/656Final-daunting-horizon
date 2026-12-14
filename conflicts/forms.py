from django import forms

from productions.models import clean_text

from .models import Conflict


class ConflictForm(forms.ModelForm):
    class Meta:
        model = Conflict
        fields = ["first_day", "last_day", "note"]
        widgets = {
            "first_day": forms.DateInput(attrs={"type": "date"}),
            "last_day": forms.DateInput(attrs={"type": "date"}),
        }
        help_texts = {
            "last_day": "The same as the first day for a single day.",
            "note": "Optional, up to 200 characters. Directors and stage managers can read it.",
        }

    def clean_note(self):
        return clean_text(self.cleaned_data["note"])

    def clean(self):
        cleaned = super().clean()
        first, last = cleaned.get("first_day"), cleaned.get("last_day")
        if first and last and last < first:
            self.add_error("last_day", "The last day can't be before the first day.")
        return cleaned
