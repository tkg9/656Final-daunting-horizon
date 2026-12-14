from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import BooleanField, Count, ExpressionWrapper, F, Prefetch, Q, TextField, Value
from django.db.models.functions import Coalesce
from django.http import Http404, HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from notices import invitations, mail

from . import script
from .breakdown import add_to_tracker, draft_next_batch, link_speakers, saved_draft
from .forms import (
    AttendanceForm, CastForm, CharacterForm, CompanyInviteForm, CueForm, DirectorNoteForm, ItemFilterForm, ProductionForm,
    ProductionInfoForm, ProductionItemForm, RehearsalForm, ScriptFileForm, ScriptForm,
)
from .importers import MAX_UPLOAD_BYTES, UnreadableScript, extract_text
from .models import (
    ADMIN_ROLES, EDITOR_ROLES, ActorNote, BreakdownSuggestion, Character, Cue, Membership, ProgramEntry,
    Production, Scene,
)
from .poster import process_poster
from .program_photo import EXPORT_HINT, PhotoError, process_photo

EDITORS = EDITOR_ROLES
PROGRAM_ENTRY_MESSAGE = "program-entry"


def _membership(request, pk):
    production = get_object_or_404(Production.objects.defer("poster"), pk=pk)
    membership = production.memberships.filter(user=request.user).first()
    if membership is None:
        raise Http404
    return production, membership


def _admin(request, pk):
    production, membership = _membership(request, pk)
    if not membership.is_admin:
        raise Http404
    return production, membership


@login_required
def production_list(request):
    memberships = (
        request.user.memberships.select_related("production").defer("production__poster")
        .annotate(
            scene_count=Count("production__scenes", distinct=True),
            member_count=Count("production__memberships", distinct=True),
        )
        .order_by("-production__created_at")
    )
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
        "can_edit": membership.can_edit,
        "members": production.memberships.select_related("user").order_by("role", "user__username"),
        "scenes": production.scenes.only("production", "number", "heading"),
        "cue_count": Cue.objects.filter(line__scene__production=production).count(),
        "upcoming": _upcoming_rehearsals(production) if membership.can_edit else [],
        "entry": ProgramEntry.objects.get_or_create(membership=membership)[0],
        "entry_messages": [m for m in messages.get_messages(request) if m.extra_tags == PROGRAM_ENTRY_MESSAGE],
        "entry_message_tag": PROGRAM_ENTRY_MESSAGE,
        "photo_max_bytes": settings.PROGRAM_PHOTO_MAX_BYTES,
        "photo_refusal": f"That file cannot be used as a photo. {EXPORT_HINT}",
    })


def _upcoming_rehearsals(production):
    return list(
        production.rehearsals.filter(starts_at__gte=timezone.now())
        .annotate(called_count=Count("attendance"))
        .order_by("starts_at")[:3]
    )


@login_required
def script_upload(request, pk):
    production, membership = _membership(request, pk)
    if membership.role not in EDITORS:
        if request.method != "GET":
            raise Http404
        return _render_script(request, production, membership)
    if request.method == "POST" and request.POST.get("action") == "import":
        return _import_script_file(request, production, membership)
    form = ScriptForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            # Serialize script replacement and cue writes for this production.
            Production.objects.select_for_update().only("pk").get(pk=pk)
            if Cue.objects.filter(line__scene__production=production).exists():
                form.add_error(None, "This script has cues. Remove its cues before replacing the script.")
                return _render_script(request, production, membership, form)
            production.scenes.all().delete()
            for scene in script.split_scenes(form.cleaned_data["script"]):
                Scene.objects.create(production=production, **scene)
            link_speakers(production)
        return redirect("production-detail", pk=production.pk)
    return _render_script(request, production, membership, form)


def _import_script_file(request, production, membership):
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
    return _render_script(request, production, membership, form, upload_form, imported)


