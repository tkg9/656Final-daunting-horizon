from django.urls import path

from . import views

urlpatterns = [
    path("productions/<int:pk>/rehearsals/<int:rehearsal_pk>/report/", views.report, name="rehearsal-report"),
    path("productions/<int:pk>/rehearsals/<int:rehearsal_pk>/report/edit/", views.report_edit, name="rehearsal-report-edit"),
]
