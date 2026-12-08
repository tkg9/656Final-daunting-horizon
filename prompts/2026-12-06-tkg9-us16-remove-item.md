# Remove an item from Items & tasks

**From:** tkg9
**Date:** 2026-12-06
**User story:** US-16 (#52)

## Request

Let a stage manager remove an item or task that was added by mistake: a Remove link on the edit page, a confirmation page that names the item, and a POST that deletes it and returns to the list with a message. Add an Items and tasks section to the README.

## Done when

- Each of the five acceptance criteria on #52 has a passing test.
- `python manage.py test` passes.
- No migration is missing.

## Notes

Stage managers only; everyone else gets 404. A GET never deletes. No JavaScript and no new dependencies.
