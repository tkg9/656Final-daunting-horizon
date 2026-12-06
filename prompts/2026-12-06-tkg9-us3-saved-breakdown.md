# Save the AI breakdown and cover the whole script

**From:** tkg9
**Date:** 2026-12-06
**User story:** US-3 (#9; pieces #44, #45, #46)

## Request

Finish US-3. The breakdown is drafted when a director or stage manager asks for it and is saved. It covers every scene, one batch per request, and lists characters, props, costumes, set pieces and cues for each scene. A stage manager can add a suggested prop, costume or set piece to Items & tasks. Model requests are capped per account per day.

## Done when

- Each of the 15 acceptance criteria on #9 has a passing test.
- `python manage.py test` passes.
- No migration is missing.

## Notes

Data model in the first comment on #9. One model request per web request, because there is no worker. Parser fallback on any failure. No new dependencies.
