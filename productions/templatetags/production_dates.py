from django import template

from .. import dates

register = template.Library()


@register.filter
def run_dates(production):
    return dates.run_dates(production.opening_date, production.closing_date)
