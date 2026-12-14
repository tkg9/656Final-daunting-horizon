# StageCraft visual brand

The base identity for StageCraft: logo, icons, fonts, colours and type. Build new
screens from these files rather than from copies of them.

Direction: **Glow Tape**. A matte black stage deck, fluorescent tape and a label on
everything. Loud and hands-on. The source board is
[`docs/design/2026-12-02-glow-tape/`](../docs/design/2026-12-02-glow-tape/).

Open [`index.html`](index.html) in a browser for a sheet of every asset.

## What's here

| Path | Contents |
|---|---|
| `tokens.css` | `@font-face` rules and CSS custom properties (colours, font stacks, radius, tape clip-paths). Load before any other stylesheet. |
| `tokens.json` | The same values as data, with a note on what each colour is for. |
| `logo/stagecraft-wordmark.svg` | Primary logo: STAGECRAFT on yellow tape with the pink `.stream` tag. Text is outlined, so no font is needed. |
| `logo/stagecraft-wordmark-no-tag.svg` | Logo without the `.stream` tag. |
| `logo/stagecraft-mark.svg` | Square app mark (SC on tape) for favicons and app icons. |
| `logo/favicon-32.png`, `logo/apple-touch-icon.png`, `logo/icon-512.png` | PNG renders of the mark. |
| `icons/*.svg` | 21 line icons, 24px grid, 2px stroke, square caps, `currentColor`. |
| `fonts/` | Bricolage Grotesque (variable) and DM Mono, subset to Latin, WOFF2, with their OFL licences. |
| `playbill/masthead.svg` | The word PLAYBILL for the playbill PDF's cover, as outlines. Made by `scripts/make_playbill_masthead.py`; do not edit it by hand. |
| `tools/` | Scripts that regenerate fonts, logo, tokens and PNGs, plus the source font files. |

## Colour

| Token | Hex | Use |
|---|---|---|
| `--deck` | `#0E0E10` | Page background |
| `--ink` | `#F4F2EC` | Primary text |
| `--tape` | `#FFD60A` | Wordmark, primary buttons, labels, links |
| `--spike` | `#FF3D8B` | `.stream` tag, spike-mark corners, secondary labels |
| `--standby` | `#FF5A3C` | Warnings, errors, destructive actions |
| `--go` | `#3DDC84` | Success, present, confirmed |
| `--cue` | `#22D3EE` | Line references and metadata |
| `--muted` | `#A3A1A8` | Mono labels, secondary text |
| `--soft` | `#C9C7CE` | Body copy |
| `--line` | `#3A3A42` | Hairlines, borders, inputs |

Text on tape, spike, standby and go is always `--deck`, never white.

## Type

- **Bricolage Grotesque** for everything readable. Headlines: weight 800, width 75
  (`font-variation-settings: 'wdth' 75`), uppercase, line-height about 0.9.
- **DM Mono** for labels, navigation and metadata: 12–13px, `letter-spacing: 0.12em`,
  uppercase.

| Role | Setting |
|---|---|
| Hero | 800, 70px / 0.9, width 75 |
| Page title | 800, 44px / 0.95, width 75 |
| Lead | 500, 18px / 1.25 |
| Body | 400, 17px / 1.35 |
| Label | DM Mono 400, 12px, 0.12em, uppercase, `--muted` |
| Meta | DM Mono 400, 12px, 0.08em, uppercase, `--cue` |

## Signature elements

- **Tape**: a yellow strip with torn ends (`clip-path: var(--clip-tape)`), rotated -3°.
- **Tag / label**: smaller tape pieces (`--clip-tag`, `--clip-label`) rotated ±2°, mono text.
- **Spike marks**: pink corner brackets (28px arms, 6px thick) around one featured block.
- **Buttons**: tape yellow, 3px radius, 800 condensed uppercase.

Use one spike-marked block per screen, and keep tilted tape to labels and the logo.
Body text and form fields are never rotated.

## Icons

In Django templates use `{% icon "cue" %}`. It renders a CSS mask that takes the
text colour; adding an SVG to `icons/` is all a new icon needs. Icons sit beside a
text label and are hidden from screen readers. Elsewhere:

```css
.icon { width: 1.15em; height: 1.15em; background: currentColor;
        mask: url(/static/brand/icons/cue.svg) center / contain no-repeat; }
```

Drawing rules for new icons are in [docs/building-pages.md](../docs/building-pages.md).

## Building with it

Page recipes, template tags and the rules tests enforce:
[docs/building-pages.md](../docs/building-pages.md). Other front ends can link
`https://stagecraft.stream/static/brand/tokens.css` directly (served with CORS).

## How the site uses this folder

Django serves this folder at `/static/brand/` (`STATICFILES_DIRS` in
`config/settings.py`). `templates/base.html` loads `brand/tokens.css`, the favicon and
the wordmark from here; `static/stagecraft/site.css` holds the page styles built on
the tokens. Change a brand value here, not in the site stylesheet.

## Regenerating

Edit values in `tools/build_brand.py`, then from the repo root:

```sh
pip install fonttools brotli        # dev only
python visual-brand/tools/build_brand.py
visual-brand/tools/render_pngs.sh   # macOS: needs Chrome and sips
```

## Licences

Bricolage Grotesque and DM Mono are under the SIL Open Font License 1.1
(`fonts/OFL-*.txt`); both come from github.com/google/fonts.

`playbill/masthead.svg` is drawn from the typeface Argentina by Carlos Matteoli
(Qbotype), in its free version. That licence allows personal use and no commercial
use; StageCraft is a student project for a class and uses it on that basis. The font
file is not in this repository and must not be added. Anyone using this code
commercially needs the designer's paid licence or another masthead.
