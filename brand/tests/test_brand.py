import re
from pathlib import Path

from django.conf import settings
from django.template import Context, Template, TemplateSyntaxError
from django.test import SimpleTestCase

from brand.assets import ICON_NAMES
from brand.headers import add_cors_headers

BASE = Path(settings.BASE_DIR)
TEMPLATE_ROOTS = [BASE / 'templates', *BASE.glob('*/templates')]
STANDALONE_PAGES = {'abtest/page.html'}
LAYOUTS = {'productions/_workspace.html'}
HEX = re.compile(r'#[0-9a-fA-F]{3,8}\b')


def is_partial(name):
    """A template whose file name starts with an underscore is included by a page, unless it is a layout."""
    return name.rsplit('/', 1)[-1].startswith('_') and name not in LAYOUTS


def page_templates():
    for root in TEMPLATE_ROOTS:
        for path in root.rglob('*.html'):
            name = path.relative_to(root).as_posix()
            if not name.startswith('brand/'):
                yield name, path.read_text()


def split_print_blocks(css):
    """The CSS outside the print blocks, then the CSS inside them."""
    printed = ''
    while (match := re.search(r'@media print\s*{', css)):
        depth, end = 1, match.end()
        while depth:
            depth += {'{': 1, '}': -1}.get(css[end], 0)
            end += 1
        printed += css[match.end():end - 1]
        css = css[:match.start()] + css[end:]
    return css, printed


def render(source):
    return Template(source).render(Context())


class TagTests(SimpleTestCase):
    def test_icon_points_at_the_brand_file(self):
        html = render('{% icon "cue" %}')
        self.assertIn('/static/brand/icons/cue.svg', html)
        self.assertIn('aria-hidden="true"', html)

    def test_unknown_icon_fails_loudly(self):
        with self.assertRaises(TemplateSyntaxError):
            render('{% icon "nope" %}')

    def test_action_and_tape(self):
        self.assertInHTML('<span class="tape standby">Late</span>', render('{% tape "Late" "standby" %}'))
        html = render('{% action "/x/" "Cue sheet" "cue-sheet" %}')
        self.assertIn('class="action" href="/x/"', html)
        self.assertIn('cue-sheet.svg', html)
        with self.assertRaises(TemplateSyntaxError):
            render('{% tape "x" "purple" %}')

    def test_page_header_escapes_text(self):
        html = Template('{% page_header title lead="Lead" back_url="/p/" back_label="Back to production" %}').render(Context({'title': '<b>Hi</b>'}))
        self.assertIn('&lt;b&gt;Hi&lt;/b&gt;', html)
        self.assertIn('Back to production', html)


class BrandRuleTests(SimpleTestCase):
    """Rules from docs/building-pages.md, so new pages pick up the brand."""

    def test_pages_extend_the_base_layout(self):
        for name, source in page_templates():
            if name == 'base.html' or name in STANDALONE_PAGES or is_partial(name):
                continue
            parents = ['base.html', *LAYOUTS]
            with self.subTest(template=name):
                self.assertTrue(any(f'{{% extends "{parent}" %}}' in source for parent in parents))

    def test_partials_are_fragments(self):
        for name, source in page_templates():
            if is_partial(name):
                with self.subTest(template=name):
                    self.assertNotRegex(source, r'(?i)<html|<body|{%\s*extends', 'a partial is a fragment, never a whole page')

    def test_templates_use_tokens_not_hex_colours(self):
        for name, source in page_templates():
            source = source.replace('content="#0E0E10"', '')
            with self.subTest(template=name):
                self.assertEqual(HEX.findall(source), [])

    def test_site_css_uses_tokens_outside_print(self):
        css = (BASE / 'static/stagecraft/site.css').read_text()
        self.assertEqual(HEX.findall(split_print_blocks(css)[0]), [])

    def test_icons_named_in_templates_exist(self):
        for name, source in page_templates():
            for icon_name in re.findall(r'{%\s*icon\s+"([^"]+)"', source):
                with self.subTest(template=name, icon=icon_name):
                    self.assertIn(icon_name, ICON_NAMES)

    def test_brand_files_are_shareable_across_origins(self):
        headers = {}
        add_cors_headers(headers, '', '/static/brand/fonts/DMMono-Regular.woff2')
        self.assertEqual(headers['Access-Control-Allow-Origin'], '*')
        headers = {}
        add_cors_headers(headers, '', '/static/stagecraft/site.css')
        self.assertNotIn('Access-Control-Allow-Origin', headers)
