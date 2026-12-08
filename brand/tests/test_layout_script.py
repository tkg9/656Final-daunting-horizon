import contextlib
import importlib.util
import io
import os
import sys
from pathlib import Path
from unittest import mock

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


BASE = 'http://127.0.0.1:8765'
DIRECTOR = ('admin@example.com', 'director-pw')
ACTOR = ('member@example.com', 'actor-pw')
# What the fake site shows: selector -> (the path the page must end with, the href of the element found).
ELEMENTS = {
    '#script-import': ('/productions/1/script/', None),
    'main a[href*="/attendance/"]': ('/productions/1/rehearsals/', '/productions/1/rehearsals/5/attendance/'),
    'main input[name=scenes]': ('/productions/1/rehearsals/', None),
    'main .error-summary': ('/productions/1/rehearsals/', None),
    'main a[aria-label^="Edit "]': ('/productions/1/items/', '/productions/1/items/3/'),
    'main a[href$="/remove/"]': ('/productions/1/items/3/', '/productions/1/items/3/remove/'),
    'form[action$="/invite/"]': ('/productions/1/company/', None),
    'main [role=status]:visible': ('', None),
}


class FakeSite:
    """Stands in for Playwright and the app: every page answers 200 and measures as passing every rule."""

    def __init__(self, saves_rehearsal=False):
        self.saves_rehearsal = saves_rehearsal
        self.visits = []
        self.clicks = []
        self.scripts = []
        self.filled = []
        self.open_contexts = 0

    def new_context(self, **kwargs):
        self.open_contexts += 1
        return FakeContext(self)

    def close(self):
        pass


class FakeContext:
    def __init__(self, site):
        self.site = site

    def new_page(self):
        return FakePage(self.site)

    def close(self):
        self.site.open_contexts -= 1


class FakeElement:
    def __init__(self, href):
        self.href = href

    def get_attribute(self, name):
        return self.href


class FakePage:
    def __init__(self, site):
        self.site = site
        self.url = 'about:blank'
        self.fields = {}

    def goto(self, url, wait_until=None):
        self.url = url
        self.site.visits.append(url)
        return mock.Mock(status=200)

    def fill(self, selector, value):
        self.fields[selector] = value
        self.site.filled.append((selector, value))

    def set_input_files(self, selector, files):
        pass

    @contextlib.contextmanager
    def expect_navigation(self):
        yield

    def click(self, selector):
        self.site.clicks.append((self.url, selector))
        if self.url.endswith('/login/') and (self.fields.get('#id_username'), self.fields.get('#id_password')) in [DIRECTOR, ACTOR]:
            self.url = BASE + '/productions/'
        elif self.url.endswith('/rehearsals/') and self.site.saves_rehearsal:
            self.url = BASE + '/productions/1/rehearsals/9/attendance/'

    def evaluate(self, script, phone=None):
        if phone is None:
            self.site.scripts.append(script)
            return True
        return {'vw': 390, 'sw': 390, 'body': 17, 'minText': 17, 'minControl': 44, 'problems': [], 'wide': [],
                'fields': 0, 'errorBoxes': 1}

    def query_selector(self, selector):
        path, href = ELEMENTS.get(selector, (None, None))
        if path is None or not self.url.endswith(path):
            return None
        return FakeElement(href)


