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
SEED_ADMIN_PASSWORD=choose-one SEED_MEMBER_PASSWORD=choose-another python manage.py seed   # grader accounts and demo data
python manage.py runserver   # http://127.0.0.1:8000
```

Without `DATABASE_URL` the app uses a local SQLite file; staging uses Postgres.
`seed` creates `admin@example.com` and `member@example.com` with the passwords in `SEED_ADMIN_PASSWORD` and `SEED_MEMBER_PASSWORD`. Choose your own for local use; no password is kept in the repo. `seed` also runs without them: an account whose variable is missing keeps the password it has, and a new one cannot log in until the variable is set.
`seed` also creates the Demo production, with the admin account as director and the member account as actor, and fills in what is still empty: its info, a breakdown drafted from the script text, the member cast as the first character, a rehearsal a week ahead for scenes 1 and 2, and one note from the director. Staging runs `migrate` and `seed` on every deploy (`build.sh`, named in `render.yaml`).
Set `OPENROUTER_API_KEY` to draft script breakdowns with OpenRouter. With no key, pressing Draft breakdown drafts from the script text. `OPENROUTER_MODEL` defaults to `openai/gpt-4o-mini`, and `AI_DAILY_CALL_LIMIT` (default 40) caps model requests per account in any 24 hours.

## Test

```sh
python manage.py test
```

Tests and the linter run on every pull request (GitHub Actions), and a failure blocks the merge.
Run the linter locally with `pipx run ruff==0.17.6 check .` (or `uvx ruff@0.17.6 check .`). The rules are in `ruff.toml`.

For repeatable hosted read checks and a local script-to-rehearsal-to-cue HTTP
workflow, see [the script QA report and runner](docs/qa/2026-12-03-script-check.md).
The local write mode (`--write-local`) also removes an item, casts the actor, schedules a
rehearsal for a scene their character speaks in and one for a scene it does not, writes
the actor a note, and checks My part (which must list only the first rehearsal), the note
route and the Program page by role. The header of `scripts/site_smoke.py` lists every step.

The test runner refuses network connections to other machines (`config/test_runner.py`), so a test that forgets to mock an outside service fails instead of calling it.
Seven tests need Postgres locks (the daily model limit, the rehearsal create lock, three for adding conflicts, the first save of a rehearsal report and the site's daily email limit). On SQLite they are skipped, so a local run ends `OK (skipped=7)`; CI runs them on Postgres.

## Phone and desktop check (US-10)

`scripts/check_layout.py` opens these pages at 390 by 844 and 1280 by 800 in Google
Chrome: home, login (and a failed login), My productions, and for each production the
overview, Info, Script (and a script import message), Breakdown, Cast, Rehearsals (and
the rehearsal form with its scene checklist, after a submit the server refuses), the first
rehearsal's Attendance, Cue sheet, Items & tasks (and the first item's removal
confirmation, which only a stage manager can open), Program, Company (and an invite
error), and My part as the actor account. The app has no sign-up page, so none is
opened. It checks the rules on issue #23: no sideways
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
LAYOUT_ACTOR_USERNAME=member@example.com LAYOUT_ACTOR_PASSWORD=<seeded password> \
  uv run --with playwright python scripts/check_layout.py http://127.0.0.1:8765 --no-screenshots \
  --allow-skip item-remove
```

Add `--production ID` (repeatable) to choose which productions to check. The account
needs to be a director in one of them (for the import message and the invite error), one
of them needs a rehearsal and a script, and the actor account needs the actor role in
each of them (for My part). The seeded Demo production has a script and a rehearsal, with
`admin@example.com` as its director and `member@example.com` as its actor. Without `LAYOUT_ACTOR_USERNAME` and `LAYOUT_ACTOR_PASSWORD`
My part is not measured, which fails unless `--allow-skip my-part` is given. A wrong
actor password stops the run with exit status 2 before any page is measured. The item
removal confirmation needs a production where the account is a stage manager and there
is an item. The seeded data has none, which is why the example above has
`--allow-skip item-remove`.

