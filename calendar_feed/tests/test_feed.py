import base64
import re
from datetime import UTC, datetime
from html import unescape
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.db import connection
from django.db.models import F, Value
from django.db.models.functions import Concat
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from calendar_feed.models import CalendarFeed
from productions.models import PROGRAM_ROLES, Membership, Production, Rehearsal
from productions.tests.test_cast import ALL_ROLES, SCRIPT
from productions.tests.test_my_part import MyPartTestCase
from productions.tests.test_workspace import add_scenes

SUBSCRIBE = "For any other calendar app, choose to subscribe to a calendar by URL and paste this link."
GOOGLE, OUTLOOKS = "Add to Google Calendar", ("Add to Outlook (work or school)", "Add to Outlook.com")
LINK = re.compile(r'id="calendar-link" value="(http://testserver/calendar/rehearsals\.ics\?key=([A-Za-z0-9_-]+))"')


def feed_address(token):
    return reverse("calendar-feed") + "?key=" + token


class SectionForm(HTMLParser):
    """The Calendar section's form as a browser would submit it: method, action, named fields, and the ids of inputs inside it."""

    def __init__(self, html):
        super().__init__()
        self.in_section = self.in_form = False
        self.method = self.action = None
        self.fields, self.ids_in_form = {}, []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "section" and attrs.get("id") == "calendar":
            self.in_section = True
        elif self.in_section and tag == "form":
            self.in_form = True
            self.method, self.action = attrs.get("method", "get").lower(), attrs.get("action")
        elif self.in_form and tag == "input":
            if attrs.get("id"):
                self.ids_in_form.append(attrs["id"])
            if attrs.get("name"):
                self.fields[attrs["name"]] = attrs.get("value", "")

    def handle_endtag(self, tag):
        if tag == "form":
            self.in_form = False
        elif tag == "section":
            self.in_section = False


def events(body):
    """Each VEVENT of an unfolded feed as a dict of property name to raw value."""
    lines = body.replace("\r\n ", "").split("\r\n")
    found, current = [], None
    for line in lines:
        if line == "BEGIN:VEVENT":
            current = {}
        elif line == "END:VEVENT":
            found.append(current)
            current = None
        elif current is not None:
            name, _, value = line.partition(":")
            current[name] = value
    return found


class FeedTestCase(MyPartTestCase):
    """MyPartTestCase's production with every role, plus names and emails on every account."""

    def setUp(self):
        super().setUp()
        get_user_model().objects.update(
            email=Concat(F("username"), Value(".mail")), first_name=Concat(Value("First"), F("pk")), last_name=Concat(Value("Last"), F("pk")))

    def feed_url(self, user, production=None):
        membership = user.memberships.get(production=production or self.production)
        feed, _ = CalendarFeed.objects.get_or_create(membership=membership)
        return feed_address(feed.token)

    def fetch(self, user, production=None):
        self.client.logout()
        return self.client.get(self.feed_url(user, production))

    def titles(self, user, production=None):
        return [event["SUMMARY"] for event in events(self.fetch(user, production).content.decode())]

    def overview(self, user):
        self.client.force_login(user)
        return self.client.get(reverse("production-detail", args=[self.pk]))

    def shown_link(self, response):
        match = LINK.search(response.content.decode())
        self.assertIsNotNone(match)
        return match


class SectionTests(FeedTestCase):
    def test_every_member_sees_the_calendar_section_on_the_overview(self):
        for role in ALL_ROLES:
            with self.subTest(role=role):
                response = self.overview(self.users[role])
                html = response.content.decode()
                self.assertIn('<h2 id="calendar-heading">Calendar</h2>', html)
                self.assertIn(SUBSCRIBE, html)
                self.assertInHTML('<button type="submit" class="ghost">Reset link</button>', html)
                url, token = self.shown_link(response).groups()
                self.assertTrue(urlsplit(url).path.endswith(".ics"))
                self.assertEqual(token, self.users[role].memberships.get().calendar_feed.token)

    def test_actors_also_see_it_on_my_part(self):
        response = self.page()
        self.assertIn(SUBSCRIBE, response.content.decode())
        self.assertEqual(self.shown_link(response).group(2), self.member(self.users["actor"]).calendar_feed.token)

    def test_the_link_is_made_once_and_shown_again(self):
        first = self.shown_link(self.overview(self.users["actor"])).group(1)
        self.assertEqual(self.shown_link(self.page()).group(1), first)
        self.assertEqual(CalendarFeed.objects.count(), 1)

    def test_the_link_says_what_it_lists_for_each_kind_of_member(self):
        self.assertContains(self.overview(self.users["actor"]), "the rehearsals you are called to")
        for role in PROGRAM_ROLES:
            with self.subTest(role=role):
                self.assertContains(self.overview(self.users[role]), "every rehearsal of this production")

    def test_the_token_is_random_and_at_least_32_bytes(self):
        tokens = [self.shown_link(self.overview(self.users[role])).group(2) for role in ALL_ROLES]
        self.assertEqual(len(set(tokens)), len(tokens))
        for token in tokens:
            self.assertGreaterEqual(len(base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))), 32)


