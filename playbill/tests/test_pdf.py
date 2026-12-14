from unittest import mock

from django.test import SimpleTestCase
from PIL import Image

from playbill.pdf import COLOR, Person, Playbill, build, initials, wrap_words

from .helpers import jpeg, page_texts, pages_with, reader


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