The rehearsal form is submitted with a start time but no title, scene or actor, so the
server's validation refuses it for two separate reasons and nothing is saved. If the
server ever accepts it, a rehearsal may have been saved: the run fails with a line that
says so and does not measure that page. Delete that rehearsal by hand.

## Logs and hosted settings

Errors and one line per request go to stdout (`LOGGING` in `config/settings.py`, `gunicorn.conf.py`). The request line has the method, path, status and time, without the query string.
Gunicorn serves requests on four threads, so a request that waits on the model does not hold up the rest of the site.
With `DEBUG=0` the app does not start unless `SECRET_KEY` is set. The hosted services also set `ALLOWED_HOSTS`, `DATABASE_URL` and the two seed passwords.

## Deploying

Staging (`https://daunting-horizon-staging.onrender.com`) deploys on every merge to `main`.
Production (`https://stagecraft.stream`) does not. It is promoted on purpose, one commit at a time, after staging has served that commit and passed the smoke check:

```sh
export RENDER_API_KEY=...                  # from the Render dashboard; never commit it
export RENDER_STAGING_SERVICE_ID=srv-...
export RENDER_PRODUCTION_SERVICE_ID=srv-...
scripts/promote.sh --dry-run <commit>      # every check, no deploy
scripts/promote.sh <commit>
```

The script refuses a commit that is not on `main`, refuses when staging is serving a different commit or fails `scripts/site_smoke.py`, prints the commit production is on, waits until the deploy is live or has failed, and then runs the same smoke check against production. It must not be run with `bash -x`, which would print the key; it refuses if it is.

To roll back, promote the commit production was on before: `scripts/promote.sh --rollback <previous commit>`. The script printed that commit before it deployed, and prints the exact command if production fails its check. A rollback skips the staging checks. Migrations are not reversed, so read the migrations in between before rolling back across one.

Do not promote while the course's A/B run is in progress. Production has to stay up and unchanged for it.

Production sets `DEBUG=0`, `SECRET_KEY`, `ALLOWED_HOSTS=stagecraft.stream,www.stagecraft.stream,daunting-horizon.onrender.com`, its own `DATABASE_URL`, the two seed passwords, `OPENROUTER_API_KEY` and the Google sign-in variables. `render.yaml` describes staging.

## Workflow

Branch, pull request, one teammate's review, merge. No direct pushes to `main`. A pull
request merged without a teammate's approval carries a comment saying why.

## A/B test page

The course A/B test page is `/bdcabb0` (the first 7 characters of the SHA-1 of
the team nickname `daunting-horizon`), and its live results are at
`/bdcabb0/stats`. The code is in `abtest/`; `abtest/tests/` has a test for each rule.

- The page is public, lists the team nicknames, and has one `<button id="abtest">`
  whose text, `kudos` or `thanks`, is written by the server. It has no JavaScript.
- Each new visitor gets a variant at random, 50/50, kept in their session. Their
  first view stores one impression (a `Visit` row with a timestamp); reloads add
  nothing. A HEAD request is answered with an empty 200 and stores nothing.
- The button posts a form to `/bdcabb0/click`, which stores at most one click per
  visitor (`clicked_at`) and redirects back to the page without a new impression
  or a new variant.
- `/bdcabb0/stats` returns JSON with impressions and clicks per variant and
  `preferred`, the variant with the higher click rate (clicks divided by
  impressions). With no data or a tie it answers `kudos`.
- `/bdcabb0/` and `/bdcabb0/stats/` permanently redirect to the paths without the
  slash. The redirect stores no visit.

Test visits count in the graded run, so delete them just before it. The free web
service has no shell, so run the command from a developer machine against the
production database. To keep the URL out of shell history on macOS, copy the
production `DATABASE_URL` from the Render dashboard and paste it with `pbpaste`:

