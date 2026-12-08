# Technical challenge

Six items, each tested. Staging deploys every merge to `main`; production gets a
build only when it is promoted on purpose with `scripts/promote.sh` (item 6).

## 1. Roles and permissions beyond logged-in

Every production has its own company with five roles: director, executive
producer, stage manager, actor, crew. What you can do depends on your role in
*that* production: directors and executive producers are admins who add people to
the company, assign and remove roles, and edit the production's info page and poster
(a production always keeps at least one admin); directors and stage managers edit the
script, draft the breakdown and create rehearsals; only stage managers record
attendance, edit cues, add, edit and remove items, and add a breakdown suggestion to
Items & tasks; only directors cast characters and write notes to actors; only actors
have **My part**, and an actor sees only their own notes; directors, executive
producers and stage managers see the **Program** page. Everyone in the company can
read the script, breakdown, cast list, cue sheet, items, company list and info page.
Non-members get a 404, not a 403, so they cannot learn a production exists; a member
gets the same 404 on any change their role does not allow, even with a direct POST.
The navigation only shows what your role can use, and the server checks again on
every request.

- Code: `productions/models.py` (`Membership.ROLES`, `ADMIN_ROLES`, `PROGRAM_ROLES`,
  `can_edit`, `is_admin`, `sees_program`), `productions/views.py` (`_membership`,
  `EDITORS`), `productions/part_views.py`, `productions/templates/productions/_workspace.html`
