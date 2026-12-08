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


class LayoutScriptPagesTests(SimpleTestCase):
    """The Sprint 4 pages are measured in every production, and the header says how to run them."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.script = load_script()

    def test_production_pages_include_cast_and_program(self):
        pages = self.script.PRODUCTION_PAGES
        self.assertIn(('cast', 'cast/'), pages)
        self.assertIn(('program', 'program/'), pages)

    def test_header_names_the_actor_account_and_the_new_pages(self):
        for text in ['LAYOUT_ACTOR_USERNAME', 'LAYOUT_ACTOR_PASSWORD', '--allow-skip my-part', 'rehearsal-form', 'item-remove']:
            with self.subTest(text=text):
                self.assertIn(text, self.script.__doc__)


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
