from django import template
from django.db.models import F
from django.db.models.functions import TruncDate
from django.utils import timezone

from productions.models import Attendance

from ..models import format_days

register = template.Library()


def clashes(production):
    """Each upcoming rehearsal of this production whose day, in the site's time zone, is inside a conflict of someone called to it."""
    rows = (
        Attendance.objects.filter(rehearsal__production=production, rehearsal__starts_at__gte=timezone.now())
        .annotate(day=TruncDate("rehearsal__starts_at"))
        .filter(
            actor__memberships__production=production,
            actor__memberships__conflicts__first_day__lte=F("day"),
            actor__memberships__conflicts__last_day__gte=F("day"),
        )
        .values(
            "rehearsal_id", "day", title=F("rehearsal__title"), member=F("actor__username"),
            first_day=F("actor__memberships__conflicts__first_day"), last_day=F("actor__memberships__conflicts__last_day"),
        )
        .order_by("rehearsal__starts_at", "rehearsal_id", "actor__username", "first_day", "last_day")
    )
    return [{**row, "days": format_days(row["first_day"], row["last_day"])} for row in rows]


@register.inclusion_tag("conflicts/_warnings.html")
def conflict_warnings(production):
    return {"production": production, "warnings": clashes(production)}