class SubscribeLinkTests(FeedTestCase):
    """The buttons that open Google Calendar or Outlook ready to subscribe to the member's feed."""

    def links(self, response):
        section = re.search(r'<section id="calendar".*?</section>', response.content.decode(), re.DOTALL).group(0)
        found = re.findall(r'<a class="action" href="([^"]*)">([^<]*)</a>', section)
        return {unescape(label): urlsplit(unescape(href)) for href, label in found}

    def query(self, link):
        return parse_qs(link.query, strict_parsing=True)

    def test_the_section_links_to_google_and_to_both_outlooks_on_the_overview_and_on_my_part(self):
        for response in (self.overview(self.users["actor"]), self.page()):
            self.assertEqual({label: (link.scheme, link.netloc, link.path) for label, link in self.links(response).items()}, {
                GOOGLE: ("https", "calendar.google.com", "/calendar/u/0/r"),
                OUTLOOKS[0]: ("https", "outlook.office.com", "/calendar/0/addfromweb/"),
                OUTLOOKS[1]: ("https", "outlook.live.com", "/calendar/0/addfromweb/"),
            })

    def test_every_link_carries_this_members_feed_as_a_webcal_address(self):
        response = self.overview(self.users["actor"])
        links = self.links(response)
        feed = "webcal://testserver" + feed_address(self.shown_link(response).group(2))
        self.assertEqual(self.query(links[GOOGLE]), {"cid": [feed]})
        for label in OUTLOOKS:
            self.assertEqual(self.query(links[label]), {"url": [feed], "name": [f"{self.production.title} rehearsals"]})

    def test_the_feed_address_is_escaped_so_its_key_stays_inside_it(self):
        for label, link in self.links(self.overview(self.users["actor"])).items():
            with self.subTest(label=label):
                self.assertIn("webcal%3A%2F%2Ftestserver%2Fcalendar%2Frehearsals.ics%3Fkey%3D", link.query)

    def test_a_page_read_over_https_gives_a_webcal_address_too(self):
        self.client.force_login(self.users["actor"])
        response = self.client.get(reverse("production-detail", args=[self.pk]), secure=True)
        address = self.query(self.links(response)[GOOGLE])["cid"][0]
        self.assertTrue(address.startswith("webcal://testserver/calendar/rehearsals.ics?key="), address)

    def test_the_outlook_name_is_the_calendar_name_in_the_feed_whatever_the_title(self):
        title = 'Tom & Jerry: 50% "Live"? + more'
        Production.objects.filter(pk=self.pk).update(title=title)
        links = self.links(self.overview(self.users["actor"]))
        named = [line for line in self.fetch(self.users["actor"]).content.decode().split("\r\n") if line.startswith("X-WR-CALNAME:")]
        self.assertEqual(named, [f"X-WR-CALNAME:{title} rehearsals"])
        for label in OUTLOOKS:
            with self.subTest(label=label):
                self.assertEqual(self.query(links[label])["name"], [f"{title} rehearsals"])
                self.assertNotIn("+", links[label].query)

    def test_a_reset_changes_every_link(self):
        before = self.links(self.overview(self.users["actor"]))
        self.client.post(reverse("calendar-reset", args=[self.pk]))
        token = self.member(self.users["actor"]).calendar_feed.token
        after = self.links(self.overview(self.users["actor"]))
        for label in (GOOGLE, *OUTLOOKS):
            with self.subTest(label=label):
                self.assertNotEqual(before[label].query, after[label].query)
                self.assertIn(f"key%3D{token}", after[label].query)


