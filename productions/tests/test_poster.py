import io
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from PIL import Image, ImageCms

from productions.poster import process_poster
from productions.program_photo import PhotoError

from .test_program_entry import image_bytes, upload


def result(data):
    return Image.open(io.BytesIO(data))


class PosterProcessingTests(SimpleTestCase):
    def test_large_poster_is_scaled_to_fit_the_box_keeping_its_aspect_ratio(self):
        for size, expected in [((2400, 3600), (1200, 1800)), ((3000, 1000), (1200, 400)), ((1000, 3000), (600, 1800)),
                               ((4000, 4000), (1200, 1200)), ((1201, 1801), (1200, 1800))]:
            with self.subTest(size=size):
                image = result(process_poster(upload(image_bytes(size))))
                self.assertEqual(image.format, "JPEG")
                self.assertEqual(image.size, expected)
                self.assertAlmostEqual(image.width / image.height, size[0] / size[1], places=1)

    def test_small_poster_is_never_upscaled(self):
        for size in [(600, 900), (1200, 1800), (50, 80), (900, 100)]:
            with self.subTest(size=size):
                self.assertEqual(result(process_poster(upload(image_bytes(size)))).size, size)

    def test_all_accepted_formats_become_jpeg(self):
        for fmt in ("PNG", "JPEG", "WEBP", "GIF"):
            with self.subTest(fmt=fmt):
                image = result(process_poster(upload(image_bytes((300, 400), fmt))))
                self.assertEqual((image.format, image.size), ("JPEG", (300, 400)))

    def test_metadata_is_stripped(self):
        exif = Image.Exif()
        exif[0x010F] = "SecretCamera"
        exif[0x8298] = "Copyright holder"
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        data = image_bytes((2000, 3000), "JPEG", exif=exif, icc_profile=profile)
        self.assertIn("icc_profile", result(data).info)
        out = process_poster(upload(data, "p.jpg"))
        image = result(out)
        self.assertEqual(len(image.getexif()), 0)
        self.assertNotIn("icc_profile", image.info)
        self.assertNotIn(b"SecretCamera", out)
        self.assertNotIn(b"Exif", out)

    def test_png_text_chunks_do_not_survive(self):
        source = Image.new("RGB", (300, 300), "red")
        from PIL.PngImagePlugin import PngInfo
        info = PngInfo()
        info.add_text("Author", "Someone Private")
        buffer = io.BytesIO()
        source.save(buffer, "PNG", pnginfo=info)
        self.assertNotIn(b"Someone Private", process_poster(upload(buffer.getvalue())))

    def test_exif_orientation_is_applied_before_fitting(self):
        exif = Image.Exif()
        exif[0x0112] = 6
        for size, expected in [((300, 200), (200, 300)), ((3000, 2000), (1200, 1800))]:
            with self.subTest(size=size):
                data = image_bytes(size, "JPEG", exif=exif)
                self.assertEqual(result(process_poster(upload(data, "p.jpg"))).size, expected)

    def test_transparency_is_flattened_to_white(self):
        source = Image.new("RGBA", (200, 300), (255, 0, 0, 0))
        buffer = io.BytesIO()
        source.save(buffer, "PNG")
        image = result(process_poster(upload(buffer.getvalue()))).convert("RGB")
        self.assertTrue(all(channel > 240 for channel in image.getpixel((100, 150))))

    def test_oversize_upload_is_rejected(self):
        with override_settings(POSTER_MAX_BYTES=1024):
            with self.assertRaisesMessage(PhotoError, "That poster is larger than"):
                process_poster(SimpleUploadedFile("big.png", image_bytes((600, 600), "PNG", color=(5, 6, 7)) + bytes(2000)))

    def test_non_images_are_rejected(self):
        for data in (b"plain text", b"%PDF-1.4 fake", b"", image_bytes((50, 50), "BMP")):
            with self.subTest(data=data[:8]), self.assertRaises(PhotoError):
                process_poster(upload(data))

    def test_too_many_pixels_are_rejected(self):
        with mock.patch("productions.program_photo.MAX_FULL_DECODE_PIXELS", 1000):
            with self.assertRaisesMessage(PhotoError, "too many pixels"):
                process_poster(upload(image_bytes((100, 100))))
        with mock.patch.object(Image, "MAX_IMAGE_PIXELS", 100):
            with self.assertRaisesMessage(PhotoError, "too many pixels"):
                process_poster(upload(image_bytes((100, 100))))

    def test_large_jpeg_is_decoded_at_reduced_size(self):
        buffer = io.BytesIO()
        Image.new("RGB", (6000, 4000), (255, 255, 255)).save(buffer, "JPEG", quality=90)
        opened = []
        real_load = Image.Image.load

        def spy(image):
            opened.append(image.size)
            return real_load(image)

        with mock.patch.object(Image.Image, "load", spy):
            image = result(process_poster(upload(buffer.getvalue(), "big.jpg")))
        self.assertEqual(image.size, (1200, 800))
        self.assertLess(max(w * h for w, h in opened), 6000 * 4000)
