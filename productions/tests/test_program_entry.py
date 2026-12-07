import io
import re
from unittest import mock, skipUnless

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.backends.db import SessionStore
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase
from PIL import Image, features

from productions.models import Membership, ProgramEntry, Production
from productions.program_photo import DRAFT_MIN_SIDE, EXPORT_HINT, process_photo
from productions.views import PROGRAM_ENTRY_MESSAGE, production_detail

AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


def image_bytes(size=(600, 300), fmt="PNG", color=(200, 30, 30), **save_args):
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, fmt, **save_args)
    return out.getvalue()


def mpo_bytes(main, **save_args):
    out = io.BytesIO()
    main.save(out, "MPO", save_all=True, append_images=[Image.new("RGB", (64, 64), (0, 255, 0))], **save_args)
    data = out.getvalue()
    assert Image.open(io.BytesIO(data)).format == "MPO"
    return data


def upload(data, name="me.png"):
    return SimpleUploadedFile(name, data)


class ProgramEntryTestCase(TestCase):
    def setUp(self):
        User = get_user_model()
        self.alice = User.objects.create_user("alice@example.com", password="pw-alice-123")
        self.ben = User.objects.create_user("ben@example.com", password="pw-ben-123")
        self.outsider = User.objects.create_user("out@example.com", password="pw-out-123")
        self.production = Production.objects.create(title="Our Town", created_by=self.alice)
        self.alice_membership = Membership.objects.create(production=self.production, user=self.alice, role="director")
        self.ben_membership = Membership.objects.create(production=self.production, user=self.ben, role="actor")
        self.client.login(username="alice@example.com", password="pw-alice-123")
        base = f"/productions/{self.production.pk}/program-entry/"
        self.bio_url = base + "bio/"
        self.photo_url = base + "photo/"
        self.detail_url = f"/productions/{self.production.pk}/"

    def entry(self, membership=None):
        return ProgramEntry.objects.get(membership=membership or self.alice_membership)

    def photo_image(self, membership=None):
        return Image.open(io.BytesIO(bytes(self.entry(membership).photo)))

    def post_photo(self, data, follow=True, **fields):
        return self.client.post(self.photo_url, {"photo": upload(data), **fields}, follow=follow)


class BioTests(ProgramEntryTestCase):
    def test_autosave_saves_and_returns_json(self):
        r = self.client.post(self.bio_url, {"bio": "Plays Emily."}, **AJAX)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"saved": True, "complete": False, "missing": "a photo", "length": 12})
        self.assertEqual(self.entry().bio, "Plays Emily.")

    def test_bio_of_500_is_accepted_and_501_is_rejected_without_truncating(self):
        self.assertEqual(self.client.post(self.bio_url, {"bio": "x" * 500}, **AJAX).status_code, 200)
        r = self.client.post(self.bio_url, {"bio": "y" * 501}, **AJAX)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.json()["saved"])
        self.assertEqual(self.entry().bio, "x" * 500)

    def test_browser_line_breaks_count_once(self):
        bio = "\r\n".join(["line"] * 100)
        r = self.client.post(self.bio_url, {"bio": bio}, **AJAX)
        self.assertEqual(r.json()["length"], 499)
        self.assertNotIn("\r", self.entry().bio)

    def test_completion_needs_both_bio_and_photo(self):
        self.post_photo(image_bytes())
        self.assertFalse(self.client.post(self.bio_url, {"bio": "   \n "}, **AJAX).json()["complete"])
        self.assertTrue(self.client.post(self.bio_url, {"bio": "Plays Emily."}, **AJAX).json()["complete"])
        self.assertFalse(self.client.post(self.bio_url, {"bio": ""}, **AJAX).json()["complete"])

    def test_bio_without_photo_is_not_complete(self):
        self.assertFalse(self.client.post(self.bio_url, {"bio": "Plays Emily."}, **AJAX).json()["complete"])

    def test_form_post_without_js_redirects_back(self):
        r = self.client.post(self.bio_url, {"bio": "Plays Emily."})
        self.assertRedirects(r, self.detail_url + "#program-entry", fetch_redirect_response=False)
        self.assertEqual(self.entry().bio, "Plays Emily.")

    def test_form_post_without_js_reports_too_long(self):
        r = self.client.post(self.bio_url, {"bio": "y" * 501}, follow=True)
        self.assertContains(r, "500 characters or fewer")
        self.assertEqual(self.entry().bio, "")

    def test_get_is_not_allowed(self):
        self.assertEqual(self.client.get(self.bio_url).status_code, 405)


