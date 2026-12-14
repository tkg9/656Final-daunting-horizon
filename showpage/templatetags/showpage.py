"""Public page links for the production Info and Edit info pages. Load with {% load showpage %}.

{% public_page_link production %}      one line with the link, while the page is on
{% public_page_controls production %}  the Public page section with the on/off button
"""
from django import template
from django.urls import reverse

from showpage.models import PublicPage

register = template.Library()


def _url(request, page):
    return request.build_absolute_uri(reverse("public-page", args=[page.slug]))


@register.inclusion_tag("showpage/_link.html", takes_context=True)
def public_page_link(context, production):
    page = PublicPage.objects.filter(production=production, is_on=True).only("slug").first()
    return {"url": _url(context["request"], page) if page else ""}


@register.inclusion_tag("showpage/_controls.html", takes_context=True)
def public_page_controls(context, production):
    page = PublicPage.objects.filter(production=production).first()
    return {"production": production, "page": page, "url": _url(context["request"], page) if page and page.is_on else ""}
