# Static font cuts for the playbill PDF

Generated files: do not edit them by hand. A PDF needs static TrueType fonts, so
`scripts/make_playbill_fonts.py` makes these from the brand's full source fonts in
`visual-brand/tools/source-fonts/`. The web fonts in `visual-brand/fonts/` are cut down to
Western European letters; these keep every letter the sources have, so names with other
Latin accents print as typed.

| File | From | Setting | Playbill use |
|---|---|---|---|
| `BricolageGrotesque-Display.ttf` | `BricolageGrotesque[opsz,wdth,wght].ttf` | weight 800, width 75, optical size 84 | Cover title |
| `BricolageGrotesque-Heading.ttf` | same | 800, 75, 34 | Section titles on tape, initials |
| `BricolageGrotesque-Name.ttf` | same | 700, 85, 19 | Names in the company and on the note |
| `BricolageGrotesque-Cast.ttf` | same | 600, 100, 14 | Names on the cast and team list |
| `BricolageGrotesque-Lead.ttf` | same | 500, 100, 18 | Cover tagline |
| `BricolageGrotesque-Text.ttf` | same | 400, 100, 12 | Bios and the director's note |
| `BricolageGrotesque-Signature.ttf` | same | 600, 100, 15, slanted by a quarter of the height | Signature under the note (the brand has no italic; this is the slant a browser draws) |
| `DMMono-Regular.ttf`, `DMMono-Medium.ttf` | `DMMono-Regular.ttf`, `DMMono-Medium.ttf` | copied, unchanged | Labels, running head, page numbers |

Both fonts are under the SIL Open Font License 1.1 (`../OFL-Bricolage.txt`,
`../OFL-DMMono.txt`); neither declares a Reserved Font Name. The modified Bricolage cuts
are named "Bricolage Grotesque Playbill".

To remake them, from the repository root:

```sh
uv run --no-project --with fonttools python scripts/make_playbill_fonts.py
```