class PhotoUploadTests(ProgramEntryTestCase):
    def test_explicit_crop_gives_400_jpeg_without_metadata(self):
        out = io.BytesIO()
        source = Image.new("RGB", (600, 300), (0, 0, 255))
        source.paste((255, 0, 0), (0, 0, 300, 300))
        exif = Image.Exif()
        exif[0x010F] = "TestCamera"
        source.save(out, "PNG", exif=exif)
        self.post_photo(out.getvalue(), crop_x="300", crop_y="0", crop_size="300")
        photo = self.photo_image()
        self.assertEqual((photo.format, photo.size), ("JPEG", (600, 600)))
        self.assertEqual(len(photo.getexif()), 0)
        self.assertNotIn("exif", photo.info)
        r, g, b = photo.getpixel((200, 200))
        self.assertTrue(b > 200 and r < 60, "crop should select the blue right half")

    def test_missing_crop_uses_centred_square(self):
        source = Image.new("RGB", (900, 300), (255, 0, 0))
        source.paste((0, 255, 0), (300, 0, 600, 300))
        out = io.BytesIO()
        source.save(out, "PNG")
        self.post_photo(out.getvalue())
        photo = self.photo_image()
        self.assertEqual(photo.size, (600, 600))
        r, g, b = photo.getpixel((200, 200))
        self.assertTrue(g > 200 and r < 60)
        r, g, b = photo.getpixel((5, 5))
        self.assertTrue(g > 200 and r < 60, "centred square is entirely the green middle third")

    def test_crop_box_is_clamped_to_the_image(self):
        self.post_photo(image_bytes((600, 300)), crop_x="5000", crop_y="-40", crop_size="9999")
        self.assertEqual(self.photo_image().size, (600, 600))

    def test_invalid_crop_is_rejected(self):
        r = self.post_photo(image_bytes(), crop_x="a", crop_y="0", crop_size="10")
        self.assertContains(r, "crop area was not valid")
        r = self.post_photo(image_bytes(), crop_x="0", crop_y="0", crop_size="0")
        self.assertContains(r, "crop area was not valid")
        self.assertFalse(self.entry().has_photo)

    def test_exif_rotated_jpeg_crop_applies_to_displayed_orientation(self):
        # Stored 300x600 with orientation 6 (rotate 90 CW to display): displays as 600x300.
        stored = Image.new("RGB", (300, 600), (255, 0, 0))
        stored.paste((0, 0, 255), (0, 300, 300, 600))
        exif = Image.Exif()
        exif[0x0112] = 6
        out = io.BytesIO()
        stored.save(out, "JPEG", quality=95, exif=exif)
        # Displayed: the stored bottom half becomes the left half, so left = blue, right = red.
        self.post_photo(out.getvalue(), crop_x="0", crop_y="0", crop_size="300")
        r, g, b = self.photo_image().getpixel((200, 200))
        self.assertTrue(b > 200 and r < 60, "left square of the displayed image is blue")

    def test_webp_gif_and_transparent_png_are_accepted(self):
        self.post_photo(image_bytes(fmt="WEBP"))
        self.assertEqual(self.photo_image().size, (600, 600))
        self.post_photo(image_bytes(fmt="GIF"))
        self.assertEqual(self.photo_image().size, (600, 600))
        out = io.BytesIO()
        Image.new("RGBA", (50, 50), (0, 0, 0, 0)).save(out, "PNG")
        self.post_photo(out.getvalue())
        self.assertEqual(self.photo_image().getpixel((200, 200)), (255, 255, 255))

    def test_large_valid_photo_under_the_limit_is_downsampled(self):
        data = image_bytes((2500, 2500), "PNG", compress_level=0)
        self.assertGreater(len(data), 15 * 1024 * 1024)
        self.assertLess(len(data), 20 * 1024 * 1024)
        self.post_photo(data)
        self.assertEqual(self.photo_image().size, (600, 600))
        self.assertLess(len(self.entry().photo), 200 * 1024)

    def test_oversize_upload_is_rejected_with_a_clear_message(self):
        r = self.post_photo(b"\0" * (48 * 1024 * 1024 + 1))
        self.assertContains(r, "larger than 48 MB")
        self.assertFalse(self.entry().has_photo)

    def test_non_image_is_rejected(self):
        r = self.post_photo(b"%PDF-1.4 not an image", )
        self.assertContains(r, "could not be read as an image")
        self.assertFalse(self.entry().has_photo)

    def test_unsupported_image_format_is_rejected(self):
        r = self.post_photo(image_bytes(fmt="BMP"))
        self.assertContains(r, "That photo is not a JPEG, PNG, WebP or GIF. Export it as a JPEG or PNG and try again.")
        self.assertFalse(self.entry().has_photo)

    def test_truncated_image_is_rejected(self):
        r = self.post_photo(image_bytes((400, 400), "PNG")[:200])
        self.assertContains(r, "could not be read as an image")

    def test_missing_file_is_reported(self):
        r = self.client.post(self.photo_url, {}, follow=True)
        self.assertContains(r, "Choose a photo to upload")

    def test_pixel_cap_rejects_huge_dimensions(self):
        with mock.patch("productions.program_photo.MAX_FULL_DECODE_PIXELS", 1000):
            r = self.post_photo(image_bytes((100, 100)))
        self.assertContains(r, "too many pixels")
        self.assertFalse(self.entry().has_photo)

    def test_decompression_bomb_error_is_handled(self):
        with mock.patch.object(Image, "MAX_IMAGE_PIXELS", 100):
            r = self.post_photo(image_bytes((100, 100)))
        self.assertContains(r, "too many pixels")
        self.assertFalse(self.entry().has_photo)

    def test_replacing_a_photo_updates_the_timestamp(self):
        self.post_photo(image_bytes())
        first = self.entry().photo_updated_at
        self.post_photo(image_bytes())
        self.assertGreater(self.entry().photo_updated_at, first)


