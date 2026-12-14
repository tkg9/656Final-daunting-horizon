from datetime import UTC, datetime, timedelta, timezone

from django.test import SimpleTestCase

from calendar_feed import ics

STAMP = datetime(2026, 12, 13, 9, 30, tzinfo=UTC)


def unfold(text):
    return text.replace("\r\n ", "")


class EscapeTests(SimpleTestCase):
    def test_backslash_semicolon_comma_and_line_breaks_are_escaped(self):
        self.assertEqual(ics.escape_text("a\\b;c,d\ne\r\nf\rg"), "a\\\\b\\;c\\,d\\ne\\nf\\ng")

    def test_backslash_is_escaped_before_the_others(self):
        self.assertEqual(ics.escape_text("\\,"), "\\\\\\,")

    def test_control_characters_are_dropped_and_tabs_kept(self):
        self.assertEqual(ics.escape_text("a\x00b\x0bc\td"), "abc\td")

    def test_other_text_is_left_alone(self):
        self.assertEqual(ics.escape_text("Café: Act 1 🎭"), "Café: Act 1 🎭")


class FoldTests(SimpleTestCase):
    def assert_folded(self, line):
        folded = ics.fold(line)
        pieces = folded.split("\r\n")
        for piece in pieces:
            self.assertLessEqual(len(piece.encode()), 75)
        for piece in pieces[1:]:
            self.assertTrue(piece.startswith(" "))
        self.assertEqual(unfold(folded), line)
        return pieces

    def test_a_short_line_is_unchanged(self):
        self.assertEqual(ics.fold("SUMMARY:Table read"), "SUMMARY:Table read")

    def test_a_line_of_exactly_75_octets_is_unchanged(self):
        self.assertEqual(ics.fold("X" * 75), "X" * 75)

    def test_long_ascii_lines_fold_at_75_octets(self):
        pieces = self.assert_folded("S" * 200)
        self.assertEqual([len(p) for p in pieces], [75, 75, 52])

    def test_multibyte_characters_are_never_split(self):
        for line in ("SUMMARY:" + "é" * 100, "SUMMARY:" + "🎭" * 60, "SUMMARY:x" + "€🎭é" * 40):
            with self.subTest(line=line[:12]):
                pieces = self.assert_folded(line)
                for piece in pieces:
                    piece.encode().decode()

    def test_a_four_octet_character_that_would_cross_75_moves_to_the_next_line(self):
        pieces = self.assert_folded("A" * 73 + "🎭" + "B")
        self.assertEqual(pieces, ["A" * 73, " 🎭B"])


class CalendarTests(SimpleTestCase):
    def event(self, **overrides):
        return {"uid": "rehearsal-1@example.test", "start": datetime(2026, 12, 14, 19, 0, tzinfo=UTC),
                "summary": "Our Town: Table read", "description": "Scenes:\n1 SCENE 1.", **overrides}

    def test_calendar_has_the_required_properties_and_crlf_lines(self):
        text = ics.calendar("Our Town rehearsals", [self.event()], STAMP)
        self.assertTrue(text.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:"))
        self.assertTrue(text.endswith("END:VEVENT\r\nEND:VCALENDAR\r\n"))
        self.assertNotIn("\n", text.replace("\r\n", ""))
        self.assertIn(
            "BEGIN:VEVENT\r\nUID:rehearsal-1@example.test\r\nDTSTAMP:20261213T093000Z\r\nDTSTART:20261214T190000Z\r\n"
            "SUMMARY:Our Town: Table read\r\nDESCRIPTION:Scenes:\\n1 SCENE 1.\r\nEND:VEVENT\r\n", text)

    def test_start_times_are_written_in_utc(self):
        start = datetime(2026, 12, 14, 14, 0, tzinfo=timezone(timedelta(hours=-5)))
        self.assertIn("DTSTART:20261214T190000Z\r\n", ics.calendar("x", [self.event(start=start)], STAMP))

    def test_hostile_titles_still_make_valid_lines(self):
        summary = "Our Town, Act 1; \\ the \"big\" one\nsecond line 🎭" + " very long" * 30
        text = ics.calendar("x", [self.event(summary=summary)], STAMP)
        for line in text.split("\r\n"):
            self.assertLessEqual(len(line.encode()), 75)
        lines = unfold(text).split("\r\n")
        self.assertIn("SUMMARY:" + ics.escape_text(summary), lines)
        self.assertIn("SUMMARY:Our Town\\, Act 1\\; \\\\ the \"big\" one\\nsecond line 🎭 very long", unfold(text))

    def test_an_empty_calendar_has_no_events(self):
        text = ics.calendar("x", [], STAMP)
        self.assertNotIn("VEVENT", text)
        self.assertTrue(text.endswith("END:VCALENDAR\r\n"))
