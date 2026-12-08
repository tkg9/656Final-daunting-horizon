import threading
import time
from datetime import datetime, timedelta, timezone as dt_timezone
from io import StringIO
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from productions.models import Attendance, Character, Membership, Production, Rehearsal

from .test_cast import ALL_ROLES, SCRIPT, speak
from .test_workspace import WorkspaceTestCase, add_scenes

EDITORS = ["director", "stage_manager"]
NON_EDITORS = [role for role in ALL_ROLES if role not in EDITORS]
NOBODY_CAST = "Nobody on this call list is cast in these scenes."
SCENE_REFUSED = "Choose scenes from this production&#x27;s script."
NEED_ONE = "Choose at least one scene or one actor to call."


class RehearsalScenesTestCase(WorkspaceTestCase):
    """Scenes 1 to 3: ANNA speaks in 1, BEN in 1 and 2, CARA in 3. ANNA is cast to actor@, BEN to ben@, CARA to nobody."""

    ROLES = ALL_ROLES

    def setUp(self):
        super().setUp()
        User = get_user_model()
        add_scenes(self.production, SCRIPT)
        speak(self.production, {"ANNA": [1], "BEN": [1, 2], "CARA": [3]})
        self.anna = self.users["actor"]
        self.ben = User.objects.create_user("ben@example.com")
        self.spare = User.objects.create_user("spare@example.com")
        for user in (self.ben, self.spare):
            Membership.objects.create(production=self.production, user=user, role="actor")
        self.cast("ANNA", self.anna)
        self.cast("BEN", self.ben)
        self.outsider = User.objects.create_user("outsider@example.com")
        self.list_url = reverse("rehearsal-list", args=[self.pk])

    def member(self, user):
        return user.memberships.get(production=self.production)

    def cast(self, name, user):
        Character.objects.filter(production=self.production, name=name).update(actor=self.member(user) if user else None)

    def scene_ids(self, *numbers, production=None):
        scenes = (production or self.production).scenes.filter(number__in=numbers)
        return list(scenes.values_list("pk", flat=True))

    def payload(self, scenes=(), also=(), **extra):
        return {"title": "Run", "starts_at": "2026-12-15T17:00", "scenes": self.scene_ids(*scenes), "called_actors": [u.pk for u in also], **extra}

    def post_as(self, user, data, url=None, follow=False):
        self.client.force_login(user)
        return self.client.post(url or self.list_url, data, follow=follow)

    def create(self, scenes=(), also=(), role="director"):
        response = self.post_as(self.users[role], self.payload(scenes, also))
        self.assertEqual(response.status_code, 302)
        return Rehearsal.objects.get(pk=response.url.rstrip("/").split("/")[-2])

    def called(self, rehearsal):
        return list(rehearsal.attendance.order_by("actor__username").values_list("actor__username", flat=True))

    def attendance_url(self, rehearsal):
        return reverse("rehearsal-attendance", args=[self.pk, rehearsal.pk])

    def called_as(self, response):
        return {record.actor.username: record.characters or "Also called" for record in response.context["records"]}


