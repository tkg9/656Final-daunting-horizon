# Program book: one page with every member's photo and bio

**From:** tkg9
**Date:** 2026-12-06
**User story:** US-15 (#51)

## Request

Add a Program page for directors, executive producers and stage managers that lists every company member with their program photo and bio, marks each entry complete or incomplete, counts the complete ones, filters to the incomplete ones, and prints cleanly.

## Done when

- Each of the eight acceptance criteria on #51 has a passing test
- `python manage.py test` passes
- No migration is missing

## Notes

Reads existing program entries; creates no rows. Photo bytes are not loaded to build the list. No JavaScript and no new dependencies.
