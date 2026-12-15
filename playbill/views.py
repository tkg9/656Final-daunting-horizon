from django.contrib.auth.decorators import login_required
from django.db.models import Min
from django.http import Http404, HttpResponse
from django.utils import dateformat
from django.utils.http import content_disposition_header
from django.utils.text import slugify
from django.views.decorators.http import require_safe

from productions.access import membership_or_404

from .pdf import Person, Playbill, build

COMPANY_ORDER = ["actor", "director", "executive_producer", "stage_manager", "crew"]


def display_name(user):
    """The account's full name, else its username up to any @, so no email address is printed."""
    return user.get_full_name().strip() or user.username.partition("@")[0] or user.username


def show_dates(opening, closing):
    if opening and closing and opening != closing:
        if (opening.year, opening.month) == (closing.year, closing.month):
            return f"{dateformat.format(opening, 'F j')} to {dateformat.format(closing, 'j, Y')}"
        if opening.year == closing.year:
            return f"{dateformat.format(opening, 'F j')} to {dateformat.format(closing, 'F j, Y')}"
        return f"{dateformat.format(opening, 'F j, Y')} to {dateformat.format(closing, 'F j, Y')}"
    if opening and closing:
        return dateformat.format(opening, "F j, Y")
    if opening:
        return f"Opens {dateformat.format(opening, 'F j, Y')}"
    if closing:
        return f"Closes {dateformat.format(closing, 'F j, Y')}"
    return ""


def playbill_for(production):
    """Everything the playbill prints, read from this production's rows in a fixed number of queries."""
    members = list(production.memberships.select_related("user", "program_entry"))
    names = {member.pk: display_name(member.user) for member in members}
    characters = list(production.characters.filter(actor__role="actor").annotate(first_scene=Min("scenes__number")))
    in_order = bool(characters) and all(character.first_scene is not None for character in characters)
    characters.sort(key=(lambda c: (c.first_scene, c.pk)) if in_order else (lambda c: (c.name.casefold(), c.pk)))
    parts = {}
    for character in characters:
        parts.setdefault(character.actor_id, []).append(character.name)

    members.sort(key=lambda m: (COMPANY_ORDER.index(m.role), names[m.pk].casefold(), m.pk))

    def person(member, role):
        entry = getattr(member, "program_entry", None)
        photo = bytes(entry.photo) if entry and entry.has_photo else None
        # A bio is one paragraph: line breaks and runs of spaces print as one space.
        return Person(names[member.pk], role, " ".join(entry.bio.split()) if entry else "", photo)

    company = tuple(person(m, ", ".join(parts[m.pk]) if m.pk in parts else m.get_role_display()) for m in members)
    return Playbill(
        title=production.title,
        venue=production.venue,
        tagline=production.tagline,
        dates=show_dates(production.opening_date, production.closing_date),
        poster=bytes(production.poster) if production.has_poster else None,
        note=production.director_note,
        directors=tuple(person(m, "Director") for m in members if m.role == "director"),
        cast=tuple((character.name, names[character.actor_id]) for character in characters),
        in_order_of_appearance=in_order,
        team=tuple((m.get_role_display(), names[m.pk]) for m in members if m.role != "actor"),
        company=company,
    )


@login_required
@require_safe
def playbill_pdf(request, pk):
    production, membership = membership_or_404(request, pk)
    if not membership.sees_program:
        raise Http404
    response = HttpResponse(build(playbill_for(production)), content_type="application/pdf")
    filename = f"{slugify(production.title) or 'production'}-playbill.pdf"
    response["Content-Disposition"] = content_disposition_header(True, filename)
    response["Cache-Control"] = "private, no-store"
    return response
