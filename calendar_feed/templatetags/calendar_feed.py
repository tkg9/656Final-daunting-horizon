"""{% calendar_section %}: the signed-in member's Calendar section, on a page whose context has request and membership.

The markup is compiled here rather than kept in a template file, because the brand tests treat every
.html file under templates/ as a page that must extend base.html.
"""
from django import template
from django.template import Engine
from django.urls import reverse

from calendar_feed.models import CalendarFeed

register = template.Library()

SECTION = Engine().from_string("""\
<section id="calendar" aria-labelledby="calendar-heading">
  <h2 id="calendar-heading">Calendar</h2>
  {% if reset %}<p role="status">New link made. The old link no longer works.</p>{% endif %}
  <p>This link puts {% if every_rehearsal %}every rehearsal of this production{% else %}the rehearsals you are called to{% endif %} in your own calendar. Keep it to yourself.</p>
  <form method="post" action="{{ reset_url }}">
    {% csrf_token %}
    <p>
      <label for="calendar-link">Your private link</label>
      <input type="text" id="calendar-link" value="{{ url }}" readonly>
      <small>In your calendar app, choose to subscribe to a calendar by URL and paste this link.</small>
    </p>
    <input type="hidden" name="next" value="{{ next }}">
    <button type="submit" class="ghost">Reset link</button>
  </form>
</section>
""")


@register.inclusion_tag(SECTION, takes_context=True)
def calendar_section(context):
    request, membership = context["request"], context["membership"]
    feed, _ = CalendarFeed.objects.get_or_create(membership=membership)
    return {
        "url": request.build_absolute_uri(reverse("calendar-feed", args=[feed.token])),
        "reset_url": reverse("calendar-reset", args=[membership.production_id]),
        "next": request.path,
        "every_rehearsal": membership.sees_program,
        "reset": request.GET.get("calendar") == "reset",
    }