def _render_script(request, production, membership, form=None, upload_form=None, imported=""):
    drive = {"clientId": settings.GOOGLE_CLIENT_ID, "apiKey": settings.GOOGLE_API_KEY, "appId": settings.GOOGLE_APP_ID}
    return render(request, "productions/script.html", {
        "production": production,
        "membership": membership,
        "can_edit": membership.can_edit,
        "scenes": production.scenes.all(),
        "form": form or ScriptForm(),
        "upload_form": upload_form or ScriptFileForm(),
        "imported": imported,
        "drive": drive if all(drive.values()) else None,
    })


@login_required
@require_http_methods(["GET", "POST"])
def breakdown(request, pk):
    production, membership = _membership(request, pk)
    if request.method == "POST":
        if not membership.can_edit:
            raise Http404
        result = draft_next_batch(production, request.user, restart=request.POST.get("action") == "restart")
        messages.info(request, result.message)
        return redirect("breakdown", pk=pk)
    scenes, characters = saved_draft(production)
    return render(request, "productions/breakdown.html", {
        "production": production,
        "membership": membership,
        "scenes": scenes,
        "drafted_count": sum(1 for scene in scenes if scene.drafted_at),
        "characters": characters,
        "can_draft": membership.can_edit,
        "can_track": membership.role == "stage_manager",
    })


def _locked_suggestion(production, suggestion_pk):
    # The production lock is the one drafting takes, so suggestion writes serialize with it.
    Production.objects.select_for_update().only("pk").get(pk=production.pk)
    return get_object_or_404(BreakdownSuggestion.objects.select_related("scene"), pk=suggestion_pk, scene__production=production)


def _breakdown_redirect(production, suggestion):
    return redirect(reverse("breakdown", args=[production.pk]) + f"#scene-{suggestion.scene.number}")


@login_required
@require_POST
@transaction.atomic
def breakdown_suggestion_remove(request, pk, suggestion_pk):
    production, membership = _membership(request, pk)
    if not membership.can_edit:
        raise Http404
    suggestion = _locked_suggestion(production, suggestion_pk)
    suggestion.delete()
    messages.success(request, f"Removed {suggestion.text}.")
    return _breakdown_redirect(production, suggestion)


@login_required
@require_POST
@transaction.atomic
def breakdown_suggestion_track(request, pk, suggestion_pk):
    production, membership = _membership(request, pk)
    if membership.role != "stage_manager":
        raise Http404
    suggestion = _locked_suggestion(production, suggestion_pk)
    if not suggestion.trackable:
        raise Http404
    if suggestion.item_id is None and add_to_tracker(production, suggestion):
        messages.success(request, f"Added {suggestion.text} to Items & tasks as Needed.")
    else:
        messages.info(request, f"{suggestion.text} is already in Items & tasks.")
    return _breakdown_redirect(production, suggestion)


@login_required
@require_GET
def cast(request, pk):
    production, membership = _membership(request, pk)
    return _render_cast(request, production, membership)


def _render_cast(request, production, membership, add_form=None, cast_form=None):
    is_director = membership.role == "director"
    notes = Prefetch("notes", queryset=ActorNote.objects.with_author(), to_attr="note_list")
    return render(request, "productions/cast.html", {
        "production": production,
        "membership": membership,
        "characters": list(production.characters.select_related("actor__user")),
        "is_director": is_director,
        "actors": list(production.memberships.filter(role="actor").select_related("user").prefetch_related(notes).order_by("user__username")) if is_director else [],
        "add_form": add_form or CharacterForm(production=production),
        "cast_form": cast_form,
        "part": _part(membership) if membership.role == "actor" else None,
    })


def _part(membership):
    """The actor's characters, each with .part_scenes: the scenes where that character speaks."""
    scenes = Prefetch("scenes", queryset=Scene.objects.defer("text"), to_attr="part_scenes")
    return list(membership.characters.prefetch_related(scenes))


