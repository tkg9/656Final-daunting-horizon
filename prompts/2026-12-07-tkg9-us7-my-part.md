# My part page for actors and notes from the director

**From:** tkg9
**Date:** 2026-12-07
**User story:** US-7 (#14, with #49 and #50)

## Request

Give each actor a My part page with their characters, their upcoming rehearsal calls, notes from the director and the scenes their characters speak in, with the full text and their own lines marked. Let a director write a note of up to 2,000 characters to one actor from the Cast page and delete a note they wrote. An actor never sees another actor's notes.

## Done when

- Each of the ten acceptance criteria on #14 has a passing test.
- `python manage.py test` passes.
- No migration is missing.

## Notes

Builds on casting from US-4 (#68) and rehearsal scenes from US-5 (#71); the pull request is stacked on #71. Reuse the scene, character and rehearsal queries those stories added and the existing script parser. The page's query count must not grow with its contents. No JavaScript and no new dependencies.
