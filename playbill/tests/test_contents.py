import datetime
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.urls import reverse
from reportlab.lib import utils as rl_utils

from playbill import pdf
from playbill.views import show_dates
from productions.models import Character, Membership, ProgramEntry, Production, Scene

from .helpers import PlaybillTestCase, image_filters, jpeg, page_texts, pages_with, reader

LOREM = ("Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor incididunt ut labore et dolore "
         "magna aliqua. Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea commodo "
         "consequat. Duis aute irure dolor in reprehenderit in voluptate velit esse cillum dolore eu fugiat nulla pariatur. ")


class ContentTestCase(PlaybillTestCase):
    def setUp(self):
        super().setUp()
        self.production.venue = "Venue Name"
        self.production.tagline = "Sit amet consectetur"
        self.production.opening_date = datetime.date(2026, 12, 12)
        self.production.closing_date = datetime.date(2026, 12, 20)
        self.production.director_note = "First paragraph of the note.\n\nSecond paragraph of the note."
        self.production.save()
        ProgramEntry.objects.create(membership=self.members["director"], bio="Directs things.", photo=jpeg(600, 600))
        self.scene = Scene.objects.create(production=self.production, number=1, heading="Scene 1", text="LOREM. Hello.")

    def cast(self, name, member, scene_number=None):
        character = Character.objects.create(production=self.production, name=name, actor=member)
        if scene_number is not None:
            scene = Scene.objects.get_or_create(
                production=self.production, number=scene_number, defaults={"heading": f"Scene {scene_number}", "text": "X."},
            )[0]
            scene.characters.add(character)
        return character


class PageTests(ContentTestCase):
    def test_every_page_is_five_and_a_half_by_eight_and_a_half_inches(self):
        self.production.director_note = LOREM * 25
        self.production.save()
        pages = reader(self.download()).pages
        self.assertGreater(len(pages), 4)
        for i, page in enumerate(pages):
            with self.subTest(page=i + 1):
                self.assertEqual((float(page.mediabox.width), float(page.mediabox.height)), (396.0, 612.0))

    def test_cover_note_cast_and_team_then_company_in_that_order(self):
        self.cast("Lorem", self.members["actor"], scene_number=1)
        texts = self.texts()
        self.assertEqual(pages_with(texts, pdf.MASTHEAD), [0])
        self.assertEqual(pages_with(texts, "DIRECTOR'S NOTE"), [1])
        self.assertEqual(pages_with(texts, "THE CAST"), [2])
        self.assertEqual(pages_with(texts, "TEAM AND CREW"), [2])
        self.assertEqual(pages_with(texts, "THE COMPANY"), [3])
        self.assertEqual(pages_with(texts, "Placeholder Crew CREW"), [len(texts) - 1])

    def test_every_page_after_the_cover_has_the_running_head_and_its_number(self):
        texts = self.texts()
        for number, text in enumerate(texts[1:], start=2):
            with self.subTest(page=number):
                self.assertTrue(text.startswith("LOREM IPSUM DOLOR VENUE NAME"))
                self.assertRegex(text, rf"\b{number}\b")
        self.assertNotIn("LOREM IPSUM DOLOR VENUE NAME", texts[0])


