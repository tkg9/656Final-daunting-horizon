"""Draw the playbill cover's masthead word as outlines, from a copy of the typeface Argentina.

Purpose: the cover's masthead is a fixed wordmark, so the PDF draws its outlines and needs no
font file. This sets the word letter by letter at the width, weight and positions below and
writes the outlines as one SVG path. The extra weight is a stroke on the path, not new outlines.
Inputs: the path of "Argentina free promo.ttf" (by Carlos Matteoli, Qbotype). Its licence allows
personal use only and the file must not be added to this repository.
Outputs (overwrites): visual-brand/playbill/masthead.svg.
Needs fonttools for this script only (not in requirements.txt). Run from the repo root:
    uv run --no-project --with fonttools python scripts/make_playbill_masthead.py "/path/to/Argentina free promo.ttf"
"""
import sys
from pathlib import Path

from fontTools.pens.basePen import BasePen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont

OUT = Path(__file__).resolve().parent.parent / "visual-brand" / "playbill" / "masthead.svg"

WORD = "PLAYBILL"
# All lengths are in points on the 396 by 612 point cover.
LETTER_HEIGHT = 36.6
WIDTH = 1.043
# Each edge of each letter is moved out by this share of the letter height.
EDGE = 0.0167
# Where each letter's left edge sits, so the gaps between letters look even.
LETTER_LEFT = [0.0, 40.56, 73.56, 113.28, 153.96, 197.64, 223.32, 260.16]


class PathPen(BasePen):
    """Collects a glyph as SVG path commands (M, L, Q, Z), each point mapped by place()."""

    def __init__(self, glyphs, place):
        super().__init__(glyphs)
        self.place, self.commands = place, []

    def add(self, letter, *points):
        numbers = " ".join(f"{value:.2f}" for point in points for value in self.place(*point))
        self.commands.append(f"{letter}{numbers}")

    def _moveTo(self, point):
        self.add("M", point)

    def _lineTo(self, point):
        self.add("L", point)

    def _qCurveToOne(self, control, point):
        self.add("Q", control, point)

    def _closePath(self):
        self.commands.append("Z")


def bounds(glyphs, name):
    pen = BoundsPen(glyphs)
    glyphs[name].draw(pen)
    return pen.bounds


def main(font_path):
    font = TTFont(font_path)
    glyphs, names = font.getGlyphSet(), font.getBestCmap()
    edge = EDGE * LETTER_HEIGHT
    _, flat_bottom, _, flat_top = bounds(glyphs, names[ord("I")])
    scale = (LETTER_HEIGHT - 2 * edge) / (flat_top - flat_bottom)
    commands, right = [], 0
    for letter, left in zip(WORD, LETTER_LEFT):
        name = names[ord(letter)]
        ink_left, _, ink_right, _ = bounds(glyphs, name)

        def place(x, y, left=left, ink_left=ink_left):
            return left + edge + (x - ink_left) * scale * WIDTH, LETTER_HEIGHT - edge - (y - flat_bottom) * scale

        pen = PathPen(glyphs, place)
        glyphs[name].draw(pen)
        commands += pen.commands
        right = left + (ink_right - ink_left) * scale * WIDTH + 2 * edge
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {right:.2f} {LETTER_HEIGHT}" overflow="visible" role="img" aria-label="{WORD}">'
        f"<title>{WORD}</title>"
        f'<path fill="currentColor" stroke="currentColor" stroke-width="{2 * edge:.3f}" stroke-linejoin="miter" stroke-miterlimit="4" '
        f'd="{"".join(commands)}"/></svg>\n'
    )
    print(f"{OUT}: {WORD}, {right:.2f} by {LETTER_HEIGHT} points, {len(commands)} path commands")


if __name__ == "__main__":
    main(sys.argv[1])
