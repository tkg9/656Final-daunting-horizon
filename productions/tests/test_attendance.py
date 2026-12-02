from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from productions.models import Attendance, Membership, Production, Rehearsal


class AttendanceTests(TestCase):
    def setUp(self):
        self.users = {}
        self.production = Production.objects.create(
            title="Our Town", created_by=get_user_model().objects.create_user("creator")
        )
        for role in ["stage_manager", "director", "actor", "crew"]:
            user = get_user_model().objects.create_user(role)
            Membership.objects.create(production=self.production, user=user, role=role)
            self.users[role] = user
        self.outsider = get_user_model().objects.create_user("outsider")
        self.rehearsal = Rehearsal.objects.create(
            production=self.production, title="Act 1", starts_at=timezone.now(),
            created_by=self.users["director"],
        )
        self.record = Attendance.objects.create(rehearsal=self.rehearsal, actor=self.users["actor"])
        self.url = reverse("rehearsal-attendance", args=[self.production.pk, self.rehearsal.pk])
        self.list_url = reverse("rehearsal-list", args=[self.production.pk])
        self.payload = {f"actor_{self.record.pk}": "present"}
        self.client.force_login(self.users["stage_manager"])

    def test_stage_manager_records_and_corrects_attendance(self):
        for status in ["present", "absent", ""]:
            with self.subTest(status=status):
                response = self.client.post(self.url, {f"actor_{self.record.pk}": status}, follow=True)
                self.assertContains(response, "Attendance saved.")
                self.record.refresh_from_db()
                self.assertEqual(self.record.status, status)
                self.assertEqual(self.record.recorded_by, self.users["stage_manager"])
                self.assertIsNotNone(self.record.recorded_at)
        self.assertEqual(Attendance.objects.count(), 1)

    def test_director_views_record_but_cannot_change_it(self):
        self.client.post(self.url, self.payload)
        self.client.force_login(self.users["director"])
        response = self.client.get(self.url)
        self.assertContains(response, "Present")
        self.assertNotContains(response, "Save attendance")
        self.assertEqual(self.client.post(self.url, {f"actor_{self.record.pk}": "absent"}).status_code, 403)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, "present")

    def test_actors_crew_and_nonmembers_cannot_access_or_modify_attendance(self):
        for user in [self.users["actor"], self.users["crew"], self.outsider]:
            self.client.force_login(user)
            for url in [self.url, self.list_url]:
                self.assertEqual(self.client.get(url).status_code, 404)
                self.assertEqual(self.client.post(url, self.payload).status_code, 404)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, "")

    def test_anonymous_users_must_log_in(self):
        self.client.logout()
        for url in [self.url, self.list_url]:
            self.assertEqual(self.client.get(url).status_code, 302)
            self.assertEqual(self.client.post(url, self.payload).status_code, 302)

    def test_create_rehearsal_calls_only_selected_actors(self):
        response = self.client.post(self.list_url, {
            "title": "Run-through", "starts_at": "2026-12-03T15:00",
            "called_actors": [self.users["actor"].pk],
        })
        rehearsal = Rehearsal.objects.get(title="Run-through")
        self.assertRedirects(response, reverse("rehearsal-attendance", args=[self.production.pk, rehearsal.pk]))
        self.assertEqual(list(rehearsal.attendance.values_list("actor_id", flat=True)), [self.users["actor"].pk])
        self.assertEqual(rehearsal.attendance.get().status, "")

    def test_roster_rejects_nonactors_and_actors_from_other_productions(self):
        other = Production.objects.create(title="Other", created_by=self.outsider)
        Membership.objects.create(production=other, user=self.outsider, role="actor")
        for user in [self.outsider, self.users["director"], self.users["crew"]]:
            response = self.client.post(self.list_url, {
                "title": "Invalid", "starts_at": "2026-12-03T15:00", "called_actors": [user.pk],
            })
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors)
        self.assertEqual(Rehearsal.objects.count(), 1)

    def test_invalid_status_does_not_partially_save(self):
        second = Attendance.objects.create(rehearsal=self.rehearsal, actor=self.outsider)
        response = self.client.post(self.url, {**self.payload, f"actor_{second.pk}": "invalid"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, "")

    def test_other_rehearsal_records_cannot_be_modified(self):
        other = Production.objects.create(title="Other", created_by=self.outsider)
        rehearsal = Rehearsal.objects.create(production=other, title="Other", starts_at=timezone.now(), created_by=self.outsider)
        record = Attendance.objects.create(rehearsal=rehearsal, actor=self.outsider)
        self.client.post(self.url, {**self.payload, f"actor_{record.pk}": "absent"})
        record.refresh_from_db()
        self.assertEqual(record.status, "")
        url = reverse("rehearsal-attendance", args=[self.production.pk, rehearsal.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, self.payload).status_code, 404)

    def test_unrecorded_is_visible_and_get_does_not_mark_absent(self):
        self.assertContains(self.client.get(self.url), "Not recorded")
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, "")
        self.assertIsNone(self.record.recorded_at)

    def test_repeated_save_does_not_change_recording_timestamp(self):
        self.client.post(self.url, self.payload)
        self.record.refresh_from_db()
        original = self.record.recorded_at
        self.client.post(self.url, self.payload)
        self.record.refresh_from_db()
        self.assertEqual(original, self.record.recorded_at)

    def test_database_prevents_duplicate_attendance(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Attendance.objects.create(rehearsal=self.rehearsal, actor=self.users["actor"])