class CoverTests(ContentTestCase):
    def test_masthead_is_playbill(self):
        self.assertEqual(pdf.MASTHEAD, "PLAYBILL")
        self.assertTrue(self.texts()[0].startswith("PLAYBILL"))

    def test_with_a_poster_the_cover_shows_it_instead_of_the_title(self):
        self.production.set_poster(jpeg(1200, 1800), self.users["director"])
        content = self.download()
        cover = reader(content).pages[0]
        self.assertEqual(image_filters(cover), ["/DCTDecode"])
        self.assertEqual(page_texts(content)[0].replace(" ", ""), pdf.MASTHEAD + "VENUENAME")

    def test_without_a_poster_the_cover_shows_title_tagline_director_and_dates(self):
        content = self.download()
        self.assertEqual(image_filters(reader(content).pages[0]), [])
        cover = page_texts(content)[0]
        for text in [pdf.MASTHEAD, "VENUE NAME", "LOREM IPSUM DOLOR", "Sit amet consectetur",
                     "DIRECTED BY PLACEHOLDER DIRECTOR", "DECEMBER 12 TO 20, 2026"]:
            with self.subTest(text=text):
                self.assertIn(text, cover)

    def test_without_a_venue_the_line_is_left_out(self):
        self.production.venue = ""
        self.production.save()
        texts = self.texts()
        self.assertNotIn("VENUE", " ".join(texts))
        self.assertTrue(texts[1].startswith("LOREM IPSUM DOLOR 2"))

    def test_without_tagline_dates_or_director_those_lines_are_left_out(self):
        Production.objects.filter(pk=self.production.pk).update(tagline="", opening_date=None, closing_date=None)
        self.members["director"].role = "stage_manager"
        self.members["director"].save()
        cover = self.texts()[0]
        self.assertEqual(cover.replace(" ", ""), pdf.MASTHEAD + "VENUENAMELOREMIPSUMDOLOR")

    def test_a_long_title_shrinks_and_is_never_cut(self):
        words = [f"Word{i}" for i in range(24)]
        self.production.title = " ".join(words) + " Supercalifragilisticexpialidocious"
        self.assertLessEqual(len(self.production.title), self.production._meta.get_field("title").max_length)
        self.production.save()
        cover = self.texts()[0]
        for word in [*words, "Supercalifragilisticexpialidocious"]:
            self.assertIn(word.upper(), cover)


class NoteTests(ContentTestCase):
    def test_note_page_has_the_directors_photo_name_bio_and_note(self):
        content = self.download()
        note = page_texts(content)[1]
        for text in ["Placeholder Director", "DIRECTOR", "Directs things.", "First paragraph of the note.",
                     "Second paragraph of the note."]:
            self.assertIn(text, note)
        self.assertEqual(image_filters(reader(content).pages[1]), ["/DCTDecode"])

    def test_signed_with_the_directors_name(self):
        self.assertTrue(self.texts()[1].endswith("Second paragraph of the note. Placeholder Director"))

    def test_with_no_note_the_page_is_left_out(self):
        self.production.director_note = ""
        self.production.save()
        texts = self.texts()
        self.assertEqual(pages_with(texts, "DIRECTOR'S NOTE"), [])
        self.assertEqual(pages_with(texts, "TEAM AND CREW"), [1])
        self.assertEqual(pages_with(texts, "THE COMPANY"), [2])

    def test_a_long_note_runs_on_to_a_second_page(self):
        self.production.director_note = "\n\n".join([LOREM * 2] * 3 + ["Lastparagraph closes the note."])
        self.production.save()
        texts = self.texts()
        self.assertEqual(pages_with(texts, "DIRECTOR'S NOTE"), [1])
        self.assertEqual(pages_with(texts, "Lastparagraph closes the note."), [2])
        self.assertIn("Placeholder Director", texts[2])
        self.assertIn("TEAM AND CREW", texts[3])

    def test_with_more_than_one_director_their_names_and_no_photo_or_bio(self):
        self.add_member("second@example.com", "director", "Another", "Placeholder", bio="Second bio.", photo=jpeg(600, 600))
        content = self.download()
        note = page_texts(content)[1]
        self.assertIn("Another Placeholder and Placeholder Director", note)
        self.assertIn("DIRECTORS", note)
        self.assertNotIn("Directs things.", note)
        self.assertNotIn("Second bio.", note)
        self.assertEqual(image_filters(reader(content).pages[1]), [])

    def test_director_with_no_photo_gets_the_initials_block(self):
        ProgramEntry.objects.filter(membership=self.members["director"]).update(photo=None)
        content = self.download()
        self.assertEqual(image_filters(reader(content).pages[1]), [])
        self.assertIn("PD Placeholder Director", page_texts(content)[1])


