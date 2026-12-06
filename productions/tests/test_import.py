import codecs
import io
import struct
import zipfile

from pypdf import PdfReader, PdfWriter

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings

from productions.importers import MAX_UPLOAD_BYTES, UnreadableScript, extract_text
from productions.models import Membership, Production


def make_docx(paragraphs):
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", f'<?xml version="1.0"?><w:document {ns}><w:body>{body}</w:body></w:document>')
    return buffer.getvalue()


def make_pdf(lines):
    """A one-page PDF with real text, built by hand so tests need no PDF writer."""
    text = " T* ".join(f"({line}) Tj" for line in lines)
    stream = f"BT /F1 12 Tf 14 TL 72 720 Td {text} ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref))
    return out.getvalue()


class ExtractTextTests(SimpleTestCase):
    def test_plain_text_and_fountain(self):
        self.assertEqual(extract_text("play.txt", b"SCENE 1. Here.\r\nANNA: Hi.  \r\n"), "SCENE 1. Here.\nANNA: Hi.")
        self.assertEqual(extract_text("play.FOUNTAIN", "ANNA: Café".encode()), "ANNA: Café")

    def test_windows_encoded_text(self):
        self.assertEqual(extract_text("play.txt", "ANNA: Café".encode("cp1252")), "ANNA: Café")

    def test_docx_paragraphs(self):
        data = make_docx(["SCENE 1. Here.", "ANNA: Hi.", "BEN: Bye."])
        self.assertEqual(extract_text("play.docx", data), "SCENE 1. Here.\nANNA: Hi.\nBEN: Bye.")

    def test_pdf_text(self):
        text = extract_text("play.pdf", make_pdf(["SCENE 1. Here.", "ANNA: Hi."]))
        self.assertIn("SCENE 1. Here.", text)
        self.assertIn("ANNA: Hi.", text)

    def test_unreadable_files_get_a_plain_message(self):
        cases = [
            ("play.exe", b"MZ"),
            ("play.docx", b"not a zip"),
            ("play.pdf", b"not a pdf"),
            ("play.txt", b"   \n  "),
            ("play.txt", b"x" * (MAX_UPLOAD_BYTES + 1)),
        ]
        for name, data in cases:
            with self.subTest(name=name, size=len(data)), self.assertRaises(UnreadableScript):
                extract_text(name, data)


class ScriptImportPageTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.sm = User.objects.create_user("sm@example.com", password="pw-sm-123")
        self.actor = User.objects.create_user("actor@example.com", password="pw-actor-123")
        self.production = Production.objects.create(title="Our Town", created_by=self.sm)
        Membership.objects.create(production=self.production, user=self.sm, role="stage_manager")
        Membership.objects.create(production=self.production, user=self.actor, role="actor")
        self.url = f"/productions/{self.production.pk}/script/"
        self.client.login(username="sm@example.com", password="pw-sm-123")

    def upload(self, name, data):
        return self.client.post(self.url, {"action": "import", "file": SimpleUploadedFile(name, data)})

    def test_import_fills_the_script_box_without_saving(self):
        response = self.upload("our-town.docx", make_docx(["SCENE 1. Here.", "ANNA: Hi."]))
        self.assertContains(response, "Imported our-town.docx")
        self.assertContains(response, "ANNA: Hi.</textarea>")
        self.assertEqual(self.production.scenes.count(), 0)

    def test_saving_imported_text_splits_scenes(self):
        self.client.post(self.url, {"script": "SCENE 1. Here.\nANNA: Hi.\nSCENE 2. There.\nBEN: Bye."})
        self.assertEqual(self.production.scenes.count(), 2)

    def test_bad_file_shows_the_reason(self):
        response = self.upload("notes.exe", b"MZ")
        self.assertContains(response, "Upload a .txt, .fountain, .docx or .pdf file.")
        self.assertEqual(self.production.scenes.count(), 0)

    def test_only_editors_can_import(self):
        self.client.login(username="actor@example.com", password="pw-actor-123")
        self.assertEqual(self.upload("play.txt", b"ANNA: Hi.").status_code, 404)

    def test_drive_button_needs_all_google_settings(self):
        with override_settings(GOOGLE_CLIENT_ID="cid", GOOGLE_API_KEY="", GOOGLE_APP_ID="123"):
            self.assertNotContains(self.client.get(self.url), "drive-config")
        with override_settings(GOOGLE_CLIENT_ID="cid", GOOGLE_API_KEY="key", GOOGLE_APP_ID="123"):
            response = self.client.get(self.url)
            self.assertContains(response, "drive-config")
            self.assertContains(response, "drive_picker.js")