class LayoutScriptPagesTests(SimpleTestCase):
    """Every page, including each extra state and My part, is measured at both widths, at the right address."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.script = load_script()

    def check(self, site, allow_skip=()):
        run = self.script.Run(BASE, False, allow_skip)
        for width in ['phone', 'desktop']:
            self.script.check_width(site, run, width, [1], account=DIRECTOR, actor=ACTOR)
        return run

    def measured(self, run, width):
        return {row[0] for row in run.rows if row[1] == width and row[-1] == 'ok'}

    def test_every_page_is_measured_at_both_widths(self):
        run = self.check(FakeSite())
        pages = {'home', 'login', 'productions', 'rehearsal-form', 'item-remove', 'my-part'}
        pages |= {name for name, _ in self.script.PRODUCTION_PAGES}
        self.assertEqual(run.failures, [])
        self.assertEqual(self.measured(run, 'desktop'), pages)
        self.assertEqual(self.measured(run, 'phone'), pages | {'login-error', 'script-import', 'company-error'})

    def test_production_pages_include_cast_and_program(self):
        self.assertIn(('cast', 'cast/'), self.script.PRODUCTION_PAGES)
        self.assertIn(('program', 'program/'), self.script.PRODUCTION_PAGES)

    def test_my_part_is_measured_at_its_own_address_and_its_context_is_closed(self):
        site = FakeSite()
        self.check(site)
        self.assertEqual(site.visits.count(BASE + '/productions/1/my-part/'), 2)
        self.assertEqual(site.open_contexts, 0)

    def test_item_removal_opens_the_confirmation_and_never_presses_remove(self):
        site = FakeSite()
        self.check(site)
        self.assertEqual(site.visits.count(BASE + '/productions/1/items/3/remove/'), 2)
        self.assertFalse([url for url, _ in site.clicks if '/items/' in url])

    def test_rehearsal_form_is_sent_with_no_title_past_the_browser_check(self):
        site = FakeSite()
        self.check(site)
        self.assertEqual(site.filled.count(('#id_title', '')), 2)
        self.assertEqual(sum('noValidate = true' in script for script in site.scripts), 2)

    def test_a_rehearsal_form_the_server_accepts_fails_and_is_not_measured(self):
        run = self.check(FakeSite(saves_rehearsal=True), allow_skip=['rehearsal-form'])
        self.assertNotIn('rehearsal-form', self.measured(run, 'phone') | self.measured(run, 'desktop'))
        self.assertEqual(run.failures, [
            f'rehearsal-form {width}: the server did not refuse the rehearsal form '
            '(now on /productions/1/rehearsals/9/attendance/); a rehearsal may have been saved'
            for width in ['phone', 'desktop']
        ])


class LayoutScriptMainTests(SimpleTestCase):
    """main() with a fake Playwright: the whole run, and a wrong actor password stopping it before any page is measured."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.script = load_script()

    def main(self, site, actor_password):
        env = {'LAYOUT_USERNAME': DIRECTOR[0], 'LAYOUT_PASSWORD': DIRECTOR[1],
               'LAYOUT_ACTOR_USERNAME': ACTOR[0], 'LAYOUT_ACTOR_PASSWORD': actor_password}
        argv = ['check_layout.py', BASE, '--no-screenshots', '--production', '1']
        launcher = mock.MagicMock()
        launcher.__enter__.return_value.chromium.launch.return_value = site
        sync_api = mock.Mock(sync_playwright=mock.Mock(return_value=launcher))
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(sys.modules, {'playwright': mock.Mock(sync_api=sync_api), 'playwright.sync_api': sync_api}), \
                mock.patch.dict(os.environ, env, clear=True), mock.patch.object(sys, 'argv', argv), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                self.script.main()
                code = 0
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), err.getvalue()

    def test_a_full_run_passes(self):
        code, out, _ = self.main(FakeSite(), ACTOR[1])
        self.assertEqual(code, 0)
        self.assertIn('All rules pass.', out)

    def test_a_wrong_actor_password_exits_2_before_any_page_is_measured(self):
        site = FakeSite()
        code, out, err = self.main(site, 'wrong-pw')
        self.assertEqual(code, 2)
        self.assertEqual(err, self.script.ACTOR_LOGIN_FAILED + '\n')
        self.assertEqual(out, '')
        self.assertEqual(site.visits, [BASE + '/login/'])
        self.assertNotIn('wrong-pw', err)

class LayoutScriptActorTests(SimpleTestCase):
    """My part needs an actor account: both variables or neither."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.script = load_script()

    def test_neither_variable_means_no_actor(self):
        self.assertIsNone(self.script.actor_account({}))
        self.assertIsNone(self.script.actor_account({'LAYOUT_ACTOR_USERNAME': '', 'LAYOUT_ACTOR_PASSWORD': ''}))

    def test_both_variables_give_the_account(self):
        env = {'LAYOUT_ACTOR_USERNAME': 'member@example.com', 'LAYOUT_ACTOR_PASSWORD': 'pw'}
        self.assertEqual(self.script.actor_account(env), ('member@example.com', 'pw'))

    def test_one_variable_alone_is_refused(self):
        for env in [{'LAYOUT_ACTOR_USERNAME': 'member@example.com'}, {'LAYOUT_ACTOR_PASSWORD': 'pw'}]:
            with self.subTest(env=list(env)), contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit) as refused:
                    self.script.actor_account(env)
                self.assertEqual(refused.exception.code, 2)
                self.assertIn('Set both LAYOUT_ACTOR_USERNAME and LAYOUT_ACTOR_PASSWORD, or neither.', err.getvalue())

    def test_main_refuses_one_actor_variable_before_opening_a_browser(self):
        env = {'LAYOUT_USERNAME': 'admin@example.com', 'LAYOUT_PASSWORD': 'pw', 'LAYOUT_ACTOR_USERNAME': 'member@example.com'}
        argv = ['check_layout.py', 'http://127.0.0.1:8765', '--no-screenshots']
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(sys, 'argv', argv), \
                contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as refused:
            self.script.main()
        self.assertEqual(refused.exception.code, 2)


class LayoutScriptSkipTests(SimpleTestCase):
    """Without an actor account My part is not measured, which fails unless --allow-skip my-part is given."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.script = load_script()

    def run_without_actor(self, allow_skip, production_ids):
        run = self.script.Run('http://127.0.0.1:8765', False, allow_skip)
        self.script.check_my_part(None, run, 'phone', production_ids, actor=None)
        return run

    def test_my_part_without_an_actor_fails(self):
        run = self.run_without_actor([], [1])
        self.assertEqual(run.failures, ['my-part phone: not measured (LAYOUT_ACTOR_USERNAME and LAYOUT_ACTOR_PASSWORD not set)'])
        self.assertTrue(run.rows[0][-1].startswith('NOT MEASURED'))

    def test_another_allowed_page_does_not_cover_my_part(self):
        self.assertEqual(len(self.run_without_actor(['attendance'], [1]).failures), 1)

    def test_allow_skip_my_part_skips_it_in_every_production(self):
        run = self.run_without_actor(['my-part'], [1, 2])
        self.assertEqual(run.failures, [])
        self.assertEqual(run.skipped, ['my-part #1 phone', 'my-part #2 phone'])
        self.assertTrue(all(row[-1].startswith('skipped (allowed)') for row in run.rows))
