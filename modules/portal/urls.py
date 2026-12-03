from django.urls import path

from . import views

app_name = "portal"
urlpatterns = [
    path("", views.learner_login, name="login"),
    path("management/login/", views.management_login, name="management_login"),
    path("login/verify/", views.learner_verify, name="verify"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("logout/", views.session_logout, name="logout"),
    path("organizations/new/", views.create_organization, name="organization_create"),
    path(
        "organizations/<uuid:organization_id>/", views.organization_dashboard, name="organization"
    ),
    path("organizations/<uuid:organization_id>/members/", views.members, name="members"),
    path(
        "organizations/<uuid:organization_id>/members/new/",
        views.member_create,
        name="member_create",
    ),
    path("organizations/<uuid:organization_id>/roles/", views.roles, name="roles"),
    path("organizations/<uuid:organization_id>/roles/new/", views.role_edit, name="role_create"),
    path(
        "organizations/<uuid:organization_id>/roles/<uuid:role_id>/",
        views.role_edit,
        name="role_edit",
    ),
    path("organizations/<uuid:organization_id>/access/", views.access, name="access"),
    path(
        "organizations/<uuid:organization_id>/access/<uuid:grant_id>/revoke/",
        views.access_revoke,
        name="access_revoke",
    ),
    path("settings/integrations/", views.integrations, name="integrations"),
]
