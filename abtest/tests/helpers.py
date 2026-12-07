"""Helpers shared by the A/B page tests."""
import itertools
import re
from html.parser import HTMLParser
from unittest import mock

from django.test import Client
from django.utils import timezone

from abtest.models import Visit

PAGE = "/bdcabb0"

# What config/settings.py sets when DEBUG is off; test_production_click pins the real module to it.
PRODUCTION_HTTPS = {
    "SECURE_PROXY_SSL_HEADER": ("HTTP_X_FORWARDED_PROTO", "https"),
    "SESSION_COOKIE_SECURE": True,
    "CSRF_COOKIE_SECURE": True,
}


class _AbButtonParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.texts, self._open = [], None

    def handle_starttag(self, tag, attrs):
        if tag == "button" and dict(attrs).get("id") == "abtest":
            self._open = ""

    def handle_data(self, data):
        if self._open is not None:
            self._open += data

    def handle_endtag(self, tag):
        if tag == "button" and self._open is not None:
            self.texts.append(self._open.strip())
            self._open = None


def buttons(html):
    """Text of every <button id="abtest"> in the page, surrounding whitespace removed."""
    parser = _AbButtonParser()
    parser.feed(html)
    return parser.texts


def view(client):
    return buttons(client.get(PAGE).content.decode())[0]


def alternating_variants():
    """New visitors get kudos, thanks, kudos, ... so any re-assignment shows as a changed variant."""
    flip = itertools.cycle(["kudos", "thanks"])
    return mock.patch("abtest.views.random.choice", side_effect=lambda options: next(flip))


def make_visits(variant, impressions, clicks):
    now = timezone.now()
    for i in range(impressions):
        Visit.objects.create(variant=variant, clicked_at=now if i < clicks else None)


class Browser:
    """A new visitor on https://<host>, as the app sees them behind Render's proxy."""

    def __init__(self, host, secure=True, origin=None):
        self.client = Client(enforce_csrf_checks=True)
        self.host = host
        self.secure = secure
        self.origin = origin or f"https://{host}"
        self.headers = {"host": host, "x-forwarded-proto": "https"}

    def get(self, path):
        return self.client.get(path, secure=self.secure, headers=self.headers)

    def click(self, token):
        return self.client.post(
            f"{PAGE}/click",
            {"csrfmiddlewaretoken": token},
            secure=self.secure,
            headers={**self.headers, "origin": self.origin, "referer": f"https://{self.host}{PAGE}"},
        )


def csrf_token(response):
    return re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', response.content.decode()).group(1)
