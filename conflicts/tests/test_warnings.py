from datetime import datetime, time, timedelta, timezone as dt_timezone

from django.contrib.auth import get_user_model
from django.db import connection
from django.template import Context, Template
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from conflicts.models import Conflict, format_days
from productions.models import Attendance, Membership, Production, Rehearsal
from productions.tests.test_rehearsal_scenes import RehearsalScenesTestCase

DAY = timedelta(days=1)


class WarningTestCase(RehearsalScenesTestCase):
    """The rehearsal day is ten days ahead; rehearsals start at noon UTC unless a test says otherwise."""

    def setUp(self):
        super().setUp()
        self.day = timezone.now().date() + 10 * DAY

    def noon(self, day):
        return datetime.combine(day, time(12), tzinfo=dt_timezone.utc)

    def rehearsal(self, title, starts_at=None, called=(), production=None):
        made = Rehearsal.objects.create(
            production=production or self.production, title=title, starts_at=starts_at or self.noon(self.day), created_by=self.users["director"])
        Attendance.objects.bulk_create([Attendance(rehearsal=made, actor=user) for user in called])
        return made

    def give(self, user, first, last=None, production=None):
        membership = Membership.objects.get(production=production or self.production, user=user)
        return Conflict.objects.create(membership=membership, first_day=first, last_day=last or first)

    def page(self, role="director"):
        self.client.force_login(self.users[role])
        return self.client.get(self.list_url)

    def warnings(self, role="director"):
        return [(w["title"], w["day"], w["member"], w["days"]) for w in self.page(role).context["warnings"]]

    def line(self, title, day, user, first, last=None):
        return (title, day, user.username, format_days(first, last or first))


