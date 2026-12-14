import secrets
import string

from django.db import models
from django.utils.text import slugify

from productions.models import Production

SLUG_TITLE_LENGTH = 40
SLUG_ENDING_LENGTH = 6


def new_slug(title):
    """The title as a slug, cut to a sensible length, with a short random ending."""
    base = slugify(title)[:SLUG_TITLE_LENGTH].strip("-") or "show"
    ending = "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(SLUG_ENDING_LENGTH))
    return f"{base}-{ending}"


class PublicPage(models.Model):
    production = models.OneToOneField(Production, on_delete=models.CASCADE, related_name="public_page")
    slug = models.SlugField(max_length=60, unique=True)
    is_on = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.slug
