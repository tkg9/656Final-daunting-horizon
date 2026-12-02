# 656Final

StageCraft, a backstage assistant for theatre stage managers and crews.
MGT 656 (Fall 2026) final project, team daunting-horizon.

- [Project proposal](docs/proposal.md)
- [User stories](docs/user-stories.md)
- [Progress log](PROGRESS.md)
- [Prompts for the coding agent](prompts/README.md)

## Run locally

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed        # grader accounts
python manage.py runserver   # http://127.0.0.1:8000
```

Without `DATABASE_URL` the app uses a local SQLite file; staging uses Postgres.
Set `OPENROUTER_API_KEY` to draft script breakdowns with OpenRouter. With no key, the breakdown is parsed from the script text. `OPENROUTER_MODEL` defaults to `openai/gpt-4o-mini`.

## Test

```sh
python manage.py test
```

Tests also run on every pull request (GitHub Actions).

## Workflow

Branch, pull request, one teammate's review, merge. No direct pushes to `main`.

## Rehearsal attendance (US-6)

Directors and stage managers can open a production and select **Rehearsals and
attendance**. Create a rehearsal with a title, UTC start time, and called actors
selected from that production's actor memberships. Stage managers can mark each
actor Present, Absent, or Not recorded and save corrections. Directors can view
the saved record; actors and crew cannot access or change attendance. Records
show the last recorder and timestamp. New rehearsals start with attendance
unrecorded, so missing data is not counted as absence.

Run `python manage.py migrate` before using this feature. It adds the minimal
rehearsal/roster foundation for attendance; scene selection and the full US-5
scheduling workflow remain separate. Assign production roles through the
Membership model using the existing team setup.
