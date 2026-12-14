from django.urls import path

from . import views

urlpatterns = [
    path("productions/<int:pk>/program/playbill.pdf", views.playbill_pdf, name="playbill-pdf"),
]
