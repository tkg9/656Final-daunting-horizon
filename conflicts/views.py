from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render

from productions.models import Membership
from productions.views import _membership

from .forms import ConflictForm
from .models import Conflict

LIMIT_REACHED = f"You already have {Conflict.MAX_PER_MEMBER} conflicts in this production. Remove one before adding another."


@login_required
def conflict_list(request, pk):
    production, membership = _membership(request, pk)
    form = ConflictForm(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        with transaction.atomic():
            # Lock the member's row so two adds at once can't pass the limit together.
            get_object_or_404(Membership.objects.select_for_update().only("pk"), pk=membership.pk)
            if form.is_valid():
                if membership.conflicts.count() >= Conflict.MAX_PER_MEMBER:
                    form.add_error(None, LIMIT_REACHED)
                else:
                    conflict = form.save(commit=False)
                    conflict.membership = membership
                    conflict.save()
                    messages.success(request, f"Conflict added: {conflict.days}.")
                    return redirect("conflicts", pk=pk)
    company = None
    if membership.can_edit:
        company = Conflict.objects.filter(membership__production=production).select_related("membership__user").order_by(
            "membership__user__username", "membership__pk", "first_day", "pk")
    return render(request, "conflicts/conflicts.html", {
        "production": production,
        "membership": membership,
        "form": form,
        "conflicts": membership.conflicts.all(),
        "company_conflicts": company,
        "max_conflicts": Conflict.MAX_PER_MEMBER,
    })


@login_required
def conflict_remove(request, pk, conflict_pk):
    production, membership = _membership(request, pk)
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    conflict = get_object_or_404(membership.conflicts, pk=conflict_pk)
    conflict.delete()
    messages.success(request, f"Conflict removed: {conflict.days}.")
    return redirect("conflicts", pk=production.pk)
