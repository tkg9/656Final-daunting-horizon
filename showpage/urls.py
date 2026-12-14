from django.urls import path

from . import views

urlpatterns = [
    path("shows/<slug:slug>/", views.public_page, name="public-page"),
    path("shows/<slug:slug>/poster/", views.public_poster, name="public-poster"),
    path("productions/<int:pk>/info/public-page/", views.public_page_switch, name="public-page-switch"),
]
