from django.db import models

from productions.dates import format_days
from productions.models import Membership


class Conflict(models.Model):
    MAX_PER_MEMBER = 50

    membership = models.ForeignKey(Membership, on_delete=models.CASCADE, related_name="conflicts")
    first_day = models.DateField()
    last_day = models.DateField()
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["first_day", "pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(last_day__gte=models.F("first_day")), name="conflict_last_day_not_before_first"),
        ]

    def __str__(self):
        return self.days

    @property
    def days(self):
        return format_days(self.first_day, self.last_day)
