import re
import struct
from unittest import mock

from django.test import SimpleTestCase
from PIL import Image
from reportlab.pdfbase import pdfmetrics

from playbill.pdf import (
    COLOR, MASTHEAD, MONO_MEDIUM, PRINTABLE, Person, Playbill, build, initials, printable, wrap_words,
)

from .helpers import jpeg, page_texts, pages_with, reader, text_runs


class BuildTests(SimpleTestCase):
    def test_with_no_character_and_no_one_to_list_the_cast_page_is_left_out(self):
        texts = page_texts(build(Playbill(title="Lorem", company=(Person("Firstname Lastname", "Crew"),))))
        self.assertEqual(len(texts), 2)
        self.assertEqual(pages_with(texts, "THE CAST"), [])
        self.assertEqual(pages_with(texts, "TEAM AND CREW"), [])
        self.assertEqual(pages_with(texts, "THE COMPANY"), [1])

    def test_a_person_taller_than_a_page_still_makes_a_file_with_everything_printed(self):
        roles = ", ".join(f"Character {i}" for i in range(150))
        texts = page_texts(build(Playbill(title="Lorem", company=(
            Person("Firstname Lastname", "Crew"),
            Person("Given Familyname", roles, "Lorem ipsum. " * 38 + "Endmark.", jpeg(600, 600)),
            Person("Last Person", "Crew"),
        ))))
        joined = " ".join(texts)
        self.assertIn("CHARACTER 0,", joined)
        self.assertIn("CHARACTER 149", joined)
        self.assertEqual(len(pages_with(texts, "Endmark.")), 1)
        self.assertEqual(len(pages_with(texts, "Last Person CREW")), 1)

    def test_a_long_title_and_venue_share_the_running_head_without_losing_words(self):
        title = " ".join(f"Title{i}" for i in range(20))
        venue = " ".join(f"Venue{i}" for i in range(10))
        texts = page_texts(build(Playbill(title=title, venue=venue, company=(Person("Firstname Lastname", "Crew"),))))
        for word in [*title.split(), *venue.split()]:
            self.assertIn(word.upper(), texts[1])

    def test_title_and_venue_share_one_running_head_line_when_they_fit(self):
        pdf = build(Playbill(title="Lorem production", venue="Venue Name Theatre, 12 Placeholder St.",
                             company=(Person("Firstname Lastname", "Crew"),)))
        first_line = reader(pdf).pages[1].extract_text().splitlines()[0]
        self.assertEqual(first_line, "LOREM PRODUCTION VENUE NAME THEATRE, 12 PLACEHOLDER ST.")

    def test_photos_and_poster_are_embedded_without_being_decoded(self):
        photos = [jpeg(600, 600) for _ in range(2)]
        playbill = Playbill(title="Lorem", poster=jpeg(1200, 1800),
                            company=tuple(Person(f"Person {n}", "Crew", "", photo) for n, photo in enumerate(photos)))
        with mock.patch.object(Image.Image, "tobytes", side_effect=AssertionError("decoded")):
            pdf = build(playbill)
        images = [obj for page in reader(pdf).pages for obj in page["/Resources"]["/XObject"].values()]
        self.assertTrue(images)
        self.assertTrue(all(obj.get_object()["/Filter"] in ("/DCTDecode", ["/DCTDecode"]) for obj in images))

    def test_text_outside_the_fonts_does_not_stop_the_file(self):
        build(Playbill(title="Ω 日本 🎭", venue="Ω 日本 🎭", note="Ω 日本 🎭",
                       directors=(Person("日本 🎭", "Director", "Ω 日本 🎭"),), cast=(("🎭", "日本"),),
                       team=(("Director", "日本 🎭"),), company=(Person("日本 🎭", "Ω 日本 🎭", "🎭"),)))


class HelperTests(SimpleTestCase):
    def test_initials(self):
        self.assertEqual(initials("Given Familyname"), "GF")
        self.assertEqual(initials("Firstname Middlename Lastname-Hyphenated de la Familyname"), "FF")
        self.assertEqual(initials("cher"), "C")
        self.assertEqual(initials("(The) Placeholder"), "P")

    def test_wrap_words_breaks_only_words_wider_than_the_line(self):
        self.assertEqual(wrap_words("aa bb cc", len, 5), ["aa bb", "cc"])
        self.assertEqual(wrap_words("abcdefgh ij", len, 3), ["abc", "def", "gh", "ij"])
        self.assertEqual(wrap_words("", len, 3), [])

    def test_colours_come_from_the_brand_tokens(self):
        for token in ["deck", "ink", "tape", "line", "soft"]:
            self.assertIn(token, COLOR)


TITLES = ["Lorem", "Lorem Ipsum Dolor", "Lorem ipsum dolor sit amet consectetur",
          "Lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor"]
TAGLINES = ["Sit amet consectetur", "Sit amet consectetur, a play in two acts",
            "Sit amet consectetur adipiscing elit, a play in two acts with music and an interval"]
DIRECTORS = [(Person("Firstname Lastname", "Director"),),
             tuple(Person(name, "Director") for name in ("Firstname Lastname", "Given Familyname", "Sample Surname"))]