class PermissionTests(ProgramEntryTestCase):
    def test_each_member_edits_only_their_own_entry(self):
        self.client.post(self.bio_url, {"bio": "Alice bio"}, **AJAX)
        self.client.login(username="ben@example.com", password="pw-ben-123")
        self.client.post(self.bio_url, {"bio": "Ben bio"}, **AJAX)
        self.post_photo(image_bytes())
        self.assertEqual(self.entry().bio, "Alice bio")
        self.assertFalse(self.entry().has_photo)
        self.assertEqual(self.entry(self.ben_membership).bio, "Ben bio")
        self.assertTrue(self.entry(self.ben_membership).has_photo)

    def test_non_member_gets_404_on_every_endpoint(self):
        self.client.login(username="out@example.com", password="pw-out-123")
        self.assertEqual(self.client.post(self.bio_url, {"bio": "hi"}, **AJAX).status_code, 404)
        self.assertEqual(self.client.post(self.photo_url, {"photo": upload(image_bytes())}).status_code, 404)
        self.assertEqual(self.client.get(f"{self.photo_url[:-6]}{self.alice_membership.pk}/photo/").status_code, 404)

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.post(self.bio_url, {"bio": "hi"}).status_code, 302)
        self.assertEqual(self.client.post(self.photo_url, {}).status_code, 302)
        self.assertEqual(self.client.get(f"{self.photo_url[:-6]}{self.alice_membership.pk}/photo/").status_code, 302)

    def test_writes_require_csrf(self):
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        client.login(username="alice@example.com", password="pw-alice-123")
        self.assertEqual(client.post(self.bio_url, {"bio": "hi"}).status_code, 403)
        self.assertEqual(client.post(self.photo_url, {"photo": upload(image_bytes())}).status_code, 403)


class PhotoServingTests(ProgramEntryTestCase):
    def photo_get_url(self, membership):
        return f"/productions/{self.production.pk}/program-entry/{membership.pk}/photo/"

    def test_member_can_fetch_any_members_photo_as_private_jpeg(self):
        self.post_photo(image_bytes())
        self.client.login(username="ben@example.com", password="pw-ben-123")
        r = self.client.get(self.photo_get_url(self.alice_membership))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/jpeg")
        self.assertIn("private", r["Cache-Control"])
        self.assertEqual(Image.open(io.BytesIO(r.content)).size, (600, 600))

    def test_no_photo_is_404(self):
        self.assertEqual(self.client.get(self.photo_get_url(self.ben_membership)).status_code, 404)

    def test_photo_from_another_production_is_not_reachable(self):
        other = Production.objects.create(title="Other", created_by=self.alice)
        mine = Membership.objects.create(production=other, user=self.alice, role="director")
        ProgramEntry.objects.create(membership=mine, photo=image_bytes())
        self.assertEqual(self.client.get(self.photo_get_url(mine)).status_code, 404)


