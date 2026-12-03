from django.conf import settings
from django.http import JsonResponse
from django.urls import path

from modules.identity import views
from modules.organizations.views import context

from .admin import site

urlpatterns = [
    path(
        "",
        lambda request: JsonResponse(
            {"name": "Enterprise LMS", "phase": 1, "version": settings.RELEASE_VERSION}
        ),
    ),
    path("health/", views.health),
    path("admin/", site.urls),
    path("api/v1/auth/csrf/", views.csrf),
    path("api/v1/auth/management/login/", views.management_login),
    path("api/v1/auth/logout/", views.management_logout),
    path("api/v1/me/", views.me),
    path("api/v1/organizations/<uuid:organization_id>/context/", context),
]