1. Check first. This deletes nothing:

   ```sh
   DATABASE_URL="$(pbpaste)" python manage.py clear_abtest_visits
   ```

   The first line names the database (engine, host and name). Confirm the host is
   the production database, not `sqlite3 file db.sqlite3` or staging, and that the
   impression and click counts are what you expect.
2. Delete:

   ```sh
   DATABASE_URL="$(pbpaste)" python manage.py clear_abtest_visits --yes
   ```

After that, do not open `/bdcabb0` on production: every visit is stored.

## Company and admins (US-1 / issue #7)

Directors and executive producers are a production's **admins**. Executive
producer is a role with company powers only: it does not allow script, rehearsal
or cue editing (those stay with directors and stage managers). Every member can open
**Company** to see who is in the production; only admins see the controls.

Admins can add someone by email with a role (email matching ignores case; an
address with no active account becomes a pending invitation; ambiguous accounts
are rejected; the person is emailed, see Email (US-21)), change any member's role
with the role list and **Save**, and **Remove** a member through a confirmation page.
Existing members keep their role if invited again. A production must always keep at least one admin: removing or demoting the
last director or executive producer is refused, so an admin can change their own
role or leave only while another admin remains. Removing a member deletes their
membership, program entry (photo and bio) and the director's notes to them; their
characters go back to "Not cast" and their items become unassigned. Rehearsal
attendance and other records for that account are kept. Non-admins get a 404 on every change, and
production roles do not grant Django admin privileges.

Run `python manage.py migrate` to add the executive producer role.

## Script breakdown (US-3)

On a production's overview, select **Draft a script breakdown**. Opening the page never calls
the model; it shows the saved draft and "Drafted N of M scenes". A director or stage
manager presses **Draft breakdown**, then **Continue** until every scene is drafted. Each
press sends one batch of consecutive scenes, up to 12,000 characters of script, so no
request waits on more than one model call; a scene longer than that goes alone, cut to
12,000 characters. **Draft again** starts over from the first batch: once the model has given
a usable reply for it, the whole draft is cleared, every scene is linked again to the characters
its text cues (as when the script is saved, see Casting), and that batch is saved. If the model cannot
be used (no key, the daily limit, an error or an unusable reply), the saved draft is kept and
the page says why. Other roles read the saved draft and get a 404 on every change.

