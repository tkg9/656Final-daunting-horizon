from django.conf import settings
from django.db import models

from productions.models import Rehearsal


class RehearsalReport(models.Model):
    PARTS = ["worked", "props_notes", "costume_notes", "set_notes", "lights_sound_notes", "general_notes"]

    rehearsal = models.OneToOneField(Rehearsal, on_delete=models.CASCADE, related_name="report")
    worked = models.TextField("What was worked", max_length=2000, blank=True)
    props_notes = models.TextField("Props", max_length=1000, blank=True)
    costume_notes = models.TextField("Costumes", max_length=1000, blank=True)
    set_notes = models.TextField("Set", max_length=1000, blank=True)
    lights_sound_notes = models.TextField("Lights and sound", max_length=1000, blank=True)
    general_notes = models.TextField("General notes", max_length=1000, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Report for {self.rehearsal}"

    def written_parts(self):
        """(heading, text) for each part that is not empty, in report order."""
        fields = [self._meta.get_field(name) for name in self.PARTS]
        return [(field.verbose_name, getattr(self, field.name)) for field in fields if getattr(self, field.name)]
