# Program photo upload: accept phone JPEGs and show why a photo was refused

**From:** tkg9
**Date:** 2026-12-07
**User story:** none (bug #69)

## Request

Fix #69. A member chooses a phone photo for their program entry, crops it and uploads it, and nothing changes. The server refuses JPEGs that carry a second embedded picture (Pillow format `MPO`), and the refusal is rendered above the checklist, where the `#program-entry` anchor scrolls past it.

Treat `MPO` exactly as JPEG (same pixel limit, reduced-size decode, EXIF rotation, main picture only). Show every program entry message inside the Program entry item, directly above the photo form, as an alert for a refusal and a status for success, and keep the item open while it has a message. Make every refusal for an unusable or unreadable file end with "Export it as a JPEG or PNG and try again." In the browser, refuse a file whose type is not in the input's `accept` list, or that cannot be previewed, as soon as it is chosen. Say which part of the entry is still needed, on the page and in the bio autosave response. Apply the shared reader change to the poster upload and check its refusal is in view.

## Done when

- Criteria 1, 2, 3, 5 and 6 on #69 each have a passing test; criterion 4 has written hand steps in the pull request
- `python manage.py test` passes
- `makemigrations --check --dry-run` reports no changes
- `ruff check --select E4,E7,E9,F` is clean on the changed files

## Notes

No HEIC support and no new dependency. No migration. `is_complete` stays as it is; the new model property sits next to it. Criterion 8 (a phone photo on staging) is checked after the merge, as part of #55.
