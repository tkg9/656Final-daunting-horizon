"""Public page links for the production Info and Edit info pages. Load with {% load showpage %}.

{% public_page_link production %}      one line with the link, while the page is on
{% public_page_controls production %}  the Public page section with the on/off button
"""
from django import template
from django.middleware.csrf import get_token
from django.urls import reverse
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from brand.templatetags.brand import tape
from showpage.models import PublicPage

register = template.Library()

SHOWN = "It shows only the title, tagline, poster, venue, dates, ticket link and synopsis."


def _link(request, page):
    url = request.build_absolute_uri(reverse("public-page", args=[page.slug]))
    return format_html('<a href="{}">{}</a>', url, url)


@register.simple_tag(takes_context=True)
def public_page_link(context, production):
    page = PublicPage.objects.filter(production=production, is_on=True).only("slug").first()
    if page is None:
        return ""
    return format_html("<p>Public page: {}</p>", _link(context["request"], page))


@register.simple_tag(takes_context=True)
def public_page_controls(context, production):
    request = context["request"]
    page = PublicPage.objects.filter(production=production).first()
    if page is not None and page.is_on:
        state = format_html("<p>{} Anyone with the link can see it, without signing in. {}</p>\n<p>{}</p>", tape("On", "go"), SHOWN, _link(request, page))
        value, button = "0", '<button type="submit" class="ghost">Turn off public page</button>'
    else:
        again = " Turning it back on brings back the same link." if page is not None else ""
        state = format_html("<p>{} Turn it on to get a link you can share with audiences. {}{}</p>", tape("Off"), SHOWN, again)
        value, button = "1", '<button type="submit">Turn on public page</button>'
    return format_html(
        '<h2 id="public-page">Public page</h2>\n{}\n'
        '<form method="post" action="{}" class="info-form">\n'
        '  <input type="hidden" name="csrfmiddlewaretoken" value="{}">\n'
        '  <input type="hidden" name="is_on" value="{}">\n  {}\n</form>',
        state, reverse("public-page-switch", args=[production.pk]), get_token(request), value, mark_safe(button),
    )
