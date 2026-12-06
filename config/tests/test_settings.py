from django.db import connection
from django.test import TestCase


class DatabaseTests(TestCase):
    def test_connections_are_checked_before_reuse(self):
        self.assertTrue(connection.settings_dict["CONN_HEALTH_CHECKS"])
        self.assertEqual(connection.settings_dict["CONN_MAX_AGE"], 600)

