from django.urls import path

from . import views

app_name = "courses"
urlpatterns = [
    path("organizations/<uuid:organization_id>/courses/", views.course_list, name="list"),
    path("organizations/<uuid:organization_id>/courses/new/", views.course_create, name="create"),
    path(
        "organizations/<uuid:organization_id>/courses/<uuid:course_id>/",
        views.course_detail,
        name="detail",
    ),
    path(
        "organizations/<uuid:organization_id>/courses/<uuid:course_id>/participants/",
        views.participants,
        name="participants",
    ),
    path(
        "organizations/<uuid:organization_id>/courses/<uuid:course_id>/participants/<uuid:enrollment_id>/revoke/",
        views.enrollment_revoke,
        name="revoke",
    ),
    path("my-courses/<uuid:course_id>/", views.learner_detail, name="learner"),
]
