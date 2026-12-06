"""Rules 1 to 9 and 12 on issue #53, one class each. Rule 10 and 11 have their own files."""
import hashlib
import itertools
import re
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import Client, SimpleTestCase, TestCase
from django.utils import timezone

from abtest.models import Visit
from abtest.urls import AB_PATH
from abtest.views import SESSION_KEY

from .test_abtest import PAGE, buttons

NICKNAMES = ("quaint-chinchilla", "charming-ostrich", "elated-bison", "lucky-badger", "talented-moose")


def view(client):
    return buttons(client.get(PAGE).content.decode())[0]


def alternating_variants():
    """New visitors get kudos, thanks, kudos, ... so any re-assignment shows as a changed variant."""
    flip = itertools.cycle(["kudos", "thanks"])
    return mock.patch("abtest.views.random.choice", side_effect=lambda options: next(flip))


class AbButtonParser(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.texts, self._open = [], None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "button" and dict(attrs).get("id") == "abtest":
            self._open = ""

    def handle_data(self, data):
        if self._open is not None:
            self._open += data

    def handle_endtag(self, tag):
        if tag == "button" and self._open is not None:
            self.texts.append(self._open)
            self._open = None


class Rule01PublicPageTests(TestCase):
    def test_path_is_first_7_of_sha1_of_team_nickname(self):
        self.assertEqual(hashlib.sha1(b"bright-forest").hexdigest()[:7], "211c220")
        self.assertEqual(hashlib.sha1(b"daunting-horizon").hexdigest()[:7], "bdcabb0")
        self.assertEqual(f"/{AB_PATH}", PAGE)

    def test_anonymous_visitor_gets_200_without_a_redirect(self):
        r = self.client.get(PAGE)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.wsgi_request.user.is_authenticated)

    def test_page_has_no_script_or_popup(self):
        html = self.client.get(PAGE).content.decode().lower()
        for marker in ("<script", "<dialog", "<iframe", "javascript:", "modal"):
            self.assertNotIn(marker, html)
        self.assertIsNone(re.search(r"\son[a-z]+\s*=", html))


class Rule02NicknamesTests(TestCase):
    def test_page_lists_all_five_team_nicknames(self):
        items = re.findall(r"<li>\s*(.*?)\s*</li>", self.client.get(PAGE).content.decode(), re.S)
        self.assertCountEqual(items, NICKNAMES)


class Rule03ButtonTests(TestCase):
    def test_exactly_one_abtest_button_with_exact_text(self):
        html = self.client.get(PAGE).content.decode()
        texts = AbButtonParser(html).texts
        self.assertEqual(len(texts), 1)
        self.assertIn(texts[0].strip(), ("kudos", "thanks"))
        self.assertEqual(html.count('id="abtest"'), 1)

    def test_server_writes_the_stored_variant_into_the_html(self):
        with alternating_variants():
            for expected in ("kudos", "thanks"):
                client = Client()
                texts = AbButtonParser(client.get(PAGE).content.decode()).texts
                self.assertEqual([t.strip() for t in texts], [expected])
                self.assertEqual(Visit.objects.get(pk=client.session[SESSION_KEY]).variant, expected)


class Rule04VariantAssignmentTests(TestCase):
    def test_400_new_visitors_split_about_evenly(self):
        seen = Counter(view(Client()) for _ in range(400))
        self.assertEqual(set(seen), {"kudos", "thanks"})
        for variant in ("kudos", "thanks"):
            self.assertTrue(150 <= seen[variant] <= 250, seen)

    def test_visitor_keeps_the_same_variant_on_every_later_visit(self):
        with alternating_variants():
            for _ in range(4):
                client = Client()
                first = view(client)
                for _ in range(5):
                    self.assertEqual(view(client), first)


class Rule05ImpressionTests(TestCase):
    def test_one_impression_per_visitor_however_often_they_reload(self):
        for _ in range(5):
            client = Client()
            for _ in range(3):
                client.get(PAGE)
        self.assertEqual(Visit.objects.count(), 5)
        stats = self.client.get(f"{PAGE}/stats").json()
        self.assertEqual(stats["kudos"]["impressions"] + stats["thanks"]["impressions"], 5)


class Rule06ClickTests(TestCase):
    def test_button_submits_a_post_form_to_the_server(self):
        html = self.client.get(PAGE).content.decode()
        form = re.search(r'<form method="post" action="([^"]+)">(.*?)</form>', html, re.S)
        self.assertEqual(form.group(1), f"{PAGE}/click")
        self.assertIn('<button id="abtest" type="submit">', form.group(2))

    def test_get_on_the_click_url_stores_nothing(self):
        self.client.get(PAGE)
        self.assertEqual(self.client.get(f"{PAGE}/click").status_code, 405)
        self.assertIsNone(Visit.objects.get().clicked_at)

    def test_repeat_clicks_keep_one_click_and_the_first_time(self):
        self.client.get(PAGE)
        self.client.post(f"{PAGE}/click")
        first = Visit.objects.get().clicked_at
        for _ in range(3):
            self.client.post(f"{PAGE}/click")
        self.assertEqual(Visit.objects.get().clicked_at, first)
        stats = self.client.get(f"{PAGE}/stats").json()
        self.assertEqual(stats["kudos"]["clicks"] + stats["thanks"]["clicks"], 1)

    def test_click_counts_only_for_the_visitor_who_clicked(self):
        clicker, other = Client(), Client()
        clicker.get(PAGE)
        other.get(PAGE)
        clicker.post(f"{PAGE}/click")
        clicked = Visit.objects.get(clicked_at__isnull=False)
        self.assertEqual(clicked.pk, clicker.session[SESSION_KEY])
        self.assertIsNone(Visit.objects.get(pk=other.session[SESSION_KEY]).clicked_at)


