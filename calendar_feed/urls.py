from django.urls import path

from . import views

urlpatterns = [
    path("calendar/rehearsals.ics", views.feed, name="calendar-feed"),
    path("productions/<int:pk>/calendar/reset/", views.reset, name="calendar-reset"),
]
