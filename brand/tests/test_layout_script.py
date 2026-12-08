import importlib.util
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

SCRIPT = Path(settings.BASE_DIR) / 'scripts/check_layout.py'


def load_script():
    spec = importlib.util.spec_from_file_location('check_layout', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LayoutScriptHostTests(SimpleTestCase):
    """scripts/check_layout.py types a password into the page, so it must only ever open a local server."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.local_base_url = staticmethod(load_script().local_base_url)

    def test_accepts_local_servers_and_rebuilds_the_url(self):
        self.assertEqual(self.local_base_url('http://127.0.0.1:8765'), 'http://127.0.0.1:8765')
        self.assertEqual(self.local_base_url('http://localhost:8765'), 'http://localhost:8765')
        self.assertEqual(self.local_base_url('http://LOCALHOST:8765/'), 'http://localhost:8765')

    def test_refuses_everything_else(self):
        for url in [
            'https://localhost',
            'file://localhost/x',
            'http://example.com\\@localhost',
            'http://localhost@example.com',
            'http://127.0.0.1.example.com',
            'http://example.com#@localhost',
            'http://[::1]:8765',
            'http://localhost:8765/login/',
            'http://localhost.:8765',
        ]:
            with self.subTest(url=url):
                self.assertIsNone(self.local_base_url(url))
