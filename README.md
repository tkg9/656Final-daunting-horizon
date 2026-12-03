# 656Final

StageCraft, a backstage assistant for theatre stage managers and crews.
MGT 656 (Fall 2026) final project, team daunting-horizon.

- [Project proposal](docs/proposal.md)
- [User stories](docs/user-stories.md)
- [Progress log](PROGRESS.md)
- [Prompts for the coding agent](prompts/README.md)
- [Visual brand](visual-brand/README.md) and [building pages](docs/building-pages.md)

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

## Script-line cues (US-8)

Open a production's **Cue sheet**. Stage managers can add, edit, and delete
lighting, sound, and set cues by selecting a stored scene/line reference and
entering a label and instruction. All company members can read the sheet;
only stage managers can edit it. Cues are ordered by scene number, line
number, then creation ID for cues on the same line.

Select **Print cue sheet** to open the browser print dialog (including Save as
PDF). Print styling hides navigation and editing controls and repeats table
headers. Run `python manage.py migrate` to create the cue tables and backfill
line references for existing scenes. Lines include scene headings and blank
lines, numbered from 1 within each scene. Replacing a script is blocked while
it has cues, protecting existing references; remove cues explicitly first.

## Invite company members (US-1 / issue #7)

As a production director, open the production and choose **Invite company
member**. Enter an existing active account's email and select director, stage
manager, actor, or crew. The member gets immediate access from **My productions**;
this flow does not send email or create accounts. Email matching ignores case.
Unknown, inactive, or ambiguous accounts are rejected. Existing members keep
their current role if invited again. Only directors can open or submit the
invitation form; production roles do not grant Django admin privileges.

## Program entry

Every company member sees a **Program entry** checklist item on the production
page. It is open while the entry is incomplete and closes with a **Done** label
once the member has both a photo and a bio. Each member sees and edits only their
own entry; any member of the production can load any member's program photo
(the data for a director-assembled program).

- **Bio**: up to 500 characters, autosaved about 800 ms after typing stops and on
  blur. Without JavaScript, the Save bio button submits the same endpoint.
- **Photo**: JPEG, PNG, WebP or GIF up to 20 MB (`PROGRAM_PHOTO_MAX_BYTES`).
  Members drag and zoom a square crop (arrow keys and +/- also work). The server
  applies EXIF orientation, crops, resizes to 400x400, and stores a metadata-free
  JPEG in the database, since Render's free filesystem is ephemeral. The original
  upload is never kept.

Run `python manage.py migrate` to create the `ProgramEntry` table. Pillow is a new
dependency (`pip install -r requirements.txt`).