class FeedFileTests(FeedTestCase):
    def setUp(self):
        super().setUp()
        self.cast("ANNA", self.users["actor"])
        self.cast("BEN", self.users["actor"])
        self.table_read = self.rehearsal("Table read", 2, called=[self.users["actor"]], scenes=[1, 2])
        Rehearsal.objects.filter(pk=self.table_read.pk).update(starts_at=datetime(2030, 3, 4, 18, 30, tzinfo=UTC))

    def test_the_feed_works_without_signing_in_and_is_marked_private(self):
        response = self.fetch(self.users["actor"])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/calendar; charset=utf-8")
        cache = {part.strip() for part in response["Cache-Control"].split(",")}
        self.assertIn("private", cache)
        self.assertIn("max-age=300", cache)
        self.assertNotIn("public", cache)

    def test_the_file_is_icalendar_with_crlf_lines_of_at_most_75_octets(self):
        Production.objects.filter(pk=self.pk).update(title="Our Town 🎭, the long revival; " + "very long " * 12)
        body = self.fetch(self.users["actor"]).content.decode()
        self.assertTrue(body.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:"))
        self.assertTrue(body.endswith("END:VCALENDAR\r\n"))
        self.assertNotIn("\n", body.replace("\r\n", ""))
        for line in body.split("\r\n"):
            self.assertLessEqual(len(line.encode()), 75)
        self.assertIn("SUMMARY:Our Town 🎭\\, the long revival\\; very long", body.replace("\r\n ", ""))

    def test_each_event_has_uid_stamp_utc_start_summary_and_description(self):
        [event] = events(self.fetch(self.users["actor"]).content.decode())
        self.assertEqual(event["UID"], f"rehearsal-{self.table_read.pk}@stagecraft")
        self.assertRegex(event["DTSTAMP"], r"^\d{8}T\d{6}Z$")
        self.assertEqual(event["DTSTART"], "20300304T183000Z")
        self.assertEqual(event["SUMMARY"], "Our Town: Table read")
        self.assertEqual(
            event["DESCRIPTION"],
            "Scenes:\\n1 SCENE 1. The dock. · You play ANNA\\, BEN\\n2 SCENE 2. The road. · You play BEN")
        self.assertNotIn("DTEND", event)
        self.assertNotIn("LOCATION", event)

    def test_uids_are_stable_across_requests_and_unique_per_rehearsal(self):
        self.rehearsal("Run", 3, called=[self.users["actor"]], scenes=[3])
        first = [event["UID"] for event in events(self.fetch(self.users["actor"]).content.decode())]
        second = [event["UID"] for event in events(self.fetch(self.users["actor"]).content.decode())]
        self.assertEqual(first, second)
        self.assertEqual(len(set(first)), 2)

    def test_uids_are_the_same_on_every_host_name(self):
        url = self.feed_url(self.users["actor"])
        uids = [[e["UID"] for e in events(self.client.get(url, HTTP_HOST=host).content.decode())] for host in ("testserver", "localhost")]
        self.assertEqual(uids[0], uids[1])

    def test_the_calendar_name_is_escaped(self):
        Production.objects.filter(pk=self.pk).update(title="Town, act 1; \\ the end")
        lines = self.fetch(self.users["actor"]).content.decode().replace("\r\n ", "").split("\r\n")
        self.assertIn("X-WR-CALNAME:Town\\, act 1\\; \\\\ the end rehearsals", lines)

    def test_scenes_without_your_characters_and_members_who_do_not_act_list_scenes_only(self):
        self.rehearsal("Road", 3, called=[self.users["actor"]], scenes=[3])
        descriptions = {e["SUMMARY"]: e["DESCRIPTION"] for e in events(self.fetch(self.users["actor"]).content.decode())}
        self.assertEqual(descriptions["Our Town: Road"], "Scenes:\\n3 SCENE 3. The house.")
        descriptions = {e["SUMMARY"]: e["DESCRIPTION"] for e in events(self.fetch(self.users["director"]).content.decode())}
        self.assertEqual(descriptions["Our Town: Table read"], "Scenes:\\n1 SCENE 1. The dock.\\n2 SCENE 2. The road.")

    def test_a_rehearsal_without_scenes_says_so(self):
        self.rehearsal("Fight call", 4, called=[self.users["actor"]])
        descriptions = {e["SUMMARY"]: e["DESCRIPTION"] for e in events(self.fetch(self.users["actor"]).content.decode())}
        self.assertEqual(descriptions["Our Town: Fight call"], "No scenes listed.")

    def test_the_file_never_names_another_member(self):
        self.rehearsal("Everyone", 3, called=[self.users["actor"], self.ben, self.users["crew"]], scenes=[1, 2, 3])
        self.cast("CARA", self.ben)
        for viewer in ("actor", "director", "crew"):
            body = self.fetch(self.users[viewer]).content.decode().replace("\r\n ", "")
            for user in get_user_model().objects.exclude(pk=self.users[viewer].pk):
                for value in (user.username, user.email, user.first_name, user.last_name):
                    with self.subTest(viewer=viewer, value=value):
                        self.assertNotIn(value, body)


class WhoGetsWhatTests(FeedTestCase):
    def setUp(self):
        super().setUp()
        self.rehearsal("Called", 1, called=[self.users["actor"]], scenes=[1])
        self.rehearsal("Ben only", 2, called=[self.ben], scenes=[2])
        self.rehearsal("Crew call", 3, called=[self.users["crew"]])

    def test_a_member_gets_the_rehearsals_they_are_called_to(self):
        self.assertEqual(self.titles(self.users["actor"]), ["Our Town: Called"])
        self.assertEqual(self.titles(self.ben), ["Our Town: Ben only"])
        self.assertEqual(self.titles(self.users["crew"]), ["Our Town: Crew call"])

    def test_directors_executive_producers_and_stage_managers_get_every_rehearsal(self):
        for role in PROGRAM_ROLES:
            with self.subTest(role=role):
                self.assertEqual(self.titles(self.users[role]), ["Our Town: Called", "Our Town: Ben only", "Our Town: Crew call"])

    def test_events_come_soonest_first_including_past_rehearsals(self):
        self.rehearsal("Earlier", -5, called=[self.users["actor"]])
        self.assertEqual(self.titles(self.users["actor"]), ["Our Town: Earlier", "Our Town: Called"])

    def test_a_token_reads_one_production_only(self):
        other = Production.objects.create(title="Other show", created_by=self.users["director"])
        add_scenes(other, SCRIPT)
        Membership.objects.create(production=other, user=self.users["actor"], role="actor")
        Membership.objects.create(production=other, user=self.users["director"], role="director")
        self.rehearsal("Elsewhere", 1, called=[self.users["actor"]], scenes=[1], production=other)
        self.assertEqual(self.titles(self.users["actor"]), ["Our Town: Called"])
        self.assertEqual(self.titles(self.users["actor"], other), ["Other show: Elsewhere"])
        self.assertNotIn("Other show: Elsewhere", self.titles(self.users["director"]))

    def test_the_feed_follows_a_role_change(self):
        Membership.objects.filter(pk=self.member(self.users["crew"]).pk).update(role="stage_manager")
        self.assertEqual(len(self.titles(self.users["crew"])), 3)


class NotFoundTests(FeedTestCase):
    def real_token(self):
        return urlsplit(self.feed_url(self.users["actor"])).query.removeprefix("key=")

    def test_a_wrong_token_is_404(self):
        token = self.real_token()
        for wrong in ("A" * 43, token[:-1] + ("x" if token[-1] != "x" else "y")):
            with self.subTest(token=wrong):
                self.assertEqual(self.client.get(feed_address(wrong)).status_code, 404)
        for address in (reverse("calendar-feed"), reverse("calendar-feed") + "?key=", reverse("calendar-feed") + "?other=x"):
            with self.subTest(address=address):
                self.assertEqual(self.client.get(address).status_code, 404)

    def test_a_key_not_shaped_like_a_token_is_404_before_any_query(self):
        token = self.real_token()
        keys = ["%00", "%00" + "A" * 42, "A" * 42 + "%00", token[:42], token + "A",
                "A" * 42 + ".", "A" * 42 + "%C3%A9", "A" * 42 + "+", "A" * 42 + "%2F"]
        for key in keys:
            with self.subTest(key=key), self.assertNumQueries(0):
                self.assertEqual(self.client.get(reverse("calendar-feed") + "?key=" + key).status_code, 404)

    def test_a_prefix_of_a_real_key_is_404(self):
        token = self.real_token()
        self.assertEqual(self.client.get(feed_address(token[:20])).status_code, 404)
        # A stored key longer than 43 characters makes the lookup itself, not the shape check, refuse its prefix.
        CalendarFeed.objects.filter(token=token).update(token=token + "XYZ")
        self.assertEqual(self.client.get(feed_address(token)).status_code, 404)

    def test_a_real_key_with_its_letter_case_swapped_is_404(self):
        token = self.real_token()
        self.assertNotEqual(token.swapcase(), token)
        self.assertEqual(self.client.get(feed_address(token.swapcase())).status_code, 404)
        self.assertEqual(self.client.get(feed_address(token)).status_code, 200)

    def test_a_member_whose_account_is_not_active_gets_404(self):
        url = self.feed_url(self.users["actor"])
        get_user_model().objects.filter(pk=self.users["actor"].pk).update(is_active=False)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_the_old_address_with_the_token_in_the_path_is_404(self):
        token = urlsplit(self.feed_url(self.users["actor"])).query.removeprefix("key=")
        self.assertEqual(self.client.get(f"/calendar/{token}.ics").status_code, 404)

    def test_a_member_removed_from_the_company_gets_404_on_their_old_link(self):
        url = self.feed_url(self.users["actor"])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(self.users["director"])
        removed = self.client.post(reverse("company-remove", args=[self.pk, self.member(self.users["actor"]).pk]))
        self.assertEqual(removed.status_code, 302)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertFalse(CalendarFeed.objects.filter(membership__user=self.users["actor"]).exists())

    def test_only_get_and_head_are_answered(self):
        url = self.feed_url(self.users["actor"])
        self.assertEqual(self.client.head(url).status_code, 200)
        self.assertEqual(self.client.post(url).status_code, 405)


class AddressTests(FeedTestCase):
    def test_the_feed_path_carries_no_token(self):
        # The access log records the path without its query string, so the key must stay out of the path.
        url, token = self.shown_link(self.overview(self.users["actor"])).groups()
        self.assertEqual(urlsplit(url).path, "/calendar/rehearsals.ics")
        self.assertNotIn(token, urlsplit(url).path)
        self.client.logout()
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.wsgi_request.path, "/calendar/rehearsals.ics")

    def test_log_lines_about_the_feed_carry_no_key(self):
        with self.assertLogs("django", "INFO") as logs:
            self.assertEqual(self.client.get(feed_address("A" * 43)).status_code, 404)
        self.assertNotIn("A" * 43, "\n".join(logs.output))
        with self.assertNoLogs("django", "INFO"):
            self.assertEqual(self.client.get(self.feed_url(self.users["actor"])).status_code, 200)