class CallListQueryTests(RehearsalScenesTestCase):
    def scenes(self, *numbers):
        return self.production.scenes.filter(number__in=numbers)

    def test_cast_in_gives_each_cast_character_once_with_its_actor(self):
        characters = Character.objects.cast_in(self.scenes(1, 2)).order_by("name")
        self.assertEqual([(c.name, c.actor) for c in characters], [("ANNA", self.member(self.anna)), ("BEN", self.member(self.ben))])

    def test_cast_in_leaves_out_uncast_characters_and_scenes_not_chosen(self):
        self.assertEqual(list(Character.objects.cast_in(self.scenes(3))), [])
        self.assertEqual([c.name for c in Character.objects.cast_in(self.scenes(2))], ["BEN"])

    def test_cast_in_leaves_out_a_member_whose_role_is_no_longer_actor(self):
        Membership.objects.filter(user=self.ben).update(role="crew")
        self.assertEqual([c.name for c in Character.objects.cast_in(self.scenes(1, 2))], ["ANNA"])

    def test_characters_by_actor_maps_each_called_user_to_their_characters_in_one_query(self):
        self.cast("CARA", self.anna)
        rehearsal = Rehearsal.objects.create(production=self.production, title="Run", starts_at=timezone.now(), created_by=self.users["director"])
        rehearsal.scenes.set(self.scenes(1, 3))
        with self.assertNumQueries(1):
            by_actor = rehearsal.characters_by_actor()
        self.assertEqual(by_actor, {self.anna.pk: ["ANNA", "CARA"], self.ben.pk: ["BEN"]})

    def test_characters_by_actor_is_empty_without_scenes(self):
        rehearsal = Rehearsal.objects.create(production=self.production, title="Run", starts_at=timezone.now(), created_by=self.users["director"])
        self.assertEqual(rehearsal.characters_by_actor(), {})

    def test_upcoming_for_lists_future_rehearsals_the_user_is_called_to_soonest_first_with_scenes(self):
        now = timezone.now()

        def rehearsal(title, days, production=None, call=True, scenes=(1,)):
            production = production or self.production
            made = Rehearsal.objects.create(production=production, title=title, starts_at=now + timedelta(days=days), created_by=self.users["director"])
            made.scenes.set(production.scenes.filter(number__in=scenes))
            if call:
                Attendance.objects.create(rehearsal=made, actor=self.anna)
            return made

        later = rehearsal("Later", 5, scenes=(3, 1))
        sooner = rehearsal("Sooner", 1)
        rehearsal("Past", -1)
        rehearsal("Not called", 2, call=False)
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        add_scenes(other, SCRIPT)
        Membership.objects.create(production=other, user=self.anna, role="actor")
        elsewhere = rehearsal("Elsewhere", 3, production=other)
        with self.assertNumQueries(2):
            rows = [(r.title, [s.number for s in r.scenes.all()]) for r in self.production.rehearsals.upcoming_for(self.anna)]
        self.assertEqual(rows, [("Sooner", [1]), ("Later", [1, 3])])
        self.assertEqual(list(Rehearsal.objects.upcoming_for(self.anna)), [sooner, elsewhere, later])
        self.assertEqual(list(Rehearsal.objects.upcoming_for(self.ben)), [])

    def future_call(self, production, user, title):
        made = Rehearsal.objects.create(production=production, title=title, starts_at=timezone.now() + timedelta(days=1), created_by=self.users["director"])
        Attendance.objects.create(rehearsal=made, actor=user)
        return made

    def test_upcoming_for_leaves_out_a_production_the_user_was_removed_from(self):
        kept = self.future_call(self.production, self.anna, "Kept")
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        Membership.objects.create(production=other, user=self.anna, role="actor")
        self.future_call(other, self.anna, "Left")
        Membership.objects.filter(production=other, user=self.anna).delete()
        self.assertEqual(list(Rehearsal.objects.upcoming_for(self.anna)), [kept])
        self.assertEqual(list(other.rehearsals.upcoming_for(self.anna)), [])

    def test_upcoming_for_gives_a_member_of_two_productions_each_rehearsal_once(self):
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        Membership.objects.create(production=other, user=self.anna, role="actor")
        for production in (self.production, other):
            Membership.objects.create(production=production, user=get_user_model().objects.create_user(f"x{production.pk}@example.com"), role="actor")
        here = self.future_call(self.production, self.anna, "Here")
        there = self.future_call(other, self.anna, "There")
        Attendance.objects.create(rehearsal=there, actor=self.ben)
        with self.assertNumQueries(2):
            rows = [(r.title, list(r.scenes.all())) for r in Rehearsal.objects.upcoming_for(self.anna)]
        self.assertEqual(sorted(title for title, _ in rows), ["Here", "There"])
        self.assertEqual(sorted(r.pk for r in Rehearsal.objects.upcoming_for(self.anna)), sorted([here.pk, there.pk]))


