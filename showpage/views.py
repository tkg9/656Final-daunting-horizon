from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils.text import Truncator
from django.views.decorators.http import require_POST, require_safe

from productions.models import Production
from productions.views import _membership

from .models import PublicPage, new_slug

PUBLIC_FIELDS = ("title", "tagline", "synopsis", "venue", "opening_date", "closing_date", "ticket_url", "poster_updated_at")
DESCRIPTION_LENGTH = 160
POSTER_CACHE = "public, max-age=300"


def _has_public_info(production):
    """Whether anything besides the title is public, read from PUBLIC_FIELDS only (not Production.has_info)."""
    return production.has_poster or any([
        production.tagline, production.synopsis, production.venue,
        production.opening_date, production.closing_date, production.ticket_url,
    ])


def _shown(slug, fields):
    return get_object_or_404(Production.objects.only(*fields), public_page__slug=slug, public_page__is_on=True)


def _description(production):
    text = production.tagline or " ".join(production.synopsis.split())
    return Truncator(text).chars(DESCRIPTION_LENGTH) or f"Dates, venue and tickets for {production.title}."


@require_safe
def public_page(request, slug):
    production = _shown(slug, PUBLIC_FIELDS)
    poster_url = ""
    if production.has_poster:
        poster_url = f"{reverse('public-poster', args=[slug])}?v={int(production.poster_updated_at.timestamp())}"
    return render(request, "showpage/public.html", {
        "production": production,
        "has_info": _has_public_info(production),
        "description": _description(production),
        "page_url": request.build_absolute_uri(reverse("public-page", args=[slug])),
        "poster_url": poster_url,
        "image_url": request.build_absolute_uri(poster_url or static("brand/logo/icon-512.png")),
    })


@require_safe
def public_poster(request, slug):
    production = _shown(slug, ("poster", "poster_updated_at"))
    if not production.has_poster:
        raise Http404
    response = HttpResponse(bytes(production.poster), content_type="image/jpeg")
    response["Cache-Control"] = POSTER_CACHE
    return response


@login_required
@require_POST
@transaction.atomic
def public_page_switch(request, pk):
    get_object_or_404(Production.objects.select_for_update().only("pk"), pk=pk)
    production, membership = _membership(request, pk)
    if not membership.is_admin:
        raise Http404
    is_on = request.POST.get("is_on") == "1"
    if is_on:
        PublicPage.objects.get_or_create(production=production, defaults={"slug": new_slug(production.title)})
    PublicPage.objects.filter(production=production).update(is_on=is_on)
    if is_on:
        messages.success(request, "Public page is on. Anyone with the link can see it.")
    else:
        messages.success(request, "Public page is off. Its link now shows a not-found page.")
    return redirect("production-info-edit", pk=pk)
