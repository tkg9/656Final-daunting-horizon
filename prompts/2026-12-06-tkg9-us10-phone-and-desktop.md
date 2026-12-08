# Check every page on a phone and a desktop and fix what fails

**From:** tkg9
**Date:** 2026-12-06
**User story:** US-10 (#23)

## Request

Measure each existing page at 390 px and 1280 px wide against the criteria on #23
(no sideways page scroll, readable text, 44 px controls on a phone, a section nav
that works with ten sections, wide content scrolling in its own box, usable forms).
Fix what fails using the brand tokens. Save a phone screenshot of each page and
three desktop screenshots as evidence.

## Done when

- `scripts/check_layout.py` passes on a local server for every page in the list
- The screenshots are in `docs/mgt656/sprints/img/`
- The brand rule tests and the full suite pass

## Notes

A check and fixes, not a redesign. No new dependencies in requirements.txt; the
layout script runs through `uv run --with playwright`.
