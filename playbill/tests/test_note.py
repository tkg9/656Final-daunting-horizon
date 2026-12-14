import time

from django.test import SimpleTestCase

from playbill.pdf import TEXT, Person, Playbill, Text, build, style

from .helpers import reader, text_runs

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


LOREM = ("Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor incididunt ut labore et "
         "dolore magna aliqua. Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex "
         "ea commodo consequat. Duis aute irure dolor in reprehenderit in voluptate velit esse cillum dolore eu fugiat "
         "nulla pariatur. Excepteur sint occaecat cupidatat non proident, sunt in culpa qui officia deserunt mollit "
         "anim id est laborum. ")


def lorem(length):
    return (LOREM * (length // len(LOREM) + 1))[:length].rsplit(" ", 1)[0] + "."


class NotePageTests(SimpleTestCase):
    def note_pages(self, note, bio="Lorem ipsum dolor sit amet."):
        """For each page of the note section: (has the heading, has note text, has the signature)."""
        pdf = build(Playbill(title="Lorem", note=note, directors=(Person("Firstname Lastname", "Director", bio),)))
        pages = []
        for number in range(1, len(reader(pdf).pages)):
            runs = text_runs(pdf, number)
            pages.append((any(text == "DIRECTOR'S NOTE" for text, *_ in runs),
                          any(font.endswith("-Text") and size == 9.75 for _, font, size, _ in runs),
                          any(font.endswith("-Signature") for _, font, _, _ in runs)))
        return pages

    def assert_well_paged(self, note, bio="Lorem ipsum dolor sit amet."):
        for number, (heading, text, signature) in enumerate(self.note_pages(note, bio), start=2):
            self.assertTrue(text, f"page {number} has no note text (heading={heading}, signature={signature})")

    def test_one_paragraph_notes_never_leave_a_heading_or_signature_alone(self):
        for length in (1300, 1800, 2200):
            with self.subTest(length=length):
                self.assert_well_paged(lorem(length))

    def test_three_paragraphs_under_a_long_director_bio(self):
        self.assert_well_paged("\n\n".join([lorem(700), lorem(600), lorem(500)]), bio=lorem(300))

    def test_every_length_from_600_to_3000_characters(self):
        for length in range(600, 3001, 100):
            with self.subTest(length=length):
                self.assert_well_paged(lorem(length))
                self.assert_well_paged("\n\n".join([lorem(length // 2), lorem(length // 2)]), bio=lorem(300))


class SeveralDirectorsTests(SimpleTestCase):
    def assert_all_printed(self, directors):
        pdf = build(Playbill(title="Lorem", note=lorem(600), directors=directors))
        text = "".join("".join(page.extract_text().split()) for page in reader(pdf).pages[1:])
        for director in directors:
            self.assertIn("".join(director.name.split()), text)

    def test_two_directors_with_unbroken_301_character_names(self):
        self.assert_all_printed(tuple(Person(letter * 301, "Director") for letter in "WM"))

    def test_forty_directors(self):
        self.assert_all_printed(tuple(Person(f"Firstname{i} Lastname{i}", "Director") for i in range(40)))
