import io
import json
import urllib.error
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from productions.models import Membership, Production

KEY = "re_test_not_a_real_key_9f8e7d"
FROM = "StageCraft <notices@mail.example.com>"
ERROR_BODY = {"statusCode": 422, "name": "validation_error", "message": "The mail.example.com domain is not verified."}

LOCAL = override_settings(RESEND_API_KEY="", MAIL_FROM="", MAIL_LOCAL_OUTBOX=True, MAIL_DAILY_SITE_LIMIT=80, MAIL_DAILY_PRODUCTION_LIMIT=40, MAIL_DAILY_SENDER_LIMIT=40)
OFF = override_settings(RESEND_API_KEY="", MAIL_FROM="", MAIL_LOCAL_OUTBOX=False)
RESEND = override_settings(RESEND_API_KEY=KEY, MAIL_FROM=FROM, MAIL_LOCAL_OUTBOX=True)


def accepted(count=1):
    response = mock.MagicMock()
    response.__enter__.return_value.read.return_value = json.dumps({"data": [{"id": f"id-{n}"} for n in range(count)]}).encode()
    return response


def provider_error(status=422, body=ERROR_BODY):
    return urllib.error.HTTPError("https://api.resend.com/emails/batch", status, "Unprocessable Entity", {}, io.BytesIO(json.dumps(body).encode()))


def patch_urlopen(**kwargs):
    return mock.patch("notices.mail.urllib.request.urlopen", **kwargs)


def sent_payload(urlopen):
    request = urlopen.call_args.args[0]
    return request, json.loads(request.data)


@LOCAL
class MailTestCase(TestCase):
    """A production with a director, an executive producer, a stage manager, two actors and crew; every account's email is its username."""

    ROLES = {"director": "director", "producer": "executive_producer", "sm": "stage_manager", "anna": "actor", "ben": "actor", "crew": "crew"}

    def setUp(self):
        User = get_user_model()
        self.users = {name: User.objects.create_user(f"{name}@stagecraft.stream", email=f"{name}@stagecraft.stream") for name in self.ROLES}
        self.production = Production.objects.create(title="Our Town", created_by=self.users["director"])
        for name, role in self.ROLES.items():
            Membership.objects.create(production=self.production, user=self.users[name], role=role)
        self.pk = self.production.pk
