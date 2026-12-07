import re
from pathlib import Path

from django.conf import settings
from django.test import TestCase

BASE = Path(settings.BASE_DIR)
PHONE_BREAKPOINT = re.compile(r'@media\s*\(\s*max-width\s*:\s*700px\s*\)')


class PhoneLayoutTests(TestCase):
    """CI has no browser: scripts/check_layout.py measures the pages. These keep its foundations in place."""

    def test_pages_set_the_viewport_for_phones(self):
        html = self.client.get('/login/').content.decode()
        viewport = re.search(r'<meta[^>]*name=["\']viewport["\'][^>]*>', html)
        self.assertIsNotNone(viewport)
        self.assertIn('width=device-width', viewport.group(0))

    def test_site_css_keeps_the_phone_breakpoint(self):
        css = (BASE / 'static/stagecraft/site.css').read_text()
        self.assertRegex(css, r'@media\s*\(\s*max-width\s*:\s*600px\s*\)')
        self.assertRegex(css, PHONE_BREAKPOINT)
        phone = PHONE_BREAKPOINT.split(css)[1].split('@media')[0]
        self.assertRegex(phone, r'\.workspace-nav\s*\{[^}]*overflow-x\s*:\s*auto')