class CreateRehearsalTests(RehearsalScenesTestCase):
    def test_a_director_or_stage_manager_creates_a_rehearsal_with_title_time_and_scenes(self):
        for role in EDITORS:
            with self.subTest(role=role):
                response = self.post_as(self.users[role], self.payload(scenes=(1, 2), title=f"Run for {role}"))
                rehearsal = Rehearsal.objects.get(title=f"Run for {role}")
                self.assertRedirects(response, self.attendance_url(rehearsal))
                self.assertEqual([s.number for s in rehearsal.scenes.order_by("number")], [1, 2])
                self.assertEqual(rehearsal.starts_at, datetime(2026, 12, 15, 17, 0, tzinfo=dt_timezone.utc))
                self.assertEqual(rehearsal.created_by, self.users[role])
                self.assertEqual(rehearsal.production, self.production)

    def test_every_actor_cast_in_a_chosen_scene_is_called_once(self):
        rehearsal = self.create(scenes=(1, 2))
        self.assertEqual(self.called(rehearsal), ["actor@example.com", "ben@example.com"])
        self.assertEqual(Attendance.objects.filter(rehearsal=rehearsal, actor=self.ben).count(), 1)
        self.assertEqual(set(rehearsal.attendance.values_list("status", flat=True)), {""})

    def test_an_actor_with_two_characters_in_the_chosen_scenes_is_called_once(self):
        self.cast("CARA", self.anna)
        rehearsal = self.create(scenes=(1, 3))
        self.assertEqual(self.called(rehearsal), ["actor@example.com", "ben@example.com"])

    def test_an_actor_not_cast_in_a_chosen_scene_is_left_off(self):
        rehearsal = self.create(scenes=(2,))
        self.assertEqual(self.called(rehearsal), ["ben@example.com"])

    def test_also_call_adds_actors_and_calls_each_person_once(self):
        rehearsal = self.create(scenes=(2,), also=(self.ben, self.spare))
        self.assertEqual(self.called(rehearsal), ["ben@example.com", "spare@example.com"])

    def test_also_call_alone_calls_actors_in_a_production_not_cast_yet(self):
        Character.objects.update(actor=None)
        rehearsal = self.create(also=(self.spare, self.anna))
        self.assertEqual(self.called(rehearsal), ["actor@example.com", "spare@example.com"])
        self.assertEqual(list(rehearsal.scenes.all()), [])

    def test_a_rehearsal_needs_at_least_one_scene_or_one_actor(self):
        response = self.post_as(self.users["director"], self.payload())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'role="alert"')
        self.assertContains(response, NEED_ONE)
        self.assertFalse(Rehearsal.objects.exists())

    def test_nobody_cast_in_the_chosen_scenes_still_creates_the_rehearsal_and_links_to_cast(self):
        response = self.post_as(self.users["director"], self.payload(scenes=(3,)), follow=True)
        rehearsal = Rehearsal.objects.get()
        self.assertEqual(response.redirect_chain, [(self.attendance_url(rehearsal), 302)])
        self.assertEqual(self.called(rehearsal), [])
        self.assertContains(response, NOBODY_CAST)
        self.assertContains(response, f'href="{reverse("cast", args=[self.pk])}"')

    def test_the_nobody_cast_note_shows_when_only_also_called_people_are_called(self):
        response = self.post_as(self.users["stage_manager"], self.payload(scenes=(3,), also=(self.spare,)), follow=True)
        self.assertContains(response, NOBODY_CAST)
        self.assertEqual(self.called_as(response), {"spare@example.com": "Also called"})

    def test_the_nobody_cast_note_is_not_shown_when_someone_is_cast(self):
        response = self.post_as(self.users["director"], self.payload(scenes=(2, 3)), follow=True)
        self.assertNotContains(response, NOBODY_CAST)

    def view(self, rehearsal):
        self.client.force_login(self.users["director"])
        return self.client.get(self.attendance_url(rehearsal))

    def test_the_note_shows_when_the_called_actors_casting_is_removed_later(self):
        rehearsal = self.create(scenes=(2,))
        self.cast("BEN", None)
        response = self.view(rehearsal)
        self.assertContains(response, NOBODY_CAST)
        self.assertEqual(self.called_as(response), {"ben@example.com": "Also called"})

    def test_the_note_stays_when_someone_not_on_the_call_list_is_cast_later(self):
        rehearsal = self.create(scenes=(3,), also=(self.ben,))
        self.cast("CARA", self.spare)
        response = self.view(rehearsal)
        self.assertContains(response, NOBODY_CAST)
        self.assertEqual(self.called_as(response), {"ben@example.com": "Also called"})

    def test_an_actor_whose_role_changed_on_the_company_page_is_not_called(self):
        self.client.force_login(self.users["director"])
        self.client.post(reverse("company-role", args=[self.pk, self.member(self.ben).pk]), {"role": "crew"})
        self.assertIsNone(Character.objects.get(production=self.production, name="BEN").actor)
        rehearsal = self.create(scenes=(1, 2))
        self.assertEqual(self.called(rehearsal), ["actor@example.com"])

    def test_an_actor_whose_role_changed_while_still_linked_to_a_character_is_not_called(self):
        Membership.objects.filter(production=self.production, user=self.ben).update(role="crew")
        self.assertEqual(Character.objects.get(production=self.production, name="BEN").actor, self.member(self.ben))
        rehearsal = self.create(scenes=(1, 2))
        self.assertEqual(self.called(rehearsal), ["actor@example.com"])

    def test_the_form_lists_this_productions_scenes_in_order_and_only_its_actors(self):
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        add_scenes(other, "SCENE 1. Elsewhere.\nZED: Hi.")
        Membership.objects.create(production=other, user=self.outsider, role="actor")
        self.client.force_login(self.users["director"])
        response = self.client.get(self.list_url)
        form = response.context["form"]
        self.assertEqual([label for _, label in form.fields["scenes"].choices], ["1 · SCENE 1. The dock.", "2 · SCENE 2. The road.", "3 · SCENE 3. The house."])
        self.assertEqual([u.username for u in form.fields["called_actors"].queryset], ["actor@example.com", "ben@example.com", "spare@example.com"])
        self.assertEqual(form.fields["called_actors"].label, "Also call")
        self.assertEqual(response.content.decode().count('name="scenes"'), 3)
        self.assertContains(response, '<div id="id_scenes" class="checklist">')
        self.assertNotContains(response, "Elsewhere")

    def test_the_form_is_shown_when_there_are_scenes_but_no_actors(self):
        Membership.objects.filter(role="actor").delete()
        self.client.force_login(self.users["director"])
        response = self.client.get(self.list_url)
        self.assertContains(response, "Create rehearsal")
        self.assertContains(response, 'name="scenes"', count=3)

    def test_start_times_are_stored_and_shown_in_utc(self):
        rehearsal = self.create(scenes=(1,))
        self.client.force_login(self.users["director"])
        self.assertContains(self.client.get(self.attendance_url(rehearsal)), "Dec 15, 2026 17:00 UTC")
        self.assertContains(self.client.get(self.list_url), "Dec 15, 2026 17:00 UTC")


