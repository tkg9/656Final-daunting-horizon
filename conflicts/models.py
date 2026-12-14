from django.db import models
from django.utils.dateformat import format as format_date

from productions.models import Membership

DAY_FORMAT = "M j, Y"


def format_days(first_day, last_day):
    first = format_date(first_day, DAY_FORMAT)
    return first if last_day == first_day else f"{first} to {format_date(last_day, DAY_FORMAT)}"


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
