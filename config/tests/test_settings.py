import logging
import os
import runpy
import socket
import subprocess
import sys
import urllib.request
from io import StringIO

from django.conf import settings
from django.db import connection
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import path

from config.test_runner import NetworkBlocked, is_local


def broken(request):
    raise RuntimeError("deliberate failure for the logging test")


urlpatterns = [path("broken/", broken)]


def manage_check(**env):
    clean = {k: v for k, v in os.environ.items() if k not in ("DEBUG", "SECRET_KEY", "DATABASE_URL")}
    return subprocess.run(
        [sys.executable, "manage.py", "check"], cwd=settings.BASE_DIR, env={**clean, **env}, capture_output=True, text=True,
    )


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

    def test_a_slow_request_does_not_block_the_others(self):
        config = runpy.run_path(str(settings.BASE_DIR / "gunicorn.conf.py"))
        self.assertGreater(config["threads"], 1)


class SecretKeyTests(SimpleTestCase):
    def test_refuses_to_start_with_debug_off_and_the_development_key(self):
        result = manage_check(DEBUG="0")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Set SECRET_KEY when DEBUG is off.", result.stderr)

    def test_refuses_to_start_with_debug_off_and_an_empty_key(self):
        result = manage_check(DEBUG="0", SECRET_KEY="")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Set SECRET_KEY when DEBUG is off.", result.stderr)

    def test_starts_with_debug_off_and_a_real_key(self):
        result = manage_check(DEBUG="0", SECRET_KEY="a-key-for-this-test-only")
        self.assertEqual(result.returncode, 0, result.stderr)


class NetworkTests(SimpleTestCase):
    OUTSIDE = "192.0.2.1"

    def test_a_test_cannot_connect_to_another_machine(self):
        with self.assertRaises(NetworkBlocked):
            socket.create_connection((self.OUTSIDE, 443), timeout=1)

    def test_an_unmocked_http_call_fails_instead_of_reaching_the_service(self):
        with self.assertRaises(NetworkBlocked):
            urllib.request.urlopen(f"http://{self.OUTSIDE}/", timeout=1)

    def test_this_machine_is_allowed(self):
        for address in (("127.0.0.1", 5432), ("localhost", 5432), ("::1", 5432, 0, 0)):
            self.assertTrue(is_local(address), address)
        for address in ((self.OUTSIDE, 443), ("openrouter.ai", 443), ("127.0.0.1.example.com", 80)):
            self.assertFalse(is_local(address), address)