class CrossProductionTests(RehearsalScenesTestCase):
    def setUp(self):
        super().setUp()
        self.other = Production.objects.create(title="Other", created_by=self.outsider)
        add_scenes(self.other, SCRIPT)
        Membership.objects.create(production=self.other, user=self.outsider, role="actor")
        Membership.objects.create(production=self.other, user=self.users["director"], role="director")

    def assert_refused(self, data, message):
        response = self.post_as(self.users["director"], data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'role="alert"')
        self.assertContains(response, message)
        self.assertFalse(Rehearsal.objects.exists())
        self.assertFalse(Attendance.objects.exists())

    def test_a_scene_from_another_production_is_refused_and_nothing_is_saved(self):
        foreign = self.scene_ids(1, production=self.other)
        self.assert_refused({**self.payload(), "scenes": foreign}, SCENE_REFUSED)
        self.assert_refused({**self.payload(), "scenes": self.scene_ids(1, 2) + foreign}, SCENE_REFUSED)
        self.assert_refused({**self.payload(also=(self.spare,)), "scenes": foreign}, SCENE_REFUSED)

    def test_a_scene_value_that_is_not_a_scene_is_refused(self):
        self.assert_refused({**self.payload(), "scenes": ["x"]}, SCENE_REFUSED)
        self.assert_refused({**self.payload(), "scenes": ["999999"]}, SCENE_REFUSED)

    def test_also_call_refuses_another_productions_actor_and_members_who_are_not_actors(self):
        not_actors = [self.users[role] for role in ALL_ROLES if role != "actor"]
        for user in [self.outsider, *not_actors]:
            with self.subTest(user=user.username):
                self.assert_refused(self.payload(scenes=(1,), also=(user,)), "Choose actors in this company.")

    def test_a_rehearsal_of_another_production_is_404_for_a_member_of_both(self):
        rehearsal = Rehearsal.objects.create(production=self.other, title="Other run", starts_at=timezone.now(), created_by=self.outsider)
        record = Attendance.objects.create(rehearsal=rehearsal, actor=self.outsider)
        url = self.attendance_url(rehearsal)
        self.client.force_login(self.users["director"])
        self.assertEqual(self.client.get(url).status_code, 404)
        Membership.objects.filter(production=self.other, user=self.users["director"]).update(role="stage_manager")
        Membership.objects.filter(production=self.production, user=self.users["director"]).update(role="stage_manager")
        self.assertEqual(self.client.post(url, {f"actor_{record.pk}": "absent"}).status_code, 404)
        record.refresh_from_db()
        self.assertEqual(record.status, "")