def _director(request, pk):
    """Director check under the production lock the breakdown takes, so cast writes serialize with drafting."""
    get_object_or_404(Production.objects.select_for_update().only("pk"), pk=pk)
    production, membership = _membership(request, pk)
    if membership.role != "director":
        raise Http404
    return production, membership


@login_required
@transaction.atomic
def cast_add(request, pk):
    production, membership = _director(request, pk)
    if request.method != "POST":
        return redirect("cast", pk=pk)
    form = CharacterForm(request.POST, production=production)
    if not form.is_valid():
        return _render_cast(request, production, membership, add_form=form)
    name = form.cleaned_data["name"]
    try:
        # A writer that skips the production lock can still insert the same name first.
        with transaction.atomic():
            Character.objects.create(production=production, name=name)
    except IntegrityError:
        form.add_error("name", CharacterForm.DUPLICATE.format(name))
        return _render_cast(request, production, membership, add_form=form)
    messages.success(request, f"Added {name}.")
    return redirect("cast", pk=pk)


@login_required
@transaction.atomic
def cast_remove(request, pk, character_pk):
    production, _ = _director(request, pk)
    character = get_object_or_404(production.characters, pk=character_pk)
    if request.method != "POST":
        return redirect("cast", pk=pk)
    character.delete()
    messages.success(request, f"Removed {character.name}.")
    return redirect("cast", pk=pk)


@login_required
@transaction.atomic
def cast_actor(request, pk, character_pk):
    production, membership = _director(request, pk)
    character = get_object_or_404(production.characters.select_related("production"), pk=character_pk)
    if request.method != "POST":
        return redirect("cast", pk=pk)
    form = CastForm(request.POST, character=character)
    if not form.is_valid():
        return _render_cast(request, production, membership, cast_form=form)
    character.actor = form.cleaned_data["actor"]
    character.save(update_fields=["actor"])
    if character.actor:
        messages.success(request, f"{character.name} is now played by {character.actor.user.username}.")
    else:
        messages.success(request, f"{character.name} is now not cast.")
    return redirect("cast", pk=pk)


@login_required
def rehearsal_list(request, pk):
    production, membership = _membership(request, pk)
    if membership.role not in EDITORS:
        raise Http404
    form = RehearsalForm(request.POST if request.method == "POST" else None, production=production)
    if request.method == "POST":
        with transaction.atomic():
            # Validate and save under the lock script replacement and casting take, so neither changes in between.
            Production.objects.select_for_update().only("pk").get(pk=pk)
            if form.is_valid():
                rehearsal = form.save(commit=False)
                rehearsal.production = production
                rehearsal.created_by = request.user
                rehearsal.save()
                form.save_m2m()
                rehearsal.call(form.cleaned_data["called_actors"])
                return redirect("rehearsal-attendance", pk=pk, rehearsal_pk=rehearsal.pk)
    return render(request, "productions/rehearsals.html", {
        "production": production, "membership": membership, "form": form,
        "rehearsals": production.rehearsals.with_scenes(),
        "can_create": form.fields["scenes"].queryset.exists() or form.fields["called_actors"].queryset.exists(),
    })


@login_required
def rehearsal_attendance(request, pk, rehearsal_pk):
    production, membership = _membership(request, pk)
    if membership.role not in EDITORS:
        raise Http404
    rehearsal = get_object_or_404(production.rehearsals.with_scenes(), pk=rehearsal_pk)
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
    characters = rehearsal.characters_by_actor()
    for record in records:
        record.characters = characters.get(record.actor_id, [])
    scenes = list(rehearsal.scenes.all())
    return render(request, "productions/attendance.html", {
        "production": production, "membership": membership, "rehearsal": rehearsal,
        "records": records, "form": form, "can_record": can_record,
        "scenes": scenes, "nobody_cast": bool(scenes) and not any(record.characters for record in records),
    })


@login_required
def cue_sheet(request, pk):
    production, membership = _membership(request, pk)
    cues = Cue.objects.filter(line__scene__production=production).select_related("line__scene")
    return render(request, "productions/cue_sheet.html", {
        "production": production, "membership": membership, "cues": cues,
        "can_edit_cues": membership.role == "stage_manager",
    })