class CastPageTests(ContentTestCase):
    def test_characters_in_order_of_first_appearance(self):
        self.cast("Zed", self.members["actor"], scene_number=1)
        crew_actor = self.add_member("player@example.com", "actor", "Given", "Familyname")
        self.cast("Amy", crew_actor, scene_number=2)
        self.cast("Bea", self.members["actor"], scene_number=2)
        cast_page = self.texts()[2]
        self.assertIn("THE CAST IN ORDER OF APPEARANCE ZED Placeholder Actor AMY Given Familyname BEA Placeholder Actor", cast_page)

    def test_by_name_without_the_order_line_when_scenes_do_not_give_it(self):
        self.cast("Zed", self.members["actor"], scene_number=1)
        self.cast("Amy", self.members["actor"])
        cast_page = self.texts()[2]
        self.assertIn("THE CAST AMY Placeholder Actor ZED Placeholder Actor", cast_page)
        self.assertNotIn("ORDER OF APPEARANCE", cast_page)

    def test_uncast_characters_are_not_listed(self):
        self.cast("Ghost", None, scene_number=1)
        self.assertNotIn("GHOST", self.texts()[2])

    def test_team_and_crew_by_role_then_name(self):
        self.add_member("crew2@example.com", "crew", "Aaa", "Placeholder")
        self.add_member("director2@example.com", "director", "Zzz", "Placeholder")
        team = self.texts()[2].split("TEAM AND CREW", 1)[1]
        self.assertIn(
            "DIRECTOR Placeholder Director DIRECTOR Zzz Placeholder EXECUTIVE PRODUCER Placeholder ExecutiveProducer "
            "STAGE MANAGER Placeholder StageManager CREW Aaa Placeholder CREW Placeholder Crew", team)
        self.assertNotIn("Placeholder Actor", team)


