# Cast actors in roles

**From:** tkg9
**Date:** 2026-12-06
**User story:** US-4 (#11)

## Request

Add a Cast page that every member can open. It lists each character with the actor cast in it. A director can add and remove characters and cast a company member who has the actor role. An actor sees their own characters and the scenes where each speaks. Casting is cleared when the actor leaves or changes role.

## Done when

- Each of the ten acceptance criteria on #11 has a passing test.
- `python manage.py test` passes.
- No migration is missing.

## Notes

Builds on the characters saved by US-3 (#63); the pull request is stacked on that branch. Only directors write. No JavaScript and no new dependencies.
