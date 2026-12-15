from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView

urlpatterns = [
    path("", TemplateView.as_view(template_name="home.html"), name="home"),
    path("privacy/", TemplateView.as_view(template_name="privacy.html"), name="privacy"),
    path("terms/", TemplateView.as_view(template_name="terms.html"), name="terms"),
    path("admin/", admin.site.urls),
    path("", include("accounts.urls")),
    path("", include("productions.urls")),
    path("", include("playbill.urls")),
    path("", include("calendar_feed.urls")),
    path("", include("conflicts.urls")),
    path("", include("reports.urls")),
    path("", include("notices.urls")),
    path("", include("showpage.urls")),
    path("", include("abtest.urls")),
    # Last, so that the password reset pages in notices answer instead of Django's.
    path("", include("django.contrib.auth.urls")),
]
