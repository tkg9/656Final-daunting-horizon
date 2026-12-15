"""Company additions with an email: notices to existing accounts, held invitations, and claiming them at sign-in."""
from django.db import IntegrityError, transaction
from django.utils import timezone

from productions.models import Membership

from . import mail, wording
from .models import INVITATION_LIFETIME, NOTICE_AGAIN_AFTER, REINVITE_AFTER, CompanyNotice, PendingInvitation


def invite(production, email, user, role, invited_by):
    """Add an active account to the company, or hold an invitation for an address with none, and email them.
    Returns (message, "") on success, or ("", why) when nothing was added or held."""
    if user is None:
        invitation = hold(production, email, role, invited_by)
        if invitation is None:
            return "", "This address was emailed an invitation to this production in the last 24 hours."
        result = send_invitation(invitation)
        emailed = "They have been emailed to sign in with Google using that address." if result.sent else result.problem
        return f"Invitation held for {invitation.email} as {invitation.get_role_display().lower()}. {emailed}", ""
    member, created = Membership.objects.get_or_create(production=production, user=user, defaults={"role": role})
    if not created:
        return "", "This account is already in the company. Its role has not been changed."
    result = notify_added(member, invited_by)
    emailed = "They have been emailed to say so." if result.sent else result.problem
    return f"Company member added. They can now open this production from My productions. {emailed}", ""


def notify_added(membership, added_by):
    """Email an account that was just added to a company, at most once a day per address and production."""
    production, email = membership.production, membership.user.email.strip().lower()
    notice = CompanyNotice.objects.filter(production=production, email=email).first()
    if notice and notice.emailed_at > timezone.now() - NOTICE_AGAIN_AFTER:
        return mail.Result(mail.LIMIT, limit="notice")
    subject, body = wording.company_notice(production, membership.get_role_display(), added_by)
    result = mail.send("added", production, subject, [(email, body)], sender=added_by)
    if result.sent or result.counted:
        CompanyNotice.objects.update_or_create(production=production, email=email, defaults={"emailed_at": timezone.now()})
    return result


def hold(production, email, role, invited_by):
    """Hold an invitation for an address with no account. None if that address was emailed an invitation here in the last 24 hours."""
    now = timezone.now()
    try:
        with transaction.atomic():
            invitation = PendingInvitation.objects.select_for_update().filter(production=production, email=email).first()
            if invitation is None:
                return PendingInvitation.objects.create(production=production, email=email, role=role, invited_by=invited_by, created_at=now)
            if invitation.emailed_at and invitation.emailed_at > now - REINVITE_AFTER:
                return None
            invitation.role, invitation.invited_by, invitation.created_at, invitation.cancelled_at = role, invited_by, now, None
            invitation.emailed_at = None
            invitation.save(update_fields=["role", "invited_by", "created_at", "cancelled_at", "emailed_at"])
            return invitation
    except IntegrityError:
        return None


def send_invitation(invitation):
    """Email the invitation, and record it if it went out or may have, so the address isn't emailed again within 24 hours."""
    production = invitation.production
    subject, body = wording.invitation(production, invitation.get_role_display(), invitation.invited_by)
    result = mail.send("invited", production, subject, [(invitation.email, body)], sender=invitation.invited_by)
    if result.sent or result.counted:
        PendingInvitation.objects.filter(pk=invitation.pk).update(emailed_at=timezone.now())
    return result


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
