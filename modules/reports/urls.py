from django.urls import path

from . import views

app_name = "reports"
urlpatterns = [
    path(
        "organizations/<uuid:organization_id>/courses/<uuid:course_id>/reports/",
        views.report_view,
        name="course",
    ),
    path(
        "organizations/<uuid:organization_id>/courses/<uuid:course_id>/reports/export/",
        views.report_export,
        name="export",
    ),
]
