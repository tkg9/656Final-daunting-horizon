from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import patch_cache_control
from django.views.decorators.http import require_safe

from productions.access import membership_or_404
from productions.models import Scene

from . import ics
from .models import TOKEN_FORMAT, CalendarFeed, new_token

UID_DOMAIN = "stagecraft"


def calendar_name(production):
    return f"{production.title} rehearsals"


def _own_characters_by_scene(membership):
    """Map each scene id to the names of this actor's characters who speak in it, read in one query."""
    if membership.role != "actor":
        return {}
    by_scene = {}
    links = Scene.characters.through.objects.filter(character__actor=membership).order_by("character_id")
    for scene_id, name in links.values_list("scene_id", "character__name"):
        by_scene.setdefault(scene_id, []).append(name)
    return by_scene


def _description(scenes, characters_by_scene):
    if not scenes:
        return "No scenes listed."
    lines = ["Scenes:"]
    for scene in scenes:
        names = characters_by_scene.get(scene.pk)
        lines.append(f"{scene.number} {scene.heading}" + (f" · You play {', '.join(names)}" if names else ""))
    return "\n".join(lines)


@require_safe
def feed(request):
    token = request.GET.get("key", "")
    if not TOKEN_FORMAT.fullmatch(token):
        raise Http404
    calendar_feed = get_object_or_404(
        CalendarFeed.objects.select_related("membership__production").defer("membership__production__poster"),
        token=token, membership__user__is_active=True)
    membership = calendar_feed.membership
    production = membership.production
    rehearsals = production.rehearsals.with_scenes().order_by("starts_at", "pk")
    if not membership.sees_program:
        rehearsals = rehearsals.filter(attendance__actor_id=membership.user_id)
    characters_by_scene = _own_characters_by_scene(membership)
    events = [{
        "uid": f"rehearsal-{rehearsal.pk}@{UID_DOMAIN}",
        "start": rehearsal.starts_at,
        "summary": f"{production.title}: {rehearsal.title}",
        "description": _description(rehearsal.scenes.all(), characters_by_scene),
    } for rehearsal in rehearsals]
    body = ics.calendar(calendar_name(production), events, timezone.now())
    response = HttpResponse(body, content_type="text/calendar; charset=utf-8")
    patch_cache_control(response, private=True, max_age=300)
    return response


def reset_flag(production_pk):
    """The session key that tells the Calendar section to say, once, that the link was reset."""
    return f"calendar-reset-{production_pk}"


@login_required
def reset(request, pk):
    production, membership = membership_or_404(request, pk)
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    CalendarFeed.objects.update_or_create(membership=membership, defaults={"token": new_token(), "created_at": timezone.now()})
    request.session[reset_flag(production.pk)] = True
    back = "my-part" if request.POST.get("from") == "my-part" and membership.role == "actor" else "production-detail"
    return redirect(reverse(back, args=[production.pk]) + "#calendar")
