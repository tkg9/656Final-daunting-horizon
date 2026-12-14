"""Lay out the playbill PDF from plain data.

Input: a Playbill holding text already read from the database and the app's own JPEG bytes.
Output: PDF bytes on 5.5 by 8.5 inch pages: the standard cover, the director's note, the
cast and team, and the company, each left out when it has nothing to show.
Sizes are the design board's px values (docs/design/playbill/) times 0.75.
Example: build(Playbill(title="Lorem Ipsum", company=(Person("Firstname Lastname", "Crew"),)))
"""
import hashlib
import io
import re
import threading
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from xml.sax.saxutils import escape

from django.conf import settings
from PIL import Image
from reportlab import rl_config
from reportlab.lib.colors import HexColor
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import BaseDocTemplate, CondPageBreak, Flowable, Frame, Indenter, NextPageTemplate, PageBreak, PageTemplate, Paragraph

from .masthead import WORDMARK

# Nothing in a playbill is fetched from an address, and JPEGs are embedded as binary, not ASCII text.
rl_config.trustedHosts = None
rl_config.trustedSchemes = []
rl_config.useA85 = 0

MASTHEAD = WORDMARK.word
# How the poster sits in the cover's art panel: "fit" shows all of it on the dark panel,
# "fill" covers the panel and crops evenly at the edges it overflows.
POSTER_FIT = "fit"

BRAND = Path(settings.BASE_DIR) / "visual-brand"
FONT_FILES = [
    "BricolageGrotesque-Display", "BricolageGrotesque-Heading", "BricolageGrotesque-Name",
    "BricolageGrotesque-Cast", "BricolageGrotesque-Lead", "BricolageGrotesque-Text",
    "BricolageGrotesque-Signature", "DMMono-Regular", "DMMono-Medium",
]
DISPLAY, HEADING, NAME, CAST, LEAD, TEXT, SIGNATURE, MONO, MONO_MEDIUM = FONT_FILES


def px(value):
    return value * 0.75


PAGE_W, PAGE_H = px(528), px(816)
INNER_X, INNER_W = px(40), px(448)
CONTENT_BOTTOM = px(30 + 16 + 16)


def _tokens():
    css = (BRAND / "tokens.css").read_text()
    return {name: HexColor(value) for name, value in re.findall(r"--([a-z]+):\s*(#[0-9A-Fa-f]{6})\s*;", css)}


COLOR = _tokens()


def _register_fonts():
    registered = set(pdfmetrics.getRegisteredFontNames())
    for name in FONT_FILES:
        if name not in registered:
            pdfmetrics.registerFont(TTFont(name, BRAND / "fonts" / "pdf" / f"{name}.ttf"))


_register_fonts()
# The brand fonts hold Basic Latin, Latin-1 and a little more; these are the characters every cut has,
# leaving out the few whose capital no cut has, since most text is also printed in capitals.
_EVERY_CUT = set.intersection(*(set(pdfmetrics.getFont(name).face.charToGlyph) for name in FONT_FILES))
PRINTABLE = {code for code in _EVERY_CUT if chr(code).isprintable()
             and all(ord(letter) in _EVERY_CUT for letter in chr(code).upper())}
# Letters with a stroke have no decomposition to strip, so their base letters are given here.
STROKED = str.maketrans("ŁłĐđĦħŦŧ", "LlDdHhTt")


def printable(text):
    """Text with each character the fonts lack replaced by its base letter, or "?" when the fonts lack that too."""
    out = []
    for char in unicodedata.normalize("NFC", text).translate(STROKED):
        if char.isspace():
            out.append("\n" if char == "\n" else " ")
        elif ord(char) in PRINTABLE:
            out.append(char)
        elif not unicodedata.combining(char):
            base = "".join(c for c in unicodedata.normalize("NFKD", char) if not unicodedata.combining(c))
            out.append(base if base and all(ord(c) in PRINTABLE for c in base) else "?")
    return "".join(out)


def printable_person(person):
    return replace(person, name=printable(person.name), role=printable(person.role), bio=printable(person.bio))


@dataclass(frozen=True)
class Person:
    name: str
    role: str
    bio: str = ""
    photo: bytes | None = None


