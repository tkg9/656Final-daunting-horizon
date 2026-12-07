"""Rules 1 to 9 and 12 on issue #53, one class each. Rule 10 and 11 have their own files."""
import hashlib
import re
from collections import Counter
from pathlib import Path

from django.conf import settings
from django.test import Client, SimpleTestCase, TestCase
from django.utils import timezone

from abtest.models import Visit
from abtest.urls import AB_PATH
from abtest.views import SESSION_KEY

from .helpers import PAGE, alternating_variants, buttons, make_visits, view

NICKNAMES = ("quaint-chinchilla", "charming-ostrich", "elated-bison", "lucky-badger", "talented-moose")


class Rule01PublicPageTests(TestCase):
    def test_path_is_first_7_of_sha1_of_team_nickname(self):
        self.assertEqual(hashlib.sha1(b"bright-forest").hexdigest()[:7], "211c220")
        self.assertEqual(hashlib.sha1(b"daunting-horizon").hexdigest()[:7], "bdcabb0")
        self.assertEqual(f"/{AB_PATH}", PAGE)

    def test_anonymous_visitor_gets_200_without_a_redirect(self):
        r = self.client.get(PAGE)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.wsgi_request.user.is_authenticated)

    def test_trailing_slash_redirects_permanently_without_a_visit(self):
        r = self.client.get(f"{PAGE}/")
        self.assertEqual(r.status_code, 301)
        self.assertEqual(r["Location"], PAGE)
        self.assertEqual(Visit.objects.count(), 0)

    def test_following_the_slash_redirect_stores_one_impression(self):
        r = self.client.get(f"{PAGE}/", follow=True)
        self.assertEqual(r.redirect_chain, [(PAGE, 301)])
        self.assertEqual(len(buttons(r.content.decode())), 1)
        self.assertEqual(Visit.objects.count(), 1)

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
        texts = buttons(html)
        self.assertEqual(len(texts), 1)
        self.assertIn(texts[0], ("kudos", "thanks"))
        self.assertEqual(html.count('id="abtest"'), 1)

    def test_server_writes_the_stored_variant_into_the_html(self):
        with alternating_variants():
            for expected in ("kudos", "thanks"):
                client = Client()
                self.assertEqual(buttons(client.get(PAGE).content.decode()), [expected])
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

    def test_head_returns_200_and_stores_no_visit(self):
        r = self.client.head(PAGE)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Visit.objects.count(), 0)

    def test_get_after_head_stores_one_impression_as_before(self):
        self.client.head(PAGE)
        r = self.client.get(PAGE)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(buttons(r.content.decode()), [Visit.objects.get().variant])
        self.client.head(PAGE)
        self.assertEqual(Visit.objects.count(), 1)
        self.assertEqual(view(self.client), Visit.objects.get().variant)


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

    def test_stats_trailing_slash_redirects_permanently(self):
        make_visits("thanks", 2, 1)
        r = Client().get(f"{PAGE}/stats/", follow=True)
        self.assertEqual(r.redirect_chain, [(f"{PAGE}/stats", 301)])
        self.assertEqual(r.json()["preferred"], "thanks")
        self.assertEqual(Visit.objects.count(), 2)

    def test_counts_come_from_the_database(self):
        make_visits("kudos", 7, 3)
        make_visits("thanks", 4, 1)
        data = self.stats()
        self.assertEqual(data["kudos"], {"impressions": 7, "clicks": 3})
        self.assertEqual(data["thanks"], {"impressions": 4, "clicks": 1})

    def test_kudos_preferred_on_higher_rate_with_fewer_clicks(self):
        make_visits("kudos", 5, 3)
        make_visits("thanks", 50, 10)
        self.assertEqual(self.stats()["preferred"], "kudos")

    def test_thanks_preferred_on_higher_rate_with_fewer_clicks(self):
        make_visits("kudos", 50, 10)
        make_visits("thanks", 5, 3)
        self.assertEqual(self.stats()["preferred"], "thanks")

    def test_preferred_is_computed_live(self):
        make_visits("kudos", 10, 5)
        make_visits("thanks", 10, 1)
        self.assertEqual(self.stats()["preferred"], "kudos")
        Visit.objects.filter(variant="thanks").update(clicked_at=timezone.now())
        self.assertEqual(self.stats()["preferred"], "thanks")

    def test_no_visits_answers_kudos(self):
        self.assertEqual(self.stats()["preferred"], "kudos")

    def test_tie_answers_kudos(self):
        make_visits("kudos", 4, 2)
        make_visits("thanks", 8, 4)
        self.assertEqual(self.stats()["preferred"], "kudos")
        Visit.objects.update(clicked_at=None)
        self.assertEqual(self.stats()["preferred"], "kudos")

    def test_variant_with_no_impressions_does_not_divide_by_zero(self):
        make_visits("thanks", 3, 1)
        self.assertEqual(self.stats()["preferred"], "thanks")
        Visit.objects.all().delete()
        make_visits("kudos", 3, 1)
        self.assertEqual(self.stats()["preferred"], "kudos")
        Visit.objects.all().delete()
        make_visits("thanks", 3, 0)
        self.assertEqual(self.stats()["preferred"], "kudos")


class Rule12ReadmeTests(SimpleTestCase):
    def test_readme_documents_the_page_and_the_clearing_step(self):
        readme = (Path(settings.BASE_DIR) / "README.md").read_text()
        self.assertIn("\n## A/B test page\n", readme)
        section = readme.split("\n## A/B test page\n", 1)[1].split("\n## ", 1)[0]
        for text in (PAGE, f"{PAGE}/stats", f"{PAGE}/click", "50/50", "at most one click",
                     "higher click rate", "clear_abtest_visits --yes"):
            self.assertIn(text, section)
