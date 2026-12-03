# StageCraft UI/UX design handoff

## Scope

This is a design prototype for US-10 in the **existing StageCraft product**, not a replacement service. The interactive preview uses fictional sample data, simulated authentication/AI results, and browser-local state. It does not contact StageCraft accounts, invite real people, upload scripts to StageCraft, or change GitHub or Render.

Public sources inspected:

- https://stagecraft.stream/
- https://github.com/tkg9/656Final-daunting-horizon
- https://github.com/tkg9/656Final-daunting-horizon/issues/23
- Repository templates, production models, forms, views and URL definitions, and README.

The `Current` preview preserves the signed-out home markup and styles from the public Django templates. Its links are stubbed so it cannot accidentally enter a live account.

## Where this design belongs

Adapt the approved preview into the existing Django templates and static assets. React is only the interactive design medium here; a React migration, new API, new authentication system, or new database is not required.

| Design surface | Existing integration target |
| --- | --- |
| Shared navigation, typography, feedback and responsive styles | `templates/base.html`, shared static CSS |
| Home | `templates/home.html` |
| Login | `templates/registration/login.html` |
| Production list / creation | `productions/templates/productions/list.html`, `create.html` |
| Production overview / company / scenes | `productions/templates/productions/detail.html` |
| Add company member | `productions/templates/productions/invite.html` |
| Script input / breakdown | `productions/templates/productions/script.html`, `breakdown.html` |
| Rehearsal creation / roster attendance | `productions/templates/productions/rehearsals.html`, `attendance.html` |
| Cue sheets / cue editor | `productions/templates/productions/cue_sheet.html`, `cue_form.html` |

Keep existing named Django routes, form field names, server errors, `{% csrf_token %}`, session handling and logout POSTs. Keep the login `next` value and the conditional `google_login_enabled` behavior; do not show an available Google flow when it is disabled on the server.

## Permission contract

UI visibility communicates permissions; existing server checks remain the authority.

| Action | Director | Stage manager | Actor | Crew |
| --- | --- | --- | --- | --- |
| View own production, company, scenes, breakdown, cue sheet | Yes | Yes | Yes | Yes |
| Add existing account to company | Yes | No | No | No |
| Input/replace script | Yes | Yes | No | No |
| Create rehearsal and actor roster | Yes | Yes | No | No |
| View rehearsal attendance | Yes | Yes | No | No |
| Record/correct attendance | No | Yes | No | No |
| Create/edit/delete cues | No | Yes | No | No |

- Production access is membership-scoped. Preserve the non-member 404 behavior.
- A new production's creator becomes its director.
- Company invitations add exactly one existing active account immediately. They do not send email or create an account. Case-insensitive email lookup rejects unknown, inactive or ambiguous accounts. An existing member keeps their role.
- Only actors in the current production can be selected for its rehearsal roster. Existing date/time inputs are explicitly UTC.
- Attendance has three distinct values: Not recorded, Present, Absent. Missing records must not become absences. Preserve recorder and timestamp.
- Cues reference stored `ScriptLine` records, not transient array indices or display text. Preserve scene/line identifiers, including numbering of blank lines and headings.
- Scripts with cues cannot be replaced. Do not silently delete cues, regenerate their line identifiers, or shift references.
- All company members can view the breakdown. Prototype results must be replaced by the existing breakdown behavior, not a new AI vendor.

## State and accessibility checklist for adaptation

- Clearly associated labels, visible keyboard focus, semantic buttons and headings.
- Inline errors linked to their fields, an announced error summary, and announced successful saves.
- Dialog focus management, Escape-to-close, keyboard-accessible navigation.
- Mobile reflow without hiding essential actions; scrollable dense cue data when necessary.
- Empty list, no matching search, no scenes, no cues and unrecorded attendance states.
- Explicit permission explanations for read-only director attendance and cue sheets.
- Print cue sheet hides navigation/actions, repeats table headers, keeps reference and instruction together, and remains legible without background colors.
- Replace browser-local sample state with existing Django context/form handling. Never carry the sample role selector into production permission controls.

## Needed next step

Review the interactive design, then work in an authorized checkout of **tkg9/656Final-daunting-horizon** on a feature branch. Adapt the approved design into the templates/static assets above and open a pull request referencing the issue. The repository README requires a branch, pull request, teammate review and merge rather than direct pushes to main.

Before merge, run the repository's existing Django tests and verify each role in staging, especially direct unauthorized POSTs, invitation edge cases, attendance corrections, CSRF, login redirects, stable cue references, script replacement protection and print output.

After approval and merge, use the team's existing Render release process. Confirm its connected branch and automatic/manual release settings first; this prototype has neither inspected nor changed those settings. No separate deployment is needed for this design preview.