# Ascent and descent of each face, as fractions of the font size (hhea).
EXTENT = {"Bricolage": (0.93, 0.27), "DMMono": (0.992, 0.31)}


class CoverWithoutPosterTests(SimpleTestCase):
    def blocks(self, playbill):
        """Top and bottom of the title, tagline, Directed by and dates blocks, from the glyph extents of their lines."""
        blocks = {}
        for text, font, size, baseline in text_runs(build(playbill), 0):
            kind = ("title" if font.endswith("-Display") and text != MASTHEAD else "tagline" if font.endswith("-Lead")
                    else "directed" if font == "DMMono-Regular" else "dates" if text == playbill.dates.upper() else None)
            if kind:
                ascent, descent = EXTENT[font.split("-")[0].removesuffix("GrotesquePlaybill")]
                top, bottom = blocks.get(kind, (-1e9, 1e9))
                blocks[kind] = (max(top, baseline + ascent * size), min(bottom, baseline - descent * size))
        return blocks

    def assert_stacked(self, playbill):
        blocks = self.blocks(playbill)
        order = [kind for kind in ("title", "tagline", "directed", "dates") if kind in blocks]
        for upper, lower in zip(order, order[1:]):
            self.assertLessEqual(blocks[lower][0], blocks[upper][1], f"{lower} overlaps the last line of {upper}")

    def test_each_block_sits_below_the_whole_block_above_it(self):
        for title in TITLES:
            for tagline in TAGLINES:
                for directors in DIRECTORS:
                    with self.subTest(title=title, tagline=tagline, directors=len(directors)):
                        self.assert_stacked(Playbill(title=title, tagline=tagline, directors=directors,
                                                     dates="December 12 to 20, 2026"))

    def test_the_cases_wrap_as_intended(self):
        playbill = Playbill(title=TITLES[2], tagline=TAGLINES[2], directors=DIRECTORS[1])
        runs = text_runs(build(playbill), 0)
        self.assertEqual(sum(font.endswith("-Display") and text != MASTHEAD for text, font, _, _ in runs), 4)
        self.assertEqual(sum(font.endswith("-Lead") for _, font, _, _ in runs), 3)
        self.assertEqual(sum(font == "DMMono-Regular" for _, font, _, _ in runs), 2)

    def test_long_title_long_tagline_and_three_directors(self):
        playbill = Playbill(title=TITLES[3], tagline=TAGLINES[2], directors=DIRECTORS[1], dates="December 12 to 20, 2026")
        self.assert_stacked(playbill)
        self.assertEqual(list(self.blocks(playbill)), ["title", "tagline", "directed", "dates"])


class PosterTests(SimpleTestCase):
    def placement(self, poster):
        """The poster's drawn x, y, width and height, and whether the panel clips it."""
        pdf = build(Playbill(title="Lorem", poster=poster))
        content = reader(pdf).pages[0].get_contents().get_data().decode("latin-1")
        w, h, x, y = map(float, re.search(r"([\d.]+) 0 0 ([\d.]+) ([-\d.]+) ([-\d.]+) cm\s+/FormXob\S+ Do", content).groups())
        return (x, y, w, h), "18 18 360 468 re W* n" in content

    def test_the_poster_covers_the_panel_and_is_cropped_evenly(self):
        self.assertEqual(self.placement(jpeg(1200, 1800)), ((18.0, -18.0, 360.0, 540.0), True))
        self.assertEqual(self.placement(jpeg(1000, 1000)), ((-36.0, 18.0, 468.0, 468.0), True))
        self.assertEqual(self.placement(jpeg(1800, 900)), ((-270.0, 18.0, 936.0, 468.0), True))


class GlyphTests(SimpleTestCase):
    def test_accented_latin_names_print_as_typed(self):
        names = ["Łukasz Dvořák", "Zażółć Gęślą-Jaźń", "Příliš Žluťoučký", "Şule İpek", "Ștefan Țurcanu", "Søren Ångström"]
        pdf = build(Playbill(title=names[0], company=tuple(Person(name, "Crew", name) for name in names)))
        text = " ".join(page_texts(pdf))
        for name in [*names, names[0].upper()]:
            with self.subTest(name=name):
                self.assertIn(name, text)

    def test_letters_outside_the_fonts_print_as_their_base_letters(self):
        names = {"Nguyễn Thị Trần": "Nguyen Thi Tran", "Ħal Għaxaq": "Hal Ghaxaq"}
        pdf = build(Playbill(title="Lorem", company=tuple(Person(name, "Crew", name) for name in names)))
        text = " ".join(page_texts(pdf))
        for printed in names.values():
            self.assertIn(printed, text)

    def test_a_title_in_greek_cyrillic_and_chinese_prints_a_mark_for_every_letter(self):
        title = "Ελληνικά Русский 中文"
        pdf = build(Playbill(title=title, company=(Person("Firstname Lastname", "Crew"),)))
        cover = "".join(text for text, font, _, _ in text_runs(pdf, 0) if font.endswith("-Display") and text != MASTHEAD)
        self.assertEqual(cover.replace(" ", ""), "?" * len(title.replace(" ", "")))
        self.assertIn("???????? ??????? ??", page_texts(pdf)[1])

    def test_only_characters_the_fonts_hold_reach_the_page(self):
        odd = "Łukasz Nguyễn Ελληνικά Русский 中文 😀 e\u0301 ﬁ µ ÿ"
        person = Person(odd, odd, odd)
        pdf = build(Playbill(title=odd, venue=odd, tagline=odd, dates=odd, note=odd, directors=(person,),
                             cast=((odd, odd),), team=((odd, odd),), company=(person,)))
        for text in page_texts(pdf):
            self.assertEqual({c for c in text if ord(c) not in PRINTABLE and not c.isspace()}, set())

    def test_printable(self):
        self.assertEqual(printable("Łukasz Nguyễn-Dvořák"), "Łukasz Nguyen-Dvořák")
        self.assertEqual(printable("Ħal Għaxaq"), "Hal Ghaxaq")
        self.assertEqual(printable("中文 😀"), "?? ?")
        self.assertEqual(printable("e\u0301 ﬁ µ"), "é fi ?")
        self.assertEqual(printable("one\ttwo\r\nthree"), "one two \nthree")


