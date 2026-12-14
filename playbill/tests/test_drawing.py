import hashlib
import io

from django.test import SimpleTestCase
from PIL import Image
from reportlab import rl_config
from reportlab.lib import utils as rl_utils
from reportlab.lib.rl_accel import fp_str

from playbill.masthead import WORDMARK
from playbill.pdf import COLOR, LEAD, Person, Playbill, Text, build, image, px, style

from .helpers import jpeg, reader, text_runs

LOREM = "Lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor. "


def content(pdf, page):
    return reader(pdf).pages[page].get_contents().get_data().decode("latin-1")


def rgb(name):
    return fp_str(*COLOR[name].rgb())


def image_streams(pdf):
    """The bytes of every picture in the file, found through the forms that hold them."""
    found = []

    def walk(xobjects):
        for xobject in (xobjects or {}).values():
            xobject = xobject.get_object()
            if xobject.get("/Subtype") == "/Image":
                found.append(xobject.get_data())
            else:
                walk(xobject.get("/Resources", {}).get("/XObject"))

    for page in reader(pdf).pages:
        walk(page["/Resources"].get("/XObject"))
    return found


class CoverDrawingTests(SimpleTestCase):
    def test_masthead_box_is_the_tape_colour_and_88_by_360(self):
        drawn = content(build(Playbill(title="Lorem")), 0)
        self.assertIn(f"{rgb('tape')} rg\n{rgb('deck')} RG\n1.5 w\nn 18.75 506.75 358.5 86.5 re B*", drawn)

    def test_masthead_word_is_filled_and_stroked_outlines_centred_in_the_box(self):
        drawn = content(build(Playbill(title="Lorem")), 0)
        left, top = 18 + (360 - WORDMARK.width) / 2, 612 - 18 - 51.4 + WORDMARK.height
        start = f"q\n1 0 0 -1 {fp_str(left, top)} cm\n{rgb('deck')} rg\n{rgb('deck')} RG\n{fp_str(WORDMARK.stroke)} w\n0 j\n4 M\nn "
        self.assertIn(start, drawn)
        outlines, painted = drawn.split(start)[1].split("\n", 1)
        self.assertEqual(outlines.count(" h"), 12)
        self.assertTrue(painted.startswith("B\nQ\n"))

    def test_masthead_word_is_also_text_that_is_not_painted(self):
        drawn = content(build(Playbill(title="Lorem")), 0)
        self.assertRegex(drawn, r"3 Tr [^()]*\(PLAYBILL\) Tj T\* 0 Tr")
        self.assertEqual(drawn.count("(PLAYBILL)"), 1)

    def test_frame_without_a_poster_starts_126_below_the_top(self):
        drawn = content(build(Playbill(title="Lorem")), 0)
        self.assertIn(f"{rgb('deck')} RG\n1.5 w\nn 18.75 18.75 358.5 466.5 re S", drawn)

    def test_poster_panel_is_filled_dark(self):
        drawn = content(build(Playbill(title="Lorem", poster=jpeg(1000, 1000))), 0)
        self.assertIn(f"{rgb('deck')} rg\nn 18 18 360 468 re f*", drawn)


class TypeTests(SimpleTestCase):
    def test_note_body_is_text_at_13px_and_bios_at_12px(self):
        director = Person("Firstname Lastname", "Director", "Director bio words.")
        pdf = build(Playbill(title="Lorem", note="Note body words.", directors=(director,),
                             company=(Person("Given Familyname", "Crew", "Company bio words."),)))
        runs = {text: (font, size) for page in (1, 2) for text, font, size, _ in text_runs(pdf, page)}
        self.assertEqual(runs["Note body words."], ("BricolageGrotesquePlaybill-Text", px(13)))
        self.assertEqual(runs["Director bio words."], ("BricolageGrotesquePlaybill-Text", px(12)))
        self.assertEqual(runs["Company bio words."], ("BricolageGrotesquePlaybill-Text", px(12)))

    def test_a_last_line_never_holds_one_word(self):
        text = Text("Sit amet consectetur, a play in two acts", style(LEAD, 18, 24))
        text.wrap(px(300), 1000)
        lines = text.blPara.lines
        self.assertEqual(len(lines), 2)
        self.assertGreater(Text.word_count(lines[-1]), 1)


class PageTests(SimpleTestCase):
    def test_a_rule_between_people_but_not_above_the_first(self):
        company = tuple(Person(f"Firstname Lastname{i}", "Crew", "Bio.") for i in range(3))
        drawn = content(build(Playbill(title="Lorem", company=company)), 1)
        self.assertEqual(drawn.count(f"{rgb('soft')} RG\n.75 w\nn 0 "), 2)

    def test_nothing_runs_down_over_the_page_number(self):
        company = tuple(Person(f"Firstname Lastname{i}", "Crew", LOREM * (i % 6), jpeg(600, 600) if i % 2 else None)
                        for i in range(30))
        pdf = build(Playbill(title="Lorem", company=company))
        for page in range(1, len(reader(pdf).pages)):
            *body, number = text_runs(pdf, page)
            self.assertEqual(number[0], str(page + 1))
            number_top = number[3] + 0.992 * number[2]
            for text, _, size, baseline in body:
                self.assertGreater(baseline - 0.31 * size, number_top + px(16) - 0.01, f"{text!r} on page {page + 1}")


class ImageDrawingTests(SimpleTestCase):
    def test_every_photo_is_its_own_picture(self):
        company = (Person("Firstname Lastname", "Crew", "", jpeg(600, 600, (200, 40, 40))),
                   Person("Given Familyname", "Crew", "", jpeg(600, 600, (40, 40, 200))))
        streams = image_streams(build(Playbill(title="Lorem", company=company)))
        self.assertEqual(len({hashlib.sha256(s).digest() for s in streams}), 2)

    def test_a_photo_is_never_stretched(self):
        company = (Person("Firstname Lastname", "Crew", "", jpeg(600, 300)),)
        drawn = content(build(Playbill(title="Lorem", company=company)), 1)
        self.assertIn(f"{fp_str(px(126))} 0 0 {fp_str(px(63))} 0 {fp_str(px(31.5))} cm\n/FormXob", drawn)

    def test_only_jpeg_bytes_count_as_an_image(self):
        out = io.BytesIO()
        Image.new("RGB", (600, 600), (120, 110, 100)).save(out, "PNG")
        self.assertIsNone(image(out.getvalue()))
        self.assertIsNotNone(image(jpeg(600, 600)))
        pdf = build(Playbill(title="Lorem", company=(Person("Firstname Lastname", "Crew", "", out.getvalue()),)))
        self.assertEqual(image_streams(pdf), [])


class TrustTests(SimpleTestCase):
    def test_reportlab_trusts_no_host_and_no_address_scheme(self):
        self.assertIsNone(rl_config.trustedHosts)
        self.assertEqual(rl_config.trustedSchemes, [])

    def test_even_a_data_address_is_refused(self):
        with self.assertRaises(OSError):
            rl_utils.rlUrlRead("data:,lorem")
