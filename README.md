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

For repeatable hosted read checks and a local script-to-rehearsal-to-cue HTTP
workflow, see [the script QA report and runner](docs/qa/2026-12-03-script-check.md).

## Phone and desktop check (US-10)

`scripts/check_layout.py` opens these pages at 390 by 844 and 1280 by 800 in Google
Chrome: home, login (and a failed login), My productions, and for each production the
overview, Info, Script (and a script import message), Breakdown, Rehearsals, the first
rehearsal's Attendance, Cue sheet, Items & tasks, Company (and an invite error). The app
has no sign-up page, so none is opened. It checks the rules on issue #23: no sideways
page scroll, prose at least 16 px (on a phone also messages, help text and errors),
phone links, buttons and fields at least 44 px tall, the section nav as a sidebar or a
one-row tab row with the current section in view, tables and script text kept in their
own box, table headers that do not break inside a word, and phone form fields full
width under their label. It prints a table and exits 1 if a rule fails or a page could
not be measured (`--allow-skip PAGE` lets a named page be skipped). It only runs
against `http://127.0.0.1` or `http://localhost`, and Playwright comes from `uv`, not
`requirements.txt`. CI has no browser, so this script is the check for those rules;
`brand/tests/test_layout.py` only checks that the viewport tag and the phone breakpoint
are still there.

Each run rewrites the screenshots in `docs/mgt656/sprints/img/` unless
`--no-screenshots` is given.

```sh
python manage.py seed && python manage.py runserver 127.0.0.1:8765
LAYOUT_USERNAME=admin@example.com LAYOUT_PASSWORD=<seeded password> \
  uv run --with playwright python scripts/check_layout.py http://127.0.0.1:8765 --no-screenshots
```

Add `--production ID` (repeatable) to choose which productions to check. The account
needs a production where it is a stage manager (for the import message) and one where
it is a director or executive producer (for the invite error), and a rehearsal to open.
With only the seeded data, add `--allow-skip script-import --allow-skip attendance`.

## Workflow

Branch, pull request, one teammate's review, merge. No direct pushes to `main`.

## Production workspace (US-10)

Inside a production, every page shares a section nav (Overview, Info, Script, Rehearsals,
Cue sheet, Company) from `productions/templates/productions/_workspace.html`: a left sidebar
on desktop and a tab row at 700px and below. Rehearsals appears only for directors
and stage managers. The overview shows panels for scenes, company, upcoming
rehearsals (editors only), the cue sheet and a production Info summary, under the Program entry checklist. The
Script page shows the full scene text read-only to every member; only directors and
stage managers see the import and edit forms. My productions is a card grid with a
title search that needs JavaScript and otherwise shows every card.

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

## Company and admins (US-1 / issue #7)

Directors and executive producers are a production's **admins**. Executive
producer is a role with company powers only: it does not allow script, rehearsal
or cue editing (those stay with directors and stage managers). Every member can open
**Company** to see who is in the production; only admins see the controls.

Admins can add an existing active account by email with a role (email matching
ignores case; unknown, inactive or ambiguous accounts are rejected; no email is
sent), change any member's role with the role list and **Save**, and **Remove** a
member through a confirmation page. Existing members keep their role if invited
again. A production must always keep at least one admin: removing or demoting the
last director or executive producer is refused, so an admin can change their own
role or leave only while another admin remains. Removing a member deletes their
membership and program entry (photo and bio); rehearsal attendance and other
records for that account are kept. Non-admins get a 404 on every change, and
production roles do not grant Django admin privileges.

Run `python manage.py migrate` to add the executive producer role.

## Production info and poster

**Info** (second in the production nav, readable by every member) holds the
tagline, synopsis, venue, opening and closing dates, an optional ticket link
(http or https) and a poster, with who last updated it and when. Admins use **Edit
info** to change the details (closing date can't precede opening) and to upload,
replace or remove the poster.

- **Poster**: JPEG, PNG, WebP or GIF up to 48 MB (`POSTER_MAX_BYTES`). The server
  applies EXIF orientation, flattens transparency to white, scales it down to fit
  within 1200 by 1800 pixels (never enlarged, aspect ratio kept) and stores a
  metadata-free JPEG in the database. The original is never kept. It is served only
  to members of that production, as a private response with a version in the URL.

Run `python manage.py migrate` to add the info and poster columns. `python manage.py seed`
fills the Demo production's info once and leaves later edits alone.

## Script import

On a production's script page, directors and stage managers can **Import file**
(.txt, .fountain, .docx or .pdf, up to 5 MB) or **Choose from Google Drive** (a
Google Doc, Word file, PDF or text file). The text appears in the script box to
check before **Save script**; nothing is saved until then, and uploaded files are
never stored. Scanned PDFs have no text to read.

Google Drive uses the browser: Google's picker asks for access to the one chosen
file (`drive.file` scope), the browser downloads it and submits it like a local
upload, so the server never sees a Google token. The Drive button appears only when
all three are set: `GOOGLE_CLIENT_ID`, `GOOGLE_API_KEY` and `GOOGLE_APP_ID`.

One-time Google Cloud setup, in the project that holds the OAuth client:

1. APIs & Services > Library: enable **Google Drive API** and **Google Picker API**.
2. Credentials > Create credentials > API key. Restrict it to the Google Picker API
   and to HTTP referrers `https://stagecraft.stream/*` and
   `https://daunting-horizon-staging.onrender.com/*`. This is `GOOGLE_API_KEY`.
3. The project number (Cloud console home, Project info) is `GOOGLE_APP_ID`.
4. Credentials > the OAuth client > Authorized JavaScript origins: add
   `https://stagecraft.stream` and `https://daunting-horizon-staging.onrender.com`.
5. OAuth consent screen > Data access: add the
   `https://www.googleapis.com/auth/drive.file` scope.

## Program entry

Every company member sees a **Program entry** checklist item on the production
page. It is open while the entry is incomplete and closes with a **Done** label
once the member has both a photo and a bio. Each member sees and edits only their
own entry; any member of the production can load any member's program photo
(the data for a director-assembled program).

- **Bio**: up to 500 characters, autosaved about 800 ms after typing stops and on
  blur. Without JavaScript, the Save bio button submits the same endpoint.
- **Photo**: JPEG, PNG, WebP or GIF up to 48 MB (`PROGRAM_PHOTO_MAX_BYTES`).
  Members drag and zoom a square crop (arrow keys and +/- also work). The server
  applies EXIF orientation, crops, resizes to 600x600, and stores a metadata-free
  JPEG in the database, since Render's free filesystem is ephemeral. The original
  upload is never kept.

Run `python manage.py migrate` to create the `ProgramEntry` table. Pillow is a new
dependency (`pip install -r requirements.txt`).

## Sample script

[`samples/somulation-2026.txt`](samples/somulation-2026.txt) is a real script,
*SOMulation* (the 2026 Yale SOM show), included as an example of what this tool
is built for: scenes, dialogue, song parodies, and projection, prop and costume
notes. Use it to try script import and the AI breakdown on something full-length
(about 121,000 characters, 3,500 lines). It is the text of the original Word
document with reviewer comments removed. The document contains two drafts one
after the other, so the scene numbering starts again partway through.
