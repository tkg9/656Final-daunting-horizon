import re
import secrets

from django.db import models

from productions.models import Membership

TOKEN_FORMAT = re.compile(r"[A-Za-z0-9_-]{43}")


def new_token():
    return secrets.token_urlsafe(32)


class CalendarFeed(models.Model):
    """A member's private calendar link. The token is stored as it is because the member is shown the link again."""

    membership = models.OneToOneField(Membership, on_delete=models.CASCADE, related_name="calendar_feed")
    token = models.CharField(max_length=64, unique=True, default=new_token)
    created_at = models.DateTimeField(auto_now_add=True)
