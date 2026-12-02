"""Build the StageCraft visual-brand assets from the Glow Tape board values.

Inputs: tools/source-fonts/*.ttf (OFL, from github.com/google/fonts).
Outputs (overwrites): fonts/*.woff2, logo/*.svg, tokens.css, tokens.json.
PNG icons are rendered separately by tools/render_pngs.sh.
Needs fonttools and brotli (dev only, not in requirements.txt):
    pip install fonttools brotli
Run from the repo root: python visual-brand/tools/build_brand.py
"""
import json
from pathlib import Path

from fontTools import subset
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

BRAND = Path(__file__).resolve().parent.parent
SRC = BRAND / "tools" / "source-fonts"
BRICOLAGE = SRC / "BricolageGrotesque[opsz,wdth,wght].ttf"
DM_MONO_MEDIUM = SRC / "DMMono-Medium.ttf"

COLORS = {
    "deck": ("#0E0E10", "Matte black stage deck. Page background."),
    "ink": ("#F4F2EC", "Primary text on the deck."),
    "tape": ("#FFD60A", "Glow tape yellow. Wordmark, primary buttons, labels, links."),
    "spike": ("#FF3D8B", "Spike-mark pink. .stream tag, corner brackets, secondary labels."),
    "standby": ("#FF5A3C", "Standby. Warnings, errors, destructive actions."),
    "go": ("#3DDC84", "Go. Success, present, confirmed."),
    "cue": ("#22D3EE", "Cue cyan. Line references and metadata."),
    "muted": ("#A3A1A8", "Mono labels and secondary text."),
    "soft": ("#C9C7CE", "Body copy on the deck."),
    "line": ("#3A3A42", "Hairlines, borders, input outlines."),
}
TAPE_CLIP = "polygon(0 6%, 6px 0, 100% 0, calc(100% - 7px) 20%, 100% 42%, calc(100% - 5px) 63%, 100% 82%, calc(100% - 8px) 100%, 5px 100%, 0 78%, 7px 58%, 0 36%, 6px 18%)"
TAG_CLIP = "polygon(0 0, 100% 8%, calc(100% - 4px) 34%, 100% 60%, calc(100% - 5px) 100%, 4px 100%, 0 70%, 5px 44%, 0 22%)"
LABEL_CLIP = "polygon(0 0, 100% 0, calc(100% - 4px) 30%, 100% 62%, calc(100% - 5px) 100%, 0 100%)"


def build_fonts():
    latin = "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215"
    jobs = [
        (BRICOLAGE, "BricolageGrotesque-Variable.woff2"),
        (SRC / "DMMono-Regular.ttf", "DMMono-Regular.woff2"),
        (DM_MONO_MEDIUM, "DMMono-Medium.woff2"),
    ]
    for src, name in jobs:
        opts = subset.Options()
        opts.flavor = "woff2"
        opts.layout_features = ["*"]
        opts.name_IDs = ["*"]
        font = TTFont(src)
        sub = subset.Subsetter(opts)
        sub.populate(unicodes=subset.parse_unicodes(latin))
        sub.subset(font)
        font.flavor = "woff2"
        font.save(BRAND / "fonts" / name)


def text_path(font, text, size, x, baseline):
    """Outline `text` as one SVG path at font-size `size`, starting at (x, baseline)."""
    upm = font["head"].unitsPerEm
    scale = size / upm
    glyphs = font.getGlyphSet()
    cmap = font.getBestCmap()
    hmtx = font["hmtx"]
    pen = SVGPathPen(glyphs)
    cursor = x
    for ch in text:
        name = cmap[ord(ch)]
        tpen = TransformPen(pen, (scale, 0, 0, -scale, cursor, baseline))
        glyphs[name].draw(tpen)
        cursor += hmtx[name][0] * scale
    return pen.getCommands(), cursor - x


def polygon(points):
    return " ".join(f"{px:.1f},{py:.1f}" for px, py in points)


