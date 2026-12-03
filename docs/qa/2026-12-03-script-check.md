# Script workflow QA — 3 December 2026

Baseline: `main` at `4a91a5e`. The sample play is in
[`tests/fixtures/qa-play.txt`](../../tests/fixtures/qa-play.txt), with two scenes,
accented character names, a prop, costume, set direction and sound/lighting cues.

## Confirmed failures and fixes

- BOM-marked UTF-16 text became garbled; encrypted/unsupported/corrupted Word
  entries escaped validation; PDFs over 400 pages silently lost their ending.
  [Issue #39](https://github.com/tkg9/656Final-daunting-horizon/issues/39),
  [fix PR #40](https://github.com/tkg9/656Final-daunting-horizon/pull/40).
- Carriage-return-only pasted scripts became one scene; fallback breakdowns
  missed JOSÉ and O’NEILL. The missing character also reproduced over HTTP.
  [Issue #41](https://github.com/tkg9/656Final-daunting-horizon/issues/41),
  [fix PR #42](https://github.com/tkg9/656Final-daunting-horizon/pull/42).
- Both production and staging redirected logged-out `/productions/` visits to
  `/accounts/login/`, which returned 404. The existing
  [PR #38](https://github.com/tkg9/656Final-daunting-horizon/pull/38) already fixes
  this by pointing Django to the actual login route; no duplicate fix was opened.

Each new fix PR passes its complete 218-test Django suite. The combined
verification copy also passes all 232 tests. The import cases use
small synthetic documents; malformed uploads were not sent to hosted sites.

## Hosted checks

Read-only HTTP checks ran against `https://stagecraft.stream` and
`https://daunting-horizon-staging.onrender.com`. On each host, home, login,
password-reset form, brand CSS, site CSS and cue-sheet JavaScript returned 200.
The protected-page-to-login check failed with 404 on both hosts.

After the initial read-only run, the user explicitly approved creating one staging
QA production and temporarily giving the grader actor stage-manager access within
it. The full staging workflow then passed **28 of 29 checks**. The only failure was
the protected-page sign-in redirect already covered by PR #38; no new defects were
found in the tested workflow.

[Open the retained staging QA production](https://daunting-horizon-staging.onrender.com/productions/3/).
It contains only the sample play, a QA rehearsal/attendance record and a QA sound
cue. The test account's membership was restored to Actor and verified in the
company form after the run. Other productions and production-site data were not
changed. [Saved staging assertions](staging-2026-12-03.json) contain no passwords,
cookies or response bodies.

Staging used the model-generated breakdown, which recognized the sample's
accented/apostrophe names. This does not invalidate the locally reproduced fallback
parser defects: those occur when the script-rules path is used. Google OAuth/Drive
consent, actual browser printing and visual rendering remain outside this HTTP run.

## Local workflow

A disposable SQLite database and localhost server exercised the actual HTTP
forms, cookies, CSRF validation and redirects. All 29 checks passed with the
proposed import/parser fixes and PR #38 combined in a temporary verification
copy. No changes were merged to main or deployed by this test run.

Coverage: sign-in, new QA production, text-file import for review, saving the
sample script, two scene headings, character breakdown, adding a local actor,
rehearsal creation, actor read access, denied actor script/attendance edits,
stage-manager attendance recording visible to the director, line-linked cue
creation, script replacement blocked by existing cues, and denied actor cue
editing. Local QA productions were retained in the disposable database.

Google OAuth/Drive consent, model-generated breakdown quality, actual browser
printing, image cropping and mobile/browser rendering were not tested by this
HTTP script. Existing US-3/4/5/7 work was not refiled as new defects.

## Repeat the checks

The standard-library script writes a JSON report and exits nonzero when a check
fails. It does not record passwords, cookies or response bodies. Hosted runs are
read-only; write mode refuses every hostname except localhost/127.0.0.1.

```sh
python scripts/site_smoke.py https://stagecraft.stream --report /tmp/production-qa.json
python scripts/site_smoke.py https://daunting-horizon-staging.onrender.com --report /tmp/staging-qa.json
```

For full workflow checks, start the application with a disposable local database,
run migrations and seed its test accounts. Set `SITE_TEST_USERNAME`,
`SITE_TEST_PASSWORD`, `SITE_TEST_ACTOR_USERNAME` and `SITE_TEST_ACTOR_PASSWORD` to
the local accounts, then run:

```sh
python scripts/site_smoke.py http://127.0.0.1:8020 --write-local --report /tmp/local-qa.json
```

Write mode creates a new timestamped QA production on each run, uses only its
memberships, and restores its test actor's role after the stage-manager checks.
Use a disposable database, never a local connection pointed at shared data.
