from django.urls import include, path

from modules.identity import views
from modules.organizations.views import context

from .admin import site

urlpatterns = [
    path("", include("modules.reports.urls")),
    path("", include("modules.exams.urls")),
    path("", include("modules.webinars.urls")),
    path("", include("modules.courses.urls")),
    path("", include("modules.portal.urls")),
    path("health/", views.health),
    path("admin/", site.urls),
    path("api/v1/auth/csrf/", views.csrf),
    path("api/v1/auth/management/login/", views.management_login),
    path("api/v1/auth/logout/", views.management_logout),
    path("api/v1/me/", views.me),
    path("api/v1/organizations/<uuid:organization_id>/context/", context),
]
