# Schedule rehearsals for chosen scenes

**From:** tkg9
**Date:** 2026-12-07
**User story:** US-5 (#12, with #47 and #48)

## Request

When a director or stage manager creates a rehearsal, let them choose scenes from the script. Call every actor cast in a character who speaks in those scenes, once each, and let more actors be added by hand. Show each rehearsal's scenes and who is called, with the character that puts them there. Replacing the script keeps the rehearsal and its attendance.

## Done when

- Each of the eleven acceptance criteria on #12 has a passing test.
- `python manage.py test` passes.
- No migration is missing.

## Notes

Builds on casting from US-4 (#68); the pull request is stacked on that branch. Who is called is stored as the existing attendance rows. No JavaScript and no new dependencies.