class Rule07RedirectTests(TestCase):
    def test_click_redirects_back_to_the_page(self):
        self.client.get(PAGE)
        r = self.client.post(f"{PAGE}/click")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r["Location"], PAGE)

    def test_redirect_adds_no_impression_and_keeps_the_variant(self):
        with alternating_variants():
            for _ in range(4):
                client = Client()
                variant = view(client)
                r = client.post(f"{PAGE}/click", follow=True)
                self.assertEqual(r.redirect_chain, [(PAGE, 302)])
                self.assertEqual(buttons(r.content.decode()), [variant])
                self.assertEqual(view(client), variant)
        self.assertEqual(list(Visit.objects.order_by("pk").values_list("variant", flat=True)),
                         ["kudos", "thanks", "kudos", "thanks"])
        self.assertEqual(Visit.objects.filter(clicked_at__isnull=False).count(), 4)


class Rule08TimestampTests(TestCase):
    def test_impression_and_click_are_stored_with_times(self):
        before = timezone.now()
        self.client.get(PAGE)
        visit = Visit.objects.get()
        self.assertIsNone(visit.clicked_at)
        between = timezone.now()
        self.assertTrue(before <= visit.impression_at <= between)
        self.client.post(f"{PAGE}/click")
        visit.refresh_from_db()
        self.assertTrue(between <= visit.clicked_at <= timezone.now())


class Rule09StatsTests(TestCase):
    def make(self, variant, impressions, clicks):
        now = timezone.now()
        for i in range(impressions):
            Visit.objects.create(variant=variant, clicked_at=now if i < clicks else None)

    def stats(self):
        r = Client().get(f"{PAGE}/stats")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/json")
        data = r.json()
        self.assertIn(data["preferred"], ("kudos", "thanks"))
        return data

    def test_stats_is_public_and_stores_no_visit(self):
        self.stats()
        self.assertEqual(Visit.objects.count(), 0)

    def test_counts_come_from_the_database(self):
        self.make("kudos", 7, 3)
        self.make("thanks", 4, 1)
        data = self.stats()
        self.assertEqual(data["kudos"], {"impressions": 7, "clicks": 3})
        self.assertEqual(data["thanks"], {"impressions": 4, "clicks": 1})

    def test_kudos_preferred_on_higher_rate_with_fewer_clicks(self):
        self.make("kudos", 5, 3)
        self.make("thanks", 50, 10)
        self.assertEqual(self.stats()["preferred"], "kudos")

    def test_thanks_preferred_on_higher_rate_with_fewer_clicks(self):
        self.make("kudos", 50, 10)
        self.make("thanks", 5, 3)
        self.assertEqual(self.stats()["preferred"], "thanks")

    def test_preferred_is_computed_live(self):
        self.make("kudos", 10, 5)
        self.make("thanks", 10, 1)
        self.assertEqual(self.stats()["preferred"], "kudos")
        Visit.objects.filter(variant="thanks").update(clicked_at=timezone.now())
        self.assertEqual(self.stats()["preferred"], "thanks")

    def test_no_visits_still_answers(self):
        self.stats()

    def test_tie_still_answers(self):
        self.make("kudos", 4, 2)
        self.make("thanks", 8, 4)
        self.stats()
        Visit.objects.update(clicked_at=None)
        self.stats()

    def test_variant_with_no_impressions_does_not_divide_by_zero(self):
        self.make("thanks", 3, 1)
        self.assertEqual(self.stats()["preferred"], "thanks")
        Visit.objects.all().delete()
        self.make("kudos", 3, 1)
        self.assertEqual(self.stats()["preferred"], "kudos")
        Visit.objects.all().delete()
        self.make("thanks", 3, 0)
        self.stats()


class Rule12ReadmeTests(SimpleTestCase):
    def test_readme_documents_the_page_and_the_clearing_step(self):
        readme = (Path(settings.BASE_DIR) / "README.md").read_text()
        self.assertIn("\n## A/B test page\n", readme)
        section = readme.split("\n## A/B test page\n", 1)[1].split("\n## ", 1)[0]
        for text in (PAGE, f"{PAGE}/stats", f"{PAGE}/click", "50/50", "at most one click",
                     "higher click rate", "clear_abtest_visits --yes"):
            self.assertIn(text, section)
