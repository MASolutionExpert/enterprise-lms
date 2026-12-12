from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q

from modules.access.models import Grant
from modules.access.policy import has_capability
from modules.audit.service import record
from modules.identity.models import User
from modules.identity.phones import normalize_phone

from .models import Course, Enrollment


def can_manage(actor, course, capability):
    return has_capability(actor, capability, course.organization, "course", course.pk)


def learner_enrollments(user):
    qs = Enrollment.objects.select_related("course", "course__organization")
    if not user.is_authenticated or not user.is_active or user.is_staff or user.is_superuser:
        return qs.none()
    return qs.filter(
        user=user,
        is_active=True,
        course__status=Course.Status.PUBLISHED,
        course__organization__is_active=True,
    )


def management_courses(user, organization):
    qs = Course.objects.filter(organization=organization).select_related("organization")
    if (
        not user.is_authenticated
        or not user.is_active
        or not user.is_staff
        or not organization.is_active
    ):
        return qs.none()
    codes = (
        "courses.read",
        "courses.manage",
        "enrollments.manage",
        "webinars.manage",
        "exams.manage",
        "reports.read",
        "reports.export",
    )
    if any(has_capability(user, code, organization) for code in codes):
        return qs
    ids = Grant.objects.filter(
        Q(role__organization__isnull=True) | Q(role__organization=organization),
        user=user,
        organization=organization,
        is_active=True,
        role__is_active=True,
        role__capabilities__code__in=codes,
        resource_type="course",
    ).values_list("resource_id", flat=True)
    return qs.filter(pk__in=ids)


@transaction.atomic
def save_course(actor, organization, values, course_id=None):
    if course_id:
        course = (
            Course.objects.select_for_update()
            .select_related("organization")
            .get(pk=course_id, organization=organization)
        )
        allowed = can_manage(actor, course, "courses.manage")
    else:
        course = Course(organization=organization, created_by=actor)
        allowed = has_capability(actor, "courses.manage", organization)
    if not allowed:
        raise PermissionDenied
    for key in ("title", "description", "starts_at", "ends_at", "status"):
        if key in values:
            setattr(course, key, values[key])
    course.full_clean()
    course.save()
    record(actor, "course_updated" if course_id else "course_created", course)
    return course


@transaction.atomic
def enroll_phones(actor, course_id, phones):
    course = Course.objects.select_for_update().select_related("organization").get(pk=course_id)
    if not can_manage(actor, course, "enrollments.manage"):
        raise PermissionDenied
    if course.status == Course.Status.ARCHIVED:
        raise ValidationError("دوره بایگانی قابل ثبت‌نام نیست")
    canonical = sorted(set(normalize_phone(phone) for phone in phones))
    if not canonical or len(canonical) > 5000:
        raise ValidationError("بین ۱ تا ۵۰۰۰ شماره مجاز است")
    users = []
    for phone in canonical:
        user, _ = User.objects.get_or_create(phone=phone, defaults={"password": "!"})
        user = User.objects.select_for_update().get(pk=user.pk)
        if not user.is_active or user.is_staff or user.is_superuser:
            raise ValidationError("فهرست شامل حساب غیرفعال یا مدیریتی است؛ هیچ ثبت‌نامی انجام نشد")
        users.append(user)
    counts = {"created": 0, "reactivated": 0, "existing": 0}
    for user in users:
        enrollment, created = Enrollment.objects.get_or_create(
            course=course, user=user, defaults={"created_by": actor}
        )
        if created:
            counts["created"] += 1
            record(actor, "enrollment_created", enrollment)
        elif not enrollment.is_active:
            enrollment.is_active = True
            enrollment.save(update_fields=["is_active", "updated_at"])
            counts["reactivated"] += 1
            record(actor, "enrollment_reactivated", enrollment)
        else:
            counts["existing"] += 1
    return counts


@transaction.atomic
def revoke_enrollment(actor, course_id, enrollment_id):
    course = Course.objects.select_for_update().select_related("organization").get(pk=course_id)
    if not can_manage(actor, course, "enrollments.manage"):
        raise PermissionDenied
    enrollment = Enrollment.objects.select_for_update().get(pk=enrollment_id, course=course)
    if enrollment.is_active:
        enrollment.is_active = False
        enrollment.save(update_fields=["is_active", "updated_at"])
        record(actor, "enrollment_revoked", enrollment)
    return enrollment