@login_required
@transaction.atomic
def cue_edit(request, pk, cue_pk=None):
    production, membership = _membership(request, pk)
    if membership.role != "stage_manager":
        raise Http404
    Production.objects.select_for_update().only("pk").get(pk=pk)
    cue = get_object_or_404(Cue, pk=cue_pk, line__scene__production=production) if cue_pk else None
    if request.method == "POST" and request.POST.get("action") == "delete" and cue:
        cue.delete()
        return redirect("cue-sheet", pk=pk)
    form = CueForm(request.POST if request.method == "POST" else None, instance=cue, production=production)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("cue-sheet", pk=pk)
    return render(request, "productions/cue_form.html", {"production": production, "membership": membership, "form": form, "cue": cue})


@login_required
def company(request, pk):
    production, membership = _membership(request, pk)
    return _render_company(request, production, membership)


def _render_company(request, production, membership, invite_form=None):
    return render(request, "productions/company.html", {
        "production": production,
        "membership": membership,
        "is_admin": membership.is_admin,
        "members": production.memberships.select_related("user").order_by("role", "user__username"),
        "roles": Membership.ROLES,
        "invite_form": invite_form or CompanyInviteForm(),
        "pending": production.pending_invitations.live() if membership.is_admin else [],
        "email_on": mail.is_on(),
    })


@login_required
def company_invite(request, pk):
    production, membership = _admin(request, pk)
    if request.method != "POST":
        return redirect("company", pk=pk)
    form = CompanyInviteForm(request.POST)
    if form.is_valid() and form.invited_user is None:
        invitation = invitations.hold(production, form.cleaned_data["email"], form.cleaned_data["role"], request.user)
        if invitation:
            result = invitations.send_invitation(invitation)
            emailed = "They have been emailed to sign in with Google using that address." if result.sent else result.problem
            messages.success(request, f"Invitation held for {invitation.email} as {invitation.get_role_display().lower()}. {emailed}")
            return redirect("company", pk=pk)
        form.add_error("email", "This address was emailed an invitation to this production in the last 24 hours.")
    elif form.is_valid():
        member, created = Membership.objects.get_or_create(
            production=production, user=form.invited_user,
            defaults={"role": form.cleaned_data["role"]},
        )
        if created:
            result = invitations.notify_added(member, request.user)
            emailed = "They have been emailed to say so." if result.sent else result.problem
            messages.success(request, f"Company member added. They can now open this production from My productions. {emailed}")
            return redirect("company", pk=pk)
        form.add_error("email", "This account is already in the company. Its role has not been changed.")
    return _render_company(request, production, membership, form)


def _locked_admin(request, pk):
    """Admin check under a production lock, so concurrent changes can't leave a production without an admin."""
    get_object_or_404(Production.objects.select_for_update().only("pk"), pk=pk)
    return _admin(request, pk)


def _last_admin(production, target):
    return target.is_admin and production.memberships.filter(role__in=ADMIN_ROLES).count() < 2


LAST_ADMIN_MESSAGE = "A production needs at least one director or executive producer. Make someone else one first."


@login_required
@require_POST
@transaction.atomic
def company_role(request, pk, membership_pk):
    production, membership = _locked_admin(request, pk)
    target = get_object_or_404(production.memberships.select_related("user"), pk=membership_pk)
    role = request.POST.get("role")
    if role not in dict(Membership.ROLES):
        messages.error(request, "Choose a role from the list.")
    elif role == target.role:
        messages.info(request, f"{target.user.username} is already {target.get_role_display().lower()}.")
    elif role not in ADMIN_ROLES and _last_admin(production, target):
        messages.error(request, LAST_ADMIN_MESSAGE)
    else:
        if target.role == "actor":
            target.characters.update(actor=None)
        target.role = role
        target.save(update_fields=["role"])
        messages.success(request, f"{target.user.username} is now {target.get_role_display().lower()}.")
    return redirect("company", pk=pk)