class RehearsalWarningTests(WarningTestCase):
    def test_an_upcoming_rehearsal_inside_a_called_members_conflict_warns_with_the_member_and_days(self):
        rehearsal = self.rehearsal("Act one run", called=[self.anna, self.ben])
        self.give(self.anna, self.day - DAY, self.day + DAY)
        for role in ("director", "stage_manager"):
            with self.subTest(role=role):
                response = self.page(role)
                self.assertEqual(response.context["warnings"][0]["rehearsal_id"], rehearsal.pk)
                self.assertEqual(self.warnings(role), [self.line("Act one run", self.day, self.anna, self.day - DAY, self.day + DAY)])
                self.assertContains(response, 'id="conflict-warnings"', count=1)
                self.assertContains(
                    response,
                    f"Act one run</a> on {format_days(self.day, self.day)} calls actor@example.com, who can't rehearse {format_days(self.day - DAY, self.day + DAY)}.",
                )
                self.assertContains(response, reverse("rehearsal-attendance", args=[self.pk, rehearsal.pk]))
                self.assertContains(response, reverse("conflicts", args=[self.pk]))

    def test_a_conflict_that_starts_or_ends_on_the_rehearsal_day_counts_and_the_days_beside_it_do_not(self):
        self.rehearsal("Run", called=[self.anna])
        cases = [
            ((self.day, self.day + 3 * DAY), True),
            ((self.day - 3 * DAY, self.day), True),
            ((self.day, self.day), True),
            ((self.day - 3 * DAY, self.day - DAY), False),
            ((self.day + DAY, self.day + 3 * DAY), False),
            ((self.day - DAY, self.day - DAY), False),
            ((self.day + DAY, self.day + DAY), False),
        ]
        for (first, last), warns in cases:
            with self.subTest(first=first, last=last):
                Conflict.objects.all().delete()
                self.give(self.anna, first, last)
                expected = [self.line("Run", self.day, self.anna, first, last)] if warns else []
                self.assertEqual(self.warnings(), expected)

    def test_the_day_of_a_rehearsal_is_its_date_in_the_sites_time_zone(self):
        late = datetime.combine(self.day + DAY, time(2), tzinfo=dt_timezone.utc)
        self.rehearsal("Late call", starts_at=late, called=[self.anna])
        self.give(self.anna, self.day)
        self.assertEqual(self.warnings(), [])
        with override_settings(TIME_ZONE="America/New_York"):
            self.assertEqual(self.warnings(), [self.line("Late call", self.day, self.anna, self.day)])
            Conflict.objects.all().delete()
            self.give(self.anna, self.day + DAY)
            self.assertEqual(self.warnings(), [])
        self.assertEqual(self.warnings(), [self.line("Late call", self.day + DAY, self.anna, self.day + DAY)])

    def test_only_members_called_to_the_rehearsal_and_only_upcoming_rehearsals_warn(self):
        self.rehearsal("Ben only", called=[self.ben])
        self.give(self.anna, self.day)
        today = timezone.now().date()
        self.rehearsal("Earlier today", starts_at=timezone.now() - timedelta(minutes=1), called=[self.anna])
        self.rehearsal("Last week", starts_at=self.noon(today - 7 * DAY), called=[self.anna])
        self.give(self.anna, today - 7 * DAY, today)
        self.assertEqual(self.warnings(), [])

    def test_with_nothing_to_warn_about_the_tag_renders_nothing(self):
        self.rehearsal("Run", called=[self.anna])
        response = self.page()
        self.assertNotContains(response, "conflict-warnings")
        self.assertNotContains(response, "Conflicts with upcoming rehearsals")
        rendered = Template("{% load conflict_tags %}{% conflict_warnings production %}").render(Context({"production": self.production}))
        self.assertEqual(rendered.strip(), "")

    def test_every_clash_is_listed_soonest_rehearsal_first(self):
        later = self.noon(self.day + 2 * DAY)
        self.rehearsal("Later", starts_at=later, called=[self.anna, self.ben])
        self.rehearsal("Sooner", called=[self.anna, self.ben])
        self.give(self.ben, self.day, self.day + 2 * DAY)
        self.give(self.anna, self.day + 2 * DAY)
        self.give(self.anna, self.day + DAY, self.day + 3 * DAY)
        self.assertEqual(self.warnings(), [
            self.line("Sooner", self.day, self.ben, self.day, self.day + 2 * DAY),
            self.line("Later", self.day + 2 * DAY, self.anna, self.day + DAY, self.day + 3 * DAY),
            self.line("Later", self.day + 2 * DAY, self.anna, self.day + 2 * DAY),
            self.line("Later", self.day + 2 * DAY, self.ben, self.day, self.day + 2 * DAY),
        ])

    def test_only_this_productions_rehearsals_and_conflicts_are_read(self):
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        for user in (self.users["director"], self.anna, self.ben):
            Membership.objects.create(production=other, user=user, role="director" if user == self.users["director"] else "actor")
        self.rehearsal("Here", called=[self.anna])
        self.rehearsal("There", production=other, called=[self.anna, self.ben])
        self.give(self.anna, self.day, production=other)
        self.give(self.ben, self.day)
        self.assertEqual(self.warnings(), [])
        self.client.force_login(self.users["director"])
        there = self.client.get(reverse("rehearsal-list", args=[other.pk])).context["warnings"]
        self.assertEqual([(w["title"], w["member"]) for w in there], [("There", self.anna.username)])

    def test_a_member_removed_from_the_company_no_longer_warns(self):
        self.rehearsal("Run", called=[self.anna])
        self.give(self.anna, self.day)
        self.assertEqual(len(self.warnings()), 1)
        Membership.objects.filter(production=self.production, user=self.anna).delete()
        self.assertEqual(self.warnings(), [])

    def test_two_identical_conflicts_give_one_line(self):
        rehearsal = self.rehearsal("Run", called=[self.anna])
        self.client.force_login(self.anna)
        for _ in range(2):
            self.client.post(reverse("conflicts", args=[self.pk]), {"first_day": self.day.isoformat(), "last_day": self.day.isoformat(), "note": "Same"})
        self.assertEqual(Conflict.objects.count(), 2)
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.warnings(), [self.line("Run", self.day, self.anna, self.day)])
        self.assertTrue(any(q["sql"].startswith("SELECT DISTINCT") and "conflicts_conflict" in q["sql"] for q in queries))
        self.assertContains(self.page(), "who can't rehearse", count=1)
        self.client.force_login(self.users["director"])
        self.assertContains(self.client.get(self.attendance_url(rehearsal)), "who can't rehearse", count=1)