class ResetTests(FeedTestCase):
    NOTICE = "New link made. The old link no longer works."

    def setUp(self):
        super().setUp()
        self.reset_url = reverse("calendar-reset", args=[self.pk])
        self.overview_url = reverse("production-detail", args=[self.pk])

    def reset(self, user, **data):
        self.client.force_login(user)
        return self.client.post(self.reset_url, data)

    def test_reset_makes_a_new_link_and_the_old_one_answers_404(self):
        old = self.shown_link(self.page()).group(1)
        response = self.reset(self.users["actor"], **{"from": "my-part"})
        self.assertRedirects(response, self.url + "#calendar", fetch_redirect_response=False)
        new = self.shown_link(self.client.get(self.url)).group(1)
        self.assertNotEqual(new, old)
        self.client.logout()
        self.assertEqual(self.client.get(old).status_code, 404)
        self.assertEqual(self.client.get(new).status_code, 200)

    def test_the_notice_shows_once_after_a_reset(self):
        self.reset(self.users["actor"])
        self.assertContains(self.client.get(self.overview_url), self.NOTICE)
        self.assertNotContains(self.client.get(self.overview_url), self.NOTICE)

    def test_the_address_alone_never_shows_the_notice(self):
        self.client.force_login(self.users["actor"])
        for address in (self.overview_url + "?calendar=reset", self.url + "?calendar=reset", self.overview_url + "?reset=1"):
            with self.subTest(address=address):
                self.assertNotContains(self.client.get(address), self.NOTICE)

    def test_the_notice_belongs_to_the_production_that_was_reset(self):
        other = Production.objects.create(title="Other show", created_by=self.users["director"])
        Membership.objects.create(production=other, user=self.users["actor"], role="actor")
        self.reset(self.users["actor"])
        self.assertNotContains(self.client.get(reverse("production-detail", args=[other.pk])), self.NOTICE)
        self.assertContains(self.client.get(self.overview_url), self.NOTICE)

    def test_reset_returns_only_to_this_productions_overview_or_my_part(self):
        hostile = [
            "", "overview", "//evil.example/x", "https://evil.example/", "http://testserver//evil.example/x",
            "https://other.example/productions/1/my-part/", "/productions/999/my-part/", self.url, "MY-PART", "my-part/",
        ]
        for value in hostile:
            with self.subTest(value=value):
                response = self.reset(self.users["actor"], **{"from": value, "next": "//evil.example/x"})
                self.assertRedirects(response, self.overview_url + "#calendar", fetch_redirect_response=False)
        response = self.reset(self.users["actor"], **{"from": "my-part"})
        self.assertRedirects(response, self.url + "#calendar", fetch_redirect_response=False)

    def test_a_member_without_my_part_returns_to_the_overview(self):
        response = self.reset(self.users["crew"], **{"from": "my-part"})
        self.assertRedirects(response, self.overview_url + "#calendar", fetch_redirect_response=False)

    def test_reset_before_the_link_was_ever_shown_makes_one(self):
        self.reset(self.users["crew"])
        self.assertTrue(CalendarFeed.objects.filter(membership__user=self.users["crew"]).exists())

    def test_reset_changes_only_your_own_link(self):
        others = {role: self.feed_url(self.users[role]) for role in ALL_ROLES if role != "actor"}
        self.reset(self.users["actor"])
        for role, url in others.items():
            with self.subTest(role=role):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_non_members_get_404_and_change_nothing(self):
        url = self.feed_url(self.users["actor"])
        self.assertEqual(self.reset(self.outsider).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_signed_out_visitors_go_to_sign_in_and_get_is_refused(self):
        url = self.feed_url(self.users["actor"])
        self.client.logout()
        response = self.client.post(self.reset_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])
        self.client.force_login(self.users["actor"])
        self.assertEqual(self.client.get(self.reset_url).status_code, 405)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_reset_needs_the_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users["actor"])
        url = self.feed_url(self.users["actor"])
        self.assertEqual(client.post(self.reset_url).status_code, 403)
        self.assertEqual(self.client.get(url).status_code, 200)