class DetailPageTests(ProgramEntryTestCase):
    def details_tag(self, response):
        return re.search(r'<details[^>]*id="program-entry"[^>]*>', response.content.decode()).group(0)

    def test_incomplete_entry_is_open_and_marked_to_do(self):
        r = self.client.get(self.detail_url)
        self.assertRegex(self.details_tag(r), r"\sopen\b")
        self.assertContains(r, ">To do</span>")
        self.assertContains(r, "No photo")
        self.assertContains(r, 'maxlength="500"')
        self.assertContains(r, "/ 500")

    def test_viewing_the_page_creates_the_entry_once(self):
        self.client.get(self.detail_url)
        self.client.get(self.detail_url)
        self.assertEqual(ProgramEntry.objects.filter(membership=self.alice_membership).count(), 1)
        self.assertFalse(ProgramEntry.objects.filter(membership=self.ben_membership).exists())

    def test_complete_entry_is_closed_and_marked_done(self):
        self.post_photo(image_bytes())
        self.client.post(self.bio_url, {"bio": "Plays Emily."}, **AJAX)
        r = self.client.get(self.detail_url)
        self.assertNotRegex(self.details_tag(r), r"\sopen\b")
        self.assertContains(r, ">Done</span>")
        self.assertContains(r, f"/productions/{self.production.pk}/program-entry/{self.alice_membership.pk}/photo/?v=")
        self.assertContains(r, "Plays Emily.")

    def test_page_shows_only_the_current_members_entry(self):
        ProgramEntry.objects.create(membership=self.ben_membership, bio="Ben private bio")
        self.assertNotContains(self.client.get(self.detail_url), "Ben private bio")


class LargeJpegDraftTests(TestCase):
    def test_large_jpeg_is_decoded_small_and_crop_still_lands(self):
        from PIL import Image
        from productions.program_photo import process_photo
        source = Image.new("RGB", (6000, 4000), (255, 255, 255))
        source.paste((255, 0, 0), (3000, 1000, 5000, 3000))
        buffer = io.BytesIO()
        source.save(buffer, "JPEG", quality=90)
        upload = SimpleUploadedFile("big.jpg", buffer.getvalue(), content_type="image/jpeg")
        opened = []
        real_load = Image.Image.load

        def spy(image):
            opened.append(image.size)
            return real_load(image)

        with mock.patch.object(Image.Image, "load", spy):
            data = process_photo(upload, {"crop_x": "3000", "crop_y": "1000", "crop_size": "2000"})
        result = Image.open(io.BytesIO(data))
        self.assertEqual(result.size, (600, 600))
        self.assertLess(max(w * h for w, h in opened), 6000 * 4000)
        r, g, b = result.convert("RGB").getpixel((200, 200))
        self.assertGreater(r, 200)
        self.assertLess(g, 60)


