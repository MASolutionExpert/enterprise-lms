from django.urls import path

from . import views

app_name = "webinars"
urlpatterns = [
    path(
        "organizations/<uuid:organization_id>/courses/<uuid:course_id>/webinar/",
        views.settings_panel,
        name="settings",
    ),
    path(
        "organizations/<uuid:organization_id>/courses/<uuid:course_id>/webinar/<str:action>/",
        views.session_action,
        name="action",
    ),
    path("my-courses/<uuid:course_id>/webinar/join/", views.learner_join, name="join"),
    path("settings/integrations/plugnmeet/test/", views.test_connection, name="test"),
    path("integrations/plugnmeet/webhook/", views.webhook, name="webhook"),
]
