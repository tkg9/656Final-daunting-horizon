from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from productions.models import ActorNote, Attendance, Character, Membership, Production, Rehearsal, Scene, clean_paragraphs

from .test_cast import ALL_ROLES, NON_ACTORS, NON_DIRECTORS, SCRIPT, speak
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


class NotesPrivacyTests(MyPartTestCase):
    """Two actors with notes: neither note is reachable by anyone but its actor and the directors."""

    PAGES = ["production-detail", "production-info", "script-upload", "breakdown", "cast", "cue-sheet", "item-list", "company"]

    def setUp(self):
        super().setUp()
        self.cast("ANNA", self.users["actor"])
        self.cast("BEN", self.ben)
        self.actor_note = self.note(self.users["actor"], "Note for actor alone.")
        self.ben_note = self.note(self.ben, "Note for ben alone.")

    def test_each_actor_sees_only_their_own_note(self):
        main = self.main(self.page())
        self.assertIn("Note for actor alone.", main)
        self.assertNotIn("Note for ben alone.", main)
        main = self.main(self.page(self.ben))
        self.assertIn("Note for ben alone.", main)
        self.assertNotIn("Note for actor alone.", main)

    def test_no_page_shows_a_note_to_a_member_who_is_not_a_director(self):
        users = {role: self.users[role] for role in NON_DIRECTORS}
        users["ben"] = self.ben
        for name, user in users.items():
            self.client.force_login(user)
            for page in self.PAGES:
                with self.subTest(user=name, page=page):
                    html = self.client.get(reverse(page, args=[self.pk])).content.decode()
                    self.assertNotIn("Note for actor alone.", html)
                    self.assertNotIn("Note for ben alone.", html)

    def test_the_note_routes_return_no_note_to_another_actor(self):
        self.client.force_login(self.ben)
        routes = [
            reverse("actor-note-add", args=[self.pk, self.member(self.users["actor"]).pk]),
            reverse("actor-note-delete", args=[self.pk, self.actor_note.pk]),
        ]
        for url in routes:
            with self.subTest(url=url):
                for response in (self.client.get(url), self.client.post(url, {"text": "Mine now"})):
                    self.assertEqual(response.status_code, 404)
                    self.assertNotIn("Note for actor alone.", response.content.decode())
        self.assertEqual(list(ActorNote.objects.order_by("pk").values_list("text", flat=True)), ["Note for actor alone.", "Note for ben alone."])

    def test_only_directors_see_notes_on_the_cast_page(self):
        response = self.get("director", "cast")
        self.assertContains(response, "Note for actor alone.")
        self.assertContains(response, "Note for ben alone.")
        for role in NON_DIRECTORS:
            with self.subTest(role=role):
                response = self.get(role, "cast")
                self.assertNotContains(response, "Notes to actors")
                self.assertNotContains(response, "Note for")


