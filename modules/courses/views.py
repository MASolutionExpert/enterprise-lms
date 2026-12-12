from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from modules.access.policy import has_capability
from modules.organizations.models import Organization
from modules.portal.views import portal_context

from .forms import CourseForm, EnrollmentForm
from .services import (
    can_manage,
    enroll_phones,
    learner_enrollments,
    management_courses,
    revoke_enrollment,
    save_course,
)


def managed_course(request, organization_id, course_id):
    organization = get_object_or_404(Organization, pk=organization_id, is_active=True)
    return get_object_or_404(management_courses(request.user, organization), pk=course_id)


def context(request, course):
    return {
        **portal_context(request, course.organization),
        "course": course,
        "can_edit": can_manage(request.user, course, "courses.manage"),
        "can_enroll": can_manage(request.user, course, "enrollments.manage"),
        "can_webinar": can_manage(request.user, course, "webinars.manage"),
        "can_exam": can_manage(request.user, course, "exams.manage"),
        "can_report": can_manage(request.user, course, "reports.read"),
    }


@login_required(login_url="portal:management_login")
def course_list(request, organization_id):
    organization = get_object_or_404(Organization, pk=organization_id, is_active=True)
    courses = management_courses(request.user, organization)
    can_create = has_capability(request.user, "courses.manage", organization)
    if not courses.exists() and not any(
        has_capability(request.user, c, organization)
        for c in (
            "courses.read",
            "courses.manage",
            "enrollments.manage",
            "webinars.manage",
            "exams.manage",
            "reports.read",
            "reports.export",
        )
    ):
        raise Http404
    return render(
        request,
        "courses/list.html",
        {
            **portal_context(request, organization),
            "page_obj": Paginator(courses, 25).get_page(request.GET.get("page")),
            "can_create": can_create,
        },
    )


@login_required(login_url="portal:management_login")
@require_http_methods(["GET", "POST"])
def course_create(request, organization_id):
    organization = get_object_or_404(Organization, pk=organization_id, is_active=True)
    if not has_capability(request.user, "courses.manage", organization):
        raise Http404
    can_enroll = has_capability(request.user, "enrollments.manage", organization)
    form = CourseForm(request.POST or None)
    importing = bool(
        request.POST.get("single", "").strip()
        or request.POST.get("multiple", "").strip()
        or request.FILES
    )
    enroll_form = EnrollmentForm(
        request.POST if importing else None, request.FILES if importing else None
    )
    result = None
    if request.method == "POST" and form.is_valid():
        if importing and not can_enroll:
            raise PermissionDenied
        valid_import = not importing or enroll_form.is_valid()
        if valid_import:
            result = enroll_form.cleaned_data["result"] if importing else None
            if result and result.errors:
                enroll_form.add_error(
                    None, "خطاهای ردیف‌ها را اصلاح کنید؛ دوره و ثبت‌نام هنوز ذخیره نشده‌اند"
                )
            else:
                try:
                    with transaction.atomic():
                        course = save_course(request.user, organization, form.cleaned_data)
                        if result:
                            enroll_phones(request.user, course.pk, result.phones)
                except ValidationError as exc:
                    form.add_error(None, exc)
                else:
                    messages.success(request, "دوره و فهرست معتبر ذخیره شد")
                    return redirect(
                        "courses:detail", organization_id=organization.pk, course_id=course.pk
                    )
    return render(
        request,
        "courses/create.html",
        {
            **portal_context(request, organization),
            "form": form,
            "enroll_form": enroll_form,
            "can_enroll": can_enroll,
            "result": result,
        },
    )


@login_required(login_url="portal:management_login")
@require_http_methods(["GET", "POST"])
def course_detail(request, organization_id, course_id):
    course = managed_course(request, organization_id, course_id)
    data = context(request, course)
    form = CourseForm(request.POST or None, instance=course)
    if request.method == "POST":
        if not data["can_edit"]:
            raise PermissionDenied
        if form.is_valid():
            try:
                save_course(request.user, course.organization, form.cleaned_data, course.pk)
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(request, "مشخصات دوره ذخیره شد")
                return redirect(
                    "courses:detail", organization_id=organization_id, course_id=course_id
                )
    return render(request, "courses/detail.html", {**data, "form": form})


@login_required(login_url="portal:management_login")
@require_http_methods(["GET", "POST"])
def participants(request, organization_id, course_id):
    course = managed_course(request, organization_id, course_id)
    if not can_manage(request.user, course, "enrollments.manage"):
        raise Http404
    form = EnrollmentForm(request.POST or None, request.FILES or None)
    result = None
    if request.method == "POST" and form.is_valid():
        result = form.cleaned_data["result"]
        if result.errors:
            form.add_error(None, "هیچ تغییری اعمال نشد؛ ابتدا خطاهای ردیف‌ها را اصلاح کنید")
        else:
            try:
                counts = enroll_phones(request.user, course.pk, result.phones)
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(
                    request,
                    f"جدید: {counts['created']}؛ فعال‌شده: {counts['reactivated']}؛ "
                    f"موجود: {counts['existing']}؛ تکراری ورودی: {result.duplicates}",
                )
                return redirect(
                    "courses:participants", organization_id=organization_id, course_id=course_id
                )
    enrollments = course.enrollments.select_related("user").order_by("user__phone")
    return render(
        request,
        "courses/participants.html",
        {
            **context(request, course),
            "form": form,
            "result": result,
            "page_obj": Paginator(enrollments, 25).get_page(request.GET.get("page")),
        },
    )


@login_required(login_url="portal:management_login")
@require_POST
def enrollment_revoke(request, organization_id, course_id, enrollment_id):
    course = managed_course(request, organization_id, course_id)
    get_object_or_404(course.enrollments, pk=enrollment_id)
    revoke_enrollment(request.user, course.pk, enrollment_id)
    messages.success(request, "ثبت‌نام لغو شد؛ دسترسی به این دوره فوراً قطع می‌شود")
    return redirect("courses:participants", organization_id=organization_id, course_id=course_id)


@login_required(login_url="portal:login")
def learner_detail(request, course_id):
    if request.session.get("auth_method") != "sms" or not request.user.is_verified():
        return redirect("portal:login")
    enrollment = get_object_or_404(learner_enrollments(request.user), course_id=course_id)
    from modules.exams.models import Attempt, Exam
    from modules.webinars.models import Webinar

    webinar = Webinar.objects.filter(course=enrollment.course, enabled=True).first()
    webinar_session = webinar.sessions.filter(state="active").first() if webinar else None
    attempts = {
        attempt.exam_id: attempt
        for attempt in Attempt.objects.filter(user=request.user, exam__course=enrollment.course)
    }
    exam_entries = [
        {"exam": exam, "attempt": attempts.get(exam.pk)}
        for exam in enrollment.course.exams.exclude(status=Exam.Status.DRAFT)
        if exam.status == Exam.Status.PUBLISHED or exam.pk in attempts
    ]
    return render(
        request,
        "courses/learner.html",
        {
            **portal_context(request),
            "course": enrollment.course,
            "webinar": webinar,
            "webinar_session": webinar_session,
            "exam_entries": exam_entries,
        },
    )
