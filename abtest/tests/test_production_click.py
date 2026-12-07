"""Rule 10: the click works the way the grading bot makes it, with production settings."""
import json
import os
import subprocess
import sys

from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings

from abtest.models import Visit
from config.settings import https_settings, trusted_origins

from .helpers import PAGE, Browser, buttons, csrf_token

PRODUCTION_HOSTS = ["stagecraft.stream", "www.stagecraft.stream", "daunting-horizon.onrender.com"]


class TrustedOriginsTests(SimpleTestCase):
    def test_each_production_host_becomes_an_https_origin(self):
        self.assertEqual(trusted_origins(PRODUCTION_HOSTS),
                         ["https://stagecraft.stream", "https://www.stagecraft.stream",
                          "https://daunting-horizon.onrender.com"])

    def test_local_hosts_are_left_out(self):
        self.assertEqual(trusted_origins(["localhost", "127.0.0.1"]), [])


class HttpsSettingsTests(SimpleTestCase):
    def test_debug_adds_nothing(self):
        self.assertEqual(https_settings(True), {})

    def test_settings_module_with_debug_off(self):
        env = {**os.environ, "DEBUG": "0", "SECRET_KEY": "throwaway-test-key", "ALLOWED_HOSTS": ",".join(PRODUCTION_HOSTS)}
        env.pop("DATABASE_URL", None)
        names = ["DEBUG", "ALLOWED_HOSTS", "CSRF_TRUSTED_ORIGINS", "SECURE_PROXY_SSL_HEADER",
                 "SESSION_COOKIE_SECURE", "CSRF_COOKIE_SECURE"]
        code = f"import json; from django.conf import settings; print(json.dumps({{n: getattr(settings, n) for n in {names!r}}}))"
        result = subprocess.run([sys.executable, "manage.py", "shell", "-c", code], cwd=settings.BASE_DIR, env=env,
                                capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout.splitlines()[-1]), {
            "DEBUG": False,
            "ALLOWED_HOSTS": PRODUCTION_HOSTS,
            "CSRF_TRUSTED_ORIGINS": [f"https://{host}" for host in PRODUCTION_HOSTS],
            "SECURE_PROXY_SSL_HEADER": ["HTTP_X_FORWARDED_PROTO", "https"],
            "SESSION_COOKIE_SECURE": True,
            "CSRF_COOKIE_SECURE": True,
        })


@override_settings(
    DEBUG=False,
    ALLOWED_HOSTS=PRODUCTION_HOSTS,
    CSRF_TRUSTED_ORIGINS=trusted_origins(PRODUCTION_HOSTS),
    **https_settings(False),
)
class Rule10ProductionClickTests(TestCase):
    def test_click_over_https_is_counted_on_each_production_host(self):
        for host in PRODUCTION_HOSTS:
            # secure=False is plain HTTP from Render's proxy, marked only by X-Forwarded-Proto.
            for secure in (True, False):
                with self.subTest(host=host, secure=secure):
                    Visit.objects.all().delete()
                    browser = Browser(host, secure)
                    page = browser.get(PAGE)
                    self.assertEqual(page.status_code, 200)
                    self.assertTrue(page.wsgi_request.is_secure())
                    self.assertTrue(page.cookies["sessionid"]["secure"])
                    self.assertTrue(page.cookies["csrftoken"]["secure"])
                    variant = buttons(page.content.decode())[0]

                    r = browser.click(csrf_token(page))
                    self.assertEqual(r.status_code, 302)
                    self.assertEqual(r["Location"], PAGE)
                    self.assertEqual(buttons(browser.get(r["Location"]).content.decode()), [variant])

                    visit = Visit.objects.get()
                    self.assertEqual(visit.variant, variant)
                    self.assertIsNotNone(visit.clicked_at)

    def test_click_from_a_foreign_origin_is_refused(self):
        for host in PRODUCTION_HOSTS:
            with self.subTest(host=host):
                browser = Browser(host, origin="https://evil.example")
                r = browser.click(csrf_token(browser.get(PAGE)))
                self.assertEqual(r.status_code, 403)
        self.assertFalse(Visit.objects.filter(clicked_at__isnull=False).exists())

    def test_click_without_the_csrf_token_is_refused(self):
        browser = Browser(PRODUCTION_HOSTS[0])
        browser.get(PAGE)
        self.assertEqual(browser.click("").status_code, 403)
        self.assertFalse(Visit.objects.filter(clicked_at__isnull=False).exists())

    def test_simulated_bot_run_reports_the_favoured_variant(self):
        for host in PRODUCTION_HOSTS:
            for favourite in ("kudos", "thanks"):
                with self.subTest(host=host, favourite=favourite):
                    Visit.objects.all().delete()
                    for n in range(40):
                        browser = Browser(host)
                        page = browser.get(PAGE)
                        if buttons(page.content.decode())[0] == favourite or n % 3 == 0:
                            r = browser.click(csrf_token(page))
                            self.assertEqual(r.status_code, 302)
                            browser.get(r["Location"])
                    stats = Browser(host).get(f"{PAGE}/stats").json()
                    self.assertEqual(stats["preferred"], favourite)
                    self.assertEqual(stats["kudos"]["impressions"] + stats["thanks"]["impressions"], 40)
                    self.assertEqual(stats[favourite]["clicks"], stats[favourite]["impressions"])