class NoteWriteTests(MyPartTestCase):
    def add_url(self, user):
        return reverse("actor-note-add", args=[self.pk, self.member(user).pk])

    def post(self, url, data=None, user=None):
        self.client.force_login(user or self.users["director"])
        return self.client.post(url, data or {})

    def test_the_cast_page_has_a_note_form_for_each_actor(self):
        main = self.main(self.get("director", "cast"))
        notes = main.split('id="notes"', 1)[1]
        for user in (self.users["actor"], self.ben):
            self.assertIn(f'id="notes-{self.member(user).pk}"', notes)
            self.assertIn(f'action="{self.add_url(user)}"', notes)
        self.assertEqual(notes.count('name="text"'), 2)
        self.assertIn('maxlength="2000"', notes)
        self.assertEqual(notes.count("No notes to"), 2)

    def test_a_director_writes_a_note_to_one_actor(self):
        response = self.post(self.add_url(self.users["actor"]), {"text": "  Hold   the pause. "})
        member = self.member(self.users["actor"])
        self.assertRedirects(response, reverse("cast", args=[self.pk]) + f"#notes-{member.pk}", fetch_redirect_response=False)
        note = ActorNote.objects.get()
        self.assertEqual((note.actor, note.author, note.text), (member, self.users["director"], "Hold the pause."))
        self.assertEqual(list(self.member(self.ben).notes.all()), [])
        response = self.get("director", "cast")
        self.assertContains(response, "Note added for actor@example.com.")
        self.assertContains(response, "Hold the pause.")

    def test_two_thousand_characters_is_allowed_and_more_is_refused(self):
        self.post(self.add_url(self.users["actor"]), {"text": "x" * 2000})
        self.assertEqual(ActorNote.objects.get().text, "x" * 2000)
        response = self.post(self.add_url(self.users["actor"]), {"text": "x" * 2001})
        self.assertRedirects(response, reverse("cast", args=[self.pk]), fetch_redirect_response=False)
        self.assertEqual(ActorNote.objects.count(), 1)
        self.assertContains(self.get("director", "cast"), "Keep the note to 2000 characters or fewer.")

    def test_an_empty_note_or_one_empty_after_cleaning_is_refused(self):
        for text in ("", "   ", "\x07\x1b", "\N{NO-BREAK SPACE}"):
            with self.subTest(text=repr(text)):
                self.post(self.add_url(self.users["actor"]), {"text": text})
                self.assertContains(self.get("director", "cast"), "Write a note first.")
        self.post(self.add_url(self.users["actor"]), {})
        self.assertFalse(ActorNote.objects.exists())

    def test_a_note_keeps_its_paragraphs_on_my_part_and_on_cast(self):
        self.post(self.add_url(self.users["actor"]), {"text": "\r\n Slow down.\r\n\r\n\r\n\r\nThen <b>breathe</b>.  \r\n\r\n"})
        self.assertEqual(ActorNote.objects.get().text, "Slow down.\n\nThen <b>breathe</b>.")
        shown = "Slow down.<br><br>Then &lt;b&gt;breathe&lt;/b&gt;."
        self.assertIn(shown, self.section(self.page(), "notes"))
        self.assertContains(self.get("director", "cast"), shown)

    def test_a_note_of_only_blank_lines_is_refused(self):
        self.post(self.add_url(self.users["actor"]), {"text": "\r\n  \r\n\t\r\n"})
        self.assertContains(self.get("director", "cast"), "Write a note first.")
        self.assertFalse(ActorNote.objects.exists())

    def test_the_length_limit_counts_the_cleaned_text_with_its_line_breaks(self):
        self.post(self.add_url(self.users["actor"]), {"text": "x" * 999 + "\r\n\r\n" + "y" * 999})
        self.assertEqual(len(ActorNote.objects.get().text), 2000)
        self.post(self.add_url(self.users["actor"]), {"text": "x" * 1000 + "\n\n" + "y" * 999})
        self.assertEqual(ActorNote.objects.count(), 1)

    def test_clean_paragraphs_cleans_each_line_and_keeps_one_blank_line(self):
        self.assertEqual(clean_paragraphs("\n\n  a \x07 b \n\n\n\nc\x1b\n \n"), "a b\n\nc")
        self.assertEqual(clean_paragraphs("\n \t\n"), "")

    def test_control_characters_are_dropped(self):
        self.post(self.add_url(self.users["actor"]), {"text": "Lou\x07der\x1b please"})
        self.assertEqual(ActorNote.objects.get().text, "Louder please")

    def test_a_note_to_a_member_who_is_not_an_actor_is_404(self):
        for role in NON_ACTORS:
            with self.subTest(role=role):
                self.assertEqual(self.post(self.add_url(self.users[role]), {"text": "Hi"}).status_code, 404)
        self.assertFalse(ActorNote.objects.exists())

    def test_a_note_to_an_actor_of_another_production_is_404(self):
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        Membership.objects.create(production=other, user=self.users["director"], role="director")
        elsewhere = Membership.objects.create(production=other, user=self.outsider, role="actor")
        url = reverse("actor-note-add", args=[self.pk, elsewhere.pk])
        self.assertEqual(self.post(url, {"text": "Hi"}).status_code, 404)
        self.assertFalse(ActorNote.objects.exists())

    def test_a_director_deletes_a_note_they_wrote(self):
        note = self.note(self.users["actor"], "Too loud.")
        kept = self.note(self.users["actor"], "Keep this one.")
        response = self.post(reverse("actor-note-delete", args=[self.pk, note.pk]))
        self.assertRedirects(response, reverse("cast", args=[self.pk]) + f"#notes-{note.actor_id}", fetch_redirect_response=False)
        self.assertEqual(list(ActorNote.objects.all()), [kept])

    def test_a_director_cannot_delete_another_authors_note(self):
        second = get_user_model().objects.create_user("second@example.com")
        Membership.objects.create(production=self.production, user=second, role="director")
        theirs = self.note(self.users["actor"], "Second director's note.", author=second)
        orphan = self.note(self.users["actor"], "Author account deleted.", author=second)
        ActorNote.objects.filter(pk=orphan.pk).update(author=None)
        for note in (theirs, orphan):
            with self.subTest(note=note.text):
                self.assertEqual(self.post(reverse("actor-note-delete", args=[self.pk, note.pk])).status_code, 404)
        self.assertEqual(ActorNote.objects.count(), 2)

    def test_the_delete_button_is_only_on_the_directors_own_notes(self):
        second = get_user_model().objects.create_user("second@example.com")
        Membership.objects.create(production=self.production, user=second, role="director")
        mine = self.note(self.users["actor"], "Mine.")
        theirs = self.note(self.users["actor"], "Theirs.", author=second)
        main = self.main(self.get("director", "cast"))
        self.assertIn(reverse("actor-note-delete", args=[self.pk, mine.pk]), main)
        self.assertNotIn(reverse("actor-note-delete", args=[self.pk, theirs.pk]), main)
        self.assertEqual(main.count("Delete note"), 1)

    def test_a_note_of_another_production_is_404(self):
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        Membership.objects.create(production=other, user=self.users["director"], role="director")
        elsewhere = Membership.objects.create(production=other, user=self.outsider, role="actor")
        note = ActorNote.objects.create(actor=elsewhere, author=self.users["director"], text="Elsewhere.")
        self.assertEqual(self.post(reverse("actor-note-delete", args=[self.pk, note.pk])).status_code, 404)
        self.assertTrue(ActorNote.objects.filter(pk=note.pk).exists())


