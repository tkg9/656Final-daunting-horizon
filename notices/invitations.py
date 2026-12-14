"""Company additions with an email: notices to existing accounts, held invitations, and claiming them at sign-in."""
from django.db import IntegrityError, transaction
from django.utils import timezone

from productions.models import Membership

from . import mail, wording
from .models import INVITATION_LIFETIME, REINVITE_AFTER, PendingInvitation


def notify_added(membership, added_by):
    """Email an account that was just added to a company."""
    subject, body = wording.company_notice(membership.production, membership.get_role_display(), added_by)
    return mail.send("added", membership.production, subject, [(membership.user.email, body)], sender=added_by)


def hold(production, email, role, invited_by):
    """Hold an invitation for an address with no account. None if that address was invited here in the last 24 hours."""
    now = timezone.now()
    try:
        with transaction.atomic():
            invitation = PendingInvitation.objects.select_for_update().filter(production=production, email=email).first()
            if invitation is None:
                return PendingInvitation.objects.create(production=production, email=email, role=role, invited_by=invited_by, created_at=now)
            if invitation.created_at > now - REINVITE_AFTER:
                return None
            invitation.role, invitation.invited_by, invitation.created_at, invitation.cancelled_at = role, invited_by, now, None
            invitation.save(update_fields=["role", "invited_by", "created_at", "cancelled_at"])
            return invitation
    except IntegrityError:
        return None


def send_invitation(invitation):
    production = invitation.production
    subject, body = wording.invitation(production, invitation.get_role_display(), invitation.invited_by)
    return mail.send("invited", production, subject, [(invitation.email, body)], sender=invitation.invited_by)


def claim_on_login(sender, request, user, **kwargs):
    """Turn every live invitation for this user's email into a membership, keeping any role they already have."""
    email = (user.email or "").strip().lower()
    if not user.is_active or not email:
        return
    with transaction.atomic():
        invitations = list(PendingInvitation.objects.select_for_update().filter(email=email, cancelled_at__isnull=True))
        if not invitations:
            return
        cutoff = timezone.now() - INVITATION_LIFETIME
        for invitation in invitations:
            if invitation.created_at >= cutoff:
                Membership.objects.get_or_create(production_id=invitation.production_id, user=user, defaults={"role": invitation.role})
        PendingInvitation.objects.filter(pk__in=[invitation.pk for invitation in invitations]).delete()
