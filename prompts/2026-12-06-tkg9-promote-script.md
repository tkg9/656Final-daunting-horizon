# Promote production on purpose

**From:** tkg9
**Date:** 2026-12-06
**User story:** none (issue #54)

## Request

Production no longer deploys when `main` changes. Write a script that promotes one commit to production through the Render API, only after staging has served that commit and passed the smoke check, and document deploying and rolling back.

## Done when

- Each of the five items on #54 is met
- The script never prints the API key or passes it on a command line
- `python manage.py test` passes

## Notes

Bash, curl and python3 only. The service ids and the key come from the environment.
