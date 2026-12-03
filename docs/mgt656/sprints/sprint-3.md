# Sprint 3: MVP development

**Goal:** the core stage-management workflow working end to end on staging, a
usable phone-and-desktop interface, and the technical-challenge items started.

## What shipped

- US-1, invite the company with roles (`96e85a8`, closes [#7](https://github.com/tkg9/656Final-daunting-horizon/issues/7))
- US-6, rehearsal attendance (`a4e32d3`, closes [#13](https://github.com/tkg9/656Final-daunting-horizon/issues/13))
- US-8, cue sheet tied to script lines, with printing (`3a796e7`, closes [#15](https://github.com/tkg9/656Final-daunting-horizon/issues/15))
- US-10, interface for phones and desktops ([#23](https://github.com/tkg9/656Final-daunting-horizon/issues/23)): the
  Glow Tape brand ([#24](https://github.com/tkg9/656Final-daunting-horizon/pull/24),
  [#25](https://github.com/tkg9/656Final-daunting-horizon/pull/25)), the Replit
  prototype kept as a reference ([#27](https://github.com/tkg9/656Final-daunting-horizon/pull/27)),
  and the production workspace built from it ([#29](https://github.com/tkg9/656Final-daunting-horizon/pull/29))
- Sign in with Google ([#22](https://github.com/tkg9/656Final-daunting-horizon/pull/22), story [#32](https://github.com/tkg9/656Final-daunting-horizon/issues/32))
- Script import from a file or Google Drive ([#26](https://github.com/tkg9/656Final-daunting-horizon/pull/26), story [#33](https://github.com/tkg9/656Final-daunting-horizon/issues/33))
- Program entry: each member's photo and bio for the printed program ([#28](https://github.com/tkg9/656Final-daunting-horizon/pull/28), story [#34](https://github.com/tkg9/656Final-daunting-horizon/issues/34))
- Production moved to https://stagecraft.stream; `main` now blocks merges until tests pass
- 145 tests, up from 22; technical-challenge items are in [`technical.md`](../technical.md)

## What works on staging now

Log in at https://daunting-horizon-staging.onrender.com/login/ with either grader
account. Open **Demo production**: the overview shows your program-entry checklist,
scenes, company, upcoming rehearsals and the cue sheet. From the side menu (tabs
on a phone): **Script** imports a file or Drive document and shows every scene;
**Draft a script breakdown** asks OpenRouter for the characters in each scene;
**Rehearsals** creates rehearsals and records attendance; **Cue sheet** lists and
prints cues. As the actor account, editing controls are replaced by a note saying
who can make the change.

## How we worked

We planned and tracked the sprint on the team's sprint board,
https://mgt-656-sofdev-kanban.vercel.app (code: [Abercrombie35/mgt-656-sofdev-kanban](https://github.com/Abercrombie35/mgt-656-sofdev-kanban)),
which links its cards to this repo's issues: US-1, US-6 and US-8 moved to Done
there, and Google sign-in, script upload and the program profile started as
cards. Three of those cards had no GitHub issue, so on 2026-12-02 we wrote them up
as user stories with acceptance criteria ([#32](https://github.com/tkg9/656Final-daunting-horizon/issues/32)–[#34](https://github.com/tkg9/656Final-daunting-horizon/issues/34)),
noting they were written after the work. Most pull requests this sprint (#22–#31)
merged without a teammate review to meet deadlines; each now carries a note saying
why, and its story and board card. US-1, US-6 and US-8 were committed straight to
`main` with `closes #` in the commit. From Sprint 4, `main` is protected, every
pull request links its issue with `Closes #`, and a teammate reviews before merge.

## Working with agents

Delegating whole features to agents worked when the brief named the decisions up
front (where photos are stored, which Drive permission, what "complete" means).
Review still mattered. On the program-entry pull request, review found that a
48-megapixel phone photo could use most of Render's 512 MB and crash the server;
the fix decodes large JPEGs at reduced size, measured at about 6 MB extra. One
miss: a chained command pushed a commit with a failing test because a `grep` for
"FAIL" counted as success. We now gate pushes on the test log saying `OK`, and
`main` is protected so a red check can't merge.

## Backlog changes for next sprint

- US-3: make the AI breakdown run on demand and be saved, cover the whole script
  instead of the first 12,000 characters, and add props, costumes and set pieces
- US-4 casting, US-5 scheduling chosen scenes, US-7 the actor's own view, US-9 props
- A director's view of everyone's program entries
- Write user stories for work shipped without one (Google sign-in, script import,
  program entry), link pull requests with `Closes #`, and get a teammate's review
  on each pull request
- Clear test visits from the A/B tables before the production run
