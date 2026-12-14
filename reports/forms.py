from django import forms

from productions.models import clean_paragraphs

from .models import RehearsalReport


class ParagraphsField(forms.CharField):
    """Typed text cleaned by clean_paragraphs, so the length limit counts the cleaned text."""

    def to_python(self, value):
        return clean_paragraphs(super().to_python(value))


class RehearsalReportForm(forms.ModelForm):
    class Meta:
        model = RehearsalReport
        fields = RehearsalReport.PARTS
        field_classes = {name: ParagraphsField for name in RehearsalReport.PARTS}
        widgets = {name: forms.Textarea(attrs={"rows": 5}) for name in RehearsalReport.PARTS}
        error_messages = {
            name: {"max_length": "Keep this part to %(limit_value)d characters or fewer."} for name in RehearsalReport.PARTS
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.help_text = f"Optional. Up to {field.max_length:,} characters."
