"""Email the call on the Rehearsals page: {% load notices %}{% call_email rehearsal %} inside each rehearsal's row."""
from django import template
from django.middleware.csrf import get_token
from django.urls import reverse
from django.utils import timezone
from django.utils.dateformat import format as format_date
from django.utils.html import format_html, format_html_join

from ..models import MailLog
from ..views import CALL_RESULT

register = template.Library()


def _last_calls(context, production_id):
    """Each rehearsal's latest emailed call in this production, from one query per page."""
    key = ("notices-last-calls", production_id)
    if key not in context.render_context:
        latest = {}
        logs = MailLog.objects.filter(production_id=production_id, kind="call", rehearsal__isnull=False)
        for log in logs.order_by("rehearsal_id", "-created_at", "-pk").values("rehearsal_id", "created_at", "recipient_count"):
            latest.setdefault(log["rehearsal_id"], log)
        context.render_context[key] = latest
    return context.render_context[key]


@register.simple_tag(takes_context=True)
def call_email(context, rehearsal):
    request = context["request"]
    parts = []
    if (request.session.get(CALL_RESULT) or {}).get("rehearsal") == rehearsal.pk:
        parts.append(format_html('<p role="status">{}</p>', request.session.pop(CALL_RESULT)["text"]))
    last = _last_calls(context, rehearsal.production_id).get(rehearsal.pk)
    if last:
        count = last["recipient_count"]
        parts.append(format_html(
            '<div class="meta">Call emailed {} UTC to {} {}</div>',
            format_date(last["created_at"], "M j, Y H:i"), count, "person" if count == 1 else "people",
        ))
    if rehearsal.starts_at >= timezone.now():
        parts.append(format_html(
            '<form method="post" action="{}"><input type="hidden" name="csrfmiddlewaretoken" value="{}">'
            '<button type="submit" class="ghost">Email the call</button></form>',
            reverse("rehearsal-email-call", args=[rehearsal.production_id, rehearsal.pk]), get_token(request),
        ))
    return format_html('<div id="email-call-{}">{}</div>', rehearsal.pk, format_html_join("", "{}", ((part,) for part in parts)))
