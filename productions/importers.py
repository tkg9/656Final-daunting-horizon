"""Turn an uploaded script file into plain text for the script form.

Supports .txt/.fountain/.md, .docx and .pdf (and Google Docs, which the browser
exports to text before upload). Files are read in memory and never stored.
"""
import codecs
import io
import zipfile
import zlib
from pathlib import PurePath
from xml.etree import ElementTree

from pypdf import PdfReader
from pypdf.errors import PdfReadError

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_DOCX_XML_BYTES = 30 * 1024 * 1024
MAX_PDF_PAGES = 400
TEXT_TYPES = {".txt", ".fountain", ".md", ".text"}
ACCEPT = ".txt,.fountain,.md,.docx,.pdf"
WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class UnreadableScript(ValueError):
    """A file we can't read; the message is safe to show the user."""


def extract_text(filename, data):
    if len(data) > MAX_UPLOAD_BYTES:
        raise UnreadableScript("That file is over 5 MB. Split the script or paste it instead.")
    suffix = PurePath(filename or "").suffix.lower()
    if suffix in TEXT_TYPES:
        text = _decode(data)
    elif suffix == ".docx":
        text = _docx(data)
    elif suffix == ".pdf":
        text = _pdf(data)
    else:
        raise UnreadableScript("Upload a .txt, .fountain, .docx or .pdf file.")
    text = "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")).strip()
    if not text:
        raise UnreadableScript("No text found in that file. If it's a scanned PDF, it has no text layer to read.")
    return text


def _decode(data):
    # Check UTF-32 first: its little-endian BOM starts with the UTF-16 BOM.
    if data.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        encoding = "utf-32"
    elif data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encoding = "utf-16"
    else:
        encoding = None
    if encoding:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            raise UnreadableScript("That text file has damaged Unicode text. Save it as UTF-8 and try again.") from None
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _docx(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > MAX_DOCX_XML_BYTES:
                raise UnreadableScript("That Word file is too large to read.")
            root = ElementTree.fromstring(archive.read(info))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, RuntimeError, NotImplementedError, zlib.error):
        raise UnreadableScript("That doesn't look like a Word (.docx) file.") from None
    lines = []
    for paragraph in root.iter(f"{WORD_NS}p"):
        parts = []
        for node in paragraph.iter():
            if node.tag == f"{WORD_NS}t":
                parts.append(node.text or "")
            elif node.tag == f"{WORD_NS}tab":
                parts.append("\t")
            elif node.tag in (f"{WORD_NS}br", f"{WORD_NS}cr"):
                parts.append("\n")
        lines.append("".join(parts))
    return "\n".join(lines)


def _pdf(data):
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise UnreadableScript("That PDF is password-protected.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise UnreadableScript("That PDF has more than 400 pages. Split it into smaller files before importing.")
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except (PdfReadError, ValueError, KeyError, TypeError) as exc:
        if isinstance(exc, UnreadableScript):
            raise
        raise UnreadableScript("That PDF couldn't be read.") from None
