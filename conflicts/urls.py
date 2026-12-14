from django.urls import path

from . import views

urlpatterns = [
    path("productions/<int:pk>/conflicts/", views.conflict_list, name="conflicts"),
    path("productions/<int:pk>/conflicts/<int:conflict_pk>/remove/", views.conflict_remove, name="conflict-remove"),
]
