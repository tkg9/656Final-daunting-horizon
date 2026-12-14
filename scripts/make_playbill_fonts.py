"""Make the static TrueType cuts the playbill PDF embeds, from the brand's full source fonts.

Purpose: a PDF needs static TrueType fonts. The brand's source for Bricolage Grotesque is
one variable font, so this pins it at the weight, width and optical size of each style the
playbill board draws, and copies DM Mono as it is. The full sources are used, not the web
fonts, because the web fonts are cut down to Western European letters.
Inputs: visual-brand/tools/source-fonts/BricolageGrotesque[opsz,wdth,wght].ttf,
DMMono-Regular.ttf, DMMono-Medium.ttf.
Outputs (overwrites): visual-brand/fonts/pdf/*.ttf, one file per entry in CUTS and MONO.
Needs fonttools for this script only (not in requirements.txt). Run from the repo root:
    uv run --no-project --with fonttools python scripts/make_playbill_fonts.py
"""
import math
import shutil
from pathlib import Path

from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

BRAND = Path(__file__).resolve().parent.parent / "visual-brand"
SOURCES = BRAND / "tools" / "source-fonts"
OUT = BRAND / "fonts" / "pdf"
BRICOLAGE = SOURCES / "BricolageGrotesque[opsz,wdth,wght].ttf"

# name: (wght, wdth, opsz, slant). The browser draws the board with opsz equal to the
# font size in px, and fakes italic by slanting the upright by a quarter of the height.
CUTS = {
    "Display": (800, 75, 84, 0),
    "Heading": (800, 75, 34, 0),
    "Name": (700, 85, 19, 0),
    "Cast": (600, 100, 14, 0),
    "Lead": (500, 100, 18, 0),
    "Text": (400, 100, 12, 0),
    "Signature": (600, 100, 15, 0.25),
}
MONO = ["Regular", "Medium"]


def set_names(font, family, style):
    name = font["name"]
    for record in list(name.names):
        if record.nameID in (1, 2, 3, 4, 6, 16, 17, 25):
            name.removeNames(nameID=record.nameID)
    full = f"{family} {style}"
    for name_id, value in [(1, full), (2, "Regular"), (3, f"{family.replace(' ', '')}-{style};playbill"),
                           (4, full), (6, f"{family.replace(' ', '')}-{style}")]:
        name.setName(value, name_id, 3, 1, 0x409)


def slant(font, amount):
    glyphs = font.getGlyphSet()
    glyf, hmtx = font["glyf"], font["hmtx"]
    drawn = {}
    for glyph_name in font.getGlyphOrder():
        outline = DecomposingRecordingPen(glyphs)
        glyphs[glyph_name].draw(outline)
        pen = TTGlyphPen(None)
        outline.replay(TransformPen(pen, (1, 0, amount, 1, 0, 0)))
        drawn[glyph_name] = pen.glyph()
    for glyph_name, glyph in drawn.items():
        glyph.recalcBounds(glyf)
        glyf[glyph_name] = glyph
        hmtx[glyph_name] = (hmtx[glyph_name][0], getattr(glyph, "xMin", 0))
    font["post"].italicAngle = -math.degrees(math.atan(amount))


def main():
    OUT.mkdir(exist_ok=True)
    for style, (wght, wdth, opsz, amount) in CUTS.items():
        font = instantiateVariableFont(TTFont(BRICOLAGE), {"wght": wght, "wdth": wdth, "opsz": opsz})
        if amount:
            slant(font, amount)
        set_names(font, "Bricolage Grotesque Playbill", style)
        font.save(OUT / f"BricolageGrotesque-{style}.ttf")
    for style in MONO:
        shutil.copyfile(SOURCES / f"DMMono-{style}.ttf", OUT / f"DMMono-{style}.ttf")


if __name__ == "__main__":
    main()