class NotePermissionTests(MyPartTestCase):
    def setUp(self):
        super().setUp()
        self.target = self.note(self.users["actor"], "Existing note.")

    def routes(self):
        return [
            (reverse("actor-note-add", args=[self.pk, self.member(self.users["actor"]).pk]), {"text": "New note"}),
            (reverse("actor-note-delete", args=[self.pk, self.target.pk]), {}),
        ]

    def snapshot(self):
        return list(ActorNote.objects.order_by("pk").values_list("actor", "author", "text"))

    def test_every_other_role_gets_404_by_get_and_post(self):
        before = self.snapshot()
        for role in NON_DIRECTORS:
            self.client.force_login(self.users[role])
            for url, data in self.routes():
                with self.subTest(role=role, url=url):
                    self.assertEqual(self.client.post(url, data).status_code, 404)
                    self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.snapshot(), before)

    def test_a_non_member_and_a_director_of_another_production_get_404(self):
        other = Production.objects.create(title="Other", created_by=self.users["director"])
        other_director = get_user_model().objects.create_user("other-director@example.com")
        Membership.objects.create(production=other, user=other_director, role="director")
        before = self.snapshot()
        for user in (self.outsider, other_director):
            self.client.force_login(user)
            for url, data in self.routes():
                with self.subTest(user=user.username, url=url):
                    self.assertEqual(self.client.post(url, data).status_code, 404)
                    self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.snapshot(), before)

    def test_a_logged_out_visitor_is_sent_to_login(self):
        before = self.snapshot()
        for url, data in self.routes():
            with self.subTest(url=url):
                for response in (self.client.post(url, data), self.client.get(url)):
                    self.assertRedirects(response, f"{reverse('login')}?next={url}", fetch_redirect_response=False)
        self.assertEqual(self.snapshot(), before)

    def test_a_director_get_is_405_and_changes_nothing(self):
        before = self.snapshot()
        self.client.force_login(self.users["director"])
        for url, _ in self.routes():
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.snapshot(), before)

    def test_writes_need_the_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users["director"])
        before = self.snapshot()
        for url, data in self.routes():
            with self.subTest(url=url):
                self.assertEqual(client.post(url, data).status_code, 403)
        self.assertEqual(self.snapshot(), before)

    def test_the_director_forms_carry_the_token(self):
        notes = self.main(self.get("director", "cast")).split('id="notes"', 1)[1]
        self.assertEqual(notes.count("<form"), 3)
        self.assertEqual(notes.count("csrfmiddlewaretoken"), 3)


class NoteRoleChangeTests(MyPartTestCase):
    def test_a_member_who_stops_being_an_actor_keeps_their_notes_shown_nowhere(self):
        note = self.note(self.users["actor"], "Kept but hidden.")
        member = self.member(self.users["actor"])
        self.client.force_login(self.users["director"])
        self.client.post(reverse("company-role", args=[self.pk, member.pk]), {"role": "crew"})
        self.assertEqual(self.member(self.users["actor"]).role, "crew")
        self.assertTrue(ActorNote.objects.filter(pk=note.pk).exists())
        cast = self.get("director", "cast")
        self.assertNotContains(cast, "Kept but hidden.")
        self.assertNotContains(cast, f'id="notes-{member.pk}"')
        self.assertEqual(self.page().status_code, 404)

    def test_removing_the_actor_from_the_company_deletes_their_notes(self):
        self.note(self.users["actor"], "Gone with the member.")
        self.member(self.users["actor"]).delete()
        self.assertFalse(ActorNote.objects.exists())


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

    def test_the_cast_page_runs_the_same_queries_for_one_and_many_notes(self):
        def count():
            self.get("director", "cast")
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get(reverse("cast", args=[self.pk]))
            return len(queries), response
        self.note(self.users["actor"], "One.")
        few, _ = count()
        for n in range(6):
            extra = get_user_model().objects.create_user(f"extra{n}@example.com")
            Membership.objects.create(production=self.production, user=extra, role="actor")
            self.note(extra, f"Extra {n}.")
            self.note(self.users["actor"], f"More {n}.")
        many, response = count()
        self.assertEqual(len(response.context["actors"]), 8)
        self.assertEqual(sum(len(actor.note_list) for actor in response.context["actors"]), 13)
        self.assertEqual(many, few)


class SeedNoteTests(TestCase):
    def test_seed_adds_one_note_to_the_member_only_when_they_have_none(self):
        call_command("seed", stdout=StringIO())
        call_command("seed", stdout=StringIO())
        production = Production.objects.get(title="Demo production")
        member = production.memberships.get(user__username="member@example.com")
        note = member.notes.get()
        self.assertEqual(note.author.username, "admin@example.com")
        self.client.force_login(member.user)
        self.assertContains(self.client.get(reverse("my-part", args=[production.pk])), note.text)
        note.text = "Edited."
        note.save()
        call_command("seed", stdout=StringIO())
        self.assertEqual(list(member.notes.values_list("text", flat=True)), ["Edited."])
