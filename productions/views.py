from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from . import script
from .breakdown import draft_breakdown
from .forms import AttendanceForm, CompanyInviteForm, CueForm, ProductionForm, RehearsalForm, ScriptFileForm, ScriptForm
from .importers import MAX_UPLOAD_BYTES, UnreadableScript, extract_text
from .models import Attendance, Cue, Membership, Production, Scene

EDITORS = ("director", "stage_manager")


def _membership(request, pk):
    production = get_object_or_404(Production, pk=pk)
    membership = production.memberships.filter(user=request.user).first()
    if membership is None:
        raise Http404
    return production, membership


@login_required
def production_list(request):
    memberships = request.user.memberships.select_related("production").order_by("-production__created_at")
    return render(request, "productions/list.html", {"memberships": memberships})


@login_required
def production_create(request):
    form = ProductionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            production = form.save(commit=False)
            production.created_by = request.user
            production.save()
            Membership.objects.create(production=production, user=request.user, role="director")
        return redirect("production-detail", pk=production.pk)
    return render(request, "productions/create.html", {"form": form})


@login_required
def production_detail(request, pk):
    production, membership = _membership(request, pk)
    return render(request, "productions/detail.html", {
        "production": production,
        "membership": membership,
        "can_edit": membership.role in EDITORS,
        "members": production.memberships.select_related("user").order_by("role"),
        "scenes": production.scenes.all(),
    })


@login_required
def script_upload(request, pk):
    production, membership = _membership(request, pk)
    if membership.role not in EDITORS:
        raise Http404
    if request.method == "POST" and request.POST.get("action") == "import":
        return _import_script_file(request, production)
    form = ScriptForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            # Serialize script replacement and cue writes for this production.
            Production.objects.select_for_update().get(pk=pk)
            if Cue.objects.filter(line__scene__production=production).exists():
                form.add_error(None, "This script has cues. Remove its cues before replacing the script.")
                return _render_script(request, production, form)
            production.scenes.all().delete()
            for scene in script.split_scenes(form.cleaned_data["script"]):
                Scene.objects.create(production=production, **scene)
        return redirect("production-detail", pk=production.pk)
    return _render_script(request, production, form)


def _import_script_file(request, production):
    """Read an uploaded (or Drive-downloaded) file into the script box for review. Nothing is saved."""
    upload_form = ScriptFileForm(request.POST, request.FILES)
    form = ScriptForm()
    imported = ""
    if upload_form.is_valid():
        upload = upload_form.cleaned_data["file"]
        try:
            text = extract_text(upload.name, upload.read(MAX_UPLOAD_BYTES + 1))
        except UnreadableScript as exc:
            upload_form.add_error("file", str(exc))
        else:
            form = ScriptForm(initial={"script": text})
            imported = upload.name
    return _render_script(request, production, form, upload_form, imported)


def _render_script(request, production, form, upload_form=None, imported=""):
    drive = {"clientId": settings.GOOGLE_CLIENT_ID, "apiKey": settings.GOOGLE_API_KEY, "appId": settings.GOOGLE_APP_ID}
    return render(request, "productions/script.html", {
        "production": production,
        "form": form,
        "upload_form": upload_form or ScriptFileForm(),
        "imported": imported,
        "drive": drive if all(drive.values()) else None,
    })


@login_required
def breakdown(request, pk):
    production, _ = _membership(request, pk)
    return render(request, "productions/breakdown.html", {
        "production": production,
        "breakdown": draft_breakdown(production),
    })


@login_required
def rehearsal_list(request, pk):
    production, membership = _membership(request, pk)
    if membership.role not in EDITORS:
        raise Http404
    form = RehearsalForm(request.POST if request.method == "POST" else None, production=production)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            rehearsal = form.save(commit=False)
            rehearsal.production = production
            rehearsal.created_by = request.user
            rehearsal.save()
            Attendance.objects.bulk_create([
                Attendance(rehearsal=rehearsal, actor=actor)
                for actor in form.cleaned_data["called_actors"]
            ])
        return redirect("rehearsal-attendance", pk=pk, rehearsal_pk=rehearsal.pk)
    return render(request, "productions/rehearsals.html", {
        "production": production, "form": form, "rehearsals": production.rehearsals.all(),
    })


@login_required
def rehearsal_attendance(request, pk, rehearsal_pk):
    production, membership = _membership(request, pk)
    if membership.role not in EDITORS:
        raise Http404
    rehearsal = get_object_or_404(production.rehearsals, pk=rehearsal_pk)
    can_record = membership.role == "stage_manager"
    if request.method == "POST" and not can_record:
        return HttpResponseForbidden("Only stage managers can record attendance.")
    with transaction.atomic():
        records_query = rehearsal.attendance.select_related("actor", "recorded_by")
        if request.method == "POST":
            # Lock just attendance rows (not the nullable recorded_by join).
            records_query = records_query.select_for_update(of=("self",))
        records = list(records_query)
        form = AttendanceForm(request.POST if request.method == "POST" else None, records=records)
        if request.method == "POST" and form.is_valid():
            now = timezone.now()
            for record in records:
                status = form.cleaned_data[f"actor_{record.pk}"]
                if status != record.status:
                    record.status = status
                    record.recorded_by = request.user
                    record.recorded_at = now
                    record.save(update_fields=["status", "recorded_by", "recorded_at"])
            messages.success(request, "Attendance saved.")
            return redirect("rehearsal-attendance", pk=pk, rehearsal_pk=rehearsal.pk)
    return render(request, "productions/attendance.html", {
        "production": production, "rehearsal": rehearsal,
        "records": records, "form": form, "can_record": can_record,
    })


@login_required
def cue_sheet(request, pk):
    production, membership = _membership(request, pk)
    cues = Cue.objects.filter(line__scene__production=production).select_related("line__scene")
    return render(request, "productions/cue_sheet.html", {
        "production": production, "cues": cues,
        "can_edit_cues": membership.role == "stage_manager",
    })


@login_required
@transaction.atomic
def cue_edit(request, pk, cue_pk=None):
    production, membership = _membership(request, pk)
    if membership.role != "stage_manager":
        raise Http404
    Production.objects.select_for_update().get(pk=pk)
    cue = get_object_or_404(Cue, pk=cue_pk, line__scene__production=production) if cue_pk else None
    if request.method == "POST" and request.POST.get("action") == "delete" and cue:
        cue.delete()
        return redirect("cue-sheet", pk=pk)
    form = CueForm(request.POST if request.method == "POST" else None, instance=cue, production=production)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("cue-sheet", pk=pk)
    return render(request, "productions/cue_form.html", {"production": production, "form": form, "cue": cue})


@login_required
def company_invite(request, pk):
    production, membership = _membership(request, pk)
    if membership.role != "director":
        raise Http404
    form = CompanyInviteForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        _, created = Membership.objects.get_or_create(
            production=production, user=form.invited_user,
            defaults={"role": form.cleaned_data["role"]},
        )
        if created:
            messages.success(request, "Company member added. They can now open this production from My productions.")
            return redirect("production-detail", pk=pk)
        form.add_error("email", "This account is already in the company. Its role has not been changed.")
    return render(request, "productions/invite.html", {"production": production, "form": form})
