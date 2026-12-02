"""Template tags for the StageCraft visual brand. Load with {% load brand %}.

{% icon "cue" %}                         an icon from visual-brand/icons
{% action url "Cue sheet" "cue-sheet" %} a bordered action link with an icon
{% tape "Director" %} / {% tape "Late" "standby" %}  a tape label
{% page_header "Title" lead="..." back_url=... back_label="..." %}
"""
from django import template
from django.templatetags.static import static
from django.utils.html import format_html

from brand.assets import ICON_NAMES, TAPE_VARIANTS

register = template.Library()


@register.simple_tag
def icon(name):
    if name not in ICON_NAMES:
        raise template.TemplateSyntaxError(f'No icon "{name}" in visual-brand/icons. Available: {", ".join(sorted(ICON_NAMES))}')
    return format_html('<span class="icon" style="--icon: url({})" aria-hidden="true"></span>', static(f'brand/icons/{name}.svg'))


@register.simple_tag
def action(href, label, icon_name=None):
    return format_html('<a class="action" href="{}">{}{}</a>', href, icon(icon_name) if icon_name else '', label)


@register.simple_tag
def tape(text, variant=''):
    if variant not in TAPE_VARIANTS:
        raise template.TemplateSyntaxError(f'Tape variant must be one of {TAPE_VARIANTS}, not "{variant}"')
    return format_html('<span class="tape{}">{}</span>', f' {variant}' if variant else '', text)


@register.inclusion_tag('brand/page_header.html')
def page_header(title, lead='', back_url='', back_label='Back'):
    return {'title': title, 'lead': lead, 'back_url': back_url, 'back_label': back_label}
