# Technical challenge

Four items, each tested and working on staging and production.

## 1. Roles and permissions beyond logged-in

Every production has its own company with five roles: director, executive
producer, stage manager, actor, crew. What you can do depends on your role in
*that* production: directors and executive producers are admins who add people to
the company, assign and remove roles, and edit the production's info page and poster
(a production always keeps at least one admin); directors and stage managers edit the
script and create rehearsals; only stage managers record attendance and edit cues;
everyone in the company can read the script, breakdown, cue sheet, company list and
info page. Non-members get a 404, not a 403, so they can't learn a production exists;
non-admins get the same 404 on every company or info write. The navigation only shows
what your role can use, and the server checks again on every request.

- Code: `productions/models.py` (`Membership.ROLES`, `ADMIN_ROLES`, `can_edit`, `is_admin`),
  `productions/views.py` (`_membership`, `EDITORS`), `productions/templates/productions/_workspace.html`
- PRs and commits: [#5](https://github.com/tkg9/656Final-daunting-horizon/pull/5),
  US-1 invites (`96e85a8`, closes [#7](https://github.com/tkg9/656Final-daunting-horizon/issues/7)),
  US-6 attendance (`a4e32d3`, closes [#13](https://github.com/tkg9/656Final-daunting-horizon/issues/13)),
  US-8 cues (`3a796e7`, closes [#15](https://github.com/tkg9/656Final-daunting-horizon/issues/15)),
  [#29](https://github.com/tkg9/656Final-daunting-horizon/pull/29)
- See it: log in as `admin@example.com` (director of Demo production) and as
  `member@example.com` (actor). The actor has no Rehearsals tab and can read but
  not edit the script; a direct POST returns 404.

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
cropped and resized to 600×600 server-side and stored in Postgres, not on disk.

- Code: `productions/importers.py`, `productions/static/productions/drive_picker.js`,
  `productions/program_photo.py`
- PRs: [#26](https://github.com/tkg9/656Final-daunting-horizon/pull/26),
  [#28](https://github.com/tkg9/656Final-daunting-horizon/pull/28)
- See it: open a production, **Script**, then **Import file** or **Choose from Google Drive**.

## 4. CI with merges blocked on failure, and measured query performance

Tests run against Postgres on every pull request
(`.github/workflows/test.yml`), and `main` is protected so a pull request can't
merge until the `test` check passes. Brand rule tests also fail a pull request
that adds a page outside the shared layout, a hard-coded colour, or a missing
icon. The productions list and production overview are covered by
`assertNumQueries` tests (3 and 9 queries) so N+1 queries can't creep back in.

Merging to `main` deploys staging automatically. Production does not follow:
`scripts/promote.sh <commit>` promotes one commit through the Render API, and
only after staging has served that same commit and passed the smoke check
(`scripts/site_smoke.py`). It waits for the deploy, checks production the same
way, and `--rollback` puts an earlier commit back. Its tests run the whole script
in a throwaway repository with a stand-in for `curl` and the app itself as both
sites, so every refusal and the full path are covered without touching Render.
See "Deploying" in the README.

- Code: `.github/workflows/test.yml`, `brand/tests/test_brand.py`,
  `productions/tests/test_workspace.py`, `scripts/promote.sh`,
  `config/tests/test_promote_script.py`
- PRs: [#2](https://github.com/tkg9/656Final-daunting-horizon/pull/2),
  [#25](https://github.com/tkg9/656Final-daunting-horizon/pull/25),
  [#29](https://github.com/tkg9/656Final-daunting-horizon/pull/29)
- See it: the Checks tab on any pull request.

## Testing strategy

- **Unit tests** for pure logic: the scene splitter, the file text extractor
  (real `.docx` and `.pdf` files built in memory), photo cropping and resizing,
  and the brand template tags.
- **View tests** with Django's test client for every page and form: role
  permissions (including direct POSTs from the wrong role), CSRF-protected
  writes, error messages, and the A/B page's impression and click counting.
- **Rule tests** that scan templates and CSS so the brand and layout rules hold.
- **Query-count tests** on the two busiest pages.
- **Mocked:** OpenRouter (the breakdown's HTTP call is patched; tests never call
  the model), Google's token and user-info endpoints for sign-in.
- **Not tested automatically:** the Google Drive picker and Google sign-in against
  real Google (they need a browser and a real account; checked by hand on
  staging), and visual layout (checked from screenshots at desktop and phone
  widths before merging).

212 tests, run with `python manage.py test`.