@dataclass(frozen=True)
class Playbill:
    title: str
    venue: str = ""
    tagline: str = ""
    dates: str = ""
    poster: bytes | None = None
    note: str = ""
    directors: tuple = ()
    cast: tuple = ()
    in_order_of_appearance: bool = False
    team: tuple = ()
    company: tuple = ()


def css_baseline(font, size, line_height):
    """How far below the top of a CSS line box the baseline sits."""
    face = pdfmetrics.getFont(font).face
    ascent, descent = face.ascent / 1000 * size, -face.descent / 1000 * size
    return (line_height - ascent - descent) / 2 + ascent


def mono_width(text, font, size, tracking):
    # The browser adds letter spacing after every letter, the last one too.
    return pdfmetrics.stringWidth(text, font, size) + tracking * len(text)


def wrap_words(text, width_of, max_width):
    """Greedy word wrap; a word wider than the line is broken between letters."""
    lines = []
    for word in text.split():
        if lines and width_of(f"{lines[-1]} {word}") <= max_width:
            lines[-1] += f" {word}"
            continue
        while width_of(word) > max_width and len(word) > 1:
            cut = len(word) - 1
            while cut > 1 and width_of(word[:cut]) > max_width:
                cut -= 1
            lines.append(word[:cut])
            word = word[cut:]
        lines.append(word)
    return lines


def share_line(left_w, right_w, room):
    """Widths for two texts on one line: both whole if they fit, else the shorter whole if it takes at most half."""
    if left_w + right_w <= room:
        return room, room
    if left_w <= room / 2:
        return left_w, room - left_w
    if right_w <= room / 2:
        return room - right_w, right_w
    return room / 2, room / 2


class StoredJpeg(ImageReader):
    """A stored JPEG, embedded as its own bytes and never decoded."""

    def getRGBData(self):
        # drawImage decodes a picture only to name it; a hash of the JPEG names it as well.
        self._dataA = None
        return hashlib.sha256(self.fp.getvalue()).digest()


def image(data):
    """The stored JPEG bytes as an image to draw, or None if they are not a readable JPEG."""
    if not data:
        return None
    try:
        reader = StoredJpeg(io.BytesIO(bytes(data)))
        reader.getSize()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return None
    return reader if reader._image.format == "JPEG" else None


def initials(name):
    words = [word for word in name.split() if word[0].isalnum()] or name.split() or ["?"]
    letters = words[0][0] + (words[-1][0] if len(words) > 1 else "")
    return letters.upper()


def paragraph_markup(text):
    """Typed text as Paragraph markup: every character escaped, line breaks kept."""
    return "<br/>".join(escape(line) for line in text.split("\n"))


def style(font, size, line_height, color="deck"):
    # Like the browser, a line may break after a hyphen inside a word.
    return ParagraphStyle(font, fontName=font, fontSize=px(size), leading=px(line_height), textColor=COLOR[color],
                          embeddedHyphenation=1)


class Text(Paragraph):
    """A Paragraph placed in its line boxes the way the browser places it, and wrapped
    like the board's text-wrap: pretty in its commonest case: no last line of one word."""

    def __init__(self, text, para_style, **kwargs):
        if isinstance(text, str):
            text = paragraph_markup(text)
        super().__init__(text, para_style, **kwargs)

    def wrap(self, avail_w, avail_h):
        width, height = super().wrap(avail_w, avail_h)
        lines = self.blPara.lines
        if len(lines) < 2 or self.word_count(lines[-1]) > 1:
            return width, height
        full = self._wrapWidths[-1]
        keep = max(len(lines) - 4, 0)
        # ReportLab lets a line run over by its spaces' shrinkage, so narrow by that too.
        space = self.style.spaceShrinkage * pdfmetrics.stringWidth(" ", self.style.fontName, self.style.fontSize)
        narrowed = (self.used_width(line, full) - space * self.word_count(line) - 0.01 for line in lines[keep:-1])
        for narrower in sorted(narrowed, reverse=True):
            relaid = self.breakLines([full] * keep + [narrower])
            if len(relaid.lines) == len(lines) and self.word_count(relaid.lines[-1]) > 1:
                self.blPara = relaid
                break
        # breakLines zeroes the height that drawOn places the lines by.
        self.height = height
        return width, height

    @staticmethod
    def word_count(line):
        return line.wordCount if hasattr(line, "wordCount") else len(line[1])

    @staticmethod
    def used_width(line, full):
        return line.maxWidth - line.extraSpace if hasattr(line, "extraSpace") else full - line[0]

    def drawOn(self, canvas, x, y, _sW=0):
        s = self.style
        shift = css_baseline(s.fontName, s.fontSize, s.leading) - s.fontSize
        super().drawOn(canvas, x, y - shift, _sW)