class RehearsalDisplayTests(RehearsalScenesTestCase):
    def test_the_list_shows_each_rehearsals_scenes_in_script_order(self):
        self.create(scenes=(3, 1))
        Rehearsal.objects.create(production=self.production, title="Plain", starts_at=timezone.now(), created_by=self.users["director"])
        for role in EDITORS:
            with self.subTest(role=role):
                self.client.force_login(self.users[role])
                response = self.client.get(self.list_url)
                rows = {r.title: [s.number for s in r.scenes.all()] for r in response.context["rehearsals"]}
                self.assertEqual(rows, {"Run": [1, 3], "Plain": []})
                self.assertRegex(response.content.decode(), r"1 SCENE 1\. The dock\. · 3 SCENE 3\. The house\.")

    def test_the_attendance_page_shows_the_scenes_in_script_order(self):
        rehearsal = self.create(scenes=(3, 1))
        for role in EDITORS:
            with self.subTest(role=role):
                self.client.force_login(self.users[role])
                response = self.client.get(self.attendance_url(rehearsal))
                self.assertEqual([s.number for s in response.context["scenes"]], [1, 3])
                html = response.content.decode()
                self.assertLess(html.index("SCENE 1. The dock."), html.index("SCENE 3. The house."))

    def test_each_called_person_is_shown_with_the_characters_that_call_them(self):
        self.cast("CARA", self.anna)
        rehearsal = self.create(scenes=(1, 3), also=(self.spare,))
        for role in EDITORS:
            with self.subTest(role=role):
                self.client.force_login(self.users[role])
                response = self.client.get(self.attendance_url(rehearsal))
                self.assertEqual(self.called_as(response), {
                    "actor@example.com": ["ANNA", "CARA"], "ben@example.com": ["BEN"], "spare@example.com": "Also called",
                })
                self.assertContains(response, '<strong>actor@example.com</strong> <span class="meta">ANNA, CARA</span>', html=False)
                self.assertContains(response, '<strong>spare@example.com</strong> <span class="meta">Also called</span>', html=False)

    def test_someone_whose_casting_has_changed_shows_as_also_called(self):
        rehearsal = self.create(scenes=(1, 2))
        self.cast("BEN", self.spare)
        self.cast("ANNA", None)
        self.client.force_login(self.users["director"])
        response = self.client.get(self.attendance_url(rehearsal))
        self.assertEqual(self.called_as(response), {"actor@example.com": "Also called", "ben@example.com": "Also called"})


class ScriptReplacementTests(RehearsalScenesTestCase):
    def test_replacing_the_script_keeps_the_rehearsal_and_attendance_and_drops_its_scenes(self):
        rehearsal = self.create(scenes=(1, 2), also=(self.spare,))
        record = rehearsal.attendance.get(actor=self.anna)
        self.post_as(self.users["stage_manager"], {f"actor_{record.pk}": "present"}, url=self.attendance_url(rehearsal))
        response = self.post_as(self.users["director"], {"script": "SCENE 1. New.\nDORA: Hi."}, url=reverse("script-upload", args=[self.pk]))
        self.assertRedirects(response, reverse("production-detail", args=[self.pk]))
        self.assertEqual(list(self.production.scenes.values_list("heading", flat=True)), ["SCENE 1. New."])
        rehearsal.refresh_from_db()
        self.assertEqual(list(rehearsal.scenes.all()), [])
        self.assertEqual(self.called(rehearsal), ["actor@example.com", "ben@example.com", "spare@example.com"])
        record.refresh_from_db()
        self.assertEqual(record.status, "present")
        for role in EDITORS:
            with self.subTest(role=role):
                self.client.force_login(self.users[role])
                response = self.client.get(self.attendance_url(rehearsal))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(list(response.context["scenes"]), [])
                self.assertContains(response, "No scenes listed.")
                self.assertNotContains(response, NOBODY_CAST)
                self.assertEqual(set(self.called_as(response).values()), {"Also called"})
                self.assertEqual(self.client.get(self.list_url).status_code, 200)


