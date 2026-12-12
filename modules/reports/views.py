from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from modules.audit.service import record
from modules.courses.services import can_manage
from modules.courses.views import context, managed_course
from modules.identity.throttle import allow_attempt

from .export import build_workbook
from .forms import ReportFilterForm
from .services import course_report


def private(response):
    response["Cache-Control"] = "private, no-store"
    response["Referrer-Policy"] = "same-origin"
    return response


def scoped(request, organization_id, course_id, export=False):
    course = managed_course(request, organization_id, course_id)
    if not can_manage(request.user, course, "reports.read"):
        raise Http404
    if export and not can_manage(request.user, course, "reports.export"):
        raise PermissionDenied
    return course


@login_required(login_url="portal:management_login")
@require_GET
def report_view(request, organization_id, course_id):
    course = scoped(request, organization_id, course_id)
    if not allow_attempt(f"report:read:{request.user.pk}", 120):
        return private(HttpResponse("تعداد درخواست‌ها زیاد است؛ بعداً تلاش کنید", status=429))
    form = ReportFilterForm(request.GET, course=course)
    report, status = None, 200
    if form.is_valid():
        try:
            report = course_report(request.user, course, form.cleaned_data, request.GET.get("page"))
        except ValidationError as exc:
            form.add_error(None, exc)
            status = 400
    else:
        status = 400
    params = request.GET.copy()
    params.pop("page", None)
    return private(
        render(
            request,
            "reports/course.html",
            {
                **context(request, course),
                "form": form,
                "report": report,
                "can_export": can_manage(request.user, course, "reports.export"),
                "filter_query": params.urlencode(),
                "report_url": reverse("reports:course", args=[organization_id, course_id]),
            },
            status=status,
        )
    )


@login_required(login_url="portal:management_login")
@require_POST
def report_export(request, organization_id, course_id):
    course = scoped(request, organization_id, course_id, export=True)
    if not allow_attempt(f"report:export:{request.user.pk}", 10):
        return private(HttpResponse("سقف خروجی؛ ۱۵ دقیقه بعد تلاش کنید", status=429))
    form = ReportFilterForm(request.POST, course=course)
    if not form.is_valid():
        return private(HttpResponse("فیلتر گزارش معتبر نیست", status=400))
    try:
        report = course_report(request.user, course, form.cleaned_data, export=True)
        file = build_workbook(report)
    except ValidationError:
        return private(HttpResponse("حجم گزارش زیاد است؛ فیلتر را محدود کنید", status=400))
    original_organization_id = course.organization_id
    request.user.refresh_from_db()
    course.refresh_from_db()
    course.organization.refresh_from_db()
    if (
        course.organization_id != original_organization_id
        or not can_manage(request.user, course, "reports.read")
        or not can_manage(request.user, course, "reports.export")
    ):
        file.close()
        raise PermissionDenied
    record(request.user, "course_report_export_built", course)
    return private(
        FileResponse(
            file,
            as_attachment=True,
            filename=f"course-{course.pk}-report.xlsx",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    )