def tape_points(w, h):
    # The board's wordmark clip-path, resolved for a w x h box.
    return [(0, .06 * h), (6, 0), (w, 0), (w - 7, .20 * h), (w, .42 * h), (w - 5, .63 * h), (w, .82 * h),
            (w - 8, h), (5, h), (0, .78 * h), (7, .58 * h), (0, .36 * h), (6, .18 * h)]


def tag_points(w, h):
    return [(0, 0), (w, .08 * h), (w - 4, .34 * h), (w, .60 * h), (w - 5, h), (4, h), (0, .70 * h), (5, .44 * h), (0, .22 * h)]


def line_box_baseline(font, size):
    # Baseline inside a line-height: 1 box, as the browser places it.
    hhea = font["hhea"]
    upm = font["head"].unitsPerEm
    asc, desc = hhea.ascent / upm * size, -hhea.descent / upm * size
    return (size - (asc + desc)) / 2 + asc


def build_logo():
    display = instantiateVariableFont(TTFont(BRICOLAGE), {"wght": 800, "wdth": 75, "opsz": 96})
    mono = TTFont(DM_MONO_MEDIUM)
    deck, tape, spike = COLORS["deck"][0], COLORS["tape"][0], COLORS["spike"][0]

    # Board: 72px wordmark, padding 9 30 12 26, rotate(-3deg).
    size = 72
    word_d, word_w = text_path(display, "STAGECRAFT", size, 26, 9 + line_box_baseline(display, size))
    tape_w, tape_h = 26 + word_w + 30, 9 + size + 12
    # Board: 20px .stream tag, padding 6 15 7 13, rotate(2deg), margin-top -5, margin-right 22.
    tsize = 20
    tag_d, tag_text_w = text_path(mono, ".stream", tsize, 13, 6 + line_box_baseline(mono, tsize))
    tag_w, tag_h = 13 + tag_text_w + 15, 6 + tsize + 7
    tag_x, tag_y = tape_w - 22 - tag_w, tape_h - 5

    pad = 14
    width, height = tape_w + 2 * pad, tag_y + tag_h + 2 * pad
    tape_c = (tape_w / 2, tape_h / 2)
    tag_c = (tag_x + tag_w / 2, tag_y + tag_h / 2)

    def wordmark(tag=True, title="StageCraft"):
        parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" role="img" aria-label="{title}">',
            f"<title>{title}</title>",
            f'<g transform="translate({pad} {pad})">',
            f'<g transform="rotate(-3 {tape_c[0]:.1f} {tape_c[1]:.1f})"><polygon fill="{tape}" points="{polygon(tape_points(tape_w, tape_h))}"/><path fill="{deck}" d="{word_d}"/></g>',
        ]
        if tag:
            parts.append(f'<g transform="translate({tag_x:.1f} {tag_y:.1f}) rotate(2 {tag_w / 2:.1f} {tag_h / 2:.1f})"><polygon fill="{spike}" points="{polygon(tag_points(tag_w, tag_h))}"/><path fill="{deck}" d="{tag_d}"/></g>')
        parts.append("</g></svg>\n")
        return "".join(parts)

    (BRAND / "logo" / "stagecraft-wordmark.svg").write_text(wordmark(True, "StageCraft.stream"))
    (BRAND / "logo" / "stagecraft-wordmark-no-tag.svg").write_text(wordmark(False))

    # App mark: "SC" on tape over the deck, for favicons and app icons.
    msize = 400
    m_d, m_w = text_path(display, "SC", msize, 0, 0)
    mt_w, mt_h = m_w + 60, msize * 0.88
    base = (mt_h - msize) / 2 + line_box_baseline(display, msize)
    m_d, _ = text_path(display, "SC", msize, 30, base)
    ox, oy = (512 - mt_w) / 2, (512 - mt_h - 30) / 2
    mark = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" role="img" aria-label="StageCraft">'
        f"<title>StageCraft</title>"
        f'<rect width="512" height="512" rx="96" fill="{deck}"/>'
        f'<g transform="translate({ox:.1f} {oy:.1f}) rotate(-3 {mt_w / 2:.1f} {mt_h / 2:.1f})">'
        f'<polygon fill="{tape}" points="{polygon(tape_points(mt_w, mt_h))}"/><path fill="{deck}" d="{m_d}"/></g>'
        f'<rect x="{ox + mt_w - 150:.1f}" y="{oy + mt_h + 6:.1f}" width="130" height="24" fill="{spike}" transform="rotate(2 {ox + mt_w - 85:.1f} {oy + mt_h + 18:.1f})"/>'
        f"</svg>\n"
    )
    (BRAND / "logo" / "stagecraft-mark.svg").write_text(mark)


