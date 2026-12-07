from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from productions.models import ActorNote, Attendance, Character, Membership, Production, Rehearsal, Scene

from .test_cast import ALL_ROLES, NON_ACTORS, SCRIPT, speak
from .test_workspace import WorkspaceTestCase, add_scenes, nav_links

NOT_CAST = "You have not been cast yet."


class MyPartTestCase(WorkspaceTestCase):
    """Scenes 1 to 3: ANNA speaks in 1, BEN in 1 and 2, CARA in 3. actor@ and ben@ have the actor role; nobody is cast."""

    ROLES = ALL_ROLES

    def setUp(self):
        super().setUp()
        add_scenes(self.production, SCRIPT)
        self.characters = speak(self.production, {"ANNA": [1], "BEN": [1, 2], "CARA": [3]})
        self.ben = get_user_model().objects.create_user("ben@example.com")
        Membership.objects.create(production=self.production, user=self.ben, role="actor")
        self.outsider = get_user_model().objects.create_user("outsider@example.com")
        self.url = reverse("my-part", args=[self.pk])

    def member(self, user):
        return user.memberships.get(production=self.production)

    def cast(self, name, user):
        Character.objects.filter(production=self.production, name=name).update(actor=self.member(user))

    def page(self, user=None):
        self.client.force_login(user or self.users["actor"])
        return self.client.get(self.url)

    def main(self, response):
        return response.content.decode().split('class="workspace-main"', 1)[1]

    def section(self, response, section_id):
        """The page from this h2 up to the next h2."""
        return self.main(response).split(f'id="{section_id}"', 1)[1].split("<h2", 1)[0]

    def note(self, user, text, author=None, minutes_ago=0):
        note = ActorNote.objects.create(actor=self.member(user), author=author or self.users["director"], text=text)
        ActorNote.objects.filter(pk=note.pk).update(created_at=timezone.now() - timedelta(minutes=minutes_ago))
        return note

    def rehearsal(self, title, days, called=(), scenes=(), production=None):
        production = production or self.production
        rehearsal = Rehearsal.objects.create(
            production=production, title=title, starts_at=timezone.now() + timedelta(days=days), created_by=self.users["director"])
        rehearsal.scenes.set(production.scenes.filter(number__in=scenes))
        for user in called:
            Attendance.objects.create(rehearsal=rehearsal, actor=user)
        return rehearsal


class MyPartAccessTests(MyPartTestCase):
    def test_the_address_has_no_member_id(self):
        self.assertEqual(self.url, f"/productions/{self.pk}/my-part/")

    def test_an_actor_opens_my_part(self):
        response = self.page()
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "productions/my_part.html")

    def test_every_other_role_and_a_non_member_get_404(self):
        for role in NON_ACTORS:
            with self.subTest(role=role):
                self.assertEqual(self.page(self.users[role]).status_code, 404)
        self.assertEqual(self.page(self.outsider).status_code, 404)

    def test_an_actor_of_another_production_gets_404(self):
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        Membership.objects.create(production=other, user=self.outsider, role="actor")
        self.assertEqual(self.page(self.outsider).status_code, 404)

    def test_a_logged_out_visitor_is_sent_to_login(self):
        for response in (self.client.get(self.url), self.client.post(self.url)):
            self.assertRedirects(response, f"{reverse('login')}?next={self.url}", fetch_redirect_response=False)

    def test_the_page_takes_no_post(self):
        for user in [*self.users.values(), self.outsider]:
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_my_part_is_second_in_the_nav_for_actors_only_and_current_on_its_page(self):
        links = nav_links(self.page())
        self.assertEqual([label for _, label, _ in links][:3], ["Overview", "My part", "Info"])
        self.assertEqual([(href, mark) for href, _, mark in links if mark], [(self.url, "page")])
        for role in NON_ACTORS:
            with self.subTest(role=role):
                self.assertNotIn("My part", [label for _, label, _ in nav_links(self.get(role, "production-detail"))])

    def test_the_cast_page_links_an_actor_to_my_part(self):
        response = self.get("actor", "cast")
        your_part = response.content.decode().split('id="your-part"', 1)[1].split("</section>", 1)[0]
        self.assertIn(f'href="{self.url}"', your_part)


