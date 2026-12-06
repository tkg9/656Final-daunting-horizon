import logging
import runpy
import sys
from io import StringIO

from django.conf import settings
from django.db import connection
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import path


def broken(request):
    raise RuntimeError("deliberate failure for the logging test")


urlpatterns = [path("broken/", broken)]


class DatabaseTests(TestCase):
    def test_connections_are_checked_before_reuse(self):
        self.assertTrue(connection.settings_dict["CONN_HEALTH_CHECKS"])
        self.assertEqual(connection.settings_dict["CONN_MAX_AGE"], 600)



class LoggingTests(SimpleTestCase):
    def stdout_handler(self):
        handlers = [h for h in logging.getLogger("django").handlers if isinstance(h, logging.StreamHandler)]
        self.assertEqual(len(handlers), 1)
        return handlers[0]

    def test_django_logs_go_to_stdout(self):
        self.assertIn(self.stdout_handler().stream, (sys.stdout, sys.__stdout__))

    @override_settings(ROOT_URLCONF=__name__, DEBUG=False)
    def test_a_server_error_is_written_to_the_log(self):
        handler, captured = self.stdout_handler(), StringIO()
        original = handler.setStream(captured)
        try:
            response = Client(raise_request_exception=False).get("/broken/")
        finally:
            handler.setStream(original)
        self.assertEqual(response.status_code, 500)
        self.assertIn("ERROR django.request Internal Server Error: /broken/", captured.getvalue())
        self.assertIn("deliberate failure for the logging test", captured.getvalue())

    def test_access_log_goes_to_stdout_without_the_query_string(self):
        config = runpy.run_path(str(settings.BASE_DIR / "gunicorn.conf.py"))
        self.assertEqual(config["accesslog"], "-")
        for field in ("%(q)s", "%(r)s"):
            self.assertNotIn(field, config["access_log_format"])