def build_tokens():
    tokens = {
        "name": "StageCraft Glow Tape",
        "source": "docs/design/2026-12-02-glow-tape/glow-tape.dc.html",
        "color": {k: {"value": v, "use": use} for k, (v, use) in COLORS.items()},
        "font": {
            "display": {"family": "Bricolage Grotesque", "file": "fonts/BricolageGrotesque-Variable.woff2", "axes": "wght 200-800, wdth 75-100, opsz 12-96", "headline": "weight 800, wdth 75, uppercase"},
            "mono": {"family": "DM Mono", "files": ["fonts/DMMono-Regular.woff2", "fonts/DMMono-Medium.woff2"], "label": "12-13px, letter-spacing 0.12em, uppercase"},
        },
        "type": {
            "hero": "800 70px/0.9 display, wdth 75",
            "h1": "800 44px/0.95 display, wdth 75",
            "lead": "500 18px/1.25 display",
            "body": "400 17px/1.35 display",
            "label": "400 12px mono, 0.12em, uppercase",
            "meta": "400 12px mono, 0.08em, cue colour",
        },
        "shape": {"radius": "3px", "tape-rotation": "-3deg", "tag-rotation": "2deg", "label-rotation": "-2deg", "spike-mark": "28px arms, 6px thick, spike colour", "button-height": "54px hero, 44px inline"},
        "clip-path": {"tape": TAPE_CLIP, "tag": TAG_CLIP, "label": LABEL_CLIP},
    }
    (BRAND / "tokens.json").write_text(json.dumps(tokens, indent=2) + "\n")

    lines = [
        "/* StageCraft Glow Tape tokens. Generated by visual-brand/tools/build_brand.py; edit there. */",
        "@font-face { font-family: 'Bricolage Grotesque'; src: url('fonts/BricolageGrotesque-Variable.woff2') format('woff2'); font-weight: 200 800; font-stretch: 75% 100%; font-display: swap; }",
        "@font-face { font-family: 'DM Mono'; src: url('fonts/DMMono-Regular.woff2') format('woff2'); font-weight: 400; font-display: swap; }",
        "@font-face { font-family: 'DM Mono'; src: url('fonts/DMMono-Medium.woff2') format('woff2'); font-weight: 500; font-display: swap; }",
        ":root {",
    ]
    lines += [f"  --{k}: {v};" for k, (v, _) in COLORS.items()]
    lines += [
        "  --display: 'Bricolage Grotesque', 'Arial Narrow', Arial, sans-serif;",
        "  --mono: 'DM Mono', ui-monospace, Menlo, monospace;",
        "  --radius: 3px;",
        f"  --clip-tape: {TAPE_CLIP};",
        f"  --clip-tag: {TAG_CLIP};",
        f"  --clip-label: {LABEL_CLIP};",
        "}",
        "",
    ]
    (BRAND / "tokens.css").write_text("\n".join(lines))


if __name__ == "__main__":
    build_fonts()
    build_logo()
    build_tokens()
    print("built fonts, logo, tokens in", BRAND)
