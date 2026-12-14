"""The cover's masthead word, drawn from the outlines in visual-brand/playbill/masthead.svg."""
import re
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

from django.conf import settings
from reportlab.pdfgen.canvas import FILL_NON_ZERO

FILE = Path(settings.BASE_DIR) / "visual-brand" / "playbill" / "masthead.svg"
PATH = "{http://www.w3.org/2000/svg}path"
NUMBERS = {"M": 2, "L": 2, "Q": 4, "Z": 0}


@dataclass(frozen=True)
class Wordmark:
    """A word as outlines in points, y measured down from the top of its box. The stroke gives the letters their weight."""

    word: str
    width: float
    height: float
    stroke: float
    miter_limit: float
    commands: tuple

    def draw(self, canvas, left, bottom, color):
        """Draw the word in one colour with the bottom left of its box at (left, bottom)."""
        path, at = canvas.beginPath(), (0, 0)
        for letter, n in self.commands:
            if letter == "M":
                path.moveTo(*n)
            elif letter == "L":
                path.lineTo(*n)
            elif letter == "Q":
                # A PDF curve has two control points; these two draw the same quadratic curve.
                (cx, cy, x, y), (x0, y0) = n, at
                path.curveTo(x0 + (cx - x0) * 2 / 3, y0 + (cy - y0) * 2 / 3, x + (cx - x) * 2 / 3, y + (cy - y) * 2 / 3, x, y)
            else:
                path.close()
            at = n[-2:] or at
        canvas.saveState()
        canvas.translate(left, bottom + self.height)
        canvas.scale(1, -1)
        canvas.setFillColor(color)
        canvas.setStrokeColor(color)
        canvas.setLineWidth(self.stroke)
        canvas.setLineJoin(0)
        canvas.setMiterLimit(self.miter_limit)
        canvas.drawPath(path, stroke=1, fill=1, fillMode=FILL_NON_ZERO)
        canvas.restoreState()


def load(file=FILE):
    """Read the wordmark scripts/make_playbill_masthead.py wrote: one path of M, L, Q and Z commands."""
    svg = ElementTree.parse(file).getroot()
    path = svg.find(PATH)
    _, _, width, height = (float(value) for value in svg.get("viewBox").split())
    commands = tuple(
        (letter, tuple(float(value) for value in numbers.split()))
        for letter, numbers in re.findall(r"([A-Za-z])([^A-Za-z]*)", path.get("d"))
    )
    if any(len(numbers) != NUMBERS.get(letter) for letter, numbers in commands):
        raise ValueError(f"{file} holds path data other than M, L, Q and Z commands")
    return Wordmark(svg.get("aria-label"), width, height, float(path.get("stroke-width")), float(path.get("stroke-miterlimit")), commands)


WORDMARK = load()
