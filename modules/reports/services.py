from collections import defaultdict
from dataclasses import dataclass

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from modules.audit.service import record
from modules.courses.models import Enrollment
from modules.courses.services import can_manage
from modules.exams.models import Attempt, Exam
from modules.webinars.models import WebinarEvent, WebinarSession

from .attendance import calculate_attendance, interval_seconds, merge_intervals

MAX_ENROLLMENTS = 5000
MAX_EVENTS = 100000
MAX_DETAILS = 100000
MAX_SESSIONS = 100
MAX_EXAMS = 100


@dataclass
class Report:
    course: object
    as_of: object
    rows: list
    page: object
    sessions: list
    exams: list
    total: int


def bounded(queryset, maximum):
    rows = list(queryset[: maximum + 1])
    if len(rows) > maximum:
        raise ValidationError("حجم گزارش بیش از سقف امن است؛ جلسه/آزمون یا نام را محدود کنید")
    return rows


@transaction.atomic
def course_report(actor, course, filters, page=1, export=False, as_of=None):
    if not can_manage(actor, course, "reports.read"):
        raise PermissionDenied
    if export and not can_manage(actor, course, "reports.export"):
        raise PermissionDenied
    as_of = as_of or timezone.now()
    enrollments = (
        Enrollment.objects.filter(course=course)
        .select_related("user")
        .order_by("user__phone", "pk")
    )
    query = (
        filters.get("q", "")
        .strip()
        .translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    )
    if query:
        enrollments = enrollments.filter(
            Q(user__phone__icontains=query)
            | Q(user__first_name__icontains=query)
            | Q(user__last_name__icontains=query)
            | Q(user__attempt__exam__course=course, user__attempt__display_name__icontains=query)
        ).distinct()
    status = filters.get("enrollment")
    if status in ("active", "revoked"):
        enrollments = enrollments.filter(is_active=status == "active")
    sessions_qs = WebinarSession.objects.filter(webinar__course=course).order_by("created_at", "pk")
    exams_qs = (
        Exam.objects.filter(course=course).exclude(status="draft").order_by("created_at", "pk")
    )
    for selected, qs in ((filters.get("session"), sessions_qs), (filters.get("exam"), exams_qs)):
        if selected and not qs.filter(pk=selected.pk).exists():
            raise PermissionDenied
    if filters.get("session"):
        sessions_qs = sessions_qs.filter(pk=filters["session"].pk)
    if filters.get("exam"):
        exams_qs = exams_qs.filter(pk=filters["exam"].pk)
    sessions, exams = bounded(sessions_qs, MAX_SESSIONS), bounded(exams_qs, MAX_EXAMS)
    total = enrollments.count()
    page_obj = None if export else Paginator(enrollments, 50).get_page(page)
    selected_enrollments = bounded(enrollments, MAX_ENROLLMENTS) if export else list(page_obj)
    if len(selected_enrollments) * (len(sessions) + len(exams)) > MAX_DETAILS:
        raise ValidationError("تعداد ردیف‌های خروجی زیاد است؛ فیلتر گزارش را محدود کنید")
    user_ids = [e.user_id for e in selected_enrollments]
    room_events, participant_events = defaultdict(list), defaultdict(list)
    events = bounded(
        WebinarEvent.objects.filter(session__in=sessions, occurred_at__lte=as_of)
        .filter(Q(participant__isnull=True) | Q(participant__user_id__in=user_ids))
        .select_related("participant")
        .order_by("occurred_at", "provider_id"),
        MAX_EVENTS,
    )
    for event in events:
        if event.participant_id:
            if (
                not event.participant.is_moderator
                and event.participant.session_id == event.session_id
            ):
                participant_events[(event.session_id, event.participant.user_id)].append(event)
        else:
            room_events[event.session_id].append(event)
    attempts = {
        (a.user_id, a.exam_id): a
        for a in bounded(Attempt.objects.filter(exam__in=exams, user_id__in=user_ids), MAX_DETAILS)
    }
    rows = []
    for enrollment in selected_enrollments:
        intervals, attendance = [], []
        for session in sessions:
            result = calculate_attendance(
                session,
                room_events[session.pk],
                participant_events[(session.pk, enrollment.user_id)],
                as_of,
            )
            intervals.extend(result.intervals)
            label = (
                "حاضر"
                if result.seconds
                else (
                    "در انتظار / بدون حضور ثبت‌شده"
                    if result.provisional
                    else "غایب / بدون حضور ثبت‌شده"
                )
            )
            attendance.append({"session": session, "result": result, "label": label})
        exam_rows = []
        for exam in exams:
            attempt = attempts.get((enrollment.user_id, exam.pk))
            label = "شرکت نکرده"
            if attempt:
                label = attempt.get_status_display()
                if attempt.status == Attempt.Status.ACTIVE and attempt.deadline <= as_of:
                    label = "در انتظار نهایی‌سازی سرور"
            exam_rows.append({"exam": exam, "attempt": attempt, "label": label})
        names = [a["attempt"].display_name for a in exam_rows if a["attempt"]]
        rows.append(
            {
                "enrollment": enrollment,
                "name": enrollment.user.get_full_name().strip()
                or (names[-1] if names else "ثبت نشده"),
                "seconds": interval_seconds(merge_intervals(intervals)),
                "attendance": attendance,
                "exams": exam_rows,
                "provisional": any(a["result"].provisional for a in attendance),
            }
        )
    record(actor, "course_report_export_requested" if export else "course_report_read", course)
    return Report(course, as_of, rows, page_obj, sessions, exams, total)