class MyPartCharactersTests(MyPartTestCase):
    def test_it_shows_each_character_the_actor_is_cast_in(self):
        self.cast("ANNA", self.users["actor"])
        self.cast("CARA", self.users["actor"])
        self.cast("BEN", self.ben)
        characters = self.section(self.page(), "characters")
        self.assertIn("<h3>ANNA</h3>", characters)
        self.assertIn("<h3>CARA</h3>", characters)
        self.assertNotIn("BEN", characters)
        self.assertNotIn(NOT_CAST, characters)

    def test_each_character_links_to_its_scenes_on_the_page(self):
        self.cast("ANNA", self.users["actor"])
        self.cast("BEN", self.users["actor"])
        anna, ben = self.section(self.page(), "characters").split("<h3>BEN</h3>")
        self.assertIn('href="#scene-1"', anna)
        self.assertNotIn('href="#scene-2"', anna)
        self.assertIn('href="#scene-1"', ben)
        self.assertIn('href="#scene-2"', ben)

    def test_a_character_with_no_scenes_says_so(self):
        Character.objects.create(production=self.production, name="DAN", actor=self.member(self.users["actor"]))
        self.assertIn("DAN does not speak in any scene yet.", self.section(self.page(), "characters"))


class MyPartScenesTests(MyPartTestCase):
    def test_only_the_scenes_where_the_characters_speak_are_shown_with_their_full_text(self):
        self.cast("ANNA", self.users["actor"])
        self.cast("CARA", self.users["actor"])
        scenes = self.section(self.page(), "scenes")
        self.assertIn('id="scene-1"', scenes)
        self.assertIn('id="scene-3"', scenes)
        self.assertNotIn('id="scene-2"', scenes)
        self.assertIn("SCENE 1. The dock.", scenes)
        self.assertIn("BEN: Stand by.", scenes)
        self.assertIn("CARA: Home.", scenes)
        self.assertNotIn("BEN: Go.", scenes)

    def test_the_actors_own_lines_are_marked_and_no_others(self):
        self.cast("ANNA", self.users["actor"])
        scenes = self.section(self.page(), "scenes")
        self.assertIn("<mark>ANNA: Ready.</mark>", scenes)
        self.assertEqual(scenes.count("<mark>"), 1)
        self.assertIn("\nBEN: Stand by.", scenes)

    def test_another_actors_page_marks_their_lines_in_a_shared_scene(self):
        self.cast("ANNA", self.users["actor"])
        self.cast("BEN", self.ben)
        scenes = self.section(self.page(self.ben), "scenes")
        self.assertIn("<mark>BEN: Stand by.</mark>", scenes)
        self.assertIn("<mark>BEN: Go.</mark>", scenes)
        self.assertNotIn("<mark>ANNA", scenes)

    def test_two_characters_in_one_scene_show_the_scene_once_with_both_marked(self):
        self.cast("ANNA", self.users["actor"])
        self.cast("BEN", self.users["actor"])
        response = self.page()
        scenes = self.section(response, "scenes")
        self.assertEqual(scenes.count('id="scene-1"'), 1)
        self.assertIn("<mark>ANNA: Ready.</mark>", scenes)
        self.assertIn("<mark>BEN: Stand by.</mark>", scenes)
        self.assertEqual([s.number for s in response.context["scenes"]], [1, 2])

    def test_a_speech_under_a_name_on_its_own_line_is_marked_to_the_blank_line(self):
        Scene.objects.filter(production=self.production, number=3).delete()
        Scene.objects.create(production=self.production, number=3, heading="SCENE 3. The house.",
                             text="SCENE 3. The house.\nCARA\nHome at last,\nand late.\n\nThe door closes.")
        self.characters["CARA"].scenes.set(self.production.scenes.filter(number=3))
        self.cast("CARA", self.users["actor"])
        pre = self.section(self.page(), "scenes").split("<pre>", 1)[1].split("</pre>", 1)[0]
        self.assertEqual(pre, "SCENE 3. The house.\n<mark>CARA</mark>\n<mark>Home at last,</mark>\n<mark>and late.</mark>\n\nThe door closes.")

    def test_a_name_typed_in_another_case_still_marks_its_lines(self):
        Character.objects.filter(name="BEN").delete()
        ben = Character.objects.create(production=self.production, name="Ben", actor=self.member(self.users["actor"]))
        ben.scenes.set(self.production.scenes.filter(number=2))
        self.assertIn("<mark>BEN: Go.</mark>", self.section(self.page(), "scenes"))

    def test_scene_text_is_escaped(self):
        scene = Scene.objects.create(production=self.production, number=4, heading="SCENE 4", text="SCENE 4\nANNA: <b>Hi</b>\nBEN: <i>Bye</i>")
        self.characters["ANNA"].scenes.add(scene)
        self.cast("ANNA", self.users["actor"])
        scenes = self.section(self.page(), "scenes")
        self.assertIn("<mark>ANNA: &lt;b&gt;Hi&lt;/b&gt;</mark>", scenes)
        self.assertIn("BEN: &lt;i&gt;Bye&lt;/i&gt;", scenes)

    def test_scenes_come_last_on_the_page(self):
        self.cast("ANNA", self.users["actor"])
        html = self.main(self.page())
        order = [html.index(f'id="{section}"') for section in ("characters", "rehearsals", "notes", "scenes")]
        self.assertEqual(order, sorted(order))

    def test_scenes_of_another_production_are_not_shown(self):
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        add_scenes(other, "SCENE 1. Elsewhere.\nANNA: Not here.")
        elsewhere = Membership.objects.create(production=other, user=self.users["actor"], role="actor")
        speak(other, {"ANNA": [1]})
        Character.objects.filter(production=other).update(actor=elsewhere)
        self.cast("CARA", self.users["actor"])
        main = self.main(self.page())
        self.assertNotIn("Not here.", main)
        self.assertNotIn("ANNA", main)