class EscapingTests(WarningTestCase):
    NOTE = "<script>alert('note')</script>"
    NAME = "<i>ann</i>@example.com"
    TITLE = "<b>Bold</b> run"

    def test_markup_in_a_note_a_username_and_a_rehearsal_title_prints_as_typed(self):
        get_user_model().objects.filter(pk=self.anna.pk).update(username=self.NAME)
        Conflict.objects.filter(pk=self.give(self.anna, self.day).pk).update(note=self.NOTE)
        rehearsal = self.rehearsal(self.TITLE, called=[self.anna])
        note, name, title = (escape(text) for text in (self.NOTE, self.NAME, self.TITLE))
        self.client.force_login(self.anna)
        own = self.client.get(reverse("conflicts", args=[self.pk])).content.decode()
        self.assertIn(f"<span>{note}</span>", own.split("Add a conflict")[0])
        self.client.force_login(self.users["director"])
        company = self.client.get(reverse("conflicts", args=[self.pk])).content.decode().split("Company conflicts", 1)[1]
        self.assertIn(f"<h3>{name} ", company)
        self.assertIn(f"<span>{note}</span>", company)
        listing = self.page().content.decode()
        attendance = self.client.get(self.attendance_url(rehearsal)).content.decode()
        for page in (listing, attendance):
            warning = page.split('id="conflict-warnings"', 1)[1].split("</section>", 1)[0]
            self.assertIn(f">{title}</a> on ", warning)
            self.assertIn(f" calls {name}, who can't rehearse ", warning)
        for page in (own, company, listing, attendance):
            for raw in (self.NOTE, self.NAME, self.TITLE):
                self.assertNotIn(raw, page)


class SchedulingIsNotBlockedTests(WarningTestCase):
    def test_a_rehearsal_on_a_called_members_conflict_is_saved_and_the_list_warns(self):
        self.give(self.anna, self.day)
        starts_at = self.noon(self.day).strftime("%Y-%m-%dT%H:%M")
        response = self.post_as(self.users["director"], self.payload(scenes=(1,), title="Blocking", starts_at=starts_at))
        rehearsal = Rehearsal.objects.get(title="Blocking")
        self.assertRedirects(response, self.attendance_url(rehearsal))
        self.assertEqual(self.called(rehearsal), ["actor@example.com", "ben@example.com"])
        self.assertEqual(self.warnings(), [self.line("Blocking", self.day, self.anna, self.day)])
        self.assertContains(self.page(), "Blocking</a> on ")

    def test_saving_a_clashing_rehearsal_shows_the_warning_on_the_page_that_follows(self):
        self.give(self.anna, self.day - DAY, self.day)
        starts_at = self.noon(self.day).strftime("%Y-%m-%dT%H:%M")
        response = self.post_as(self.users["director"], self.payload(scenes=(1,), title="Blocking", starts_at=starts_at), follow=True)
        rehearsal = Rehearsal.objects.get(title="Blocking")
        self.assertEqual(response.redirect_chain, [(self.attendance_url(rehearsal), 302)])
        self.assertContains(response, "Conflicts with this rehearsal")
        self.assertContains(response, f"calls actor@example.com, who can't rehearse {format_days(self.day - DAY, self.day)}.")

    def test_saving_a_rehearsal_without_a_clash_shows_no_warning_on_the_page_that_follows(self):
        self.give(self.anna, self.day + DAY)
        starts_at = self.noon(self.day).strftime("%Y-%m-%dT%H:%M")
        response = self.post_as(self.users["director"], self.payload(scenes=(1,), title="Clear", starts_at=starts_at), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["warnings"], [])
        self.assertNotContains(response, "conflict-warnings")


