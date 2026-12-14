"""{% calendar_section %}: the signed-in member's Calendar section, on a page whose context has request and membership."""
from urllib.parse import quote, urlencode

from django import template
from django.urls import reverse

from calendar_feed.models import CalendarFeed
from calendar_feed.views import calendar_name, reset_flag

register = template.Library()


def subscribe_links(url, name):
    """Label and address of each page that opens a calendar service ready to subscribe to the feed at url."""
    webcal = "webcal://" + url.split("://", 1)[1]
    outlook = urlencode({"url": webcal, "name": name}, quote_via=quote)
    return [
        ("Add to Google Calendar", "https://calendar.google.com/calendar/u/0/r?" + urlencode({"cid": webcal}, quote_via=quote)),
        ("Add to Outlook (work or school)", "https://outlook.office.com/calendar/0/addfromweb/?" + outlook),
        ("Add to Outlook.com", "https://outlook.live.com/calendar/0/addfromweb/?" + outlook),
    ]


@register.inclusion_tag("calendar_feed/_section.html", takes_context=True)
def calendar_section(context):
    request, membership = context["request"], context["membership"]
    feed, _ = CalendarFeed.objects.get_or_create(membership=membership)
    url = request.build_absolute_uri(reverse("calendar-feed") + "?" + urlencode({"key": feed.token}))
    return {
        "url": url,
        "subscribe_links": subscribe_links(url, calendar_name(membership.production)),
        "reset_url": reverse("calendar-reset", args=[membership.production_id]),
        "back_to": "my-part" if request.path == reverse("my-part", args=[membership.production_id]) else "overview",
        "every_rehearsal": membership.sees_program,
        "reset": request.session.pop(reset_flag(membership.production_id), False),
    }
