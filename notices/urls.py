from django.urls import path

from . import views

urlpatterns = [
    path("productions/<int:pk>/company/invitations/<int:invitation_pk>/cancel/", views.invitation_cancel, name="invitation-cancel"),
]