class MyPartRehearsalTests(MyPartTestCase):
    def test_upcoming_rehearsals_the_actor_is_called_to_are_listed_soonest_first(self):
        actor = self.users["actor"]
        later = self.rehearsal("Run-through", 5, called=[actor], scenes=[2, 3])
        sooner = self.rehearsal("Table read", 1, called=[actor], scenes=[1])
        self.rehearsal("Last week", -2, called=[actor])
        self.rehearsal("Ben only", 2, called=[self.ben])
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        Membership.objects.create(production=other, user=actor, role="actor")
        self.rehearsal("Other show", 3, called=[actor], production=other)
        response = self.page()
        self.assertEqual(list(response.context["rehearsals"]), [sooner, later])
        rehearsals = self.section(response, "rehearsals")
        self.assertLess(rehearsals.index("Table read"), rehearsals.index("Run-through"))
        self.assertIn(f'{sooner.starts_at:%a %b %-d, %Y %H:%M} UTC', rehearsals)
        self.assertIn("1 SCENE 1. The dock.", rehearsals)
        self.assertIn("2 SCENE 2. The road. · 3 SCENE 3. The house.", rehearsals)
        for absent in ("Last week", "Ben only", "Other show"):
            self.assertNotIn(absent, rehearsals)

    def test_no_upcoming_rehearsals_says_so(self):
        self.rehearsal("Last week", -2, called=[self.users["actor"]])
        self.assertIn("You are not called to any upcoming rehearsal.", self.section(self.page(), "rehearsals"))


class NotCastTests(MyPartTestCase):
    def test_an_actor_not_cast_is_told_so_and_still_sees_rehearsals_and_notes(self):
        self.cast("ANNA", self.ben)
        self.rehearsal("Table read", 1, called=[self.users["actor"]])
        self.note(self.users["actor"], "Learn the songs first.")
        response = self.page()
        self.assertIn(NOT_CAST, self.section(response, "characters"))
        self.assertIn("Table read", self.section(response, "rehearsals"))
        self.assertIn("Learn the songs first.", self.section(response, "notes"))
        self.assertNotIn('id="scenes"', self.main(response))
        self.assertNotIn("<pre>", self.main(response))