class Mono(Flowable):
    """DM Mono capitals with the board's letter spacing, wrapped by words, split by lines."""

    def __init__(self, text, color="line", align="left", space_before=0):
        super().__init__()
        self.text = text.upper()
        self.size, self.line_height, self.font = px(12), px(16), MONO
        self.tracking, self.color, self.align = 0.08 * px(12), color, align
        self.spaceBefore = px(space_before)
        self.lines = None

    def width_of(self, text):
        return mono_width(text, self.font, self.size, self.tracking)

    def wrap(self, avail_w, avail_h):
        self.width = avail_w
        if self.lines is None:
            self.lines = wrap_words(self.text, self.width_of, avail_w)
        self.height = len(self.lines) * self.line_height
        return avail_w, self.height

    def split(self, avail_w, avail_h):
        self.wrap(avail_w, avail_h)
        fit = int(avail_h // self.line_height)
        if fit < 1 or fit >= len(self.lines):
            return []
        return [self.piece(self.lines[:fit], self.spaceBefore), self.piece(self.lines[fit:], 0)]

    def piece(self, lines, space_before):
        part = Mono("", self.color, self.align)
        part.lines, part.spaceBefore = lines, space_before
        return part

    def draw(self):
        draw_mono_lines(self.canv, self.lines, 0, self.height, self.width, self)


def draw_mono_lines(canvas, lines, x, top, width, mono):
    """Draw lines of a Mono's text with the first line box's top at `top` (ReportLab y)."""
    canvas.setFillColor(COLOR[mono.color])
    canvas.setFont(mono.font, mono.size)
    drop = css_baseline(mono.font, mono.size, mono.line_height)
    for i, line in enumerate(lines):
        offset = {"left": 0, "right": width - mono.width_of(line), "center": (width - mono.width_of(line)) / 2}[mono.align]
        canvas.drawString(x + offset, top - i * mono.line_height - drop, line, charSpace=mono.tracking)


def tape_label(canvas, x, top, text, font, size, line_height, padding, tracking=0.0):
    """A yellow label in capitals, cut to the brand's --clip-label shape."""
    text = text.upper()
    pad_top, pad_right, pad_bottom, pad_left = (px(v) for v in padding)
    size, line_height, tracking = px(size), px(line_height), tracking * px(size)
    w = pad_left + mono_width(text, font, size, tracking) + pad_right
    h = pad_top + line_height + pad_bottom
    path = canvas.beginPath()
    points = [(0, 0), (w, 0), (w - px(4), 0.30 * h), (w, 0.62 * h), (w - px(5), h), (0, h)]
    path.moveTo(x + points[0][0], top - points[0][1])
    for dx, dy in points[1:]:
        path.lineTo(x + dx, top - dy)
    path.close()
    canvas.setFillColor(COLOR["tape"])
    canvas.drawPath(path, stroke=0, fill=1)
    canvas.setFillColor(COLOR["deck"])
    canvas.setFont(font, size)
    baseline = top - pad_top - css_baseline(font, size, line_height)
    canvas.drawString(x + pad_left, baseline, text, charSpace=tracking)


class Heading(Flowable):
    """A section title on tape: 34px/38px, weight 800, width 75, padding 5 18 3 10."""

    def __init__(self, text, space_before=0):
        super().__init__()
        self.text = text
        self.spaceBefore = px(space_before)
        self.keepWithNext = True

    def wrap(self, avail_w, avail_h):
        return avail_w, px(5 + 38 + 3)

    def draw(self):
        tape_label(self.canv, 0, px(46), self.text, HEADING, 34, 38, (5, 18, 3, 10))


class Rule(Flowable):
    """A 1px rule across the column with padding under it."""

    def __init__(self, space_before, padding_after, color="deck"):
        super().__init__()
        self.spaceBefore, self.padding, self.color = px(space_before), px(padding_after), color

    def wrap(self, avail_w, avail_h):
        self.width = avail_w
        return avail_w, px(1) + self.padding

    def draw(self):
        draw_rule(self.canv, 0, self.width, self.padding + px(0.5), self.color)


def draw_rule(canvas, x, width, y, color, dotted=False):
    canvas.saveState()
    canvas.setStrokeColor(COLOR[color])
    canvas.setLineWidth(px(1))
    if dotted:
        canvas.setDash(px(1), px(1))
    canvas.line(x, y, x + width, y)
    canvas.restoreState()


class Row(Flowable):
    """A cast or team line: a mono label, a dotted leader and a name, on one 26px baseline row."""

    GAP, MIN_LEADER, LINE_STEP = px(8), px(16), px(16)

    def __init__(self, label, name, space_before=0):
        super().__init__()
        self.label = Mono(label, color="deck")
        self.name = name
        self.spaceBefore = px(space_before)
        self.name_size = px(14)

    def name_width(self, text):
        return pdfmetrics.stringWidth(text, CAST, self.name_size)

    def wrap(self, avail_w, avail_h):
        self.width = avail_w
        room = avail_w - 2 * self.GAP - self.MIN_LEADER
        label_max, name_max = share_line(self.label.width_of(self.label.text), self.name_width(self.name), room)
        self.label_lines = wrap_words(self.label.text, self.label.width_of, label_max) or [""]
        self.name_lines = wrap_words(self.name, self.name_width, name_max) or [""]
        self.extra = (max(len(self.label_lines), len(self.name_lines)) - 1) * self.LINE_STEP
        self.height = px(26) + self.extra
        return avail_w, self.height

    def draw(self):
        canvas = self.canv
        baseline = self.height - self.extra - max(
            pdfmetrics.getFont(CAST).face.ascent / 1000 * self.name_size,
            pdfmetrics.getFont(MONO).face.ascent / 1000 * self.label.size,
        )
        canvas.setFillColor(COLOR["deck"])
        canvas.setFont(MONO, self.label.size)
        last = len(self.label_lines) - 1
        for i, line in enumerate(self.label_lines):
            canvas.drawString(0, baseline + (last - i) * self.LINE_STEP, line, charSpace=self.label.tracking)
        canvas.setFont(CAST, self.name_size)
        last = len(self.name_lines) - 1
        for i, line in enumerate(self.name_lines):
            canvas.drawRightString(self.width, baseline + (last - i) * self.LINE_STEP, line)
        start = self.label.width_of(self.label_lines[-1]) + self.GAP
        end = self.width - self.name_width(self.name_lines[-1]) - self.GAP
        draw_rule(canvas, start, end - start, baseline + px(0.5), "line", dotted=True)


@dataclass(frozen=True)
class EntryLook:
    photo: float
    name_size: float
    name_line: float
    role_gap: float


DIRECTOR_LOOK = EntryLook(photo=104, name_size=24, name_line=28, role_gap=2)
COMPANY_LOOK = EntryLook(photo=126, name_size=19, name_line=22, role_gap=3)


class Entry(Flowable):
    """A person: photo (or initials), then name, role line and bio beside it. Never split
    unless it is taller than a whole page. Every entry but the first on a page or in its
    list has a 1px rule and 16px above it."""

    GAP = px(18)

    def __init__(self, person, look, first=False, show_photo=True, space_before=16):
        super().__init__()
        self.person, self.look, self.first, self.show_photo = person, look, first, show_photo
        self.spaceBefore = px(space_before)
        self.photo = image(person.photo) if show_photo else None
        self.name = Text(person.name, style(NAME, look.name_size, look.name_line))
        self.role = Mono(person.role)
        self.bio = Text(person.bio.strip(), style(TEXT, 12, 17)) if person.bio.strip() else None

    def wrap(self, avail_w, avail_h):
        frame = getattr(self, "_frame", None)
        self.ruled = not self.first and not (frame and frame._atTop)
        self.width = avail_w
        self.photo_size = px(self.look.photo) if self.show_photo else 0
        self.column_x = self.photo_size + self.GAP if self.show_photo else 0
        column_w = avail_w - self.column_x
        self.parts = [(0, self.name, self.name.wrap(column_w, avail_h)[1])]
        if self.person.role:
            self.parts.append((px(self.look.role_gap), self.role, self.role.wrap(column_w, avail_h)[1]))
        if self.bio:
            self.parts.append((px(8), self.bio, self.bio.wrap(column_w, avail_h)[1]))
        column_h = sum(gap + h for gap, _, h in self.parts)
        self.rule_h = px(1 + 16) if self.ruled else 0
        self.height = self.rule_h + max(self.photo_size, column_h)
        return avail_w, self.height

    def split(self, avail_w, avail_h):
        frame = getattr(self, "_frame", None)
        if not frame or (not frame._atTop and self.height <= frame._height):
            return []
        # Taller than a whole page: the role line and bio run on in the column instead,
        # starting here so a section title above is not left alone.
        head = Entry(Person(self.person.name, "", "", self.person.photo), self.look, not self.ruled, self.show_photo)
        run_on = [Indenter(left=self.column_x), Mono(self.person.role, space_before=self.look.role_gap)]
        if self.bio:
            run_on.append(Text(self.person.bio.strip(), ParagraphStyle("bio-run-on", parent=self.bio.style, spaceBefore=px(8))))
        return [head, *run_on, Indenter(left=-self.column_x)]

    def draw(self):
        canvas = self.canv
        top = self.height
        if self.ruled:
            draw_rule(canvas, 0, self.width, top - px(0.5), "soft")
            top -= self.rule_h
        if self.show_photo:
            self.draw_photo(canvas, top)
        y = top
        for gap, part, h in self.parts:
            y -= gap + h
            part.drawOn(canvas, self.column_x, y)

    def draw_photo(self, canvas, top):
        size = self.photo_size
        if self.photo:
            canvas.drawImage(self.photo, 0, top - size, size, size, preserveAspectRatio=True, anchor="c")
            return
        canvas.saveState()
        canvas.setFillColor(COLOR["ink"])
        canvas.setStrokeColor(COLOR["deck"])
        canvas.setLineWidth(px(1))
        canvas.rect(px(0.5), top - size + px(0.5), size - px(1), size - px(1), stroke=1, fill=1)
        letters = initials(self.person.name)
        font_size = px(44) * self.look.photo / 126
        baseline = top - css_baseline(HEADING, font_size, size)
        canvas.setFillColor(COLOR["deck"])
        canvas.setFont(HEADING, font_size)
        canvas.drawCentredString(size / 2, baseline, letters)
        canvas.restoreState()


class Cover(Flowable):
    """The standard playbill cover, drawn in page coordinates (points, origin bottom left)."""

    def __init__(self, playbill):
        super().__init__()
        self.playbill = playbill

    def wrap(self, avail_w, avail_h):
        return avail_w, avail_h

    def draw(self):
        canvas = self.canv
        self.masthead(canvas)
        if image(self.playbill.poster):
            self.poster(canvas)
        else:
            self.framed(canvas)

    def masthead(self, canvas):
        x, top, w, h = 18, 18, 360, 88
        canvas.saveState()
        canvas.setFillColor(COLOR["tape"])
        canvas.setStrokeColor(COLOR["deck"])
        canvas.setLineWidth(1.5)
        canvas.rect(x + 0.75, PAGE_H - top - h + 0.75, w - 1.5, h - 1.5, stroke=1, fill=1)
        word_left, word_bottom = x + (w - WORDMARK.width) / 2, PAGE_H - top - 51.4
        WORDMARK.draw(canvas, word_left, word_bottom, COLOR["deck"])
        canvas.setFillColor(COLOR["deck"])
        # The word again as text that is not painted, so it can be read aloud, searched and copied.
        canvas.setFont(DISPLAY, WORDMARK.height)
        canvas.drawString(word_left, word_bottom, MASTHEAD, mode=3)
        venue = self.playbill.venue.upper()
        if venue:
            fit = w - 24

            def width(text, size):
                return pdfmetrics.stringWidth(text, MONO_MEDIUM, size) + 0.08 * size * (len(text) - 1)

            # Shrink to fit down to 6pt; a venue still too long at 6pt is cut short with an ellipsis.
            size = max(6, min(9, 9 * fit / width(venue, 9)))
            if width(venue, size) > fit:
                while len(venue) > 1 and width(venue + "…", size) > fit:
                    venue = venue[:-1]
                venue = venue.rstrip() + "…"
            canvas.setFont(MONO_MEDIUM, size)
            canvas.drawString(x + (w - width(venue, size)) / 2, PAGE_H - top - 68, venue, charSpace=0.08 * size)
        canvas.restoreState()

    def poster(self, canvas):
        x, top, w, h = 18, 126, 360, 468
        y = PAGE_H - top - h
        poster = image(self.playbill.poster)
        canvas.saveState()
        canvas.setFillColor(COLOR["deck"])
        canvas.rect(x, y, w, h, stroke=0, fill=1)
        if POSTER_FIT == "fill":
            panel = canvas.beginPath()
            panel.rect(x, y, w, h)
            canvas.clipPath(panel, stroke=0, fill=0)
            image_w, image_h = poster.getSize()
            scale = max(w / image_w, h / image_h)
            draw_w, draw_h = image_w * scale, image_h * scale
            canvas.drawImage(poster, x + (w - draw_w) / 2, y + (h - draw_h) / 2, draw_w, draw_h)
        else:
            canvas.drawImage(poster, x, y, w, h, preserveAspectRatio=True, anchor="c")
        canvas.restoreState()

    def framed(self, canvas):
        """The board's framed area: the title block centred between the presents line and the dates label."""
        playbill = self.playbill
        x, top, w, h = 18, 126, 360, 468
        canvas.saveState()
        canvas.setStrokeColor(COLOR["deck"])
        canvas.setLineWidth(1.5)
        canvas.rect(x + 0.75, PAGE_H - top - h + 0.75, w - 1.5, h - 1.5, stroke=1, fill=0)
        inner_x, inner_top = x + 1.5 + px(28), top + 1.5 + px(28)
        inner_w, inner_h = w - 3 - 2 * px(28), h - 3 - 2 * px(28)
        presents_h, label_h, gap = px(16), px(6 + 18 + 5), px(18)

        blocks = []
        if playbill.tagline:
            tagline = Text(playbill.tagline, style(LEAD, 18, 24))
            blocks.append((tagline, tagline.wrap(min(px(300), inner_w), inner_h)[1]))
        if playbill.directors:
            directed = Mono("Directed by " + join_names(p.name for p in playbill.directors))
            blocks.append((directed, directed.wrap(inner_w, inner_h)[1]))
        rest = sum(gap + bh for _, bh in blocks)
        size, lines = self.fit_title(playbill.title.upper(), inner_w, inner_h - presents_h - label_h - 2 * gap - rest)
        title_line = size * 0.92
        middle_h = len(lines) * title_line + rest
        y = inner_top + presents_h + (inner_h - presents_h - label_h - middle_h) / 2

        canvas.setFillColor(COLOR["deck"])
        canvas.setFont(DISPLAY, size)
        drop = css_baseline(DISPLAY, size, title_line)
        for i, line in enumerate(lines):
            canvas.drawString(inner_x, PAGE_H - y - i * title_line - drop, line)
        y += len(lines) * title_line
        for block, bh in blocks:
            y += gap
            block.drawOn(canvas, inner_x, PAGE_H - y - bh)
            y += bh
        if playbill.dates:
            tape_label(canvas, inner_x, PAGE_H - (inner_top + inner_h - label_h), playbill.dates,
                       MONO_MEDIUM, 13, 18, (6, 16, 5, 10), tracking=0.1)
        canvas.restoreState()

    @staticmethod
    def fit_title(title, width, height):
        """The largest size up to 84px at which the title wraps by words within width and height."""
        size = px(84)
        while True:
            lines = wrap_words(title, lambda text: pdfmetrics.stringWidth(text, DISPLAY, size), width)
            whole_words = all(pdfmetrics.stringWidth(word, DISPLAY, size) <= width for word in title.split())
            if (whole_words and len(lines) * size * 0.92 <= height) or size <= 8:
                return size, lines
            size = max(8, size * 0.96)


class NoteEnd(Flowable):
    """The note's last line of text with the signature under it. When the two do not fit,
    the text splits and at least its last two lines go over with the signature."""

    TAIL = 2

    def __init__(self, text, signature):
        super().__init__()
        self.text, self.signature = text, signature
        self.spaceBefore = text.getSpaceBefore()

    def wrap(self, avail_w, avail_h):
        self.width = avail_w
        self.text_h = self.text.wrap(avail_w, avail_h)[1]
        self.signature_h = self.signature.getSpaceBefore() + self.signature.wrap(avail_w, avail_h)[1]
        self.height = self.text_h + self.signature_h
        return avail_w, self.height

    def split(self, avail_w, avail_h):
        self.wrap(avail_w, avail_h)
        leading = self.text.style.leading
        lines = round(self.text_h / leading)
        here = min(int((avail_h + 0.01) // leading), lines - self.TAIL)
        frame = getattr(self, "_frame", None)
        if here < 2 and frame and frame._atTop:
            return [self.text, self.signature]
        if here < 2:
            return []
        parts = self.text.split(avail_w, here * leading + 0.01)
        if len(parts) != 2:
            return []
        parts[1].style = ParagraphStyle("note-tail", parent=parts[1].style, spaceBefore=0)
        return [parts[0], NoteEnd(parts[1], self.signature)]

    def draw(self):
        self.text.drawOn(self.canv, 0, self.signature_h)
        self.signature.drawOn(self.canv, 0, 0)


def join_names(names):
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


class PlaybillDoc(BaseDocTemplate):
    def __init__(self, buffer, playbill):
        self.playbill = playbill
        super().__init__(
            buffer, pagesize=(PAGE_W, PAGE_H), leftMargin=0, rightMargin=0, topMargin=0, bottomMargin=0,
            title=f"{playbill.title} playbill", author="StageCraft", creator="StageCraft", invariant=True,
            initialFontName=TEXT,
        )
        self.title_lines, self.venue_lines, head_h = self.running_head_lines()
        content_top = px(40) + head_h + px(10 + 1 + 26)
        inner = Frame(INNER_X, CONTENT_BOTTOM, INNER_W, PAGE_H - content_top - CONTENT_BOTTOM,
                      leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, id="inner")
        cover = Frame(0, 0, PAGE_W, PAGE_H, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, id="cover")
        self.addPageTemplates([
            PageTemplate("cover", frames=[cover]),
            PageTemplate("inner", frames=[inner], onPage=self.furniture),
        ])

    def running_head_lines(self):
        """Title left and venue right, as the board's space-between row; each wraps when they cannot share a line."""
        head = Mono("")
        title, venue = self.playbill.title.upper(), self.playbill.venue.upper()
        title_max, venue_max = share_line(head.width_of(title), head.width_of(venue), INNER_W) if venue else (INNER_W, 0)
        venue_lines = wrap_words(venue, head.width_of, venue_max)
        title_lines = wrap_words(title, head.width_of, title_max) or [""]
        return title_lines, venue_lines, max(len(title_lines), len(venue_lines)) * px(16)

    def furniture(self, canvas, doc):
        head = Mono("")
        canvas.saveState()
        draw_mono_lines(canvas, self.title_lines, INNER_X, PAGE_H - px(40), INNER_W, head)
        head.align = "right"
        draw_mono_lines(canvas, self.venue_lines, INNER_X, PAGE_H - px(40), INNER_W, head)
        head_h = max(len(self.title_lines), len(self.venue_lines)) * px(16)
        draw_rule(canvas, INNER_X, INNER_W, PAGE_H - px(40) - head_h - px(10.5), "deck")
        head.align = "center"
        head.text = str(canvas.getPageNumber())
        draw_mono_lines(canvas, [head.text], INNER_X, px(30 + 16), INNER_W, head)
        canvas.restoreState()


def note_story(playbill):
    story = [Heading("Director's note")]
    directors = playbill.directors
    if len(directors) == 1:
        story.append(Entry(directors[0], DIRECTOR_LOOK, first=True, space_before=22))
    elif directors:
        # Several directors: names only, as text that wraps and runs on to the next page.
        names = style(NAME, DIRECTOR_LOOK.name_size, DIRECTOR_LOOK.name_line)
        story.append(Text(join_names(p.name for p in directors), ParagraphStyle("directors", parent=names, spaceBefore=px(22))))
        story.append(Mono("Directors", space_before=DIRECTOR_LOOK.role_gap))
    # The note starts on this page only if its rule and about three lines fit.
    story.append(CondPageBreak(px(22 + 1 + 20 + 3 * 20)))
    story.append(Rule(space_before=22, padding_after=20))
    note_style = style(TEXT, 13, 20)
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", playbill.note.strip()) if p.strip()]
    # Each typed line is its own Text, so a typed line break still starts a new line and the
    # last-line re-break never works over a whole note at once.
    for i, paragraph in enumerate(paragraphs):
        lines = [line.strip() for line in paragraph.split("\n") if line.strip()]
        for j, line in enumerate(lines):
            story.append(Text(line, ParagraphStyle(f"note-{i}-{j}", parent=note_style, spaceBefore=px(10) if i and not j else 0)))
    if directors and paragraphs:
        signature = Text(join_names(p.name for p in directors), ParagraphStyle(
            "signature", parent=style(SIGNATURE, 15, 20), spaceBefore=px(16)))
        story.append(NoteEnd(story.pop(), signature))
    return story


def cast_story(playbill):
    story = []
    if playbill.cast:
        story.append(Heading("The cast"))
        if playbill.in_order_of_appearance:
            order = Mono("In order of appearance", space_before=8)
            order.keepWithNext = True
            story.append(order)
        gap = 10 if playbill.in_order_of_appearance else 14
        story += [Row(label, name, space_before=gap if i == 0 else 0) for i, (label, name) in enumerate(playbill.cast)]
    if playbill.team:
        story.append(Heading("Team and crew", space_before=30 if story else 0))
        story += [Row(label, name, space_before=14 if i == 0 else 0) for i, (label, name) in enumerate(playbill.team)]
    return story


def company_story(playbill):
    story = [Heading("The company")]
    story += [Entry(person, COMPANY_LOOK, first=i == 0, space_before=22 if i == 0 else 16) for i, person in enumerate(playbill.company)]
    return story


def printable_playbill(playbill):
    """The playbill with every typed text made printable in the brand fonts."""
    return replace(
        playbill,
        **{field: printable(getattr(playbill, field)) for field in ("title", "venue", "tagline", "dates", "note")},
        directors=tuple(printable_person(p) for p in playbill.directors),
        cast=tuple((printable(label), printable(name)) for label, name in playbill.cast),
        team=tuple((printable(label), printable(name)) for label, name in playbill.team),
        company=tuple(printable_person(p) for p in playbill.company),
    )


# ReportLab keeps each font's per-document state in the process-wide font objects, so two
# builds on two threads at once can corrupt each other's font subsets.
_BUILD_LOCK = threading.Lock()


def build(playbill):
    with _BUILD_LOCK:
        return _build(printable_playbill(playbill))


def _build(playbill):
    story = [NextPageTemplate("inner"), Cover(playbill)]
    sections = []
    if playbill.note.strip():
        sections.append(note_story(playbill))
    if playbill.cast or playbill.team:
        sections.append(cast_story(playbill))
    if playbill.company:
        sections.append(company_story(playbill))
    for i, section in enumerate(sections):
        if i:
            story.append(PageBreak())
        story += section
    buffer = io.BytesIO()
    PlaybillDoc(buffer, playbill).build(story)
    return buffer.getvalue()