@login_required
@transaction.atomic
def company_remove(request, pk, membership_pk):
    production, membership = _locked_admin(request, pk)
    target = get_object_or_404(production.memberships.select_related("user"), pk=membership_pk)
    if request.method != "POST":
        return render(request, "productions/company_remove.html", {
            "production": production, "membership": membership, "target": target,
            "is_last_admin": _last_admin(production, target),
        })
    if _last_admin(production, target):
        messages.error(request, LAST_ADMIN_MESSAGE)
        return redirect("company", pk=pk)
    target.delete()
    messages.success(request, f"{target.user.username} was removed from the company.")
    if target.user_id == request.user.pk:
        return redirect("production-list")
    return redirect("company", pk=pk)


@login_required
def production_info(request, pk):
    production, membership = _membership(request, pk)
    return render(request, "productions/info.html", {
        "production": production,
        "membership": membership,
        "is_admin": membership.is_admin,
        "updated_by": production.info_updated_by,
    })


@login_required
def production_info_edit(request, pk):
    production, membership = _admin(request, pk)
    form = ProductionInfoForm(request.POST if request.method == "POST" else None, instance=production)
    if request.method == "POST" and form.is_valid():
        info = form.save(commit=False)
        info.info_updated_at = timezone.now()
        info.info_updated_by = request.user
        info.save(update_fields=[*form.fields, "info_updated_at", "info_updated_by"])
        messages.success(request, "Info saved.")
        return redirect("production-info", pk=pk)
    return render(request, "productions/info_edit.html", {"production": production, "membership": membership, "form": form})


@login_required
def production_director_note(request, pk):
    production, membership = _membership(request, pk)
    if membership.role != "director":
        raise Http404
    form = DirectorNoteForm(request.POST if request.method == "POST" else None, instance=production)
    if request.method == "POST" and form.is_valid():
        form.save(commit=False).save(update_fields=["director_note"])
        messages.success(request, "Director's note saved.")
        return redirect("production-info", pk=pk)
    return render(request, "productions/director_note.html", {"production": production, "membership": membership, "form": form})


@login_required
@require_POST
def production_poster_upload(request, pk):
    production, _ = _admin(request, pk)
    upload = request.FILES.get("poster")
    if upload is None:
        messages.error(request, "Choose a poster to upload.")
    else:
        try:
            production.set_poster(process_poster(upload), request.user)
        except PhotoError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "Poster saved.")
    return redirect("production-info-edit", pk=pk)


@login_required
@require_POST
def production_poster_remove(request, pk):
    production, _ = _admin(request, pk)
    production.set_poster(None, request.user)
    messages.success(request, "Poster removed.")
    return redirect("production-info-edit", pk=pk)


@login_required
def production_poster(request, pk):
    production, _ = _membership(request, pk)
    if not production.has_poster:
        raise Http404
    response = HttpResponse(bytes(production.poster), content_type="image/jpeg")
    response["Cache-Control"] = "private, max-age=86400"
    return response


def _program_entry_redirect(request, production, level, text):
    messages.add_message(request, level, text, extra_tags=PROGRAM_ENTRY_MESSAGE)
    return redirect(reverse("production-detail", args=[production.pk]) + "#program-entry")


@login_required
@require_POST
def program_entry_bio(request, pk):
    production, membership = _membership(request, pk)
    entry, _ = ProgramEntry.objects.get_or_create(membership=membership)
    bio = request.POST.get("bio", "").replace("\r\n", "\n")
    wants_json = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    if len(bio) > ProgramEntry.BIO_MAX_LENGTH:
        error = f"Keep your bio to {ProgramEntry.BIO_MAX_LENGTH} characters or fewer."
        if wants_json:
            return JsonResponse({"saved": False, "error": error}, status=400)
        return _program_entry_redirect(request, production, messages.ERROR, error)
    entry.bio = bio
    entry.save(update_fields=["bio", "updated_at"])
    if wants_json:
        return JsonResponse({"saved": True, "complete": entry.is_complete, "missing": entry.missing, "length": len(bio)})
    return _program_entry_redirect(request, production, messages.SUCCESS, "Bio saved.")