- PRs and commits: [#5](https://github.com/tkg9/656Final-daunting-horizon/pull/5),
  US-1 invites (`96e85a8`, closes [#7](https://github.com/tkg9/656Final-daunting-horizon/issues/7)),
  US-6 attendance (`a4e32d3`, closes [#13](https://github.com/tkg9/656Final-daunting-horizon/issues/13)),
  US-8 cues (`3a796e7`, closes [#15](https://github.com/tkg9/656Final-daunting-horizon/issues/15)),
  [#29](https://github.com/tkg9/656Final-daunting-horizon/pull/29),
  [#36](https://github.com/tkg9/656Final-daunting-horizon/pull/36),
  [#65](https://github.com/tkg9/656Final-daunting-horizon/pull/65),
  [#67](https://github.com/tkg9/656Final-daunting-horizon/pull/67),
  [#68](https://github.com/tkg9/656Final-daunting-horizon/pull/68),
  [#73](https://github.com/tkg9/656Final-daunting-horizon/pull/73)
- See it: log in as `admin@example.com` (director of Demo production) and as
  `member@example.com` (actor). The director has Rehearsals and Program and the
  casting controls; the actor has My part instead, no Rehearsals or Program tab,
  and can read but not edit the script and the cast list. A direct POST from the
  actor returns 404.

## 2. Social login (Google)

"Sign in with Google" on the login page, written against the standard OAuth 2.0
authorization-code flow with no new dependency. The `state` value is checked
against the session, only verified Google emails are accepted, an existing account
with that email is reused, and off-site `next` redirects are dropped. The button is
hidden when the client ID isn't configured.

- Code: `accounts/views.py`, `accounts/tests/test_google.py`
- PR: [#22](https://github.com/tkg9/656Final-daunting-horizon/pull/22)
- See it: https://stagecraft.stream/login/

## 3. Importing external data: script files and Google Drive

Directors and stage managers can import a script from a `.txt`, `.fountain`,
`.docx` or `.pdf` file, or pick one from Google Drive. Text is extracted in memory
(files are never stored) into the script box for review before saving. Drive uses
Google's Picker with the narrowest scope (`drive.file`, only the picked file); the
browser downloads the file and submits it through the same import, so our server
never holds a Google token. Wrong file types, scanned or encrypted PDFs and files
over 5 MB get a plain-language error. Program-entry photos (up to 48 MB) are
cropped and resized to 600×600 server-side and stored in Postgres, not on disk. A
phone JPEG that carries a second embedded picture is read as a JPEG, and a photo the
server cannot use is refused with a message inside the Program entry item.

- Code: `productions/importers.py`, `productions/static/productions/drive_picker.js`,
  `productions/program_photo.py`
- PRs: [#26](https://github.com/tkg9/656Final-daunting-horizon/pull/26),
  [#28](https://github.com/tkg9/656Final-daunting-horizon/pull/28),
  [#40](https://github.com/tkg9/656Final-daunting-horizon/pull/40) and
  [#42](https://github.com/tkg9/656Final-daunting-horizon/pull/42) (import and scene
  fixes from scripted QA), [#72](https://github.com/tkg9/656Final-daunting-horizon/pull/72)
  (bug [#69](https://github.com/tkg9/656Final-daunting-horizon/issues/69))
- See it: open a production, **Script**, then **Import file** or **Choose from Google Drive**.

## 4. Structured model output that drives the app, with a per-account daily limit

The script breakdown asks OpenRouter for JSON in a fixed shape: for each scene, the
characters who speak, props, costumes, set pieces and lighting, sound or set cues.
The reply is checked before anything is saved: scenes that were not asked for and
values of the wrong type are dropped, and names and entries are cleaned and cut to a
set length. What is saved then drives the rest of the app. The characters are the
ones a director casts on the Cast page, the cast decides who is called to a rehearsal
for chosen scenes, and the actor's **My part** page shows those scenes with their
lines marked. A stage manager adds a suggested prop, costume or set piece to Items &
tasks with one button, and the suggestion stays linked to that item when the
breakdown is drafted again.

The script is sent in batches of scenes, up to 12,000 characters each, one model call
per button press, so the whole script is covered and no request waits on more than
one call. Every request is recorded against the account before it is sent, under a
lock on the user's row, and `AI_DAILY_CALL_LIMIT` (default 40) caps them per account
in any 24 hours. With no key, a failed or timed-out call, an unusable reply or the
limit reached, the batch is drafted from the script text instead and the page says
why. Tests patch the HTTP call; none reaches OpenRouter.

- Code: `productions/breakdown.py` (`draft_next_batch`, `validate`, `_record_call`,
  `add_to_tracker`), `productions/models.py` (`AiCall`, `Character`, `BreakdownSuggestion`),
  `productions/tests/test_breakdown.py`, `productions/tests/test_breakdown_page.py`
- PRs: [#20](https://github.com/tkg9/656Final-daunting-horizon/pull/20) (first model call),
  [#63](https://github.com/tkg9/656Final-daunting-horizon/pull/63) (saved breakdown,
  batches, limit, tracker), [#68](https://github.com/tkg9/656Final-daunting-horizon/pull/68)
  (casting), [#71](https://github.com/tkg9/656Final-daunting-horizon/pull/71) (call
  lists), [#73](https://github.com/tkg9/656Final-daunting-horizon/pull/73) (My part)
- See it: as `admin@example.com`, open Demo production and **Draft a script
  breakdown**. The seed command drafts it from the script text, so it shows "Drafted
  2 of 2 scenes". **Draft again** asks the model when the server has an OpenRouter
  key. Then open **Cast** to see the same characters.

## 5. CI with merges blocked on failure, and measured query performance

Every pull request runs the linter (`ruff check .`, pinned in the workflow) and then
the tests against Postgres (`.github/workflows/test.yml`), and `main` is protected so
a pull request cannot merge until the `test` check passes. Brand rule tests also fail a
pull request that adds a page outside the shared layout, a hard-coded colour, or a
missing icon. Query-count tests cover the busiest pages (My productions, the overview,
Company, Info, the breakdown, Cast, Rehearsals and attendance, Program and My part), so
N+1 queries cannot creep back in.

- Code: `.github/workflows/test.yml`, `ruff.toml`, `brand/tests/test_brand.py`,
  `productions/tests/test_workspace.py`
- PRs: [#2](https://github.com/tkg9/656Final-daunting-horizon/pull/2),
  [#25](https://github.com/tkg9/656Final-daunting-horizon/pull/25),
  [#29](https://github.com/tkg9/656Final-daunting-horizon/pull/29),
  [#64](https://github.com/tkg9/656Final-daunting-horizon/pull/64) (linter)
- See it: the Checks tab on any pull request.

## 6. Deliberate promotion to production

Merging to `main` deploys staging automatically. Production does not follow:
`scripts/promote.sh <commit>` promotes one commit through the Render API, and
only after staging has served that same commit and passed the smoke check
(`scripts/site_smoke.py`). It refuses a commit that is not on `main`, prints the
commit production is on, waits for the deploy, checks production the same way, and
`--rollback` puts an earlier commit back. Its tests run the whole script in a
throwaway repository with a stand-in for `curl` and the app itself as both sites, so
every refusal and the full path are covered without touching Render.

- Code: `scripts/promote.sh`, `scripts/site_smoke.py`, `config/tests/test_promote_script.py`
- PR: [#66](https://github.com/tkg9/656Final-daunting-horizon/pull/66)
- See it: "Deploying" in the README, and `python manage.py test config.tests.test_promote_script`.

## Testing strategy

- **Unit tests** for pure logic: the scene splitter and cue reader, the file text
  extractor (real `.docx` and `.pdf` files built in memory), photo cropping and
  resizing, the breakdown's reply checks, and the brand template tags.
- **View tests** with Django's test client for every page and form: role
  permissions (including direct POSTs from the wrong role and IDs from another
  production), CSRF-protected writes, and error messages.
- **A/B rule tests**: one or more tests for each rule in the course's A/B section,
  including a click made under production settings (HTTPS behind the proxy, CSRF on)
  and a simulated bot run, plus tests for `clear_abtest_visits`
  ([#62](https://github.com/tkg9/656Final-daunting-horizon/pull/62)).
- **Rule tests** that scan templates and CSS so the brand and layout rules hold.
- **Query-count tests** on the busiest pages (item 5).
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
  `scripts/check_layout.py` measures every page at phone and desktop width on a local
  copy ([#60](https://github.com/tkg9/656Final-daunting-horizon/pull/60)).

614 tests, run with `python manage.py test`, up from 145 in the Sprint 3 report. On
SQLite the two Postgres-only tests are skipped; CI runs all of them on Postgres.
