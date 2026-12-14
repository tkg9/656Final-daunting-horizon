from django.urls import path

from . import views

urlpatterns = [
    path("calendar/<slug:token>.ics", views.feed, name="calendar-feed"),
    path("productions/<int:pk>/calendar/reset/", views.reset, name="calendar-reset"),
]
