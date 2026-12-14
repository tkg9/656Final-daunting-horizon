from django.contrib.auth import get_user_model
from django.core import mail as django_mail
from django.urls import resolve, reverse

from notices import views

from .base import RESEND, MailTestCase, patch_urlopen


@RESEND
class PasswordResetTests(MailTestCase):
    def test_the_reset_address_is_ours_and_answers_with_the_explanation(self):
        self.assertEqual(reverse("password_reset"), "/password_reset/")
        self.assertEqual(resolve("/password_reset/").func, views.password_reset)
        response = self.client.get("/password_reset/")
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "base.html")
        self.assertContains(response, "StageCraft does not send password reset email.")
        self.assertContains(response, "Sign in with Google")
        self.assertContains(response, "ask the director of your production")
        self.assertContains(response, f'href="{reverse("login")}"')
        self.assertNotContains(response, "<input")
        self.assertNotContains(response, "<form method")

    def test_djangos_other_reset_addresses_answer_with_the_same_explanation(self):
        for url in ["/password_reset/done/", "/reset/MQ/set-password/", "/reset/Mg/abc-123/", "/reset/done/"]:
            with self.subTest(url=url):
                self.assertEqual(resolve(url).func, views.password_reset)
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "StageCraft does not send password reset email.")
                self.assertNotContains(response, "<input")
        self.assertEqual(self.client.post("/reset/done/").status_code, 200)

    def test_posting_an_address_sends_nothing(self):
        get_user_model().objects.create_user("member@stagecraft.stream", email="member@stagecraft.stream", password="pw-123-abc")
        with patch_urlopen() as urlopen:
            response = self.client.post("/password_reset/", {"email": "member@stagecraft.stream"})
        self.assertEqual(response.status_code, 200)
        urlopen.assert_not_called()
        self.assertEqual(django_mail.outbox, [])
