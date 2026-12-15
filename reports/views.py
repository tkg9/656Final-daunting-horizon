from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from productions.access import membership_or_404
from productions.models import Membership

from .forms import RehearsalReportForm
from .models import RehearsalReport

ATTENDANCE_GROUPS = [("present", "Present"), ("absent", "Absent"), ("", "Not recorded")]


def _report_or_none(rehearsal):
    try:
        return rehearsal.report
    except RehearsalReport.DoesNotExist:
        return None


def _reader(request, pk):
    production, membership = membership_or_404(request, pk)
    if not membership.sees_program:
        raise Http404
    return production, membership


@login_required
@require_GET
def report_list(request, pk):
    production, membership = _reader(request, pk)
    rehearsals = list(production.rehearsals.select_related("report"))
    for rehearsal in rehearsals:
        rehearsal.saved_report = _report_or_none(rehearsal)
    return render(request, "reports/report_list.html", {
        "production": production, "membership": membership, "rehearsals": rehearsals,
    })


@login_required
@require_GET
def report(request, pk, rehearsal_pk):
    production, membership = _reader(request, pk)
    saver_in_company = Membership.objects.filter(production=OuterRef("production"), user=OuterRef("report__updated_by"))
    rehearsals = production.rehearsals.with_scenes().select_related("report__updated_by").annotate(saver_is_member=Exists(saver_in_company))
    rehearsal = get_object_or_404(rehearsals, pk=rehearsal_pk)
    records = list(rehearsal.attendance.select_related("actor"))
    characters = rehearsal.characters_by_actor()
    for record in records:
        record.characters = characters.get(record.actor_id, [])
    report = _report_or_none(rehearsal)
    return render(request, "reports/report.html", {
        "production": production, "membership": membership, "rehearsal": rehearsal,
        "scenes": list(rehearsal.scenes.all()), "report": report,
        "parts": report.written_parts() if report else [],
        "called": bool(records),
        "groups": [(label, [record for record in records if record.status == status]) for status, label in ATTENDANCE_GROUPS],
    })


@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def report_edit(request, pk, rehearsal_pk):
    production, membership = membership_or_404(request, pk)
    if not membership.can_edit:
        raise Http404
    rehearsals = production.rehearsals.all()
    if request.method == "POST":
        # Serialise saves so two first saves of the same report don't both try to create it.
        rehearsals = rehearsals.select_for_update()
    rehearsal = get_object_or_404(rehearsals, pk=rehearsal_pk)
    report = _report_or_none(rehearsal) or RehearsalReport(rehearsal=rehearsal)
    form = RehearsalReportForm(request.POST if request.method == "POST" else None, instance=report)
    if request.method == "POST" and form.is_valid():
        report = form.save(commit=False)
        report.updated_by = request.user
        report.save()
        messages.success(request, "Report saved.")
        return redirect("rehearsal-report", pk=pk, rehearsal_pk=rehearsal.pk)
    return render(request, "reports/report_form.html", {
        "production": production, "membership": membership, "rehearsal": rehearsal, "form": form,
        "is_new": report.pk is None,
    })