class MpoPhotoTests(ProgramEntryTestCase):
    def test_mpo_is_accepted_and_only_the_main_picture_is_saved(self):
        r = self.post_photo(mpo_bytes(Image.new("RGB", (600, 300), (255, 0, 0))))
        self.assertContains(r, "Photo saved.")
        photo = self.photo_image()
        self.assertEqual((photo.format, photo.size), ("JPEG", (600, 600)))
        r, g, b = photo.getpixel((300, 300))
        self.assertTrue(r > 200 and g < 60, "the main red picture is saved, not the green second one")

    def test_exif_rotated_mpo_crop_applies_to_displayed_orientation(self):
        # As displayed: 900x300 in red, green and blue bands, each 300 wide.
        displayed = Image.new("RGB", (900, 300), (255, 0, 0))
        displayed.paste((0, 255, 0), (300, 0, 600, 300))
        displayed.paste((0, 0, 255), (600, 0, 900, 300))
        exif = Image.Exif()
        exif[0x0112] = 6
        # Orientation 6 means "rotate 90 degrees clockwise to display", so store it turned the other way.
        stored = displayed.transpose(Image.Transpose.ROTATE_90)
        self.assertEqual(stored.size, (300, 900))
        self.post_photo(mpo_bytes(stored, quality=95, exif=exif), crop_x="350", crop_y="50", crop_size="200")
        photo = self.photo_image()
        for point in [(20, 20), (300, 300), (580, 580)]:
            r, g, b = photo.getpixel(point)
            self.assertTrue(g > 200 and r < 60 and b < 60, f"crop inside the green middle band at {point}")

    def test_large_mpo_is_decoded_small_and_crop_still_lands(self):
        source = Image.new("RGB", (6000, 4000), (255, 255, 255))
        source.paste((255, 0, 0), (3000, 1000, 5000, 3000))
        self.assertGreater(min(source.size), DRAFT_MIN_SIDE)
        data = mpo_bytes(source, quality=90)
        opened = []
        real_load = Image.Image.load

        def spy(image):
            opened.append(image.size)
            return real_load(image)

        with mock.patch.object(Image.Image, "load", spy):
            jpeg = process_photo(upload(data, "big.jpg"), {"crop_x": "3000", "crop_y": "1000", "crop_size": "2000"})
        result = Image.open(io.BytesIO(jpeg))
        self.assertEqual(result.size, (600, 600))
        self.assertLess(max(w * h for w, h in opened), 6000 * 4000)
        r, g, b = result.convert("RGB").getpixel((200, 200))
        self.assertTrue(r > 200 and g < 60)


class RefusalWordingTests(ProgramEntryTestCase):
    HINT = "Export it as a JPEG or PNG and try again."

    def assert_refused(self, data, name):
        r = self.client.post(self.photo_url, {"photo": upload(data, name)}, follow=True)
        self.assertContains(r, self.HINT)
        self.assertFalse(self.entry().has_photo)

    def test_recognised_formats_the_server_cannot_use_say_what_to_do(self):
        self.assert_refused(image_bytes(fmt="TIFF"), "me.tiff")
        self.assert_refused(image_bytes(fmt="BMP"), "me.bmp")

    @skipUnless(features.check("avif"), "this Pillow cannot write AVIF")
    def test_avif_says_what_to_do(self):
        self.assert_refused(image_bytes(fmt="AVIF"), "me.avif")

    def test_heic_and_non_images_say_what_to_do(self):
        heic = b"\0\0\0\x18ftypheic\0\0\0\0mif1heic" + b"\0" * 64
        self.assert_refused(heic, "IMG_0001.HEIC")
        self.assert_refused(b"%PDF-1.4 not an image", "me.pdf")


