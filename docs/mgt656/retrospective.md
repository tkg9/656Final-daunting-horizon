# Retrospective

## What went well

- **Every feature started as a written story.** Each had an issue with acceptance criteria before any code was written, and each pull request said which criteria it met. The criteria were also the brief we gave the coding agents.
- **Tests and CI kept `main` working.** Tests ran on every pull request, a failing run blocked the merge, and `main` stayed green from Sprint 2 to the end.
- **Staging and production were kept separate.** Merging deployed staging, and production changed only when we promoted it on purpose. That kept production steady during the A/B run.
- **One brand folder and one page guide kept new screens consistent** without a CSS framework.

## What we would do differently

- **Name a product owner from day one.** The person who proposed the project didn't write the stories, so nobody owned the overall vision. Stories were written one at a time by whoever picked up the work. Each was clear on its own, but no one decided how they added up to a product or which ones mattered most to a director or stage manager. That made it hard to see the full set of deliverables and their value. A product owner who writes and ranks the backlog, and accepts finished stories, would have given us a shared picture early.
- **Plan the last week with less in it.** Seven features landed in two days after Sprint 4. Their reviews and fixes ran right up to the deadline.
- **Get teammate reviews sooner.** Several pull requests waited past their review window and were merged with a note instead of an approval.
- **Check each sprint on staging with the grader accounts,** not only on a local copy.

## How working with AI agents changed

- **Our briefs got more specific.** At first an agent built a feature from a short request and we read what came back. Later briefs named the key decisions up front, such as where photos are stored and what "complete" means, and agents built far fewer wrong things.
- **A second agent reviewed the work.** By Sprint 4, every agent-written pull request also got a review from a separate agent that hadn't seen the code being written. Those reviews caught real bugs. In one, drafting a script breakdown a second time emptied part of the cast list.
- **We stopped trusting a passing test on its own.** A rehearsal lock test passed even with the lock removed. After that, a test counted only once we had seen it fail with the code it guards taken out.
- **We kept the decisions ourselves.** Agents wrote most of the code, while scope, design, merging and production stayed with the team. The missing product owner showed this clearly: agents build exactly what a story says, so a gap in the overall vision became a gap in the product.
