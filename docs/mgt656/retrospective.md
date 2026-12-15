# Retrospective

**Draft.** This draft comes from the project record: issues, pull requests, reviews and sprint reports. It is not final until each team member adds two or three sentences in [#57](https://github.com/tkg9/656Final-daunting-horizon/issues/57) and the text below is rewritten from them.

## What went well

- Small stories with written acceptance criteria. Every feature had an issue before any code, and each pull request said which criteria it met.
- Tests grew from 145 at the end of Sprint 2 to more than 1,000 by the final week. CI ran them on every pull request, and `main` stayed green.
- Staging and production were separate. Merging deployed staging, and production moved only through `scripts/promote.sh` after a staging check. That let us keep production steady for the A/B run.
- One brand folder and one page guide kept new screens consistent without a CSS framework.

## What we would do differently

- Ask for teammate reviews earlier. Several pull requests waited past their review window and merged with a note instead of an approval, including eight on the day of the presentation.
- Check each sprint on staging with the grader accounts, not only on a local copy.
- Write the privacy page with the first feature that used Google, not when Google required it.
- Plan the last week with less in it. Seven features landed in two days, and their independent reviews and fixes ran right up to the presentation.

## How working with AI agents changed

- At first an agent built a feature and we read the result. By Sprint 4 every agent pull request also had an independent review by a second agent that had not seen the code being written.
- A test counted only once it had been seen to fail with the code it guards removed. Reviews broke the code on purpose, often dozens of ways, and listed which test caught each break.
- Agents worked from the acceptance criteria and the grading criteria first. We kept decisions about scope, design, merging and production for ourselves.
- We stopped trusting a passing run alone. One lock test passed with the lock removed, and one review found that drafting a breakdown again emptied part of the cast. Both were found by checking behaviour, not by reading the code.

## Team input

<!-- Each member's sentences from #57 go here, then the sections above are rewritten from them. -->