def claims_size(width, height):
    """A small JPEG whose header claims another size."""
    data = bytearray(jpeg(60, 60))
    start = data.index(b"\xff\xc0")
    data[start + 5:start + 9] = struct.pack(">HH", height, width)
    return bytes(data)


class ImageTests(SimpleTestCase):
    def test_a_header_claiming_30000_by_30000_falls_back_to_initials_and_no_poster(self):
        bomb = claims_size(30000, 30000)
        pdf = build(Playbill(title="Lorem Ipsum", poster=bomb, company=(Person("Firstname Lastname", "Crew", "", bomb),)))
        texts = page_texts(pdf)
        self.assertIn("LOREM", texts[0])
        self.assertIn("FL", texts[1])
        self.assertEqual([page["/Resources"].get("/XObject") for page in reader(pdf).pages], [None, None])


class VenueTests(SimpleTestCase):
    def venue_run(self, venue):
        runs = text_runs(build(Playbill(title="Lorem", venue=venue)), 0)
        [(text, size, baseline)] = [(text, size, baseline) for text, font, size, baseline in runs if font == "DMMono-Medium"]
        return text, size, baseline

    def drawn_width(self, text, size):
        return pdfmetrics.stringWidth(text, MONO_MEDIUM, size) + 0.08 * size * (len(text) - 1)

    def test_venue_sits_under_the_masthead_word_at_9pt(self):
        self.assertEqual(self.venue_run("Venue Name Theatre"), ("VENUE NAME THEATRE", 9, 612 - 18 - 68))

    def test_a_long_venue_shrinks_to_fit_the_box_whole(self):
        venue = "Venue Name Theatre, 12 Placeholder Street, Lorem Ipsum Dolor"
        text, size, _ = self.venue_run(venue)
        self.assertEqual(text, venue.upper())
        self.assertLess(size, 9)
        self.assertGreater(size, 6)
        self.assertAlmostEqual(self.drawn_width(text, size), 360 - 24, places=1)

    def test_a_venue_too_long_at_6pt_is_cut_with_an_ellipsis(self):
        venue = "Venue name " * 18
        text, size, _ = self.venue_run(venue)
        self.assertEqual(size, 6)
        self.assertTrue(text.endswith("…"))
        self.assertTrue(venue.upper().startswith(text[:-1]))
        self.assertLessEqual(self.drawn_width(text, size), 360 - 24)


LOREM = "Lorem ipsum dolor sit amet consectetur adipiscing elit. "
HEADINGS = {"DIRECTOR'S NOTE", "THE CAST", "TEAM AND CREW", "THE COMPANY"}


class SectionTitleTests(SimpleTestCase):
    def assert_no_title_alone(self, pdf):
        for number in range(1, len(reader(pdf).pages)):
            runs = [text for text, *_ in text_runs(pdf, number)]
            body = runs[1:-1]  # after the running head, before the page number
            for i, text in enumerate(body):
                if text in HEADINGS:
                    self.assertLess(i, len(body) - 1, f"{text} alone at the end of page {number + 1}")

    def test_a_first_company_member_taller_than_a_page_starts_under_the_title(self):
        tall = Person("Firstname Lastname", ", ".join(f"Character {i}" for i in range(150)), LOREM * 8)
        pdf = build(Playbill(title="Lorem", company=(tall, Person("Given Familyname", "Crew", "Bio"))))
        self.assertIn("Firstname Lastname", page_texts(pdf)[1])
        self.assert_no_title_alone(pdf)

    def test_team_and_crew_title_never_ends_a_page(self):
        for rows in range(14, 30):
            with self.subTest(rows=rows):
                cast = tuple((f"Character {i}", f"Firstname Lastname{i}") for i in range(rows))
                pdf = build(Playbill(title="Lorem", cast=cast, team=(("Director", "Given Familyname"),)))
                self.assert_no_title_alone(pdf)
