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
- **Code.** `productions/models.py` (`Membership.ROLES`, `ADMIN_ROLES`, `PROGRAM_ROLES`,
  `can_edit`, `is_admin`, `sees_program`), `productions/views.py` (`_membership`,
  `EDITORS`), `productions/part_views.py`, `productions/templates/productions/_workspace.html`.
- **Tests.** `productions/tests/test_views.py`, `test_company.py`, `test_invites.py`,
  `test_info.py`, `test_attendance.py`, `test_cues.py`, `test_items.py`, `test_cast.py`,
  `test_rehearsal_scenes.py`, `test_my_part.py`, `test_program_book.py`,
  `test_breakdown_page.py` (all in `productions/tests/`).
- **Pull requests.** [#5](https://github.com/tkg9/656Final-daunting-horizon/pull/5),
  [#29](https://github.com/tkg9/656Final-daunting-horizon/pull/29),
  [#36](https://github.com/tkg9/656Final-daunting-horizon/pull/36),
  [#65](https://github.com/tkg9/656Final-daunting-horizon/pull/65),
  [#67](https://github.com/tkg9/656Final-daunting-horizon/pull/67),
  [#68](https://github.com/tkg9/656Final-daunting-horizon/pull/68),
  [#73](https://github.com/tkg9/656Final-daunting-horizon/pull/73), and commits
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
  it. The saved characters are the ones a director casts; casting decides who is
  called to a rehearsal and what My part shows; a suggested prop, costume or set piece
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
  [#73](https://github.com/tkg9/656Final-daunting-horizon/pull/73).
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
- **Tests.** Eight files in `productions/tests/`: `test_workspace.py`, `test_company.py`,
  `test_info.py`, `test_breakdown_page.py`, `test_cast.py`, `test_rehearsal_scenes.py`,
  `test_my_part.py`, `test_program_book.py`. Find them with
  `grep -rlE "assertNumQueries|CaptureQueriesContext" productions/tests`.
- **Pull requests.** [#29](https://github.com/tkg9/656Final-daunting-horizon/pull/29),
  [#36](https://github.com/tkg9/656Final-daunting-horizon/pull/36),
  [#63](https://github.com/tkg9/656Final-daunting-horizon/pull/63),
  [#67](https://github.com/tkg9/656Final-daunting-horizon/pull/67),
  [#68](https://github.com/tkg9/656Final-daunting-horizon/pull/68),
  [#71](https://github.com/tkg9/656Final-daunting-horizon/pull/71),
  [#73](https://github.com/tkg9/656Final-daunting-horizon/pull/73).
- **See it working.** `python manage.py test productions.tests.test_workspace`; the
  query-count tests are among those that run.
- **When it fails.** A change that adds a query per row fails its test, so the pull
  request cannot merge.

## Testing strategy

- **Unit tests** for pure logic: the scene splitter and cue reader, the file text
  extractor (real `.docx` and `.pdf` files built in memory), photo cropping and
  resizing, the breakdown's reply checks, and the brand template tags.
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
  and a rehearsal create waits for a script replacement that holds the production
  lock ([#71](https://github.com/tkg9/656Final-daunting-horizon/pull/71)). SQLite has
  no row locks, so they are skipped locally and run in CI.
- **Mocked:** OpenRouter (the breakdown's HTTP call is patched; tests never call
  the model), Google's token and user-info endpoints for sign-in, and Render and
  `curl` in the promote script's tests. The test runner refuses network connections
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
  staging), and layout in a real browser. CI has no browser, so
  `scripts/check_layout.py` measures pages at 390 and 1280 px wide on a local copy
  ([#60](https://github.com/tkg9/656Final-daunting-horizon/pull/60),
  [#77](https://github.com/tkg9/656Final-daunting-horizon/pull/77)): home, login, a
  failed login, My productions, and in each production the overview, Info, Script,
  Breakdown, Cast, Rehearsals, the first rehearsal's attendance, Cue sheet, Items &
  tasks, Program and Company, plus the rehearsal form with its error summary. My part
  is measured only with an actor account (`LAYOUT_ACTOR_USERNAME`), and the item
  removal confirmation only with a stage manager account in a production that has an
  item. The script's own tests, with a stand-in browser, are in
  `brand/tests/test_layout_script.py`.

630 tests, run with `python manage.py test`, up from 145 in the Sprint 3 report. On
SQLite the two Postgres-only tests are skipped; CI runs all of them on Postgres.
