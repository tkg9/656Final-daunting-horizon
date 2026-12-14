from django.test import TestCase
from django.urls import reverse


class PrivacyPageTests(TestCase):
    def test_anyone_can_read_it_without_signing_in(self):
        self.assertEqual(reverse("privacy"), "/privacy/")
        response = self.client.get("/privacy/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<h1>Privacy</h1>", html=True)

    def test_it_says_what_it_does_with_google(self):
        response = self.client.get("/privacy/")
        for text in (
            "the one file you pick and nothing else in your Drive",
            "does not keep the file",
            "keeps no Google password and no Google access",
            "does not use it for advertising and does not sell it",
        ):
            with self.subTest(text=text):
                self.assertContains(response, text)

    def test_the_home_page_and_the_login_page_link_to_it(self):
        for name in ("home", "login"):
            with self.subTest(page=name):
                self.assertContains(self.client.get(reverse(name)), '<a href="/privacy/">Privacy</a>')