class CompanyTests(ContentTestCase):
    def company(self):
        texts = self.texts()
        start = pages_with(texts, "THE COMPANY")[0]
        return " ".join(texts[start:])

    def test_cast_first_then_director_executive_producer_stage_manager_crew_by_name(self):
        self.add_member("a2@example.com", "actor", "Aaa", "Placeholder")
        self.add_member("c2@example.com", "crew", "Aaa", "Crewmember")
        self.add_member("e2@example.com", "executive_producer", "Zzz", "Producer")
        company = self.company()
        order = ["Aaa Placeholder", "Placeholder Actor", "Placeholder Director", "Placeholder ExecutiveProducer",
                 "Zzz Producer", "Placeholder StageManager", "Aaa Crewmember", "Placeholder Crew"]
        positions = [company.index(name) for name in order]
        self.assertEqual(positions, sorted(positions))

    def test_names_sort_without_regard_to_capitals(self):
        self.add_member("c3@example.com", "crew", "Bob", "Placeholder")
        self.add_member("c4@example.com", "crew", "alice", "Placeholder")
        company = self.company()
        self.assertLess(company.index("alice Placeholder"), company.index("Bob Placeholder"))

    def test_a_bio_of_line_breaks_adds_no_pages(self):
        self.client.force_login(self.users["actor"])
        bio_url = reverse("program-entry-bio", args=[self.production.pk])
        self.client.post(bio_url, {"bio": "x y"})
        plain = len(self.texts())
        self.client.force_login(self.users["actor"])
        self.client.post(bio_url, {"bio": "x" + "\n" * 493 + "   \t y"})
        self.assertEqual(len(ProgramEntry.objects.get(membership=self.members["actor"]).bio), 500)
        texts = self.texts()
        self.assertEqual(len(texts), plain)
        self.assertIn("x y", " ".join(texts))

    def test_cast_members_show_their_characters_others_their_role(self):
        self.cast("Lorem", self.members["actor"], scene_number=1)
        self.cast("Ipsum", self.members["actor"], scene_number=2)
        self.add_member("uncast@example.com", "actor", "Uncast", "Placeholder")
        company = self.company()
        self.assertIn("Placeholder Actor LOREM, IPSUM", company)
        self.assertIn("Uncast Placeholder ACTOR", company)
        self.assertIn("Placeholder StageManager STAGE MANAGER", company)

    def test_names_never_show_an_email_address(self):
        self.add_member("no.name@example.com", "crew")
        texts = self.texts()
        self.assertIn("no.name CREW", " ".join(texts))
        self.assertNotIn("@", " ".join(texts))
        self.assertNotIn("example.com", " ".join(texts))

    def test_another_productions_people_never_appear(self):
        other = Production.objects.create(title="Other Show", created_by=self.users["crew"])
        stranger = self.add_member("stranger@example.com", "actor", "Stranger", "Elsewhere", bio="Elsewhere bio.",
                                   photo=jpeg(600, 600), production=other)
        Character.objects.create(production=other, name="Outsider Role", actor=stranger)
        Membership.objects.create(production=other, user=self.users["actor"], role="crew")
        joined = " ".join(self.texts())
        for text in ["Stranger", "Elsewhere", "OUTSIDER ROLE", "Other Show".upper()]:
            self.assertNotIn(text, joined)

    def test_no_entry_is_split_across_pages_in_a_company_of_60(self):
        for i in range(55):
            bio = (LOREM * 3)[: (i * 37) % 480] + f" Endmark{i:02d}."
            self.add_member(f"m{i}@example.com", "actor" if i % 3 else "crew", "Person", f"Number{i:02d}",
                            bio=bio, photo=jpeg(600, 600) if i % 4 else None)
        texts = self.texts()
        start = pages_with(texts, "THE COMPANY")[0]
        self.assertGreater(len(texts) - start, 5)
        for i in range(55):
            with self.subTest(member=i):
                name_pages = pages_with(texts[start:], f"Person Number{i:02d}")
                self.assertEqual(len(name_pages), 1)
                self.assertEqual(pages_with(texts[start:], f"Endmark{i:02d}."), name_pages)

    def test_awkward_cases_of_the_board(self):
        long_name = self.add_member("long@example.com", "actor", "Firstname Middlename", "Lastname-Hyphenated de la Familyname",
                                    bio=(LOREM * 3)[:499] + "Z", photo=jpeg(600, 600))
        for name in ["Adipiscing", "Elit", "Tempor", "Ensemble"]:
            self.cast(name, long_name, scene_number=1)
        self.add_member("gf@example.com", "crew", "Given", "Familyname", bio="Lorem ipsum dolor sit amet.")
        self.add_member("nobio@example.com", "executive_producer", "Firstname", "Nobio", photo=jpeg(600, 600))
        self.add_member("broken@example.com", "crew", "Broken", "Photo", bio="Has odd bytes.", photo=b"\xff\xd8jpeg-bytes")
        company = self.company()
        self.assertIn("Firstname Middlename Lastname- Hyphenated de la Familyname ADIPISCING, ELIT, TEMPOR, ENSEMBLE", company)
        self.assertIn("eiusmod tempor", company)
        self.assertIn("GF Given Familyname CREW Lorem ipsum dolor sit amet.", company)
        self.assertIn("Firstname Nobio EXECUTIVE PRODUCER", company)
        self.assertIn("BP Broken Photo CREW Has odd bytes.", company)

    def test_a_company_of_60_with_photos_makes_a_file(self):
        for i in range(55):
            self.add_member(f"m{i}@example.com", "actor", "Person", f"Number{i:02d}", bio=LOREM[:300], photo=jpeg(600, 600))
        content = self.download()
        self.assertGreater(len(reader(content).pages), 12)


