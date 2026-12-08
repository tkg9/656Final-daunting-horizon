import os
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

PASSWORDS = {"SEED_ADMIN_PASSWORD": "admin-for-this-test", "SEED_MEMBER_PASSWORD": "member-for-this-test"}


def seed():
    out = StringIO()
    call_command("seed", stdout=out)
    return out.getvalue()


def seed_without_passwords():
    with mock.patch.dict(os.environ):
        for name in PASSWORDS:
            os.environ.pop(name, None)
        return seed()


class SeedTests(TestCase):
    @mock.patch.dict(os.environ, PASSWORDS)
    def test_seed_creates_loginable_accounts_and_is_rerunnable(self):
        seed()
        seed()
        self.assertEqual(get_user_model().objects.count(), 2)
        self.assertTrue(self.client.login(username="admin@example.com", password=PASSWORDS["SEED_ADMIN_PASSWORD"]))
        self.assertTrue(self.client.login(username="member@example.com", password=PASSWORDS["SEED_MEMBER_PASSWORD"]))

    def test_new_accounts_have_no_usable_password_when_the_variables_are_missing(self):
        output = seed_without_passwords()
        for user in get_user_model().objects.all():
            self.assertFalse(user.has_usable_password())
        self.assertIn("SEED_ADMIN_PASSWORD is not set", output)
        self.assertIn("SEED_MEMBER_PASSWORD is not set", output)

    def test_existing_passwords_are_kept_when_the_variables_are_missing(self):
        with mock.patch.dict(os.environ, PASSWORDS):
            seed()
        seed_without_passwords()
        self.assertTrue(self.client.login(username="admin@example.com", password=PASSWORDS["SEED_ADMIN_PASSWORD"]))

    def test_login_page_loads(self):
        self.assertEqual(self.client.get("/login/").status_code, 200)
