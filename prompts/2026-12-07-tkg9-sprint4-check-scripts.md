# Cover the Sprint 4 pages in the smoke and layout check scripts

**From:** tkg9
**Date:** 2026-12-07
**User story:** none (part of #55, item 2 and the layout half of item 1)

## Request

Extend the local write mode of `scripts/site_smoke.py` so that, in its own QA production, it also casts the actor from the Cast page, schedules a rehearsal by choosing a scene the character speaks in (without ticking the actor under Also call) and checks the actor is called because of the casting, writes the actor a note as the director, opens My part as the actor (character, scene, marked lines, rehearsal, note), checks the actor gets a 404 when posting a note, checks Program opens for the director and not for the actor, and removes an item through the Items and tasks removal flow. Keep the existing checks, their order and the read-only mode as they are.

Add Cast, the rehearsal create form with its scene checklist, Program, the item removal confirmation and My part to `scripts/check_layout.py`, at both widths, under the same rules. My part uses an optional actor account (`LAYOUT_ACTOR_USERNAME`, `LAYOUT_ACTOR_PASSWORD`) and is skipped without one only with `--allow-skip my-part`.

## Done when

- Both scripts pass against a fresh, seeded local database, and the smoke script passes twice in a row.
- Tests cover what can be checked without a browser: the page list, the actor variables and the skip rule.
- `python manage.py test` passes and no migration is missing.

## Notes

Read the views, forms and templates for the real field names and addresses. No new dependency. No application change unless a new page fails a layout rule and the fix is small. Run the layout check with `--no-screenshots` and commit no image. No secrets in any file, output or report.