class AttendancePageWarningTests(WarningTestCase):
    def attendance(self, rehearsal, role="director"):
        self.client.force_login(self.users[role])
        return self.client.get(self.attendance_url(rehearsal))

    def attendance_warnings(self, rehearsal, role="director"):
        return [(w["title"], w["day"], w["member"], w["days"]) for w in self.attendance(rehearsal, role).context["warnings"]]

    def test_the_attendance_page_lists_only_its_own_rehearsals_clashes(self):
        here = self.rehearsal("Here", called=[self.anna])
        self.rehearsal("Same day", called=[self.anna, self.ben])
        self.give(self.anna, self.day)
        self.give(self.ben, self.day)
        for role in ("director", "stage_manager"):
            with self.subTest(role=role):
                self.assertEqual(self.attendance_warnings(here, role), [self.line("Here", self.day, self.anna, self.day)])
                self.assertContains(self.attendance(here, role), 'id="conflict-warnings"', count=1)

    def test_on_the_attendance_page_both_end_days_count_and_the_days_beside_them_do_not(self):
        rehearsal = self.rehearsal("Run", called=[self.anna])
        cases = [
            ((self.day, self.day + 3 * DAY), True),
            ((self.day - 3 * DAY, self.day), True),
            ((self.day - 3 * DAY, self.day - DAY), False),
            ((self.day + DAY, self.day + 3 * DAY), False),
        ]
        for (first, last), warns in cases:
            with self.subTest(first=first, last=last):
                Conflict.objects.all().delete()
                self.give(self.anna, first, last)
                expected = [self.line("Run", self.day, self.anna, first, last)] if warns else []
                self.assertEqual(self.attendance_warnings(rehearsal), expected)

    def test_on_the_attendance_page_the_day_is_the_date_in_the_sites_time_zone(self):
        rehearsal = self.rehearsal("Late call", starts_at=datetime.combine(self.day + DAY, time(2), tzinfo=dt_timezone.utc), called=[self.anna])
        self.give(self.anna, self.day)
        self.assertEqual(self.attendance_warnings(rehearsal), [])
        with override_settings(TIME_ZONE="America/New_York"):
            self.assertEqual(self.attendance_warnings(rehearsal), [self.line("Late call", self.day, self.anna, self.day)])

    def test_the_attendance_page_warns_only_about_called_members_and_not_for_a_past_rehearsal(self):
        uncalled = self.rehearsal("Ben only", called=[self.ben])
        past = self.rehearsal("Last week", starts_at=self.noon(timezone.now().date() - 7 * DAY), called=[self.anna])
        self.give(self.anna, timezone.now().date() - 7 * DAY, self.day)
        for rehearsal in (uncalled, past):
            with self.subTest(rehearsal=rehearsal.title):
                response = self.attendance(rehearsal)
                self.assertEqual(response.context["warnings"], [])
                self.assertNotContains(response, "conflict-warnings")

    def test_a_rehearsal_from_another_production_gives_no_clashes_here(self):
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        Membership.objects.create(production=other, user=self.anna, role="actor")
        there = self.rehearsal("There", production=other, called=[self.anna])
        self.give(self.anna, self.day)
        self.give(self.anna, self.day, production=other)
        rendered = Template("{% load conflict_tags %}{% conflict_warnings production rehearsal %}").render(
            Context({"production": self.production, "rehearsal": there}))
        self.assertEqual(rendered.strip(), "")

    def test_the_attendance_page_runs_the_same_queries_however_many_clashes(self):
        rehearsal = self.rehearsal("Run", called=[self.anna])

        def count(role):
            self.attendance(rehearsal, role)
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(self.attendance(rehearsal, role).status_code, 200)
            return len(queries)

        small = {role: count(role) for role in ("director", "stage_manager")}
        for n in range(6):
            user = get_user_model().objects.create_user(f"extra{n}@example.com")
            Membership.objects.create(production=self.production, user=user, role="actor")
            Attendance.objects.create(rehearsal=rehearsal, actor=user)
            self.give(user, self.day)
            self.give(user, self.day - DAY, self.day + DAY)
        self.give(self.anna, self.day)
        self.assertEqual(len(self.attendance(rehearsal).context["warnings"]), 13)
        self.assertEqual({role: count(role) for role in ("director", "stage_manager")}, small)


class RehearsalPageQueryCountTests(WarningTestCase):
    def count(self, role):
        self.page(role)
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.page(role).status_code, 200)
        return len(queries)

    def test_the_rehearsals_page_runs_the_same_queries_however_many_conflicts_and_rehearsals(self):
        self.rehearsal("Run", called=[self.anna])
        self.give(self.anna, self.day)
        small = {role: self.count(role) for role in ("director", "stage_manager")}
        users = [self.anna, self.ben, self.spare]
        for n in range(4):
            user = get_user_model().objects.create_user(f"extra{n}@example.com")
            Membership.objects.create(production=self.production, user=user, role="actor")
            users.append(user)
        for n in range(5):
            self.rehearsal(f"Run {n}", starts_at=self.noon(self.day + n * DAY), called=users)
        for user in users:
            self.give(user, self.day, self.day + 5 * DAY)
            self.give(user, self.day + 2 * DAY)
        self.assertEqual(len(self.page().context["warnings"]), 45)
        self.assertEqual({role: self.count(role) for role in ("director", "stage_manager")}, small)
