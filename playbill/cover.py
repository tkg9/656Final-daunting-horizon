"""The standard playbill cover: the masthead, then the poster or the framed title block."""
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import Flowable

from .masthead import WORDMARK
from .pdf import (
    COLOR, DISPLAY, LEAD, MASTHEAD, MONO_MEDIUM, PAGE_H, Mono, Text, css_baseline, image, join_names, px, style,
    tape_label, wrap_words,
)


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
        panel = canvas.beginPath()
        panel.rect(x, y, w, h)
        canvas.clipPath(panel, stroke=0, fill=0)
        image_w, image_h = poster.getSize()
        scale = max(w / image_w, h / image_h)
        draw_w, draw_h = image_w * scale, image_h * scale
        canvas.drawImage(poster, x + (w - draw_w) / 2, y + (h - draw_h) / 2, draw_w, draw_h)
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
