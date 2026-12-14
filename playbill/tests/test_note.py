import time

from django.test import SimpleTestCase

from playbill.pdf import TEXT, Person, Playbill, Text, build, style

from .helpers import reader

DIRECTOR = Person("Firstname Lastname", "Director", "Lorem ipsum dolor sit amet.")


class NoteLineTests(SimpleTestCase):
    def test_a_typed_line_break_starts_a_new_line(self):
        pdf = build(Playbill(title="Lorem", note="Alpha beta\nGamma delta\n\nEpsilon zeta", directors=(DIRECTOR,)))
        lines = [line.strip() for line in reader(pdf).pages[1].extract_text().splitlines()]
        self.assertIn("Alpha beta", lines)
        self.assertIn("Gamma delta", lines)
        self.assertIn("Epsilon zeta", lines)

    def test_a_note_of_1500_one_letter_lines_builds_quickly(self):
        playbill = Playbill(title="Lorem", note="\n".join(["a"] * 1500), directors=(DIRECTOR,))
        start = time.perf_counter()
        build(playbill)
        self.assertLess(time.perf_counter() - start, 1.5)

    def test_a_line_break_typed_inside_any_text_starts_a_new_line(self):
        text = Text("Alpha beta\nGamma", style(TEXT, 12, 17))
        text.wrap(400, 1000)
        self.assertEqual(len(text.blPara.lines), 2)