class RehearsalRoleTests(RehearsalScenesTestCase):
    def setUp(self):
        super().setUp()
        self.rehearsal = Rehearsal.objects.create(production=self.production, title="Fixture", starts_at=timezone.now(), created_by=self.users["director"])
        self.record = Attendance.objects.create(rehearsal=self.rehearsal, actor=self.anna)
        self.url = self.attendance_url(self.rehearsal)
        self.create_data = self.payload(scenes=(1,), also=(self.spare,), title="Created")

    def snapshot(self):
        return (
            list(Rehearsal.objects.order_by("title").values_list("title", flat=True)),
            list(Attendance.objects.order_by("rehearsal__title", "actor__username").values_list("rehearsal__title", "actor__username", "status")),
        )

    def test_editors_open_both_pages_and_every_other_role_gets_404(self):
        for role in ALL_ROLES:
            for url in (self.list_url, self.url):
                with self.subTest(role=role, url=url):
                    self.client.force_login(self.users[role])
                    self.assertEqual(self.client.get(url).status_code, 200 if role in EDITORS else 404)
        self.client.force_login(self.outsider)
        for url in (self.list_url, self.url):
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_the_create_post_with_scenes_and_also_call_works_only_for_editors(self):
        for role in EDITORS:
            with self.subTest(role=role):
                response = self.post_as(self.users[role], {**self.create_data, "title": f"By {role}"})
                self.assertEqual(response.status_code, 302)
                self.assertEqual(self.called(Rehearsal.objects.get(title=f"By {role}")), ["actor@example.com", "ben@example.com", "spare@example.com"])
        before = self.snapshot()
        for user in [*(self.users[role] for role in NON_EDITORS), self.outsider]:
            with self.subTest(user=user.username):
                self.assertEqual(self.post_as(user, self.create_data).status_code, 404)
        self.assertEqual(self.snapshot(), before)

    def test_only_stage_managers_record_attendance(self):
        payload = {f"actor_{self.record.pk}": "absent"}
        self.assertEqual(self.post_as(self.users["director"], payload, url=self.url).status_code, 403)
        for user in [*(self.users[role] for role in NON_EDITORS), self.outsider]:
            with self.subTest(user=user.username):
                self.assertEqual(self.post_as(user, payload, url=self.url).status_code, 404)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, "")
        self.assertRedirects(self.post_as(self.users["stage_manager"], payload, url=self.url), self.url)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, "absent")

    def test_a_logged_out_visitor_is_sent_to_login_and_nothing_changes(self):
        before = self.snapshot()
        for url, data in ((self.list_url, self.create_data), (self.url, {f"actor_{self.record.pk}": "absent"})):
            with self.subTest(url=url):
                login = f"{reverse('login')}?next={url}"
                self.assertRedirects(self.client.get(url), login, fetch_redirect_response=False)
                self.assertRedirects(self.client.post(url, data), login, fetch_redirect_response=False)
        self.assertEqual(self.snapshot(), before)

    def test_the_create_post_needs_the_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users["director"])
        before = self.snapshot()
        self.assertEqual(client.post(self.list_url, self.create_data).status_code, 403)
        self.assertEqual(self.snapshot(), before)


class RehearsalQueryCountTests(RehearsalScenesTestCase):
    def build(self, rehearsals, scenes, extra_actors):
        Rehearsal.objects.all().delete()
        for n in range(extra_actors):
            user = get_user_model().objects.create_user(f"extra{rehearsals}-{n}@example.com")
            membership = Membership.objects.create(production=self.production, user=user, role="actor")
            character = Character.objects.create(production=self.production, name=f"EXTRA {rehearsals}-{n}", actor=membership)
            character.scenes.set(self.production.scenes.all())
        for n in range(rehearsals):
            rehearsal = self.create(scenes=range(1, scenes + 1), also=(self.spare,))
        return rehearsal

    def count(self, role, url):
        self.client.force_login(self.users[role])
        self.client.get(url)
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.client.get(url).status_code, 200)
        return len(queries)

    def test_the_list_runs_the_same_queries_for_more_rehearsals_scenes_and_actors(self):
        self.build(1, 1, 0)
        small = {role: self.count(role, self.list_url) for role in EDITORS}
        self.build(6, 3, 5)
        self.assertEqual(Rehearsal.objects.count(), 6)
        self.assertEqual({role: self.count(role, self.list_url) for role in EDITORS}, small)

    def test_the_attendance_page_runs_the_same_queries_for_more_scenes_and_called_actors(self):
        small = self.build(1, 1, 0)
        small_counts = {role: self.count(role, self.attendance_url(small)) for role in EDITORS}
        large = self.build(1, 3, 6)
        self.assertEqual(large.attendance.count(), 9)
        self.assertEqual({role: self.count(role, self.attendance_url(large)) for role in EDITORS}, small_counts)