class RenderedFormTests(FeedTestCase):
    """Submit the reset form exactly as each page renders it, with CSRF checks on."""

    def submit(self, page_url, expected):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users["actor"])
        form = SectionForm(client.get(page_url).content.decode())
        before = self.member(self.users["actor"]).calendar_feed.token
        self.assertEqual(form.method, "post")
        self.assertEqual(form.action, reverse("calendar-reset", args=[self.pk]))
        self.assertIn("csrfmiddlewaretoken", form.fields)
        self.assertIn("from", form.fields)
        self.assertNotIn("calendar-link", form.ids_in_form)
        response = client.post(form.action, form.fields)
        self.assertRedirects(response, expected + "#calendar", fetch_redirect_response=False)
        self.assertNotEqual(CalendarFeed.objects.get(membership__user=self.users["actor"]).token, before)

    def test_the_overview_form_resets_and_returns_to_the_overview(self):
        overview = reverse("production-detail", args=[self.pk])
        self.submit(overview, overview)

    def test_the_my_part_form_resets_and_returns_to_my_part(self):
        self.submit(self.url, self.url)


class QueryCountTests(FeedTestCase):
    def build(self, count):
        """Add `count` rehearsals of scenes 1 to 3, each calling the actor and ben."""
        for n in range(count):
            self.rehearsal(f"Call {n}", n + 1, called=[self.users["actor"], self.ben], scenes=[1, 2, 3])

    def count(self, user):
        url = self.feed_url(user)
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return queries, len(events(response.content.decode()))

    def test_the_feed_runs_a_fixed_number_of_queries(self):
        self.cast("ANNA", self.users["actor"])
        self.cast("BEN", self.users["actor"])
        for user in (self.users["actor"], self.users["director"]):
            with self.subTest(user=user.username):
                Rehearsal.objects.all().delete()
                self.build(1)
                few, shown = self.count(user)
                self.assertEqual(shown, 1)
                self.build(9)
                many, shown = self.count(user)
                self.assertEqual(shown, 10)
                self.assertEqual(len(few), len(many))
                self.assertLessEqual(len(many), 4)

    def test_the_feed_never_loads_the_poster_or_scene_text(self):
        self.build(2)
        queries, _ = self.count(self.users["actor"])
        sql = " ".join(q["sql"] for q in queries)
        self.assertNotIn('."poster"', sql)
        self.assertNotIn('"productions_scene"."text"', sql)

    def test_the_section_adds_one_query_once_the_link_exists(self):
        self.overview(self.users["actor"])
        with CaptureQueriesContext(connection) as queries:
            self.client.get(reverse("production-detail", args=[self.pk]))
        self.assertEqual(len([q for q in queries if "calendar_feed" in q["sql"]]), 1)

