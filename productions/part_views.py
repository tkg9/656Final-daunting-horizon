from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_GET

from .models import Scene
from .views import _membership


@login_required
@require_GET
def my_part(request, pk):
    production, membership = _membership(request, pk)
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