def unreadable_docx(*, encrypted=False, compression=None):
    data = bytearray(make_docx(["SCENE 1. Here.", "ANNA: Hi."]))
    for signature, flag_offset, method_offset in [(b"PK\x03\x04", 6, 8), (b"PK\x01\x02", 8, 10)]:
        position = data.index(signature)
        if encrypted:
            flags = struct.unpack_from("<H", data, position + flag_offset)[0]
            struct.pack_into("<H", data, position + flag_offset, flags | 1)
        if compression is not None:
            struct.pack_into("<H", data, position + method_offset, compression)
    return bytes(data)


class ImportIntegrityTests(SimpleTestCase):
    def test_unicode_bom_text_preserves_scenes_and_names(self):
        text = "SCENE 1. Dock.\nJOSÉ: Ready.\nSCENE 2. Stage.\nMAYA: Go."
        encodings = [(codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF16_BE, "utf-16-be"),
                     (codecs.BOM_UTF32_LE, "utf-32-le"), (codecs.BOM_UTF32_BE, "utf-32-be")]
        for bom, encoding in encodings:
            with self.subTest(encoding=encoding):
                self.assertEqual(extract_text("play.txt", bom + text.encode(encoding)), text)

    def test_damaged_unicode_file_has_readable_error(self):
        with self.assertRaisesRegex(UnreadableScript, "damaged Unicode"):
            extract_text("play.txt", codecs.BOM_UTF16_LE + b"x")

    def test_unreadable_word_archives_are_validation_errors(self):
        for data in [unreadable_docx(encrypted=True), unreadable_docx(compression=99), unreadable_docx(compression=8)]:
            with self.subTest(data=data[:12]), self.assertRaises(UnreadableScript):
                extract_text("play.docx", data)

    def test_pdf_over_page_limit_is_rejected_instead_of_losing_ending(self):
        first = PdfReader(io.BytesIO(make_pdf(["ANNA: Opening."]))).pages[0]
        final = PdfReader(io.BytesIO(make_pdf(["BEN: Final curtain."]))).pages[0]
        writer = PdfWriter()
        for _ in range(400):
            writer.add_page(first)
        output = io.BytesIO()
        writer.write(output)
        self.assertIn("Opening", extract_text("play.pdf", output.getvalue()))
        writer.add_page(final)
        output = io.BytesIO()
        writer.write(output)
        with self.assertRaisesRegex(UnreadableScript, "more than 400 pages"):
            extract_text("play.pdf", output.getvalue())


class InvalidWordUploadTests(TestCase):
    def test_unreadable_word_upload_renders_error_and_preserves_script(self):
        from productions.models import Scene
        user = get_user_model().objects.create_user("import-manager")
        production = Production.objects.create(title="Existing show", created_by=user)
        Membership.objects.create(production=production, user=user, role="stage_manager")
        scene = Scene.objects.create(production=production, number=1, heading="Opening", text="ANNA: Keep this.")
        self.client.force_login(user)
        for data in [unreadable_docx(encrypted=True), unreadable_docx(compression=99)]:
            response = self.client.post(f"/productions/{production.pk}/script/", {
                "action": "import", "file": SimpleUploadedFile("play.docx", data),
            })
            self.assertContains(response, "doesn&#x27;t look like a Word")
            self.assertIn("file", response.context["upload_form"].errors)
            self.assertEqual(production.scenes.get().pk, scene.pk)
