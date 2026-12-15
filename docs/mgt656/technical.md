# Technical challenge

Six items, grouped as in the course's list. Paths under "See it working" are site
paths, so they work on staging or a local run with the seeded accounts
(`admin@example.com`, director; `member@example.com`, actor). `<id>` is Demo
production's number, shown in the address bar after opening it from `/productions/`.

## 1. Roles and permissions beyond logged-in

- **What it is.** Five roles per production (director, executive producer, stage
  manager, actor, crew), and what you can do depends on your role in that production:
  for example only directors cast, only stage managers record attendance, only actors
  have My part. The nav shows only what your role can use, and the server checks again.
  The features added after Sprint 4 follow the same rules: only a director writes the
  director's note; directors and stage managers write rehearsal reports, which executive
  producers can also read; directors, executive producers and stage managers download the
  playbill; only admins turn the public page on; each member sees only their own
  conflicts and calendar link.
- **Code.** `productions/models.py` (`Membership.ROLES`, `ADMIN_ROLES`, `PROGRAM_ROLES`,
  `can_edit`, `is_admin`, `sees_program`), `productions/access.py` (`membership_or_404`,
  `admin_or_404`), `productions/views.py` (`EDITORS`), `productions/part_views.py`, `productions/templates/productions/_workspace.html`.
- **Tests.** `productions/tests/test_views.py`, `test_company.py`, `test_invites.py`,
  `test_info.py`, `test_attendance.py`, `test_cues.py`, `test_items.py`, `test_cast.py`,
  `test_rehearsal_scenes.py`, `test_my_part.py`, `test_program_book.py`,
  `test_breakdown_page.py` (all in `productions/tests/`), and in the feature apps
  `conflicts/tests/test_conflicts.py`, `reports/tests/test_report.py`,
  `calendar_feed/tests/test_feed.py`, `showpage/tests/test_public_page.py`,
  `notices/tests/test_call.py`, `notices/tests/test_invitations.py` and
  `playbill/tests/test_access.py`.
