from pathlib import Path

from django.conf import settings
from django.test import TestCase

BASE = Path(settings.BASE_DIR)


class PhoneLayoutTests(TestCase):
    """CI has no browser: scripts/check_layout.py measures the pages. These keep its foundations in place."""

    def test_pages_set_the_viewport_for_phones(self):
        response = self.client.get('/login/')
        self.assertContains(response, '<meta name="viewport" content="width=device-width, initial-scale=1">', html=False)

    def test_site_css_keeps_the_phone_breakpoint(self):
        css = (BASE / 'static/stagecraft/site.css').read_text()
        self.assertIn('@media (max-width: 600px)', css)
        self.assertIn('@media (max-width: 700px)', css)
        phone = css.split('@media (max-width: 700px)')[1].split('@media')[0]
        self.assertRegex(phone, r'\.workspace-nav \{[^}]*overflow-x: auto')
