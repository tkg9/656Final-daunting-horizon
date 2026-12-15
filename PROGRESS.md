# Progress

Shared log for the team. Add lines; don't rewrite other people's. Update it in
the same pull request as your work.

## Now

One line per person: who is working on what.

- 

## Done

- 2026-12-14, tkg9, structure tidy with no change in behaviour: member and admin checks in `productions/access.py` (`membership_or_404`, `admin_or_404`) for every app; one date helper (`productions/dates.py` and the `run_dates` filter) for the Info page, the public page and conflicts; company invitations through `notices.invitations.invite`; the public page's info check read from `PUBLIC_FIELDS`; the playbill cover in `playbill/cover.py`.

- 2026-12-07, tkg9 with a coding agent, Sprint 4 docs (#56): sprint-4.md; technical.md with the AI item, deliberate promotion and the current testing strategy (630 tests); user stories matched to the issues and the project board; README sections ordered like the section nav, with stale lines fixed; prompt log rows marked done; screenshots retaken after #77, now with Cast, Program and My part. What works on staging is still to be confirmed with the grader accounts (#55).

- 2026-12-07, tkg9 with a coding agent, check scripts (part of #55): `scripts/site_smoke.py --write-local` also removes an item, casts the actor, calls them to a rehearsal by scene, writes them a note and checks My part, the note route and Program by role; `scripts/check_layout.py` also measures Cast, the rehearsal form with its scene checklist, Program, the item removal confirmation and My part (optional actor account) at both widths. After review: the layout check fails, and says a rehearsal may have been saved, if the server ever accepts its rehearsal form; a wrong actor password exits 2 before anything is measured; tests with a fake browser cover every page.

- 2026-12-07, tkg9 with a coding agent, My part print fix (#74): printed pages give list items, links, facts and member names dark text, so My part, Cast, Company and Info can be read on paper.

- 2026-12-07, tkg9 with a coding agent, US-7 (#14): actors get My part with their characters, upcoming calls, director notes and their scenes with their own lines marked; directors write and delete their own notes to one actor from the Cast page (director only, 404 for every other role); no member can read another actor's notes; seed adds one note.

- 2026-12-07, tkg9 with a coding agent, US-5 (#12): rehearsals are created for chosen scenes; every actor cast in those scenes is called once, more can be added with Also call, and a rehearsal needs a scene or an actor; the rehearsal list and attendance page show the scenes and the character that calls each person ("Also called" otherwise); an uncast scene links to Cast; replacing the script keeps attendance; seed adds a demo rehearsal.

- 2026-12-07, tkg9 with a coding agent, bug #69: a refused program photo now says why inside the Program entry item, and phone JPEGs with a second embedded picture (MPO) are accepted (#72).

- 2026-12-06, tkg9 with a coding agent, US-4 (#11): Cast page for every member listing each character with its actor; directors add, remove and cast characters from the company's actors (server-validated, 404 for every other role); actors see Your part with their scenes linked to the script; casting cleared when an actor leaves or changes role; seed casts the member account.

- 2026-12-06, tkg9 with a coding agent, US-3 (#9): saved script breakdown drafted on demand in batches that cover the whole script, with characters, props, costumes, set pieces and cues per scene, validated model JSON, parser fallback, a per-account daily model limit, suggestion removal and one-button add to Items & tasks.

- 2026-12-06, tkg9 with a coding agent, US-10 (#23): a Playwright layout check (`scripts/check_layout.py`) for every page at 390 and 1280 px; fixes for 44 px phone controls and list links, 16 px script text, error summaries and phone messages, a readable cue sheet table, one-line phone tabs with the current section in view; phone and desktop screenshots in `docs/mgt656/sprints/img/`.

- 2026-12-06, tkg9 with a coding agent, US-15 (#51): Program book page for directors, executive producers and stage managers listing every member's photo and bio, with complete counts, an incomplete-only filter, print rules and a constant query count; no new rows or migrations.

- 2026-12-06, tkg9 with a coding agent, US-16 (#52): stage managers can remove an item from Items & tasks through a Remove link on the edit page, a confirmation page and a POST that returns to the list with a message; other roles, non-members and items from other productions get 404; README section for Items and tasks.

- 2026-12-06, tkg9 with a coding agent, A/B page (#53): a test for each counting rule, including the click under production settings (HTTPS behind the proxy, CSRF on, both production hosts) and a simulated bot run; `clear_abtest_visits` command that names the database and deletes test visits; README section with the clearing step. Two small behaviour changes from review: a HEAD request stores no visit, and `/bdcabb0/` and `/bdcabb0/stats/` redirect to the paths without the slash.

- 2026-12-06, tkg9 with a coding agent, production hardening (#58): database connections are checked before reuse, errors and one line per request go to stdout, the seed command reads its passwords from the environment only, and the app refuses to start with DEBUG off and the development key.

- 2026-12-06, tkg9 with a coding agent, CI lint (#59): the `test` check runs `ruff check .` before the tests; four findings on `main` fixed.

- 2026-12-06, tkg9 with a coding agent, deliberate production deploys (#54): production no longer deploys on merge; `scripts/promote.sh <commit>` promotes a commit after staging has served it and passed the smoke check, waits for the deploy and checks production. README has a Deploying section.

- 2026-12-03, Hrishikesh / Codex, approved staging QA follow-up: created one isolated sample-play production; 28/29 HTTP checks passed, with only the known login redirect failure (#38). Verified rehearsal, attendance, cue and role restrictions; restored the grader account to Actor. Saved sanitized assertions in the QA report PR (#43).

- 2026-12-03, Hrishikesh / Codex, scripted site QA: tested production/staging public routes read-only and the sample-play workflow locally; 29 HTTP checks pass with proposed fixes. Added a repeatable HTTP runner, theatre-script fixture and report linking import/parsing fixes (#40, #42) and the existing login fix (#38). Shared staging writes were not performed.

- 2026-12-03, Hrishikesh / Codex, script QA: normalized carriage-return-only pasted scripts before scene splitting and included accented uppercase names and typographic apostrophes in character breakdowns; regression tests cover stored scenes, lines and rendered breakdowns.

- 2026-12-03, Hrishikesh / Codex, script QA: fixed garbled UTF-16/32 imports, unreadable Word archive crashes, and silent truncation of PDFs over 400 pages; synthetic-format and upload-preservation regression tests.

- 2026-12-03, Hrishikesh / Codex, US-9 (#16, 5 points): moved backlog sticky to WIP; built Items & tasks in the existing production workspace. Stage managers add/edit props, costumes, set items and tasks, set Needed/In progress/Ready status and assign company members. All members can view and filter by type. Added migration, access/isolation/validation tests, and corrected the login redirect found during browser verification.

- 2026-12-02, US-10 (#23): production workspace shell (section nav as sidebar or mobile tab row), overview panels, production cards with search, empty states and permission notes, read-only script page for all members, error summaries; query-count tests.

- 2026-12-02, Hrishikesh / Codex: exported Replit US-10 prototype and handoff as review-only design artifacts on `codex/replit-design-review`; no deployed UI changes.

- 2026-12-02, Hrishikesh / Codex, US-1 part 2 (#7): director-only invitations for existing accounts by email, immediate production access with assigned roles, duplicate protection; 62 tests pass. Direct main push requested by Hrishikesh.

- 2026-12-02, Hrishikesh / Codex, US-8 (#15): stored script lines, lighting/sound/set cues, stage-manager editing, ordered printable cue sheets, migration for existing scripts and permission tests.

- 2026-12-02, Hrishikesh / Codex, US-6 (#13): rehearsal roster and attendance, stage-manager recording, director read access, permission tests. Direct main push requested by Hrishikesh.

Newest first: date, who, what, PR.

- 2026-11-27, tkg9, Sign in with Google on the login page
- 2026-11-18, Baggs99, script breakdown calls OpenRouter; talented-moose added to the roster
- 2026-11-18, tkg9, staging and production live on Render with separate Neon databases
- 2026-11-18, tkg9, US-1/US-2 shipped and US-3 started: productions, script scenes, rule-based breakdown (#5)
- 2026-11-18, tkg9, prompts folder and log (#4)
- 2026-11-11, tkg9, Sprint 1 skeleton: Django, accounts, A/B page, seed, tests

## Decisions

Decision, reason, date.

- Django + Postgres (Neon) on Render free tier: course default, free, built-in accounts and test runner. 2026-11-11
- Cloudflare not used for the database: its database is SQLite and the course requires Postgres or MySQL. 2026-11-11
- Separate Neon branches for staging and production, auto-delete off. 2026-11-18
- AI breakdown behind one function; rule-based first, LLM next. 2026-11-18

## Blocked / questions

- Course nicknames still missing for Lasya1106 and msomoyeeta. Baggs99 is talented-moose.
- Team to review the drafted user stories (docs/user-stories.md)
- GitHub Project board needs the `project` scope on the gh token
