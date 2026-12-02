# Design boards

Board snapshots the site is built from. The drawn markup and its values are the
spec; the board's prose only labels the specimen.

| Folder | Board | Canon |
|---|---|---|
| `2026-12-02-glow-tape/` | Direction A · Glow Tape (500×770 identity card) | Everything: palette, type, tape wordmark, tape labels, spike-mark panel, primary button |

Only `Main.dc.html` is kept (as `glow-tape.dc.html`); the export's React runtime is
not part of the design. To view it, use the original export folder.

## Where the values live

The brand kit is [`visual-brand/`](../../visual-brand/) (tokens, logo, icons, fonts). Page styles built on it are in `static/stagecraft/site.css`.

| Board element | Site class |
|---|---|
| Palette swatches and text greys | `visual-brand/tokens.css` |
| STAGECRAFT tape + `.stream` tag | `visual-brand/logo/stagecraft-wordmark.svg` (header at half size, home hero at 1.5×) |
| "HIT YOUR MARK." headline (800, `wdth` 75, 44px) | `h1` |
| Mono labels (`DIRECTION A`, `YOUR NEXT ENTRANCE`) | `h2`, `label`, `th`, nav |
| STANDBY tape label | `.tape` (variants `.spike`, `.go`, `.standby`), status messages |
| Pink corner brackets around "YOUR NEXT ENTRANCE" | `.spiked` |
| STANDING BY button (54px, radius 3, 800 condensed) | `button` |
| Cue line `ON OLIVIA'S LINE · DSL WING` | `small`, `.meta` |

## Deltas (departures from the board)

1. Fonts are self-hosted from `visual-brand/fonts/` (the board linked the font service).
2. The board draws no form fields. Inputs use the deck background with the swatch border colour (`#3A3A42`) and a tape-yellow focus ring.
3. Spike marks are drawn with background gradients instead of four `<span>`s, so any element can take `.spiked` without extra markup.
4. Buttons are 44px tall in forms (board: 54px full-width hero button) so they fit inline; text styling matches.
5. The wordmark is an outlined SVG built from the board's exact sizes, padding, rotations and tear points.
6. Print (cue sheet) switches to black on white; the deck colours are screen-only.
7. The board's demo copy ("Matte black deck…", "STAGE LEFT", the Twelfth Night line) is not used; pages keep their real copy.
8. Icons and the square app mark are new; the board has neither. They follow its stroke weight, square corners and tape colours.
