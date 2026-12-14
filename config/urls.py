from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView

urlpatterns = [
    path("", TemplateView.as_view(template_name="home.html"), name="home"),
    path("privacy/", TemplateView.as_view(template_name="privacy.html"), name="privacy"),
    path("terms/", TemplateView.as_view(template_name="terms.html"), name="terms"),
    path("", include("notices.urls")),
    path("", include("django.contrib.auth.urls")),
    path("", include("playbill.urls")),
    path("", include("accounts.urls")),
    path("", include("showpage.urls")),
    path("admin/", admin.site.urls),
    path("", include("reports.urls")),
    path("", include("abtest.urls")),
    path("", include("calendar_feed.urls")),
    path("", include("productions.urls")),
    path("", include("conflicts.urls")),
]
