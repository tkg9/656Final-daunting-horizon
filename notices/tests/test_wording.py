import re
from datetime import datetime, timezone as dt_timezone

from django.core import mail as django_mail
from django.urls import reverse

from notices import wording
from productions.models import Rehearsal

from .base import MailTestCase

LINK = re.compile(r"(?i)https?:|www\.|://|\b[a-z0-9-]+\.[a-z]{2,}\b|<[a-z]")
URGENT = re.compile(r"(?i)urgent|immediately|act now|expires? (today|soon)|right away|asap|!")


class WordingTests(MailTestCase):
    def all_messages(self, title):
        self.production.title = title
        self.production.save()
        rehearsal = Rehearsal(production=self.production, title="Run at www.example.org", starts_at=datetime(2027, 1, 2, 3, 4, tzinfo=dt_timezone.utc))
        director = self.users["director"]
        return [
            wording.company_notice(self.production, "Actor", director),
            wording.invitation(self.production, "Actor", director),
            (wording.call_subject(self.production), wording.call_body(self.production, rehearsal, director, [], ["MAYA.COM"])),
        ]

    def test_no_message_has_a_link_html_or_urgency_even_with_link_like_typed_text(self):
        for title in ["Our Town", "Claim it at https://evil.example.com/x now", "Visit WWW.EVIL.CO.UK", "Write to boss@evil.example"]:
            for subject, body in self.all_messages(title):
                with self.subTest(title=title, subject=subject):
                    self.assertIsNone(LINK.search(body.replace("stagecraft dot stream", "")), body)
                    self.assertIsNone(LINK.search(subject), subject)
                    self.assertIsNone(URGENT.search(body), body)
                    self.assertIn("StageCraft, at stagecraft dot stream", body)

    def test_link_like_text_is_spelled_out_not_dropped(self):
        self.assertEqual(wording.plain("See evil.example.com"), "See evil dot example dot com")
        self.assertEqual(wording.plain("http://x.io/a"), "x dot io/a")
        self.assertEqual(wording.plain("ftp://files"), "files")
        self.assertEqual(wording.plain("Mr. Smith Goes"), "Mr. Smith Goes")

    def test_a_dot_between_letters_in_any_script_is_spelled_out(self):
        self.assertEqual(wording.plain("www.bücher.de"), "www dot bücher dot de")
        self.assertEqual(wording.plain("\u0440\u0430\u0443\u0440\u0430l.com/login"), "\u0440\u0430\u0443\u0440\u0430l dot com/login")
        self.assertEqual(wording.plain("\u043f\u0440\u0438\u043c\u0435\u0440.\u0440\u0444"), "\u043f\u0440\u0438\u043c\u0435\u0440 dot \u0440\u0444")
        self.assertEqual(wording.plain("x1.io"), "x1 dot io")

    def test_a_dot_between_digits_stays(self):
        self.assertEqual(wording.plain("Act 2.1 at 7.30"), "Act 2.1 at 7.30")

    def test_subjects_are_one_line_with_the_title_and_nothing_personal(self):
        for subject, _ in self.all_messages("Our\nTown"):
            with self.subTest(subject=subject):
                self.assertTrue(subject.startswith("Our Town: "))
                self.assertNotIn("\n", subject)
                self.assertNotIn("director", subject)

    def test_the_company_page_names_email_in_its_add_form(self):
        self.client.force_login(self.users["director"])
        page = self.client.get(reverse("company", args=[self.pk]))
        self.assertContains(page, "they get one email saying so")
        self.assertNotContains(page, "No email is sent")
        self.assertEqual(django_mail.outbox, [])
