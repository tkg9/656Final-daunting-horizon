from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone

from productions.views import _admin



@login_required
def invitation_cancel(request, pk, invitation_pk):
    production, membership = _admin(request, pk)
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    invitation = get_object_or_404(production.pending_invitations.live(), pk=invitation_pk)
    invitation.cancelled_at = timezone.now()
    invitation.save(update_fields=["cancelled_at"])
    messages.success(request, f"The invitation for {invitation.email} is cancelled.")
    return redirect("company", pk=pk)

