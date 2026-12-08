# Sprint 4: finish the core stories and get ready for the A/B run

**Goal:** finish the stories carried over from Sprint 3 (a saved AI breakdown,
casting, rehearsals by scene, the actor's own page), check every page on a phone and
a desktop, and make production safe to run the course's A/B test on.

## What shipped

- US-3, the AI breakdown is saved, covers the whole script and suggests props,
  costumes, set pieces and cues, with a daily model limit per account
  ([#63](https://github.com/tkg9/656Final-daunting-horizon/pull/63), closes
  [#9](https://github.com/tkg9/656Final-daunting-horizon/issues/9),
  [#44](https://github.com/tkg9/656Final-daunting-horizon/issues/44),
  [#45](https://github.com/tkg9/656Final-daunting-horizon/issues/45),
  [#46](https://github.com/tkg9/656Final-daunting-horizon/issues/46))
- US-4, casting ([#68](https://github.com/tkg9/656Final-daunting-horizon/pull/68), closes [#11](https://github.com/tkg9/656Final-daunting-horizon/issues/11))
- US-5, rehearsals for chosen scenes, with the call list worked out from casting
  ([#71](https://github.com/tkg9/656Final-daunting-horizon/pull/71), closes
  [#12](https://github.com/tkg9/656Final-daunting-horizon/issues/12),
  [#47](https://github.com/tkg9/656Final-daunting-horizon/issues/47),
  [#48](https://github.com/tkg9/656Final-daunting-horizon/issues/48))
- US-7, My part for actors and notes from the director
  ([#73](https://github.com/tkg9/656Final-daunting-horizon/pull/73), closes
  [#14](https://github.com/tkg9/656Final-daunting-horizon/issues/14),
  [#49](https://github.com/tkg9/656Final-daunting-horizon/issues/49),
  [#50](https://github.com/tkg9/656Final-daunting-horizon/issues/50))
- US-9, items and tasks ([#38](https://github.com/tkg9/656Final-daunting-horizon/pull/38), closes [#16](https://github.com/tkg9/656Final-daunting-horizon/issues/16)),
  and US-16, remove an item ([#65](https://github.com/tkg9/656Final-daunting-horizon/pull/65), closes [#52](https://github.com/tkg9/656Final-daunting-horizon/issues/52))
- US-10, every page measured at phone and desktop width and fixed where it failed
  ([#60](https://github.com/tkg9/656Final-daunting-horizon/pull/60), closes
  [#23](https://github.com/tkg9/656Final-daunting-horizon/issues/23)); screenshots in [`img/`](img/)
- US-15, the Program page with every member's photo and bio
  ([#67](https://github.com/tkg9/656Final-daunting-horizon/pull/67), closes [#51](https://github.com/tkg9/656Final-daunting-horizon/issues/51))
- Script import and scene fixes from scripted QA
  ([#40](https://github.com/tkg9/656Final-daunting-horizon/pull/40), [#42](https://github.com/tkg9/656Final-daunting-horizon/pull/42),
  [#43](https://github.com/tkg9/656Final-daunting-horizon/pull/43)), and bug
  [#69](https://github.com/tkg9/656Final-daunting-horizon/issues/69), a program photo
  refused with no visible reason ([#72](https://github.com/tkg9/656Final-daunting-horizon/pull/72))
- Ready for the A/B run: a test for each counting rule and a command to clear test
  visits ([#62](https://github.com/tkg9/656Final-daunting-horizon/pull/62)), production
  hardening ([#61](https://github.com/tkg9/656Final-daunting-horizon/pull/61)), a linter
  in CI ([#64](https://github.com/tkg9/656Final-daunting-horizon/pull/64)), and
  production promoted on purpose with `scripts/promote.sh`
  ([#66](https://github.com/tkg9/656Final-daunting-horizon/pull/66))
- 614 tests, up from 145; [`technical.md`](../technical.md) has six items

## What works on staging now

Staging deploys every merge to `main` and runs the seed command; when this was
written it served `5a6553e`, the last feature merge. Production is promoted on
purpose with `scripts/promote.sh` after the staging check. Log in at
https://daunting-horizon-staging.onrender.com/login/ and open **Demo production**.

1. As `admin@example.com` (director): **Draft a script breakdown** on the overview
   shows "Drafted 2 of 2 scenes" and the characters MAYA, THEO and JUNE.
2. **Cast** lists those characters, with MAYA played by `member@example.com`.
3. **Rehearsals** lists "Work-through, scenes 1 and 2", a week ahead; its attendance
   page lists the member as MAYA.
4. **Program** shows every member's photo and bio and how many entries are complete.
5. As `member@example.com` (actor): **My part** shows MAYA, the rehearsal, the
   director's note, and scene 1 with MAYA's lines marked. The actor has no
   Rehearsals or Program tab, and Cast has no controls.

## How we worked

We planned on the team's sprint board, https://mgt-656-sofdev-kanban.vercel.app, and
kept GitHub Project #3 in step with it, with a Sprint 4 iteration. Each story was an
issue with acceptance criteria, split into sub-issues where it needed several pieces,
and each feature pull request said `Closes #`. A coding agent built each of the twelve
pull requests from #60 to #73 from a prompt file in `prompts/`. A second coding agent
that had not seen the author's notes reviewed each of them and posted its findings on
the pull request, followed by the changes made in review. A teammate approved #66, #67, #68, #71, #72 and #73
before merge. #60, #61, #62, #63, #64 and #65 had no teammate approval when the
waiting period for one ended at 7 pm ET on December 7, and were merged without it;
each carries a comment saying so. All twelve changed the README and the prompt log, so
after #66 they were merged one at a time, each with `main` merged in and CI run again
first. Bug #69 came from using the live site; it was filed
with acceptance criteria, fixed and reviewed like a story.

## Working with agents

The independent review found real defects, and breaking the code on purpose found
weak tests. On #73, a script cue with a direction, such as `MAYA (whispering):`, made
My part mark Maya's lines as the previous speaker's; the fix reads the name from such
a cue and gives lines under an unreadable cue to nobody. On #71, the first test of
the rehearsal lock passed with the lock removed, because Postgres already made the
insert wait. It was rewritten to fail without the lock. Reviews now list each
deliberate break and the tests that failed, and a break that no test catches gets a
test.

## Backlog changes for next sprint

- Check every Sprint 4 acceptance criterion on staging with the grader accounts
  ([#55](https://github.com/tkg9/656Final-daunting-horizon/issues/55)), then promote production
- Clear the A/B test visits on production just before the run
- US-17, a playbill PDF ([#70](https://github.com/tkg9/656Final-daunting-horizon/issues/70)),
  added to the backlog and not part of Sprint 4; its page design comes first
- The retrospective for the final submission ([#57](https://github.com/tkg9/656Final-daunting-horizon/issues/57))
- Out of scope: HEIC photos (they need a new dependency). Deferred: splitting
  `productions/views.py` by feature
