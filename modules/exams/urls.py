from django.urls import path

from . import views

app_name = "exams"
urlpatterns = [
    path(
        "organizations/<uuid:organization_id>/courses/<uuid:course_id>/exams/",
        views.manage,
        name="new",
    ),
    path(
        "organizations/<uuid:organization_id>/courses/<uuid:course_id>/exams/<uuid:exam_id>/",
        views.manage,
        name="manage",
    ),
    path(
        "organizations/<uuid:organization_id>/courses/<uuid:course_id>/exams/<uuid:exam_id>/questions/new/",
        views.question_edit,
        name="question_new",
    ),
    path(
        "organizations/<uuid:organization_id>/courses/<uuid:course_id>/exams/<uuid:exam_id>/questions/<uuid:question_id>/",
        views.question_edit,
        name="question_edit",
    ),
    path(
        "organizations/<uuid:organization_id>/courses/<uuid:course_id>/exams/<uuid:exam_id>/actions/<str:action>/",
        views.action,
        name="action",
    ),
    path("exams/<uuid:exam_id>/enter/", views.enter, name="enter"),
    path("exam-attempts/<uuid:attempt_id>/", views.attempt_panel, name="attempt"),
    path("exam-attempts/<uuid:attempt_id>/save/", views.autosave, name="autosave"),
    path("exam-attempts/<uuid:attempt_id>/result/", views.result, name="result"),
]
