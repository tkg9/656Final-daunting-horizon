from django.urls import path

from . import views

urlpatterns = [
    path("password_reset/", views.password_reset, name="password_reset"),
    # Django's other reset pages talk about emailed links; these addresses get the same explanation.
    path("password_reset/done/", views.password_reset, name="password_reset_done"),
    path("reset/<uidb64>/<token>/", views.password_reset, name="password_reset_confirm"),
    path("reset/done/", views.password_reset, name="password_reset_complete"),
    path("productions/<int:pk>/rehearsals/<int:rehearsal_pk>/email-call/", views.email_call, name="rehearsal-email-call"),
    path("productions/<int:pk>/company/invitations/<int:invitation_pk>/cancel/", views.invitation_cancel, name="invitation-cancel"),
]
