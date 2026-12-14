"""The only place StageCraft sends email.

Purpose: send plain-text messages over Resend's HTTPS API within daily limits, and count
each send in MailLog (no message text, no addresses). Addresses at reserved names, such as
the seeded demo accounts, are dropped before anything is counted.
Inputs: settings RESEND_API_KEY and MAIL_FROM (both set turns sending on),
MAIL_DAILY_PRODUCTION_LIMIT, MAIL_DAILY_SITE_LIMIT, and MAIL_LOCAL_OUTBOX: with no key,
messages go to Django's EMAIL_BACKEND instead (files in development, the in-memory
outbox under tests), or nowhere when it is off.
Outputs: one POST to the batch endpoint per send, a MailLog row for each send that went
out, a warning log line with the provider's status and reason when one fails.
Returns a Result and never raises.
Run: send("call", production, "Our Town: rehearsal call", [(address, body)], sender=user, rehearsal=rehearsal)
"""
import http.client
import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from productions.models import Production

from .models import MailLog

API_URL = "https://api.resend.com/emails/batch"
TIMEOUT_SECONDS = 10
MAX_RECIPIENTS = 100
CALL_REPEAT_WINDOW = timedelta(minutes=10)
LOCAL_FROM = "StageCraft <notices@localhost>"
# Reserved names that never take mail (RFC 2606 and 6761); the seeded demo accounts use example.com.
RESERVED_DOMAINS = ("example.com", "example.net", "example.org")
RESERVED_TOP_LEVEL = ("test", "example", "invalid", "localhost")

SENT, OFF, LIMIT, FAILED, UNREACHABLE = "sent", "off", "limit", "failed", "unreachable"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Result:
    status: str
    count: int = 0
    limit: str = ""
    skipped: int = 0

    @property
    def sent(self):
        return self.status == SENT

    @property
    def problem(self):
        """What to tell the member when nothing was sent."""
        if self.status == OFF:
            return "Email is off, so no email was sent."
        if self.status == UNREACHABLE:
            return f"No email was sent because the {'address' if self.skipped == 1 else 'addresses'} cannot receive email."
        if self.status == FAILED:
            return "The email could not be sent. Try again later."
        if self.status == LIMIT:
            return {
                "size": f"No email was sent: one send can go to at most {MAX_RECIPIENTS} people.",
                "repeat": "No email was sent: this call was emailed less than 10 minutes ago.",
                "production": f"No email was sent: this production has reached its limit of {settings.MAIL_DAILY_PRODUCTION_LIMIT} emails today (UTC).",
                "site": f"No email was sent: StageCraft has reached its limit of {settings.MAIL_DAILY_SITE_LIMIT} emails today (UTC).",
            }[self.limit]
        return ""


class DeliveryFailed(Exception):
    pass


def mode():
    if settings.RESEND_API_KEY and settings.MAIL_FROM:
        return "resend"
    return "local" if settings.MAIL_LOCAL_OUTBOX else "off"


def is_on():
    return mode() != "off"


def can_receive(address):
    """False for an address at a reserved name, which would only bounce."""
    domain = address.rsplit("@", 1)[-1].strip().lower().rstrip(".")
    reserved = any(domain == name or domain.endswith("." + name) for name in RESERVED_DOMAINS)
    return not reserved and domain.rsplit(".", 1)[-1] not in RESERVED_TOP_LEVEL


def send(kind, production, subject, messages, *, sender, rehearsal=None):
    """Send each (address, body) pair as its own message with this subject. Call it outside a transaction."""
    messages = list(messages)
    if mode() == "off":
        return Result(OFF)
    receivable = [(address, body) for address, body in messages if can_receive(address)]
    skipped = len(messages) - len(receivable)
    messages = receivable
    if not messages:
        return Result(UNREACHABLE, skipped=skipped)
    if len(messages) > MAX_RECIPIENTS:
        return Result(LIMIT, limit="size", skipped=skipped)
    try:
        log, refusal = _reserve(kind, production, rehearsal, sender, len(messages))
        if refusal:
            return refusal
        try:
            _deliver(subject, messages)
        except Exception:
            log.delete()
            raise
    except DeliveryFailed:
        return Result(FAILED)
    except Exception as exc:
        logger.warning("Email send failed: %s", type(exc).__name__)
        return Result(FAILED)
    return Result(SENT, len(messages), skipped=skipped)


def _reserve(kind, production, rehearsal, sender, count):
    """Check the limits and count the send, under the production's lock so two presses can't both pass."""
    with transaction.atomic():
        Production.objects.select_for_update().only("pk").get(pk=production.pk)
        now = timezone.now()
        if rehearsal is not None and MailLog.objects.filter(rehearsal=rehearsal, kind=kind, created_at__gte=now - CALL_REPEAT_WINDOW).exists():
            return None, Result(LIMIT, limit="repeat")
        today = MailLog.objects.filter(created_at__gte=now.replace(hour=0, minute=0, second=0, microsecond=0))
        if _total(today.filter(production=production)) + count > settings.MAIL_DAILY_PRODUCTION_LIMIT:
            return None, Result(LIMIT, limit="production")
        if _total(today) + count > settings.MAIL_DAILY_SITE_LIMIT:
            return None, Result(LIMIT, limit="site")
        log = MailLog.objects.create(production=production, rehearsal=rehearsal, kind=kind, sender=sender, recipient_count=count, created_at=now)
    return log, None


def _total(logs):
    return logs.aggregate(total=Sum("recipient_count"))["total"] or 0


def _deliver(subject, messages):
    if mode() == "resend":
        _post_to_resend(subject, messages)
        return
    try:
        with get_connection() as connection:
            connection.send_messages([EmailMessage(subject, body, settings.MAIL_FROM or LOCAL_FROM, [address]) for address, body in messages])
    except OSError as exc:
        logger.warning("Email could not be written: %s", type(exc).__name__)
        raise DeliveryFailed from None


def _post_to_resend(subject, messages):
    payload = [{"from": settings.MAIL_FROM, "to": [address], "subject": subject, "text": body} for address, body in messages]
    request = urllib.request.Request(API_URL, data=json.dumps(payload).encode(), method="POST", headers={
        "Authorization": f"Bearer {settings.RESEND_API_KEY}",
        "Content-Type": "application/json",
        "User-Agent": "StageCraft/1.0",
    })
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            response.read()
    except urllib.error.HTTPError as exc:
        logger.warning("Resend refused the email: HTTP %s %s", exc.code, _provider_reason(exc))
        raise DeliveryFailed from None
    except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        logger.warning("Resend could not be reached: %s", _one_line(f"{type(reason).__name__} {reason}"))
        raise DeliveryFailed from None


def _provider_reason(error):
    """The provider's error name and message from its JSON body, or the HTTP reason phrase."""
    try:
        body = json.loads(error.read(4000))
        reason = f"{body.get('name', '')}: {body.get('message', '')}"
    except (ValueError, AttributeError, OSError):
        reason = str(error.reason)
    return _one_line(reason)


def _one_line(text):
    return " ".join(str(text).split())[:300]
