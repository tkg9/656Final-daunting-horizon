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
Set `OPENROUTER_API_KEY` to draft script breakdowns with OpenRouter. With no key, pressing Draft breakdown drafts from the script text. `OPENROUTER_MODEL` defaults to `openai/gpt-4o-mini`, and `AI_DAILY_CALL_LIMIT` (default 40) caps model requests per account in any 24 hours.

## Test

```sh
python manage.py test
```

Tests also run on every pull request (GitHub Actions).

For repeatable hosted read checks and a local script-to-rehearsal-to-cue HTTP
workflow, see [the script QA report and runner](docs/qa/2026-12-03-script-check.md).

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
rehearsal/roster foundation for attendance; scene selection is described in the
next section. Assign production roles through the
Membership model using the existing team setup.

## Rehearsal scenes and call list (US-5)

When a director or stage manager creates a rehearsal, the form lists this production's scenes
in script order, each with its number and heading, and an optional **Also call** list of the
company's actors. Every actor cast in a character who speaks in a chosen scene gets one
attendance row, once even when they are in several chosen scenes; actors not cast in those
scenes are left off unless they are ticked under **Also call**. A rehearsal needs at least one
scene or one actor. The server refuses a scene from another production, and an actor who is
not in this company or does not have the actor role, with a message, and saves nothing. The
rehearsal, its scenes and its attendance rows are saved in one transaction, under the same
production lock that script replacement and casting take.

The rehearsal list and the attendance page show each rehearsal's scenes. The attendance page
lists each called person with the character or characters that put them there, worked out
from the rehearsal's scenes and the current casting each time the page is shown; someone
called only through **Also call**, or whose casting has changed since, shows "Also called".
When nobody is cast in the chosen scenes, the rehearsal is still created. Whenever a rehearsal has
scenes and nobody on its call list is cast in them, the page says so, with a link to **Cast**.
People cast after a rehearsal is created are not added to its call list. Replacing the script keeps every rehearsal and its attendance but
drops its scene list, so everyone on it then shows "Also called". Who may open the rehearsal
pages and record attendance is unchanged, and start times stay in UTC.

`Character.objects.cast_in(scenes)` and `Rehearsal.characters_by_actor()` in
`productions/models.py` work out who is called; `Rehearsal.objects.upcoming_for(user)` lists the
rehearsals from now on that a user is called to, in productions they are still a member of,
soonest first, with their scenes.
`python manage.py seed` adds one Demo production rehearsal a week ahead for scenes 1 and 2
when the production has no rehearsal. Run `python manage.py migrate` to add the rehearsal scenes table.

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

## Script breakdown (US-3)

On a production's overview, select **Draft a script breakdown**. Opening the page never calls
the model; it shows the saved draft and "Drafted N of M scenes". A director or stage
manager presses **Draft breakdown**, then **Continue** until every scene is drafted. Each
press sends one batch of consecutive scenes, up to 12,000 characters of script, so no
request waits on more than one model call; a scene longer than that goes alone, cut to
12,000 characters. **Draft again** starts over from the first batch: once the model has given
a usable reply for it, the whole draft is cleared and that batch is saved. If the model cannot
be used (no key, the daily limit, an error or an unusable reply), the saved draft is kept and
the page says why. Other roles read the saved draft and get a 404 on every change.

For each scene the draft lists the characters who speak and suggested props, costumes,
set pieces and lighting, sound or set cues. The page also lists every character once, in
order of first appearance. The model must reply with JSON; the reply is checked before
anything is saved (unknown scenes and wrong types dropped, names cut to 80 characters,
suggestions to 200, at most 40 entries per list). On **Draft breakdown** or **Continue**,
with no key, a failed or timed-out call, an unusable reply, or the daily limit reached, the
batch is drafted from the script text (speaking characters only) and the page says why. A
scene the reply leaves out is drafted from the script text too.

Directors and stage managers can **Remove** a suggestion. Stage managers can **Add to Items
& tasks** for a prop, costume or set piece: it is created as Needed and the suggestion then
shows "In tracker". A suggestion is linked to an existing item of the same kind and name
(trimmed, ignoring case) instead, both when it is drafted and when the button is pressed, so
the link survives Draft again and items made by hand are not duplicated. Cues are added on
the Cue sheet instead.

