# Prove the A/B counting rules and add a way to clear test visits

**From:** tkg9
**Date:** 2026-12-06
**User story:** none (issue #53)

## Request

Give every rule in the course's A/B test section a test, including a click made
the way the grading bot makes it (HTTPS behind the proxy, CSRF on, each
production host). Add a management command that clears stored visits, and
document the step to run before the production A/B run.

## Done when

- Each of the 12 items on #53 has a passing test.
- `python manage.py clear_abtest_visits --yes` deletes all visits and reports the counts.
- The README explains the page and the clearing step.

## Notes

Do not change the path, the button markup or the server-side rendering. No
JavaScript. Never load the hosted A/B page.
