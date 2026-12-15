"""Reach a production as the signed-in member: Http404 for anyone who is not one, or not an admin where that is asked."""
from django.http import Http404
from django.shortcuts import get_object_or_404

from .models import Production


def membership_or_404(request, pk):
    production = get_object_or_404(Production.objects.defer("poster"), pk=pk)
    membership = production.memberships.filter(user=request.user).first()
    if membership is None:
        raise Http404
    return production, membership


def admin_or_404(request, pk):
    production, membership = membership_or_404(request, pk)
    if not membership.is_admin:
        raise Http404
    return production, membership