Every request sent to the model is recorded against the account before it is sent, including
failed ones. `AI_DAILY_CALL_LIMIT` (default 40) caps them per account in any 24 hours. No
database transaction is open during the request: if the script is replaced or the scenes are
drafted by someone else meanwhile, those scenes are left as they are. Characters belong
to the production, so they survive Draft again and a script replacement; replacing the
script removes the old scenes' draft. `python manage.py seed` drafts the Demo production's
breakdown from the script text (never the model) when none of it is drafted. Run
`python manage.py migrate` to add the breakdown tables.

## Casting (US-4)

Every member can open **Cast** (after Script in the production nav). It lists each character
in the production with the company member who plays it, or "Not cast". Characters come from
the script breakdown, and a director can also add one by name (spaces trimmed and collapsed,
1 to 80 characters, unique in the production ignoring case) or remove one, which also takes it
off every scene's list of speaking characters.

A director casts a character by choosing, from a list of the company's members with the actor
role, an actor or "Not cast", and pressing **Save**. One actor can play several characters; a
character has one actor. The server refuses a member of another production or a member with
another role, so a hand-made request saves nothing. Only directors see the controls; every
other role, including stage managers and executive producers, gets a 404 on every change.

An actor sees **Your part** at the top of the page: each of their characters and the scenes
where it speaks, linking to that scene on the Script page, or "You have not been cast yet."
When an actor is removed from the company, or an admin changes their role to anything other
than actor, their characters go back to "Not cast". `python manage.py seed` casts
`member@example.com` as the Demo production's first character when nobody there is cast yet.
Run `python manage.py migrate` to add the casting column.

## My part and director notes (US-7)

An actor sees **My part** second in the production nav, right after Overview. The page is
always the signed-in member's own: there is no member id in its address. Every other role and
every non-member gets a 404. It shows, in this order: the actor's characters, each linking to
its scenes further down; the upcoming rehearsals they are called to, soonest first, with start
time (UTC), title and scenes; notes from the director, newest first, with who wrote each and
when; and each scene where one of their characters speaks, once each, with the full text and
their own lines marked. An actor who is not cast sees "You have not been cast yet." and still
sees their rehearsals and notes. The Cast page's **Your part** block links to it.

Lines are not stored with a speaker, so `script.speakers()` in `productions/script.py` reads
them with the same cue rule the breakdown uses to find speaking characters (`script.cue()`).
A line that starts with an all-caps name, followed by a colon or alone on its line, begins that
character's speech, which runs until a blank line, a scene heading or the next cue. A trailing
bracketed direction is dropped (`MAYA (V.O.):` is MAYA) and inner spaces are collapsed. A line
whose text before a colon is in capitals but is not a readable name (`GUARD 1:`, `MAYA & THEO:`,
`MAYA [ASIDE]:`) ends the speech, and its lines are nobody's, so another character's lines are
never marked as yours. A line is marked when its speaker matches one of the actor's character
names, ignoring case. Limits: a stage direction straight after a speech, with no blank line, is
marked with the speech; a cue written another way (for example `MAYA. Hi.`) is not read; and a
character whose name does not appear as a cue still lists its scenes, with no line marked.
Because the breakdown's rules draft uses the same cue rule, it now also finds a character whose
every cue carries a bracketed direction.

On the Cast page, directors see **Notes to actors**: for each member with the actor role, the
notes written to them and a box to add one. Line breaks are kept: each line is cleaned as a
character name is (`clean_paragraphs()` beside `clean_text()` in `productions/models.py`), runs of
blank lines become one, and the 2,000-character limit and the not-empty rule apply after
cleaning. A director can delete a note they
wrote, and no other. The write and delete routes are POST only and need the CSRF token; every
other role gets a 404. A note's author who has left the company, or whose account is deleted,
shows as "a former member". An actor never sees another actor's notes, and no other member
sees them at all.

If a member stops being an actor, their notes are kept but shown nowhere: My part is a 404 for
them and the notes block lists only current actors. Removing the member from the company
deletes their notes. `python manage.py seed` adds one note from `admin@example.com` to
`member@example.com` when the member has none. Run `python manage.py migrate` to add the notes
table.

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
