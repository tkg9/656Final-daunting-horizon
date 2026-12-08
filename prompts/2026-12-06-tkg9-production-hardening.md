# Harden production before the A/B run

**From:** tkg9
**Date:** 2026-12-06
**User story:** none (issue #58)

## Request

Close the gaps a check of `main` against the course requirements found: check database connections before reuse, write errors and an access log to stdout, take the seed passwords out of the repo, and refuse to start with `DEBUG` off and the development secret key.

## Done when

- Each of the six items on #58 has a passing test or a file to point at
- `python manage.py test` passes and no migration is missing

## Notes

No change to what a user sees. No new dependencies. The access log leaves out the query string, because the Google sign-in callback carries a code there.
