import re
from pathlib import Path

from django.conf import settings
from django.test import TestCase

from .test_brand import split_print_blocks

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


class PrintTests(TestCase):
    """Paper is white, so text that is light or yellow on screen has to end up dark in the print rules."""

    def test_print_rules_leave_lists_links_facts_and_names_dark(self):
        printed = split_print_blocks((BASE / 'static/stagecraft/site.css').read_text())[1]
        rules = re.findall(r'([^{}]+)\{[^}]*?(?<![\w-])color\s*:\s*([^;}]+)', printed)
        for selector in ('main.page li', 'main.page a', 'main.page dd', 'main.page .company-who'):
            colours = [colour.strip() for selectors, colour in rules if selector in [s.strip() for s in selectors.split(',')]]
            self.assertEqual(colours[-1:], ['#000'], selector)
