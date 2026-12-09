# Sprint 4: finish the core stories and get ready for the A/B run

**Goal:** finish the stories carried over from Sprint 3, check pages on phone
and desktop, and make production safe for the A/B run.

## What shipped

- US-3, saved AI breakdown ([#63](https://github.com/tkg9/656Final-daunting-horizon/pull/63); [#9](https://github.com/tkg9/656Final-daunting-horizon/issues/9), [#44](https://github.com/tkg9/656Final-daunting-horizon/issues/44), [#45](https://github.com/tkg9/656Final-daunting-horizon/issues/45), [#46](https://github.com/tkg9/656Final-daunting-horizon/issues/46))
- US-4, casting ([#68](https://github.com/tkg9/656Final-daunting-horizon/pull/68); [#11](https://github.com/tkg9/656Final-daunting-horizon/issues/11))
- US-5, rehearsals for chosen scenes ([#71](https://github.com/tkg9/656Final-daunting-horizon/pull/71); [#12](https://github.com/tkg9/656Final-daunting-horizon/issues/12), [#47](https://github.com/tkg9/656Final-daunting-horizon/issues/47), [#48](https://github.com/tkg9/656Final-daunting-horizon/issues/48))
- US-7, My part and director notes ([#73](https://github.com/tkg9/656Final-daunting-horizon/pull/73); [#14](https://github.com/tkg9/656Final-daunting-horizon/issues/14), [#49](https://github.com/tkg9/656Final-daunting-horizon/issues/49), [#50](https://github.com/tkg9/656Final-daunting-horizon/issues/50))
- US-9, items and tasks ([#38](https://github.com/tkg9/656Final-daunting-horizon/pull/38); [#16](https://github.com/tkg9/656Final-daunting-horizon/issues/16)); US-16, remove an item ([#65](https://github.com/tkg9/656Final-daunting-horizon/pull/65); [#52](https://github.com/tkg9/656Final-daunting-horizon/issues/52))
- US-10, every page that existed at the time measured at phone and desktop width ([#60](https://github.com/tkg9/656Final-daunting-horizon/pull/60); [#23](https://github.com/tkg9/656Final-daunting-horizon/issues/23)); [screenshots](img/)
- US-15, Program page ([#67](https://github.com/tkg9/656Final-daunting-horizon/pull/67); [#51](https://github.com/tkg9/656Final-daunting-horizon/issues/51))
- Script import fixes and QA checks ([#40](https://github.com/tkg9/656Final-daunting-horizon/pull/40), [#42](https://github.com/tkg9/656Final-daunting-horizon/pull/42), [#43](https://github.com/tkg9/656Final-daunting-horizon/pull/43)); bug [#69](https://github.com/tkg9/656Final-daunting-horizon/issues/69), found on the live site ([#72](https://github.com/tkg9/656Final-daunting-horizon/pull/72))
- A/B counting tests and clearing command ([#62](https://github.com/tkg9/656Final-daunting-horizon/pull/62)), production hardening ([#61](https://github.com/tkg9/656Final-daunting-horizon/pull/61)), linter in CI ([#64](https://github.com/tkg9/656Final-daunting-horizon/pull/64)), deliberate promotion ([#66](https://github.com/tkg9/656Final-daunting-horizon/pull/66))
- 614 tests, up from 145; see [`technical.md`](../technical.md)

A teammate reviewed and approved #38, #40, #42 and #43, and approved #66, #67, #68,
#71, #72 and #73. #60 to #65 were merged without a teammate's approval after the
waiting period ended at 7 pm ET on December 7, and each carries a note saying so.

## What works on staging now

Not yet checked on staging with the grader accounts (#55). The steps below were run on a local seeded copy.

1. As `admin@example.com`, open **Demo production**. **Draft a script breakdown**
   shows "Drafted 2 of 2 scenes" with MAYA, THEO and JUNE.
2. **Cast** shows MAYA played by `member@example.com`.
3. **Rehearsals** lists "Work-through, scenes 1 and 2"; its attendance lists the member as MAYA.
4. **Program** shows each member's photo and bio.
5. As `member@example.com`, **My part** shows MAYA, the rehearsal, the director's note
   and MAYA's lines marked in scene 1. There is no Rehearsals or Program tab.

## Working with agents

What did not work: on #71, the coding agent's first test of the rehearsal lock passed
even with the lock removed, because Postgres already made the insert wait. It was
rewritten to fail without the lock. What we changed: a test now counts only once it
has been seen to fail with the code it guards removed. The reviews of #71, #72 and #73
broke the code 11, 12 and 18 ways and list the tests that failed.

## Backlog changes for next sprint

- Check Sprint 4 on staging (#55), then promote production
- Clear the A/B test visits on production before the run
- US-17, playbill PDF (#70): new, not in Sprint 4; design comes first
- Retrospective (#57)
- Out of scope: HEIC photos. Deferred: splitting `productions/views.py`