class MyPartNotesTests(MyPartTestCase):
    def test_notes_are_newest_first_with_author_and_time(self):
        older = self.note(self.users["actor"], "Slow down in scene 1.", minutes_ago=60)
        newer = self.note(self.users["actor"], "Much better tonight.")
        response = self.page()
        self.assertEqual(list(response.context["notes"]), [newer, older])
        notes = self.section(response, "notes")
        self.assertLess(notes.index("Much better tonight."), notes.index("Slow down in scene 1."))
        older.refresh_from_db()
        self.assertIn(f"From director@example.com, {older.created_at:%b %-d, %Y %H:%M} UTC", notes)

    def test_no_notes_says_so(self):
        self.assertIn("No notes yet.", self.section(self.page(), "notes"))

    def test_a_removed_or_deleted_author_shows_as_a_former_member(self):
        second = get_user_model().objects.create_user("second@example.com")
        Membership.objects.create(production=self.production, user=second, role="director")
        self.note(self.users["actor"], "From a removed director.", author=second)
        gone = get_user_model().objects.create_user("gone@example.com")
        Membership.objects.create(production=self.production, user=gone, role="director")
        self.note(self.users["actor"], "From a deleted account.", author=gone)
        self.member(second).delete()
        gone.delete()
        notes = self.section(self.page(), "notes")
        self.assertEqual(notes.count("From a former member"), 2)
        self.assertNotIn("second@example.com", notes)
        self.assertNotIn("gone@example.com", notes)

    def test_note_text_is_escaped(self):
        self.note(self.users["actor"], "<script>alert(1)</script>")
        notes = self.section(self.page(), "notes")
        self.assertIn("&lt;script&gt;", notes)
        self.assertNotIn("<script>", notes)


class NoteModelTests(MyPartTestCase):
    def test_notes_are_newest_first_by_default(self):
        older = self.note(self.users["actor"], "Older.", minutes_ago=5)
        newer = self.note(self.users["actor"], "Newer.")
        self.assertEqual(list(ActorNote.objects.all()), [newer, older])

    def test_a_deleted_author_leaves_the_note(self):
        author = get_user_model().objects.create_user("author@example.com")
        note = self.note(self.users["actor"], "Stays.", author=author)
        author.delete()
        note.refresh_from_db()
        self.assertIsNone(note.author)

    def test_with_author_says_whether_the_author_is_still_in_the_company(self):
        self.note(self.users["actor"], "Current.")
        orphan = self.note(self.users["actor"], "Orphan.")
        ActorNote.objects.filter(pk=orphan.pk).update(author=None)
        self.note(self.users["actor"], "Outsider.", author=self.outsider)
        flags = dict(ActorNote.objects.with_author().values_list("text", "author_is_member"))
        self.assertEqual(flags, {"Current.": True, "Orphan.": False, "Outsider.": False})


class MyPartQueryCountTests(MyPartTestCase):
    def build(self, count):
        """Cast the actor in `count` characters across `count` scenes, with `count` upcoming rehearsals and notes."""
        actor = self.users["actor"]
        start = self.production.scenes.count() + 1
        for n in range(start, start + count):
            scene = Scene.objects.create(production=self.production, number=n, heading=f"SCENE {n}", text=f"SCENE {n}\nX{n}: Line.\nANNA: Reply.")
            character = Character.objects.create(production=self.production, name=f"X{n}", actor=self.member(actor))
            character.scenes.add(scene)
            self.characters["ANNA"].scenes.add(scene)
            self.rehearsal(f"Call {n}", n, called=[actor], scenes=[n, 1])
            self.note(actor, f"Note {n}.")

    def queries(self):
        self.page()
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return len(queries), response

    def test_the_page_runs_the_same_queries_for_one_and_many_of_everything(self):
        self.cast("ANNA", self.users["actor"])
        self.build(1)
        few, response = self.queries()
        self.assertEqual(len(response.context["scenes"]), 2)
        self.build(8)
        many, response = self.queries()
        self.assertEqual(len(response.context["scenes"]), 10)
        self.assertEqual(len(response.context["characters"]), 10)
        self.assertEqual(len(response.context["rehearsals"]), 9)
        self.assertEqual(len(response.context["notes"]), 9)
        self.assertEqual(few, many)
