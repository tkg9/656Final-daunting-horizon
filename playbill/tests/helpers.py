import io
from functools import cache

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from PIL import Image
from pypdf import PdfReader

from productions.models import Membership, ProgramEntry, Production

ROLES = ["director", "executive_producer", "stage_manager", "actor", "crew"]
SEES_PROGRAM = {"director", "executive_producer", "stage_manager"}


@cache
def jpeg(width, height, colour=(120, 110, 100)):
    out = io.BytesIO()
    Image.new("RGB", (width, height), colour).save(out, "JPEG", quality=85)
    return out.getvalue()


def reader(pdf):
    return PdfReader(io.BytesIO(pdf))


def page_texts(pdf):
    """Each page's text with runs of whitespace made one space."""
    return [" ".join(page.extract_text().split()) for page in reader(pdf).pages]


def pages_with(texts, needle):
    return [i for i, text in enumerate(texts) if needle in text]


def image_filters(page):
    xobjects = page["/Resources"].get("/XObject") or {}
    filters = []
    for xobject in xobjects.values():
        xobject = xobject.get_object()
        if xobject.get("/Subtype") == "/Image":
            found = xobject.get("/Filter")
            filters += [str(f) for f in found] if isinstance(found, list) else [str(found)]
        elif xobject.get("/Subtype") == "/Form":
            filters += image_filters(xobject)
    return filters


class PlaybillTestCase(TestCase):
    """A production with one member in each role, each with a placeholder full name."""

    def setUp(self):
        User = get_user_model()
        self.users = {
            role: User.objects.create_user(
                f"{role}@example.com", first_name="Placeholder",
                last_name=role.replace("_", " ").title().replace(" ", ""),
            )
            for role in ROLES
        }
        self.production = Production.objects.create(title="Lorem Ipsum Dolor", created_by=self.users["director"])
        self.members = {
            role: Membership.objects.create(production=self.production, user=user, role=role)
            for role, user in self.users.items()
        }
        self.url = reverse("playbill-pdf", args=[self.production.pk])

    def add_member(self, username, role, first_name="", last_name="", bio="", photo=None, production=None):
        user = get_user_model().objects.create_user(username, first_name=first_name, last_name=last_name)
        member = Membership.objects.create(production=production or self.production, user=user, role=role)
        if bio or photo:
            ProgramEntry.objects.create(membership=member, bio=bio, photo=photo)
        return member

    def download(self, role="director"):
        self.client.force_login(self.users[role])
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return response.content

    def texts(self, role="director"):
        return page_texts(self.download(role))


def text_runs(pdf, page_number):
    """(text, base font name, size, baseline y) for each run of text on a page, top of the page first."""
    runs = []

    def visit(text, cm, tm, font, size):
        if text.strip():
            name = font["/BaseFont"].split("+")[-1] if font else ""
            for line in text.strip().split("\n"):
                runs.append((line, name, size, tm[4] * cm[1] + tm[5] * cm[3] + cm[5]))

    reader(pdf).pages[page_number].extract_text(visitor_text=visit)
    return sorted(runs, key=lambda run: -run[3])
