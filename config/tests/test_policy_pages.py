from django.test import TestCase
from django.urls import reverse


class PolicyPageTests(TestCase):
    def test_anyone_can_read_both_pages_without_signing_in(self):
        for name, path, heading in (("privacy", "/privacy/", "Privacy"), ("terms", "/terms/", "Terms")):
            with self.subTest(page=name):
                self.assertEqual(reverse(name), path)
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, f"<h1>{heading}</h1>", html=True)

    def test_each_page_links_to_the_other(self):
        self.assertContains(self.client.get("/privacy/"), '<a href="/terms/">Terms</a>')
        self.assertContains(self.client.get("/terms/"), '<a href="/privacy/">Privacy</a>')

    def test_the_privacy_page_says_what_it_does_with_google(self):
        response = self.client.get("/privacy/")
        for text in (
            "the one file you pick and nothing else in your Drive",
            "does not keep the file",
            "keeps no Google password and no Google access",
            "does not use it for advertising and does not sell it",
        ):
            with self.subTest(text=text):
                self.assertContains(response, text)

    def test_the_home_page_and_the_login_page_link_to_both(self):
        for name in ("home", "login"):
            with self.subTest(page=name):
                self.assertContains(self.client.get(reverse(name)), '<a href="/privacy/">Privacy</a> · <a href="/terms/">Terms</a>')
