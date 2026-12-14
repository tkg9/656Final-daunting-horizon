# Playbill design board (US-17, issue #70)

`2026-12-07/` is a snapshot of the playbill board: five 528 by 816 px frames (5.5 by
8.5 inches at 96 px per inch) of drawn markup with placeholder text, and the board's
`canvas.json` (page order and notes). The drawn markup and its inline values are the
spec; the PDF (`playbill/pdf.py`) uses each px value times 0.75 as points.

| Page | File | Canon | Superseded |
|---|---|---|---|
| 1 Cover | `Main.dc.html` | The content of the framed area: title, tagline, "Directed by" line and the dates label, in their styles. It is the cover's fallback when a production has no poster. | The cover as a whole: the PDF draws the standard playbill cover (a yellow masthead box with STAGECRAFT and the venue, then a framed art panel). The board's "presents", running time and intermission lines have no data and are left out. |
| 2 Director's note | `DirectorsNote.dc.html` | Everything | |
| 3 Cast and creative team | `CastList.dc.html` | Everything | |
| 4 Company | `Company.dc.html` | Everything | |
| 5 Company, awkward cases | `CompanyEdgeCases.dc.html` | Everything: a very long name, several characters, a 500 character bio, a one line bio, a missing photo (initials block), a missing bio, a continuation page with no heading, and the page number | |

The board loads its fonts from a web font service; the PDF embeds static cuts made from
the brand's own files (`visual-brand/fonts/pdf/`).

## Where the PDF departs from the drawn markup

1. Text is set without kerning, so a line can differ from the browser's by about a pixel.
2. `text-wrap: pretty` is matched only for its commonest case: a paragraph never ends
   on a line of one word. The browser also evens out other short last lines.
3. Each style is one static font cut at one optical size; where the board uses the same
   style at two sizes, the second size uses the first size's cut (names at 24 px use the
   19 px cut, the initials at 44 px use the 34 px heading cut).
4. The board does not draw a full page, so the content stops 16 px above the page
   number's line.
5. The last paragraph of the board's note is bold. A director types the note as plain
   text, so every paragraph is set in the regular weight.
6. The board does not draw a director with no photo or several directors. With no photo
   the note page uses the company page's initials block at the note photo's 104 px; with
   several directors their names stand together with no photo and no bio.
