"""Email the call on the Rehearsals page: {% load notices %}{% call_email rehearsal %} inside each rehearsal's row."""
from django import template
from django.utils import timezone

from .. import mail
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


@register.inclusion_tag("notices/_call_email.html", takes_context=True)
def call_email(context, rehearsal):
    """The row's button and last-emailed line while email is on, and the result of a press just made."""
    session = context["request"].session
    result = ""
    if (session.get(CALL_RESULT) or {}).get("rehearsal") == rehearsal.pk:
        result = session.pop(CALL_RESULT)["text"]
    email_on = mail.is_on()
    return {
        "rehearsal": rehearsal,
        "result": result,
        "email_on": email_on,
        "last": _last_calls(context, rehearsal.production_id).get(rehearsal.pk) if email_on else None,
        "upcoming": email_on and rehearsal.starts_at >= timezone.now(),
        "csrf_token": context.get("csrf_token"),
    }