class SeedRehearsalTests(TestCase):
    def test_seed_adds_one_demo_rehearsal_with_a_call_list_and_keeps_later_changes(self):
        call_command("seed", stdout=StringIO())
        call_command("seed", stdout=StringIO())
        production = Production.objects.get(title="Demo production")
        rehearsal = production.rehearsals.get()
        self.assertEqual([s.number for s in rehearsal.scenes.order_by("number")], [1, 2])
        self.assertTrue(timedelta(days=6) < rehearsal.starts_at - timezone.now() < timedelta(days=8))
        self.assertEqual([a.actor.username for a in rehearsal.attendance.all()], ["member@example.com"])
        rehearsal.title = "Renamed"
        rehearsal.save()
        rehearsal.scenes.clear()
        call_command("seed", stdout=StringIO())
        self.assertEqual([(r.title, r.scenes.count()) for r in production.rehearsals.all()], [("Renamed", 0)])


@skipUnless(connection.vendor == "postgresql", "Needs Postgres row locks; SQLite ignores select_for_update. Runs in CI.")
class RehearsalCreateLockTests(TransactionTestCase):
    def wait_for_a_lock_waiter(self):
        with connection.cursor() as cursor:
            for _ in range(300):
                cursor.execute("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'")
                if cursor.fetchone()[0]:
                    return True
                time.sleep(0.1)
        return False

    def test_a_create_waits_for_a_script_replacement_and_validates_against_the_new_script(self):
        User = get_user_model()
        director = User.objects.create_user("director@example.com")
        actor = User.objects.create_user("actor@example.com")
        production = Production.objects.create(title="Our Town", created_by=director)
        Membership.objects.create(production=production, user=director, role="director")
        member = Membership.objects.create(production=production, user=actor, role="actor")
        add_scenes(production, SCRIPT)
        speak(production, {"ANNA": [1]})
        Character.objects.filter(production=production, name="ANNA").update(actor=member)
        data = {"title": "Run", "starts_at": "2026-12-15T17:00", "scenes": [production.scenes.get(number=1).pk]}
        locked, release, created = threading.Event(), threading.Event(), threading.Event()
        responses, errors = [], []

        def replace_script():
            # The same lock and writes as the script-replace view.
            try:
                with transaction.atomic():
                    Production.objects.select_for_update().only("pk").get(pk=production.pk)
                    locked.set()
                    release.wait(timeout=30)
                    production.scenes.all().delete()
                    add_scenes(production, "SCENE 1. New.\nDORA: Hi.")
            except Exception as exc:
                errors.append(exc)
            finally:
                locked.set()
                connection.close()

        def create():
            try:
                client = Client()
                client.force_login(director)
                responses.append(client.post(reverse("rehearsal-list", args=[production.pk]), data))
            except Exception as exc:
                errors.append(exc)
            finally:
                created.set()
                connection.close()

        replacer = threading.Thread(target=replace_script)
        replacer.start()
        self.assertTrue(locked.wait(timeout=30))
        creator = threading.Thread(target=create)
        creator.start()
        try:
            self.assertTrue(self.wait_for_a_lock_waiter())
            self.assertFalse(created.is_set())
        finally:
            release.set()
            replacer.join(timeout=60)
            creator.join(timeout=60)
        # Without the lock in the view the create validates the old scene first and fails on it at commit.
        self.assertEqual(errors, [])
        self.assertEqual(responses[0].status_code, 200)
        self.assertContains(responses[0], SCENE_REFUSED)
        self.assertFalse(Rehearsal.objects.exists())
        self.assertFalse(Attendance.objects.exists())
        self.assertEqual(list(production.scenes.values_list("heading", flat=True)), ["SCENE 1. New."])