class HostileTextTests(ContentTestCase):
    HOSTILE = ('<img src="/etc/passwd"/> <b>bold</b> &amp; <font color="red">x</font> '
               '<a href="http://example.net/x">link</a> <img src="https://example.net/x.png" width="9" height="9"/>')

    def test_markup_typed_anywhere_prints_as_typed_and_opens_nothing(self):
        Production.objects.filter(pk=self.production.pk).update(
            title=f"T {self.HOSTILE}"[:200], venue=f"V {self.HOSTILE}"[:200], tagline=f"G {self.HOSTILE}"[:200],
            director_note=f"N {self.HOSTILE}\n\nSecond {self.HOSTILE}",
        )
        ProgramEntry.objects.filter(membership=self.members["director"]).update(bio=f"B {self.HOSTILE}")
        user = self.users["actor"]
        user.first_name, user.last_name = "F <b>x</b>", '<img src="/etc/hosts"/>'
        user.save()
        self.cast(f"C {self.HOSTILE}"[:80], self.members["actor"], scene_number=1)
        pdf.build(pdf.Playbill(title="warm up", company=(pdf.Person("A B", "Crew"),)))

        opened = []
        real_open, real_open_for_read = open, rl_utils.open_for_read

        def watch_open(file, *args, **kwargs):
            opened.append(file)
            return real_open(file, *args, **kwargs)

        def watch_open_for_read(name, *args, **kwargs):
            if not hasattr(name, "read"):
                opened.append(name)
            return real_open_for_read(name, *args, **kwargs)

        with mock.patch("builtins.open", watch_open), \
                mock.patch.object(rl_utils, "open_for_read", watch_open_for_read), \
                mock.patch.object(rl_utils, "rlUrlRead", side_effect=AssertionError("ReportLab fetched an address")):
            content = self.download()
        self.assertEqual(opened, [])

        joined = " ".join(page_texts(content))
        self.assertIn('B <img src="/etc/passwd"/> <b>bold</b> &amp; <font color="red">x</font>', joined)
        self.assertIn('N <img src="/etc/passwd"/>', joined)
        self.assertIn('G <img src="/etc/passwd"/>', joined)
        self.assertIn('F <b>x</b> <img src="/etc/hosts"/>', joined)
        self.assertIn('<IMG SRC="/ETC/PASSWD"/>', joined)
        for page in reader(content).pages:
            self.assertEqual([f for f in image_filters(page) if f != "/DCTDecode"], [])
            self.assertNotIn("/Annots", page)


class FontTests(ContentTestCase):
    def test_every_font_is_embedded_and_is_one_of_the_brand_cuts(self):
        brand = {path.stem.replace("BricolageGrotesque-", "BricolageGrotesquePlaybill-")
                 for path in (Path(settings.BASE_DIR) / "visual-brand/fonts/pdf").glob("*.ttf")}
        seen = set()
        for page in reader(self.download()).pages:
            for font in page["/Resources"]["/Font"].values():
                font = font.get_object()
                name = str(font["/BaseFont"]).split("+", 1)[-1]
                with self.subTest(font=name):
                    self.assertIn(name, brand)
                    self.assertIn("/FontFile2", font["/FontDescriptor"].get_object())
                seen.add(name)
        self.assertTrue({"BricolageGrotesquePlaybill-Heading", "DMMono-Regular", "BricolageGrotesquePlaybill-Text"} <= seen)


class DateTests(PlaybillTestCase):
    def test_dates_read_like_the_board(self):
        d = datetime.date
        cases = [
            ((d(2026, 12, 12), d(2026, 12, 20)), "December 12 to 20, 2026"),
            ((d(2026, 11, 28), d(2026, 12, 6)), "November 28 to December 6, 2026"),
            ((d(2026, 12, 28), d(2027, 1, 3)), "December 28, 2026 to January 3, 2027"),
            ((d(2026, 12, 12), d(2026, 12, 12)), "December 12, 2026"),
            ((d(2026, 12, 12), None), "Opens December 12, 2026"),
            ((None, d(2026, 12, 20)), "Closes December 20, 2026"),
            ((None, None), ""),
        ]
        for args, expected in cases:
            with self.subTest(args=args):
                self.assertEqual(show_dates(*args), expected)
