from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from productions.access import admin_or_404, membership_or_404

from . import mail, wording

CALL_RESULT = "notices-call-result"


@login_required
def email_call(request, pk, rehearsal_pk):
    production, membership = membership_or_404(request, pk)
    if not membership.can_edit:
        raise Http404
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    rehearsal = get_object_or_404(production.rehearsals.with_scenes(), pk=rehearsal_pk)
    request.session[CALL_RESULT] = {"rehearsal": rehearsal.pk, "text": _email_call(request.user, production, rehearsal)}
    return redirect(reverse("rehearsal-list", args=[pk]) + f"#email-call-{rehearsal.pk}")


def _email_call(user, production, rehearsal):
    if rehearsal.starts_at < timezone.now():
        return "This rehearsal has started, so its call was not emailed."
    scenes = list(rehearsal.scenes.all())
    characters = rehearsal.characters_by_actor()
    called = (
        rehearsal.attendance.filter(actor__is_active=True, actor__memberships__production=production)
        .exclude(actor__email="").select_related("actor")
    )
    bodies = {}
    for record in called:
        address = record.actor.email.strip().lower()
        bodies.setdefault(address, wording.call_body(production, rehearsal, user, scenes, characters.get(record.actor_id, [])))
    if not bodies:
        return "Nobody on this call has an email address, so no email was sent."
    result = mail.send("call", production, wording.call_subject(production), bodies.items(), sender=user, rehearsal=rehearsal)
    if result.status == mail.UNREACHABLE:
        return "Nobody on this call can receive email, so no email was sent."
    if result.sent:
        return f"Call emailed to {result.count} {'person' if result.count == 1 else 'people'}, each separately."
    return result.problem


@login_required
def invitation_cancel(request, pk, invitation_pk):
    production, membership = admin_or_404(request, pk)
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    invitations = production.pending_invitations.live().filter(pk=invitation_pk)
    email = invitations.values_list("email", flat=True).first()
    # One filtered update, so an invitation claimed or cancelled meanwhile is left alone.
    if not invitations.update(cancelled_at=timezone.now()):
        raise Http404
    messages.success(request, f"The invitation for {email} is cancelled.")
    return redirect("company", pk=pk)


def password_reset(request, **kwargs):
    return render(request, "notices/password_reset.html")