@login_required
@require_POST
def program_entry_photo_upload(request, pk):
    production, membership = _membership(request, pk)
    entry, _ = ProgramEntry.objects.get_or_create(membership=membership)
    upload = request.FILES.get("photo")
    if upload is None:
        return _program_entry_redirect(request, production, messages.ERROR, "Choose a photo to upload.")
    try:
        entry.set_photo(process_photo(upload, request.POST))
    except PhotoError as error:
        return _program_entry_redirect(request, production, messages.ERROR, str(error))
    return _program_entry_redirect(request, production, messages.SUCCESS, "Photo saved.")


@login_required
def program_entry_photo(request, pk, membership_pk):
    production, _ = _membership(request, pk)
    entry = get_object_or_404(ProgramEntry, membership__pk=membership_pk, membership__production=production)
    if not entry.has_photo:
        raise Http404
    response = HttpResponse(bytes(entry.photo), content_type="image/jpeg")
    response["Cache-Control"] = "private, max-age=86400"
    return response


@login_required
@require_GET
def program_book(request, pk):
    production, membership = _membership(request, pk)
    if not membership.sees_program:
        raise Http404
    members = list(
        production.memberships.select_related("user")
        .annotate(
            has_photo=ExpressionWrapper(
                Q(program_entry__photo__isnull=False) & ~Q(program_entry__photo=b""), output_field=BooleanField(),
            ),
            photo_updated_at=F("program_entry__photo_updated_at"),
            bio=Coalesce("program_entry__bio", Value(""), output_field=TextField()),
        )
        .order_by("role", "user__username")
    )
    for member in members:
        member.has_bio = bool(member.bio.strip())
        member.is_complete = ProgramEntry.counts_as_complete(member.has_photo, member.bio)
    complete_count = sum(member.is_complete for member in members)
    show_incomplete = request.GET.get("show") == "incomplete"
    return render(request, "productions/program_book.html", {
        "production": production,
        "membership": membership,
        "members": [m for m in members if not m.is_complete] if show_incomplete else members,
        "progress": f"{complete_count} of {len(members)} complete",
        "show_incomplete": show_incomplete,
    })


@login_required
@require_GET
def item_list(request, pk):
    production, membership = _membership(request, pk)
    form = ItemFilterForm(request.GET)
    items = production.items.select_related("responsible__user")
    if form.is_valid() and form.cleaned_data["kind"]:
        items = items.filter(kind=form.cleaned_data["kind"])
    return render(request, "productions/items.html", {
        "production": production, "membership": membership,
        "form": form, "items": items, "can_manage_items": membership.role == "stage_manager",
    })


def _stage_manager(request, pk):
    production, membership = _membership(request, pk)
    if membership.role != "stage_manager":
        raise Http404
    return production, membership


@login_required
def item_edit(request, pk, item_pk=None):
    production, membership = _stage_manager(request, pk)
    item = get_object_or_404(production.items, pk=item_pk) if item_pk is not None else None
    form = ProductionItemForm(
        request.POST if request.method == "POST" else None, instance=item, production=production,
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Production item saved.")
        return redirect("item-list", pk=pk)
    return render(request, "productions/item_form.html", {
        "production": production, "membership": membership, "form": form, "item": item,
    })


@login_required
def item_remove(request, pk, item_pk):
    production, membership = _stage_manager(request, pk)
    item = get_object_or_404(production.items, pk=item_pk)
    if request.method != "POST":
        return render(request, "productions/item_confirm_remove.html", {
            "production": production, "membership": membership, "item": item,
        })
    item.delete()
    messages.success(request, f"{item.name} was removed from items and tasks.")
    return redirect("item-list", pk=pk)