For each scene the draft lists the characters who speak and suggested props, costumes,
set pieces and lighting, sound or set cues. The page also lists every character once: those in
drafted scenes in order of first appearance, then the rest. The model must reply with JSON; the reply is checked before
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
in the production with the company member who plays it, or "Not cast". Saving a script makes
its speaking characters at once and links each to the scenes it speaks in
(`breakdown.link_speakers`), by the cue rule in `productions/script.py` and with no model call,
so the Cast page is filled before any breakdown is drafted. The scenes stay undrafted, and a
later draft replaces each scene's list with its own. A script replacement removes no character,
so a name that is still in the new script keeps its actor. Rehearsal calls, My part and the calendar feed follow these links from the
moment the script is saved, and drafting again relinks every scene first, so no scene loses its
cast while a redraft is part done. Characters also come from the script breakdown, and a director can add one by name (spaces trimmed and collapsed,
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

## Rehearsal attendance (US-6)

Directors and stage managers can open a production and select **Rehearsals and
attendance**. A rehearsal has a title, a UTC start time and a call list; how scenes
and **Also call** fill the call list is in the previous section. Stage managers can mark each
actor Present, Absent, or Not recorded and save corrections. Directors can view
the saved record; every other role gets a 404 on the rehearsal pages. Records
show the last recorder and timestamp. New rehearsals start with attendance
unrecorded, so missing data is not counted as absence.

Run `python manage.py migrate` before using this feature. Roles are assigned on the
**Company** page.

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

On a printed My part the actor's own lines are bold and underlined (#73). Printed pages show
notes, scene links, cast and company names and Info facts in dark text (#75). Forms are not
restyled for print.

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

## Items and tasks (US-9)

Open a production's **Items & tasks** to track the props, costumes, set items and
tasks the show needs. Each item has a name, a type (prop, costume, set or task), a
status (Needed, In progress or Ready) and an optional responsible company member.
Every member of the production can read the list and filter it by type. Only stage
managers see **Add item** and **Edit**. Every other role gets a 404 on the add, edit
and remove pages, even with a direct request, and so does an item ID from another
production. Removing a company member keeps the items assigned to them, unassigned.

To remove an item added by mistake, a stage manager opens its edit page and selects
**Remove**. A confirmation page names the item and its type and says the removal
cannot be undone; **Cancel** returns to the edit page. Nothing is deleted until
**Remove** is pressed on that page. The item is then deleted and the list shows a
message naming it.

Run `python manage.py migrate` to create the items table.

## Production workspace (US-10)

Inside a production, every page shares a section nav (Overview, My part, Info, Script, Cast,
Conflicts, Rehearsals, Reports, Cue sheet, Items & tasks, Program, Company) from
`productions/templates/productions/_workspace.html`: a left sidebar on desktop and a tab row
at 700px and below. My part appears only for actors, Rehearsals only for directors and stage
managers, and Reports and Program only for directors, executive producers and stage managers. The overview shows panels for scenes, company, upcoming
rehearsals (editors only), the cue sheet and a production Info summary, under the Program entry checklist, and ends
with the Calendar section (US-18). The
Script page shows the full scene text read-only to every member; only directors and
stage managers see the import and edit forms. My productions is a card grid with a
title search that needs JavaScript and otherwise shows every card.

## Brand and page parts (US-10)

The `brand` app serves `visual-brand/` at `/static/brand/` and gives every template four tags
without a `{% load %}`: `{% page_header %}`, `{% action %}`, `{% tape %}` and `{% icon %}`. How to
build a page with them is in [docs/building-pages.md](docs/building-pages.md). An icon name that
has no file in `visual-brand/icons/` stops the page with an error instead of showing nothing.
Files under `/static/brand/` carry `Access-Control-Allow-Origin: *` (`brand/headers.py`), so other
StageCraft front ends can load the fonts and icons.

The tests in `brand/tests/` hold the rules for every page: each page template extends the base
layout, partials are fragments, templates and `static/stagecraft/site.css` use tokens and no hex
colours outside the print rules, every icon named exists, and the phone viewport and breakpoint
are still there. No migration is needed.

## Sign in with Google (US-11)

The login page has **Sign in with Google** when `GOOGLE_CLIENT_ID` is set, and hides it otherwise.
The `accounts` app runs Google's OAuth 2.0 authorization-code flow with the standard library. It
asks for `openid`, `email` and `profile` only, checks a random `state` kept in the session, and
trades the code for the person's details on the server with a 10 second timeout. A verified Google
email signs in to the account with that email, ignoring case, and an account with no password is
made when there is none. A pending invitation to that email joins its production at the same
sign-in (see Email (US-21)).

A cancelled sign-in, a wrong or expired `state`, an email Google has not verified, a disabled
account or a Google that cannot be reached sends the person back to the login page with a
message. A `next` address on another site is dropped. The server needs `GOOGLE_CLIENT_ID` and
`GOOGLE_CLIENT_SECRET`, and the Google client must list `https://<host>/auth/google/callback/` as
an authorized redirect URI. The consent screen and publishing steps are in Script import (US-12).
No migration is needed.

## Script import (US-12)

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
6. Branding: set the application home page to `https://stagecraft.stream`, the
   privacy policy link to `https://stagecraft.stream/privacy/` and the terms of service
   link to `https://stagecraft.stream/terms/`, and add `stagecraft.stream` under
   Authorized domains. The console keeps **Publish app**
   greyed out until these are saved. Leave the logo empty: a logo starts a Google review.
7. Audience: press **Publish app**. While the status is Testing, only the listed test
   users can sign in with Google or choose a Drive file. The app asks only for
   `openid`, `email`, `profile` and `drive.file`, which Google classes as
   non-sensitive, so publishing needs no review.

The public **Privacy** page at `/privacy/` (`templates/privacy.html`) and **Terms** page at
`/terms/` (`templates/terms.html`) are linked from the home page and the login page. Privacy
says what the site keeps (conflicts, rehearsal reports, invitations and the mail log among it),
what it does with Google, what the public page and the playbill show, what goes to Resend when
email is on, who can read a calendar link and what the Google and Outlook buttons hand over, and
what it sends to the model. Keep it true when a feature starts to keep or send something new.

## Program entry (US-13)

Every company member sees a **Program entry** checklist item on the production
page. It is open while the entry is incomplete, says what is still needed, and
closes with a **Done** label once the member has both a photo and a bio. Each
member sees and edits only their own entry; any member of the production can load
any member's program photo (the data for a director-assembled program).

- **Bio**: up to 500 characters, autosaved about 800 ms after typing stops and on
  blur. Without JavaScript, the Save bio button submits the same endpoint.
- **Photo**: JPEG, PNG, WebP or GIF up to 48 MB (`PROGRAM_PHOTO_MAX_BYTES`).
  Members drag and zoom a square crop (arrow keys and +/- also work). The server
  applies EXIF orientation, crops, resizes to 600x600, and stores a metadata-free
  JPEG in the database, since Render's free filesystem is ephemeral. The original
  upload is never kept. A phone JPEG that carries a second embedded picture (Pillow
  reports it as `MPO`) is read as a JPEG, for the poster too. A file the server cannot
  use (HEIC, TIFF, or not an image) is refused with a message inside the Program
  entry item that says to export it as a JPEG or PNG; the browser refuses it as soon
  as it is chosen when it can already tell.

Run `python manage.py migrate` to create the `ProgramEntry` table. Photos and posters
need Pillow, which is in `requirements.txt`.

## Production info and poster (US-14)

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
- **Director's note** (US-17a, issue #79, printed in the playbill of US-17): plain text of up to 3,000 characters, with
  a blank line between paragraphs. Every member reads it on Info, after the
  synopsis. Only a director can write or change it, with **Write director's note**
  (or **Edit director's note**) on Info; every other role gets a 404 on that page.
  Extra spaces and runs of blank lines are tidied when it is saved, and saving it
  changes no other info and not the "last updated" line.

Run `python manage.py migrate` to add the info, poster and director's note columns. `python manage.py seed`
fills the Demo production's info once and leaves later edits alone.

## Program book (US-15)

Directors, executive producers and stage managers see **Program** in the section
nav, just before Company (`/productions/<id>/program/`). Actors, crew and
non-members get a 404. The page lists every company member in the Company page's
order with their name, role, program photo and bio, and marks each entry complete
(a photo and a non-blank bio) or incomplete. The header says how many are complete,
for example "7 of 12 complete".

- **Filter**: **Show incomplete only** links to `?show=incomplete`; **Show everyone**
  returns to the full list. No JavaScript.
- **Photos** load from the existing private photo route, so only members of the
  production can see them. The page reads whether a photo exists without loading the
  photo bytes, so it runs the same number of queries for any company size.
- **Read only**: opening the page creates no program entries. A member who has never
  opened their entry shows as incomplete, with "No photo yet" and "No bio yet".
- **Print**: the browser's print dialog (or Save as PDF) hides the site header,
  section nav and filter link, and keeps each member's photo and bio together.

No migration is needed.

## Playbill PDF (US-17)

The Program page has **Download playbill (PDF)**
(`/productions/<id>/program/playbill.pdf`) for directors, executive producers and
stage managers; every other role, non-members and other productions' ids get a 404.
The server lays out a 5.5 by 8.5 inch booklet from what the company has entered, with
ReportLab (`playbill/pdf.py`), and sends it as a private download that is not cached.

1. **Cover**: the standard playbill cover, the same on every production. A yellow
   masthead box with the word PLAYBILL (drawn from the outlines in
   `visual-brand/playbill/masthead.svg`) and the venue, then the
   poster filling a panel below it, cropped evenly at the edges where its shape differs
   from the panel's. With no poster the panel holds the title, tagline,
   "Directed by" line and dates.
2. **Director's note** (left out when there is none): the director's photo, name and
   bio, then the note, running on to a second page if it is long. With more than one
   director, their names without photo or bio.
3. **The cast** (each character with who plays it, in order of first appearance when
   every character is in a scene, otherwise by name) and **Team and crew** by role.
4. **The company**: cast first, then director, executive producer, stage manager and
   crew, by name inside each group, with photo (or initials), name, characters or role,
   and bio. No entry is split across two pages.

A name is the account's full name, or the username up to any `@`; no email address is
printed. Everything typed is escaped before ReportLab reads it, and nothing is fetched
from an address. The pages follow the design board in
[`docs/design/playbill/`](docs/design/playbill/README.md), which lists where the PDF
departs from it. The fonts are static cuts of the brand fonts, embedded in the file; how
they are made is in [`visual-brand/fonts/pdf/`](visual-brand/fonts/pdf/README.md). The
masthead word is a drawing, not type: see Licences in
[`visual-brand/README.md`](visual-brand/README.md).

The PDF's fonts are cut from the brand's full source fonts, so Latin letters with accents
(Polish, Czech, Turkish, Romanian, the Nordic languages) print as typed: about 360
characters are in every cut. A letter outside them prints as its base letter (the
Vietnamese ễ as e, the Maltese ħ as h), and a character with no base letter in the fonts
(Greek, Cyrillic, Chinese, emoji) prints as `?`, because the brand's typefaces have no
such letters.

The file is made in a fixed number of database queries, and the stored JPEGs are copied
into it as they are, never decoded. Measured locally for 60 members with 600 by 600
photos and a 1200 by 1800 poster: about 0.07 seconds a request, 17 MB peak Python memory,
and a 5.1 MB file.

No migration is needed.

## Calendar feed (US-18)

Every member sees a **Calendar** section at the end of the production Overview, and actors
also see it at the end of My part. It shows three buttons, **Add to Google Calendar**,
**Add to Outlook (work or school)** and **Add to Outlook.com**, then the member's private link,
`/calendar/rehearsals.ics?key=<token>`, and one line on subscribing to it from any other calendar
app. Each button opens that service's own "add a calendar from a web address" page with the
member's link filled in as a `webcal://` address, so one confirmation subscribes the calendar.
The service then reads the link on its own schedule, which can take up to a day to show a change.
StageCraft holds no Google or Microsoft sign-in for this and writes nothing to anyone's calendar.
The button addresses are the ones those services accept today; neither publishes them as a
supported interface, so the pasted link stays as the dependable route.
The link works without signing in, because calendar apps cannot sign in, so the token is the
only key: it is made with `secrets.token_urlsafe(32)` the first time the section is shown,
stored in a `CalendarFeed` row tied to that one membership, and reads that member's calls in
that production only. The token travels in the query string, not the path: the access log
records each request's path without its query string, so an ordinary request never puts the
key in the log. **Reset link** (a POST) gives the member a new token, returns them to the
Overview or My part, and shows a one-time notice; the old link then answers 404. A missing key,
or one that is not exactly 43 letters, digits, `-` and `_`, answers 404 before the database is
read, as does a wrong key. Removing a member from the company deletes their feed, and an
account that is not active gets no feed, so their old link answers 404 too.

Directors, executive producers and stage managers get every rehearsal of the production;
everyone else gets the rehearsals they have an attendance row for. Each rehearsal is one event
with a UID that ends in `@stagecraft`, the same on every host name, its start time in UTC, the summary "production title: rehearsal title" and a
description that lists its scenes and, for an actor, the characters they play in them. Rehearsals
have no end time or place yet, so events have neither. The file names no member and no email.

`calendar_feed/ics.py` writes the iCalendar text with the standard library: CRLF line ends,
lines folded at 75 octets without splitting a character, and text escaped. The answer is
`text/calendar; charset=utf-8` with `Cache-Control: private, max-age=300`, and it runs the same
few queries however many rehearsals there are. Run `python manage.py migrate` to add the table.

## Conflicts (US-19)

Every member can open **Conflicts** (after Cast in the production nav) to give the days they
cannot rehearse: a first day, a last day (the same day for a single day, never earlier) and an
optional note of up to 200 characters. They see and remove only their own; a member can hold
up to 50 conflicts in one production, and the server refuses the 51st with a message.
Directors and stage managers also see every member's conflicts and notes on the same page,
grouped by member. Removing someone else's conflict, or one from another production, answers
404 for every role. Removing a member from the company removes their conflicts.

The Rehearsals page warns about each upcoming rehearsal whose day, its date in the site's
time zone (UTC), falls inside a conflict of someone on its call list, naming the rehearsal,
the member and the conflict's days. A conflict never blocks scheduling: the rehearsal is
saved as before, and the attendance page it opens on shows that rehearsal's clashes straight
away (each rehearsal's attendance page lists only its own). The code is in the `conflicts`
app; the warning is its `{% conflict_warnings production %}` tag, or
`{% conflict_warnings production rehearsal %}` for one rehearsal. Run
`python manage.py migrate` to create the conflicts table.

## Rehearsal report (US-20)

On a rehearsal's attendance page, directors and stage managers select **Rehearsal
report** (`/productions/<id>/rehearsals/<rehearsal id>/report/`). Each rehearsal has one
report with optional parts: what was worked (up to 2,000 characters) and notes for props,
costumes, set, lights and sound, and general notes (up to 1,000 each). Line breaks are
kept and the limits count the text after it is cleaned, as for director notes. Directors
and stage managers see **Write report**, then **Edit report**; the page shows who last
saved it and when.

The page shows the rehearsal's title, time and scenes, and its attendance as recorded
now (present, absent, not recorded). Attendance is read from the attendance records,
not copied into the report. Directors, executive producers and stage managers can read
it; only directors and stage managers can write it. Actors, crew and non-members get a
404, and so does a rehearsal from another production. **Print report** opens the
browser's print dialog; printing hides navigation and buttons. The page runs the same
number of queries however many actors were called.

The same three roles see **Reports** in the section nav, after Rehearsals
(`/productions/<id>/reports/`). It lists every rehearsal, newest first, with its time,
whether a report has been written and when it was last saved, and links to each report.
Executive producers cannot open the attendance page, so this list is their way in, and
their report pages link back to it. The list runs the same number of queries however
many rehearsals there are.

The `reports` app holds the feature. Run `python manage.py migrate` to create its table.

## Email (US-21)

The `notices` app sends three kinds of plain-text email: no HTML, no links, no
images. Each names the site in words, the production, and the member who added or
called the person.

- **Company notice.** When a director or executive producer adds an existing
  account on **Company**, that account gets one email with the production and its
  role. The add happens whether or not the email goes out. One address gets at most
  one such email per production every 24 hours, so adding, removing and adding again
  sends one.
- **Pending invitation.** When no active account has the email, the invitation is
  held and the address gets one email asking them to sign in with Google using it
  (there is no password sign-up). Admins see pending invitations on **Company** with
  their role and date, and can **Cancel** them. When an active account with that
  email signs in, it joins with that role (an existing member keeps their role) and
  the invitation goes away. Invitations stop working after 30 days. An address that
  was emailed an invitation to a production is not emailed another for 24 hours,
  cancelled or not; if the email did not go out, the address can be invited again
  straight away.
  An address with no account at a reserved name (below) is refused.
- **Email the call.** On **Rehearsals**, a director or stage manager presses
  **Email the call** on an upcoming rehearsal. Each called member with an email gets
  their own message with the rehearsal's title, its time in UTC, its scenes and
  their characters in them. All of a call goes in one request; a call goes to at most
  100 people and cannot be emailed again within 10 minutes. The row then shows when
  the call was last emailed and to how many people. While email is off the rows show
  neither the button nor that line.

Mail goes over Resend's HTTPS API (the host blocks outbound SMTP), with the standard
library and a 10 second timeout. Sending stays **off** until both of these are set in
the environment; until then nothing is sent and the pages say "Email is off":

| Variable | Meaning |
|---|---|
| `RESEND_API_KEY` | Resend API key. Never commit it. |
| `MAIL_FROM` | From address on a verified sending subdomain, for example `StageCraft <notices@mail.example.com>`. |
| `MAIL_DAILY_PRODUCTION_LIMIT` | Messages one production may send per UTC day (default 40). |
| `MAIL_DAILY_SENDER_LIMIT` | Messages one member may send per UTC day, across all their productions (default: the production limit). |
| `MAIL_DAILY_SITE_LIMIT` | Messages the whole site may send per UTC day (default 80, below Resend's free 100). |

Reserved addresses are never emailed: the domains example.com, example.net and
example.org (and their subdomains) and anything ending in .test, .example, .invalid
or .localhost. That includes the seeded demo accounts. A member with such an address
is still added or called but gets no email, and the page says so when nobody could be
emailed.

When a send would pass any of the three limits, nothing is sent and the page names the
limit. Each send is counted in `MailLog` (kind, production, rehearsal, sender, how many
people, when) with no message text and no addresses; one lock taken by every send
keeps two at once from passing a limit together. A send that Resend refused with an
error status is not counted. A send that timed out or got no answer stays counted,
because it may have gone out. Either way the member's change stays done, the page
says the email was not sent (or may not have been), and the log line has Resend's
status and reason with any address replaced, never the key, the headers or the
message.

With `DEBUG` on and no key, messages are written to files in `dev-mail/` (git-ignored)
instead of being sent; tests use Django's in-memory outbox and a stand-in for the API.
The site sends no password reset email: `/password_reset/` says so and points to
Google sign-in and the member's director, as do Django's other reset addresses
(`/password_reset/done/`, `/reset/<uid>/<token>/`, `/reset/done/`).

Run `python manage.py migrate` to add the invitation, company notice and mail log tables. Before
switching sending on, set up the Resend account, the sending subdomain's DNS records
and the two variables on the hosted services.

## Public show page (US-22)

Directors and executive producers turn a production's **public page** on or off in
the Public page section at the end of **Edit info**. It is off until someone turns it
on. The first time it is turned on, the page gets an address at `/shows/<slug>/`: the
title as a slug with a short random ending, for example `/shows/our-town-k3x9q2/`.
The address never changes after that, so renaming the production or turning the page
off and on again keeps a shared link working. While the page is on, the Info page
shows every member the link.

- **What it shows**: only the title, tagline, poster, venue, dates, ticket link and
  synopsis, to anyone, with no sign-in, no JavaScript and no pop-up. It never shows member names,
  emails, photos or bios, the script or anything else from the production. The ticket
  link has `rel="noopener noreferrer nofollow"`.
- **Off means off**: while the page is off, the page and its poster
  (`/shows/<slug>/poster/`) answer 404 for everyone, members included. A wrong slug
  answers 404. The public poster is cached for five minutes, so turning the page off
  takes effect quickly; the members' poster route stays private.
- **Link previews**: the page has a title, a description (the tagline, or the start
  of the synopsis) and Open Graph title, description and image tags. The image is the
  poster, or the StageCraft icon when there is none.
- **Cost**: the page runs one query for a visitor (three when signed in) and never
  loads the poster bytes.

Run `python manage.py migrate` to create the `PublicPage` table (app `showpage`).

## Sample script

[`samples/somulation-2026.txt`](samples/somulation-2026.txt) is a real script,
*SOMulation* (the 2026 Yale SOM show), included as an example of what this tool
is built for: scenes, dialogue, song parodies, and projection, prop and costume
notes. Use it to try script import and the AI breakdown on something full-length
(about 121,000 characters, 3,500 lines). It is the text of the original Word
document with reviewer comments removed. The document contains two drafts one
after the other, so the scene numbering starts again partway through.
