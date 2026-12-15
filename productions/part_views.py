from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET

from .forms import ActorNoteForm
from .models import ActorNote, Scene
from .access import membership_or_404


@login_required
@require_GET
def my_part(request, pk):
    production, membership = membership_or_404(request, pk)
    if membership.role != "actor":
        raise Http404
    scenes = list(Scene.objects.for_actor(membership).with_characters_of(membership))
    characters = list(membership.characters.all())
    for character in characters:
        character.part_scenes = [scene for scene in scenes if character in scene.own_characters]
    for scene in scenes:
        scene.marked = scene.marked_lines(character.name for character in scene.own_characters)
    return render(request, "productions/my_part.html", {
        "production": production,
        "membership": membership,
        "characters": characters,
        "scenes": scenes,
        "rehearsals": production.rehearsals.upcoming_for(request.user),
        "notes": membership.notes.with_author(),
    })


def _director_production(request, pk):
    production, membership = membership_or_404(request, pk)
    if membership.role != "director":
        raise Http404
    return production


def _notes_redirect(production, actor):
    return redirect(reverse("cast", args=[production.pk]) + f"#notes-{actor.pk}")


@login_required
def actor_note_add(request, pk, membership_pk):
    production = _director_production(request, pk)
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    actor = get_object_or_404(production.memberships.select_related("user"), pk=membership_pk, role="actor")
    form = ActorNoteForm(request.POST)
    if not form.is_valid():
        messages.error(request, f"Note for {actor.user.username} not added. {form.errors['text'][0]}")
        return redirect("cast", pk=production.pk)
    ActorNote.objects.create(actor=actor, author=request.user, text=form.cleaned_data["text"])
    messages.success(request, f"Note added for {actor.user.username}.")
    return _notes_redirect(production, actor)


@login_required
def actor_note_delete(request, pk, note_pk):
    production = _director_production(request, pk)
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    note = get_object_or_404(ActorNote.objects.select_related("actor__user"), pk=note_pk, actor__production=production, author=request.user)
    note.delete()
    messages.success(request, f"Note for {note.actor.user.username} deleted.")
    return _notes_redirect(production, note.actor)
