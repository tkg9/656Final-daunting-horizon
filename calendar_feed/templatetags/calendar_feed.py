"""{% calendar_section %}: the signed-in member's Calendar section, on a page whose context has request and membership."""
from django import template
from django.urls import reverse
from django.utils.http import urlencode

from calendar_feed.models import CalendarFeed
from calendar_feed.views import reset_flag

register = template.Library()


@register.inclusion_tag("calendar_feed/_section.html", takes_context=True)
def calendar_section(context):
    request, membership = context["request"], context["membership"]
    feed, _ = CalendarFeed.objects.get_or_create(membership=membership)
    return {
        "url": request.build_absolute_uri(reverse("calendar-feed") + "?" + urlencode({"key": feed.token})),
        "reset_url": reverse("calendar-reset", args=[membership.production_id]),
        "back_to": "my-part" if request.path == reverse("my-part", args=[membership.production_id]) else "overview",
        "every_rehearsal": membership.sees_program,
        "reset": request.session.pop(reset_flag(membership.production_id), False),
    }