- **Pull requests.** [#5](https://github.com/tkg9/656Final-daunting-horizon/pull/5),
  [#29](https://github.com/tkg9/656Final-daunting-horizon/pull/29),
  [#36](https://github.com/tkg9/656Final-daunting-horizon/pull/36),
  [#65](https://github.com/tkg9/656Final-daunting-horizon/pull/65),
  [#67](https://github.com/tkg9/656Final-daunting-horizon/pull/67),
  [#68](https://github.com/tkg9/656Final-daunting-horizon/pull/68),
  [#73](https://github.com/tkg9/656Final-daunting-horizon/pull/73),
  [#85](https://github.com/tkg9/656Final-daunting-horizon/pull/85) to [#91](https://github.com/tkg9/656Final-daunting-horizon/pull/91), and commits
  `96e85a8` (US-1 invites), `a4e32d3` (US-6 attendance), `3a796e7` (US-8 cues).
- **See it working.** As `admin@example.com`, `/productions/<id>/` has Rehearsals,
  Program and Company controls. As `member@example.com`, the nav has My part and no
  Rehearsals or Program, and `/productions/<id>/rehearsals/` returns 404.
- **When it fails.** A non-member, or a member whose role does not allow a change, gets
  a 404 (not a 403, so a production's existence is not revealed), even on a direct POST.
  A logged-out visitor is sent to the login page.

## 2. Social login (Google)

- **What it is.** "Sign in with Google" on the login page, using the OAuth 2.0
  authorization-code flow with no new dependency.
- **Code.** `accounts/views.py`.
- **Tests.** `accounts/tests/test_google.py`.
- **Pull requests.** [#22](https://github.com/tkg9/656Final-daunting-horizon/pull/22).
- **See it working.** https://stagecraft.stream/login/
- **When it fails.** A wrong or expired `state`, a cancelled sign-in, an unreachable
  Google or an unverified email sends the user back to the login page with a message.
  Off-site `next` redirects are dropped, and the button is hidden when no client ID is set.

## 3. Importing external data: script files, Google Drive and photos

- **What it is.** Directors and stage managers import a script from a `.txt`,
  `.fountain`, `.docx` or `.pdf` file, or from Google Drive through Google's Picker
  (`drive.file` scope, so the server never holds a Google token). The text goes into
  the script box for review; files are never stored. Program photos and posters are
  resized on the server and stored in Postgres.
- **Code.** `productions/importers.py`, `productions/static/productions/drive_picker.js`,
  `productions/program_photo.py`, `productions/poster.py`.
- **Tests.** `productions/tests/test_import.py`, `productions/tests/test_script.py`,
  `productions/tests/test_program_entry.py`, `productions/tests/test_poster.py`.
- **Pull requests.** [#26](https://github.com/tkg9/656Final-daunting-horizon/pull/26),
  [#28](https://github.com/tkg9/656Final-daunting-horizon/pull/28),
  [#40](https://github.com/tkg9/656Final-daunting-horizon/pull/40),
  [#42](https://github.com/tkg9/656Final-daunting-horizon/pull/42),
  [#72](https://github.com/tkg9/656Final-daunting-horizon/pull/72).
- **See it working.** As `admin@example.com`, open `/productions/<id>/script/` and use
  **Import file** with a text file; the text appears in the box and nothing is saved
  until **Save script**. On `/productions/<id>/`, upload a photo in the Program entry item.
- **When it fails.** A wrong file type, a file over 5 MB, a scanned or password-protected
  PDF or a damaged Word file gets a plain message and nothing is saved. A photo the
  server cannot use (HEIC, TIFF, not an image) is refused with a message inside the
  Program entry item.

## 4. Structured model output that drives the app, with per-account usage limits

- **What it is.** The script breakdown asks OpenRouter for JSON in a fixed shape (per
  scene: speaking characters, props, costumes, set pieces, cues), checks it and saves
  it. Saving a script already makes its speaking characters by the script's cue rule,
  with no model call, so a director can cast before any draft
  ([#95](https://github.com/tkg9/656Final-daunting-horizon/pull/95)); a draft replaces each scene's list, and Draft again links every scene to the
  script's speakers first, so no scene loses its cast while a redraft is part done
  ([#96](https://github.com/tkg9/656Final-daunting-horizon/pull/96)). These characters are the ones a director casts; casting decides who is
  called to a rehearsal, what My part shows and what each calendar link lists; a suggested prop, costume or set piece
  becomes an Items & tasks entry with one button. Each account may send
  `AI_DAILY_CALL_LIMIT` (default 40) model requests in any 24 hours.
- **Code.** `productions/breakdown.py` (`draft_next_batch`, `validate`, `_record_call`,
  `add_to_tracker`), `productions/models.py` (`AiCall`, `Character`, `BreakdownSuggestion`).
- **Tests.** `productions/tests/test_breakdown.py`, `productions/tests/test_breakdown_page.py`,
  `productions/tests/test_cast.py`, `productions/tests/test_rehearsal_scenes.py`. The
  model call is patched; no test reaches OpenRouter.
- **Pull requests.** [#20](https://github.com/tkg9/656Final-daunting-horizon/pull/20),
  [#63](https://github.com/tkg9/656Final-daunting-horizon/pull/63),
  [#68](https://github.com/tkg9/656Final-daunting-horizon/pull/68),
  [#71](https://github.com/tkg9/656Final-daunting-horizon/pull/71),
  [#73](https://github.com/tkg9/656Final-daunting-horizon/pull/73),
  [#95](https://github.com/tkg9/656Final-daunting-horizon/pull/95),
  [#96](https://github.com/tkg9/656Final-daunting-horizon/pull/96).
- **See it working.** As `admin@example.com`, open `/productions/<id>/breakdown/`: it
  shows "Drafted 2 of 2 scenes" (the seed drafts it from the script text). **Draft
  again** asks the model when the server has an OpenRouter key. Then open
  `/productions/<id>/cast/` to see the same characters.
- **When it fails.** With no key, a failed or timed-out call, a reply that is not valid
  JSON in the expected shape, or the daily limit reached, the batch is drafted from the
  script text and the page says why. On **Draft again** the saved draft is kept instead.
  Scenes not asked for and values of the wrong type are dropped before saving.

## 5. Delivery: CI that blocks merges, staging on merge, deliberate promotion

- **What it is.** Every pull request runs the linter and the tests against Postgres,
  and `main` is protected so a pull request cannot merge until the `test` check passes.
  Merging to `main` deploys staging. Production is promoted one commit at a time with
  `scripts/promote.sh`, only after staging has served that commit and passed
  `scripts/site_smoke.py`.
- **Code.** `.github/workflows/test.yml`, `ruff.toml`, `render.yaml`, `build.sh`,
  `scripts/promote.sh`, `scripts/site_smoke.py`.
- **Tests.** `config/tests/test_promote_script.py` (runs the whole script against a
  stand-in for `curl` and the app as both sites), `brand/tests/test_brand.py`.
- **Pull requests.** [#2](https://github.com/tkg9/656Final-daunting-horizon/pull/2),
  [#25](https://github.com/tkg9/656Final-daunting-horizon/pull/25),
  [#64](https://github.com/tkg9/656Final-daunting-horizon/pull/64),
  [#66](https://github.com/tkg9/656Final-daunting-horizon/pull/66).
- **See it working.** The Checks tab on any pull request; "Deploying" in the README;
  `python manage.py test config.tests.test_promote_script`.
- **When it fails.** A lint error or failing test turns the check red and the merge is
  blocked. `promote.sh` refuses a commit that is not on `main`, and refuses when staging
  serves another commit or fails its smoke check. If production fails its check after a
  deploy, the script prints the exact `--rollback` command.

## 6. Measured query performance

- **What it is.** Tests fix the number of database queries on the busiest pages, so a
  page cannot start running one query per member, scene or rehearsal.
- **Code.** `productions/views.py`, `productions/part_views.py` and the query helpers in
  `productions/models.py` (`Rehearsal.objects.with_scenes()`, `upcoming_for`,
  `characters_by_actor`).
- **Tests.** Sixteen files. Eight in `productions/tests/`: `test_workspace.py`,
  `test_company.py`, `test_info.py`, `test_breakdown_page.py`, `test_cast.py`,
  `test_rehearsal_scenes.py`, `test_my_part.py`, `test_program_book.py`. Eight in the
  feature apps: `calendar_feed/tests/test_feed.py`, `conflicts/tests/test_conflicts.py`,
  `conflicts/tests/test_warnings.py`, `reports/tests/test_report.py`,
  `showpage/tests/test_public_page.py`, `notices/tests/test_call.py`,
  `notices/tests/test_invitations.py`, `playbill/tests/test_access.py`. Find them with
  `grep -rlE "assertNumQueries|CaptureQueriesContext" --include='test_*.py' .`.
- **Pull requests.** [#29](https://github.com/tkg9/656Final-daunting-horizon/pull/29),
  [#36](https://github.com/tkg9/656Final-daunting-horizon/pull/36),
  [#63](https://github.com/tkg9/656Final-daunting-horizon/pull/63),
  [#67](https://github.com/tkg9/656Final-daunting-horizon/pull/67),
  [#68](https://github.com/tkg9/656Final-daunting-horizon/pull/68),
  [#71](https://github.com/tkg9/656Final-daunting-horizon/pull/71),
  [#73](https://github.com/tkg9/656Final-daunting-horizon/pull/73),
  [#86](https://github.com/tkg9/656Final-daunting-horizon/pull/86) to [#91](https://github.com/tkg9/656Final-daunting-horizon/pull/91).
- **See it working.** `python manage.py test productions.tests.test_workspace`; the
  query-count tests are among those that run.
- **When it fails.** A change that adds a query per row fails its test, so the pull
  request cannot merge.

## Testing strategy

- **Unit tests** for pure logic: the scene splitter and cue reader, the file text
  extractor (real `.docx` and `.pdf` files built in memory), photo cropping and
  resizing, the breakdown's reply checks, the brand template tags, the iCalendar writer
  (line folding and escaping), the email wording and limits, and the playbill layout
  (the PDF is built and its text read back with `pypdf`).
- **View tests** with Django's test client for every page and form: role
  permissions (including direct POSTs from the wrong role and IDs from another
  production), CSRF-protected writes, and error messages.
- **Local end-to-end run**, between view tests and checks by hand:
  `scripts/site_smoke.py --write-local` signs in over HTTP on a disposable local copy
  and walks the Sprint 4 flows end to end (script import, breakdown, casting,
  rehearsals by scene, attendance, cues, items, a note, My part and Program by role),
  49 checks ([#77](https://github.com/tkg9/656Final-daunting-horizon/pull/77)). It
  refuses any host but `127.0.0.1` or `localhost`.
- **A/B rule tests**: one or more tests for each rule in the course's A/B section,
  including a click made under production settings (HTTPS behind the proxy, CSRF on)
  and a simulated bot run, plus tests for `clear_abtest_visits`
  ([#62](https://github.com/tkg9/656Final-daunting-horizon/pull/62)).
- **Rule tests** that scan templates and CSS so the brand and layout rules hold.
- **Query-count tests** on the busiest pages (item 6).
- **Concurrency tests on Postgres only**: two threads race for the last model request
  under the daily limit ([#63](https://github.com/tkg9/656Final-daunting-horizon/pull/63)),
  a rehearsal create waits for a script replacement that holds the production
  lock ([#71](https://github.com/tkg9/656Final-daunting-horizon/pull/71)), two conflicts are added at once
  under the 50 limit and a member is removed while adding one ([#87](https://github.com/tkg9/656Final-daunting-horizon/pull/87)), two
  first saves of a report make one report ([#88](https://github.com/tkg9/656Final-daunting-horizon/pull/88)), and two productions sending
  at once pass the site's daily email limit only once ([#90](https://github.com/tkg9/656Final-daunting-horizon/pull/90)). SQLite has no row
  or advisory locks, so these seven tests are skipped locally and run in CI.
- **Mocked:** OpenRouter (the breakdown's HTTP call is patched; tests never call
  the model), Google's token and user-info endpoints for sign-in, Resend (a stand-in
  for its HTTPS API, and Django's in-memory outbox), and Render and `curl` in the
  promote script's tests. The calendar buttons are plain links, so tests check the
  addresses they build and never open them. The test runner refuses network connections
  to other machines (`config/test_runner.py`,
  [#61](https://github.com/tkg9/656Final-daunting-horizon/pull/61)), so a test that
  forgets a mock fails instead of calling out.
- **Checking the tests:** reviewers broke the code on purpose (a missing permission
  check, a removed lock, a wrong order) and recorded which tests failed. Where none
  failed, or a test could not fail, the test was added or rewritten. For example, the
  first rehearsal lock test passed with the lock removed, so it was rewritten to fail
  without it.
- **Not tested automatically:** the Google Drive picker and Google sign-in against
  real Google (they need a browser and a real account; checked by hand on
  staging); sending through the real Resend (sending stays off until a key is set);
  Google Calendar and Outlook reading a real calendar link (their add pages are not a
  published interface, so the pasted link stays the dependable route); the playbill's
  overall look next to the design board in `docs/design/playbill/` (tests check its
  drawing: sizes, positions, colours, type and page breaks); and
  layout in a real browser. CI has no browser, so
  `scripts/check_layout.py` measures pages at 390 and 1280 px wide on a local copy
  ([#60](https://github.com/tkg9/656Final-daunting-horizon/pull/60),
  [#77](https://github.com/tkg9/656Final-daunting-horizon/pull/77)): home, login, a
  failed login, My productions, and in each production the overview, Info, Script,
  Breakdown, Cast, Rehearsals, the first rehearsal's attendance, Cue sheet, Items &
  tasks, Program and Company, plus the rehearsal form with its error summary. My part
  is measured only with an actor account (`LAYOUT_ACTOR_USERNAME`), and the item
  removal confirmation only with a stage manager account in a production that has an
  item. The script's own tests, with a stand-in browser, are in
  `brand/tests/test_layout_script.py`. The pages added after Sprint 4 (Conflicts,
  Reports and a report, the public show page, Privacy and Terms) are not in its list
  yet, and neither the layout script nor `site_smoke.py` walks those features.

1,069 tests, run with `python manage.py test`, up from 630 in the Sprint 4 report
and 145 in the Sprint 3 report. A local run on SQLite ends `OK (skipped=7)`: those are the seven
Postgres-only tests above. CI runs all of them on Postgres.

## Architecture

One Django 5.2 project (`config/`) on Postgres, served by Gunicorn with WhiteNoise for
static files, on Render. Pages are rendered on the server. There is no JavaScript
framework, no job queue and no file storage: photos and posters are kept in Postgres.
Besides Django and its helpers, Gunicorn, WhiteNoise and the Postgres driver,
`requirements.txt` has Pillow for images, pypdf and charset-normalizer for imported
scripts, and ReportLab for the playbill.

The project's apps, in the order `INSTALLED_APPS` lists them (shared apps first, then
one app per later story in story order, then the course A/B page):

| App | What it holds | Stories |
|-----|---------------|---------|
| `accounts` | Sign in with Google | US-11 |
| `brand` | The brand template tags and the rule tests for templates and CSS | US-10 |
| `productions` | Productions, company and roles, script and scenes, breakdown, casting, rehearsals and attendance, My part and notes, cues, items, program entries, Info, poster and director's note, the Program page | US-1 to US-16, US-17a |
| `playbill` | The playbill PDF, laid out with ReportLab | US-17 |
| `calendar_feed` | The private calendar link and its iCalendar file | US-18 |
| `conflicts` | Days a member cannot rehearse, and the warnings on Rehearsals | US-19 |
| `reports` | Rehearsal reports and the Reports list | US-20 |
| `notices` | Email, pending invitations, and the password reset page that sends nothing | US-21 |
| `showpage` | The public show page | US-22 |
| `abtest` | The course A/B test page, `clear_abtest_visits`, and the `seed` command | none |

Each app after `productions` reaches a production through `productions.views._membership`,
so the same 404 rules apply, and shows itself on an existing page through one template
tag or link. Only `notices` is called from `productions` code, when the Company page adds
or invites someone. `config/urls.py` includes the apps in the same order, after the home,
privacy and terms pages, and includes Django's sign-in routes last so that the reset pages
in `notices` answer instead of Django's.

### Data model

- **`productions`.** A `Production` holds its info, the poster as JPEG bytes and the
  director's note. A `Membership` gives one user one role in one production. The script is
  `Scene` rows, each split into `ScriptLine` rows that a `Cue` points to. A `Character` has
  a name unique in its production (ignoring case) and an optional actor `Membership`; scenes
  link to the characters who speak in them. A `BreakdownSuggestion` belongs to a scene and
  may link to a `ProductionItem`. An `AiCall` row is written for each model request, for the
  daily limit. A `Rehearsal` has its scenes and one `Attendance` row per called person.
  `ActorNote` is a director's note to one actor `Membership`; `ProgramEntry` is one
  membership's photo and bio.
- **Feature apps.** `conflicts.Conflict` (a first day, a last day and a note, per
  membership), `calendar_feed.CalendarFeed` (one token per membership),
  `reports.RehearsalReport` (one per rehearsal), `showpage.PublicPage` (one per production,
  with a slug that never changes and an on or off switch), and in `notices`
  `PendingInvitation` (one per address per production), `CompanyNotice` (when an address
  was last told it was added) and `MailLog` (one row per send: kind, production,
  rehearsal, sender, how many people and when, with no text and no addresses).
- **`abtest.Visit`**: a variant, an impression time and a click time.

Removing a member deletes their membership and with it their conflicts, calendar link,
notes and program entry; their characters go back to "Not cast" and their items become
unassigned. Every schema change is a migration in its app.

## External services

| Service | What for | Who calls it | Settings | When it is off or fails |
|---------|----------|--------------|----------|-------------------------|
| OpenRouter | Script breakdown drafts | The server, only when an editor presses Draft breakdown, Continue or Draft again | `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `AI_DAILY_CALL_LIMIT` | The batch is drafted from the script text, or on Draft again the saved draft is kept, and the page says why |
| Google sign-in | Signing in | The server, to Google's token and user-info endpoints, with a 10 second timeout | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | The button is hidden with no client ID; a failure returns to the login page with a message |
| Google Picker and Drive | Choosing a script file | The browser only, with the `drive.file` scope; the server never sees a Google token | `GOOGLE_CLIENT_ID`, `GOOGLE_API_KEY`, `GOOGLE_APP_ID` | The Drive button is hidden unless all three are set; file upload still works |
| Resend | Company notices, invitations and rehearsal calls | The server, one HTTPS request per send to the batch endpoint, with a 10 second timeout and the standard library | `RESEND_API_KEY`, `MAIL_FROM`, `MAIL_DAILY_PRODUCTION_LIMIT`, `MAIL_DAILY_SENDER_LIMIT`, `MAIL_DAILY_SITE_LIMIT` | Off until the key and the from address are both set, and the pages say "Email is off"; a failed send leaves the member's change done and the page says the email was not sent |
| Google Calendar and Outlook (work or school, and Outlook.com) | Subscribing to a calendar link | Nobody at StageCraft: the buttons are links that open the service's own add-a-calendar page with the member's `webcal://` link filled in, and the service then reads the link on its own schedule | None | The link on the page can be pasted into any calendar app |

Hosting is Render (staging and production), with separate Neon Postgres databases.
Tests call none of these services; see Testing strategy.

## Security notes

- **Roles on the server.** Every page inside a production checks the member's role there and
  answers 404 to a non-member or a role that may not act, on GET and on POST, so a
  production's existence is not revealed. Every write is a POST with CSRF protection.
- **Calendar link.** It works without signing in, because calendar apps cannot sign in,
  so its token is the only key: 32 random bytes (`secrets.token_urlsafe(32)`), tied to one
  membership, reading that member's calls in that production only. The token is in the
  query string, not the path, because the app's request log records the path without the
  query string. A key that is not exactly 43 URL-safe characters answers 404 before the
  database is read, as does a wrong key, an inactive account or a removed member. Reset
  link (a POST) replaces the token at once. The file names no member and no email, and is
  sent with `Cache-Control: private`. Anyone who has the link can read those calls until it
  is reset, which the privacy page says, including that pressing a Google or Outlook button
  hands the link to that service.
- **Public show page.** Off for every production until an admin turns it on. It shows only
  the title, tagline, poster, venue, dates, ticket link and synopsis, all escaped, with
  no names, emails, photos, bios or script. While it is off, the page and its poster
  answer 404 for everyone, members included. The members' poster route stays private.
- **Email.** Off until both `RESEND_API_KEY` and `MAIL_FROM` are set; the key comes only
  from the environment and never reaches a log line, which carries Resend's status and
  reason with any address replaced. Messages are plain text with no links or images.
  Limits: per production per UTC day (default 40), per sender per day across productions
  (default the production limit), and for the whole site per day (default 80, below
  Resend's free 100); a call goes to at most 100 people and not again within 10 minutes;
  an address gets one company notice per production per 24 hours and is not invited to
  the same production twice in 24 hours. Every send takes one Postgres lock, so two sends
  at once cannot pass a limit together. Reserved addresses (example.com and the like,
  including the seeded accounts) are never emailed. The site sends no password reset
  email.
- **Playbill.** Only directors, executive producers and stage managers can download it. It
  is a private download that is not cached; everything typed is escaped before ReportLab
  reads it, nothing is fetched from an address, and no email address is printed.
- **Uploads and imports.** Photos and posters are re-encoded as JPEG without metadata and
  stored in Postgres; the original is never kept. Imported script files are read for text
  and never stored.
- **Model and secrets.** Only script text goes to OpenRouter, under a per-account daily
  limit. Every key comes from the environment; with `DEBUG=0` the app will not start
  without `SECRET_KEY`, and with `DEBUG` off the session and CSRF cookies are secure. The test runner refuses
  connections to other machines.
