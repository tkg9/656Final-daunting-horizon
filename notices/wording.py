"""Subjects and plain-text bodies for every message StageCraft sends: no links, no images, no urgency."""
import re
from datetime import timezone as dt_timezone

from django.utils import timezone
from django.utils.dateformat import format as format_date

from productions.models import clean_text

SITE = "StageCraft, at stagecraft dot stream"
INNER_DOT = re.compile(r"(?<=(\w))\.(?=(\w))")
SCHEME = re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://")


def _spell_dot(match):
    before, after = match.groups()
    return "." if before.isdigit() and after.isdigit() else " dot "


def plain(text):
    """Typed text made safe for a message: one line, and nothing a mail program would turn into a link.

    A dot between two letters (in any script) is spelled out; one between two digits, as in 7.30, stays.
    """
    return INNER_DOT.sub(_spell_dot, SCHEME.sub("", clean_text(str(text))))


def _subject(production, what):
    return f"{plain(production.title)}: {what}"


def company_notice(production, role_label, added_by):
    who, title = plain(added_by.username), plain(production.title)
    body = (
        f"Hello,\n\n"
        f"{who} has added you to the company of {title} on {SITE}.\n\n"
        f"Your role: {role_label}\n\n"
        f"Sign in to StageCraft as usual and you will find {title} under My productions.\n\n"
        f"If you did not expect this, you can ignore this email or ask {who} to remove you.\n"
    )
    return _subject(production, "you were added to the company"), body


def invitation(production, role_label, invited_by):
    who, title = plain(invited_by.username), plain(production.title)
    body = (
        f"Hello,\n\n"
        f"{who} has invited you to join the company of {title} on {SITE}.\n\n"
        f"Role offered: {role_label}\n\n"
        f"To accept, sign in to StageCraft with Google using this email address. "
        f"If you have no StageCraft account yet, signing in with Google creates one. "
        f"{title} then appears under My productions.\n\n"
        f"The invitation lasts 30 days. If you did not expect it, you can ignore this email and nothing will change.\n"
    )
    return _subject(production, "invitation to join the company"), body


def call_subject(production):
    return _subject(production, "rehearsal call")


def call_body(production, rehearsal, called_by, scenes, characters):
    when = format_date(timezone.localtime(rehearsal.starts_at, dt_timezone.utc), "M j, Y H:i")
    lines = [
        "Hello,",
        "",
        f"{plain(called_by.username)} has called you to a rehearsal of {plain(production.title)} on {SITE}.",
        "",
        f"Rehearsal: {plain(rehearsal.title)}",
        f"When: {when} UTC",
    ]
    if scenes:
        lines += ["Scenes:"] + [f"  {scene.number} {plain(scene.heading)}" for scene in scenes]
    if characters:
        lines.append(f"Your characters in these scenes: {', '.join(plain(name) for name in characters)}")
    else:
        lines.append("You are called without a character in these scenes.")
    lines += ["", f"You get this email because you are in the company of {plain(production.title)} on StageCraft.", ""]
    return "\n".join(lines)