class EntryMessageTests(ProgramEntryTestCase):
    def item(self, response):
        """The Program entry item, from its opening tag to the start of the photo form."""
        page = response.content.decode()
        start = page.rindex("<details", 0, page.index('id="program-entry"'))
        return page[start:page.index('class="entry-photo"', start)]

    def above_checklist(self, response):
        page = response.content.decode()
        return page[:page.index("Your checklist")]

    def assert_in_item(self, response, role, text):
        self.assertEqual(response.redirect_chain[-1][0], self.detail_url + "#program-entry")
        item = self.item(response)
        self.assertRegex(item, r"^<details[^>]*\sopen\b")
        html = f'<p role="{role}">{text}'
        self.assertRegex(item, re.escape(html) + r"[^<]*</p></div>\s*<form[^>]*$", "directly above the photo form")
        self.assertNotIn(text, self.above_checklist(response))

    def test_refused_photo_is_an_alert_inside_the_open_item(self):
        r = self.post_photo(image_bytes(fmt="BMP"))
        self.assert_in_item(r, "alert", "That photo is not a JPEG, PNG, WebP or GIF.")

    def test_missing_photo_is_an_alert_inside_the_item(self):
        r = self.client.post(self.photo_url, {}, follow=True)
        self.assert_in_item(r, "alert", "Choose a photo to upload.")

    def test_saved_photo_is_a_status_and_keeps_a_complete_item_open_once(self):
        self.client.post(self.bio_url, {"bio": "Plays Emily."}, **AJAX)
        r = self.post_photo(image_bytes())
        self.assertTrue(self.entry().is_complete)
        self.assert_in_item(r, "status", "Photo saved.")
        again = self.client.get(self.detail_url)
        self.assertNotRegex(self.item(again), r"^<details[^>]*\sopen\b")
        self.assertNotContains(again, "Photo saved.")

    def test_bio_messages_without_js_are_inside_the_item(self):
        r = self.client.post(self.bio_url, {"bio": "Plays Emily."}, follow=True)
        self.assert_in_item(r, "status", "Bio saved.")
        r = self.client.post(self.bio_url, {"bio": "y" * 501}, follow=True)
        self.assert_in_item(r, "alert", "Keep your bio to 500 characters or fewer.")

    def render_detail(self, *queued):
        """Render the Overview page with (level, text, extra_tags) messages already queued."""
        request = RequestFactory().get(self.detail_url)
        request.user = self.alice
        request.session = SessionStore()
        request._messages = FallbackStorage(request)
        for level, text, extra_tags in queued:
            messages.add_message(request, level, text, extra_tags=extra_tags)
        return production_detail(request, self.production.pk).content.decode()

    def test_other_messages_stay_above_the_checklist(self):
        page = self.render_detail(
            (messages.INFO, "Something else happened.", ""),
            (messages.SUCCESS, "Photo saved.", PROGRAM_ENTRY_MESSAGE),
        )
        above = page[:page.index("Your checklist")]
        self.assertIn('<p role="status">Something else happened.</p>', above)
        self.assertNotIn("Photo saved.", above)
        self.assertEqual(page.count("Photo saved."), 1)

    def test_other_message_with_the_same_text_as_an_entry_message_stays_above_the_checklist(self):
        page = self.render_detail(
            (messages.SUCCESS, "Photo saved.", ""),
            (messages.SUCCESS, "Photo saved.", PROGRAM_ENTRY_MESSAGE),
        )
        checklist = page.index("Your checklist")
        start = page.rindex("<details", 0, page.index('id="program-entry"'))
        item = page[start:page.index('class="entry-photo"', start)]
        self.assertEqual(page[:checklist].count('<p role="status">Photo saved.</p>'), 1)
        self.assertEqual(item.count('<p role="status">Photo saved.</p>'), 1)
        self.assertEqual(page.count("Photo saved."), 2)


class BrowserRefusalTests(ProgramEntryTestCase):
    def test_photo_form_carries_the_refusal_the_script_shows(self):
        page = self.client.get(self.detail_url).content.decode()
        form = re.search(r'<form[^>]*class="entry-photo"[^>]*>', page).group(0)
        self.assertIn(f'data-refusal="That file cannot be used as a photo. {EXPORT_HINT}"', form)


class StillNeededTests(ProgramEntryTestCase):
    def test_missing_names_what_is_still_needed(self):
        entry = ProgramEntry(membership=self.alice_membership)
        self.assertEqual(entry.missing, "a photo and a bio")
        entry.bio = "  \n "
        self.assertEqual(entry.missing, "a photo and a bio")
        entry.bio = "Plays Emily."
        self.assertEqual(entry.missing, "a photo")
        entry.photo = image_bytes()
        self.assertEqual(entry.missing, "")
        entry.bio = ""
        self.assertEqual(entry.missing, "a bio")

    def test_page_says_what_is_still_needed_until_complete(self):
        self.assertContains(self.client.get(self.detail_url), "<p>Still needed: <span data-missing>a photo and a bio</span>.</p>")
        self.post_photo(image_bytes())
        self.assertContains(self.client.get(self.detail_url), "<p>Still needed: <span data-missing>a bio</span>.</p>")
        self.client.post(self.bio_url, {"bio": "Plays Emily."}, **AJAX)
        self.assertContains(self.client.get(self.detail_url), "<p hidden>Still needed: <span data-missing></span>.</p>")

    def test_autosave_returns_what_is_still_needed(self):
        self.assertEqual(self.client.post(self.bio_url, {"bio": "Plays Emily."}, **AJAX).json()["missing"], "a photo")
        self.post_photo(image_bytes())
        self.assertEqual(self.client.post(self.bio_url, {"bio": "Plays Emily."}, **AJAX).json()["missing"], "")
        self.assertEqual(self.client.post(self.bio_url, {"bio": " "}, **AJAX).json()["missing"], "a bio")
