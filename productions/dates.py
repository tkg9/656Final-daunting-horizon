"""Dates as the site's pages show them: "Dec 4, 2026", or "Dec 4, 2026 to Dec 13, 2026"."""
from django.utils.dateformat import format as format_date

DAY_FORMAT = "M j, Y"


def format_days(first_day, last_day):
    first = format_date(first_day, DAY_FORMAT)
    return first if last_day == first_day else f"{first} to {format_date(last_day, DAY_FORMAT)}"


def run_dates(opening, closing):
    """A production's run from whichever of its dates are set; empty when neither is."""
    if opening and closing:
        return format_days(opening, closing)
    if opening:
        return f"Opens {format_date(opening, DAY_FORMAT)}"
    if closing:
        return f"Closes {format_date(closing, DAY_FORMAT)}"
    return ""
