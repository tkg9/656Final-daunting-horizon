from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone

from productions.models import Membership, Production, Rehearsal

INVITATION_LIFETIME = timedelta(days=30)
REINVITE_AFTER = timedelta(hours=24)
NOTICE_AGAIN_AFTER = timedelta(hours=24)


class PendingInvitationQuerySet(models.QuerySet):
    def live(self):
        """Invitations that are neither cancelled nor older than 30 days."""
        return self.filter(cancelled_at__isnull=True, created_at__gte=timezone.now() - INVITATION_LIFETIME)


class PendingInvitation(models.Model):
    production = models.ForeignKey(Production, on_delete=models.CASCADE, related_name="pending_invitations")
    email = models.EmailField()
    role = models.CharField(max_length=20, choices=Membership.ROLES)
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    # A cancelled row is kept so an address emailed an invitation isn't emailed again within 24 hours.
    cancelled_at = models.DateTimeField(null=True, blank=True)
    # When the invitation email went out (or may have); empty means the address may be emailed again.
    emailed_at = models.DateTimeField(null=True, blank=True)

    objects = PendingInvitationQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["production", "email"], name="one_invitation_per_address"),
            models.CheckConstraint(condition=models.Q(email=Lower("email")), name="invitation_email_lower_case"),
        ]

    def __str__(self):
        return f"{self.email} ({self.get_role_display()})"


class CompanyNotice(models.Model):
    """When an existing account was last emailed that it joined a production, so an add, remove, add again sends one email a day."""

    production = models.ForeignKey(Production, on_delete=models.CASCADE, related_name="+")
    email = models.EmailField()
    emailed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["production", "email"], name="one_notice_per_address"),
            models.CheckConstraint(condition=models.Q(email=Lower("email")), name="notice_email_lower_case"),
        ]


class MailLog(models.Model):
    """One row per send: how many messages went out, never their text or addresses."""

    KINDS = [("added", "Company notice"), ("invited", "Invitation"), ("call", "Rehearsal call")]

    production = models.ForeignKey(Production, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    rehearsal = models.ForeignKey(Rehearsal, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    kind = models.CharField(max_length=10, choices=KINDS)
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    recipient_count = models.PositiveIntegerField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["created_at"], name="mail_log_time"),
            models.Index(fields=["production", "created_at"], name="mail_log_production_time"),
        ]
        constraints = [models.CheckConstraint(condition=models.Q(kind__in=["added", "invited", "call"]), name="valid_mail_kind")]
