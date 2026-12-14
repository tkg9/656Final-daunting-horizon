from django.urls import path

from . import views

urlpatterns = [
    path("password_reset/", views.password_reset, name="password_reset"),
    path("productions/<int:pk>/rehearsals/<int:rehearsal_pk>/email-call/", views.email_call, name="rehearsal-email-call"),
    path("productions/<int:pk>/company/invitations/<int:invitation_pk>/cancel/", views.invitation_cancel, name="invitation-cancel"),
]
