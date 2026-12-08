# My part: print the notes and scene links in dark text

**From:** tkg9
**Date:** 2026-12-07
**User story:** none (bug #74, found on US-7)

## Request

Fix #74. In a print preview of My part, the text of each director's note and the scene links under each character are in the site's light text colour and the brand yellow, on white paper, so they cannot be read. The print rules in `static/stagecraft/site.css` darken headings, paragraphs and tables one element at a time and miss list items and links.

Give list items and links dark text in the print rules, for every page. Change nothing outside the print rules.

## Done when

- The printed My part shows the note text and the scene links in dark text, and the marked lines still print heavier and underlined
- The printed cue sheet and program book are unchanged apart from text that was light and is now dark
- A test keeps the rule inside the print rules
- `python manage.py test` passes and `ruff check .` is clean

## Notes

One rule, no new colour outside the print rules. The review found the same defect on other pages: the actor beside each character on Cast, each member on Company, and the venue and dates on Info. The rule was widened to cover them. Forms, their labels and their buttons are not restyled for print. Helper text such as "Your lines are marked." stays the muted grey it is on every printed page; that is not part of this fix.
