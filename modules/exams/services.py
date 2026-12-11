import uuid
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from modules.audit.service import record
from modules.courses.models import Course
from modules.courses.services import can_manage, learner_enrollments
from modules.identity.models import User
from modules.identity.phones import normalize_phone

from .models import Answer, Attempt, Choice, Exam, Question


class RevisionConflict(Exception):
    pass


def require_manager(actor, exam):
    if not can_manage(actor, exam.course, "exams.manage"):
        raise PermissionDenied


def require_draft(exam):
    if exam.status != Exam.Status.DRAFT:
        raise ValidationError("آزمون منتشرشده قابل ویرایش نیست؛ آزمون جدید بسازید")


@transaction.atomic
def save_exam(actor, course_id, values, exam_id=None):
    course = Course.objects.select_related("organization").get(pk=course_id)
    exam = (
        Exam.objects.select_for_update().get(pk=exam_id, course=course)
        if exam_id
        else Exam(course=course, created_by=actor)
    )
    require_manager(actor, exam)
    require_draft(exam)
    for key in (
        "title",
        "instructions",
        "duration_minutes",
        "pass_percent",
        "opens_at",
        "closes_at",
    ):
        if key in values:
            setattr(exam, key, values[key])
    exam.full_clean()
    exam.save()
    record(actor, "exam_saved", exam)
    return exam


def validate_question(question, choices):
    question.full_clean()
    texts = [item["text"].strip() for item in choices]
    if not 2 <= len(texts) <= 8 or not all(texts) or len(set(texts)) != len(texts):
        raise ValidationError("۲ تا ۸ گزینه متفاوت و غیرخالی لازم است")
    correct = sum(bool(item["is_correct"]) for item in choices)
    if not correct or (question.kind == Question.Kind.SINGLE and correct != 1):
        raise ValidationError("تک‌گزینه‌ای دقیقاً یک و چندگزینه‌ای حداقل یک پاسخ درست لازم دارد")
    if any(len(text) > 1000 for text in texts):
        raise ValidationError("متن هر گزینه حداکثر ۱۰۰۰ نویسه است")


@transaction.atomic
def save_question(actor, exam_id, values, choices, question_id=None):
    exam = Exam.objects.select_for_update().select_related("course__organization").get(pk=exam_id)
    require_manager(actor, exam)
    require_draft(exam)
    question = (
        Question.objects.get(pk=question_id, exam=exam) if question_id else Question(exam=exam)
    )
    for key in ("position", "text", "kind", "points"):
        if key in values:
            setattr(question, key, values[key])
    validate_question(question, choices)
    question.save()
    question.choices.all().delete()
    Choice.objects.bulk_create(
        [
            Choice(
                question=question,
                position=i,
                text=item["text"].strip(),
                is_correct=bool(item["is_correct"]),
            )
            for i, item in enumerate(choices, 1)
        ]
    )
    record(actor, "exam_question_saved", question)
    return question


@transaction.atomic
def delete_question(actor, exam_id, question_id):
    exam = Exam.objects.select_for_update().select_related("course__organization").get(pk=exam_id)
    require_manager(actor, exam)
    require_draft(exam)
    question = Question.objects.get(pk=question_id, exam=exam)
    record(actor, "exam_question_deleted", question)
    question.delete()


@transaction.atomic
def publish_exam(actor, exam_id, archive=False):
    exam = Exam.objects.select_for_update().select_related("course__organization").get(pk=exam_id)
    require_manager(actor, exam)
    if archive:
        if exam.attempts.filter(status=Attempt.Status.ACTIVE).exists():
            raise ValidationError("تا پایان پاسخ‌گویی فراگیران، آزمون را بایگانی نکنید")
        exam.status = Exam.Status.ARCHIVED
    else:
        require_draft(exam)
        if exam.course.status != Course.Status.PUBLISHED:
            raise ValidationError("ابتدا دوره را منتشر کنید")
        questions = list(exam.questions.prefetch_related("choices"))
        if not 1 <= len(questions) <= 100:
            raise ValidationError("آزمون باید ۱ تا ۱۰۰ سؤال داشته باشد")
        for question in questions:
            validate_question(
                question,
                [{"text": c.text, "is_correct": c.is_correct} for c in question.choices.all()],
            )
        if exam.closes_at and exam.closes_at <= timezone.now():
            raise ValidationError("زمان پایان آزمون گذشته است")
        exam.status = Exam.Status.PUBLISHED
    exam.save(update_fields=["status"])
    record(actor, "exam_archived" if archive else "exam_published", exam)
    return exam


def require_learner(actor, exam):
    if not getattr(actor, "is_verified", lambda: False)():
        raise PermissionDenied
    if not User.objects.filter(
        pk=actor.pk, is_active=True, is_staff=False, is_superuser=False
    ).exists():
        raise PermissionDenied
    enrollment = (
        learner_enrollments(actor)
        .select_for_update(of=("self",))
        .filter(course=exam.course)
        .first()
    )
    if not enrollment:
        raise PermissionDenied


def require_window(exam, now):
    if exam.status != Exam.Status.PUBLISHED:
        raise ValidationError("آزمون برای پاسخ‌گویی منتشر نشده است")
    course = exam.course
    for start in (exam.opens_at, course.starts_at):
        if start and now < start:
            raise ValidationError("زمان شروع آزمون نرسیده است")
    for end in (exam.closes_at, course.ends_at):
        if end and now >= end:
            raise ValidationError("زمان آزمون پایان یافته است")


@transaction.atomic
def start_attempt(actor, exam_id, phone, display_name):
    exam = Exam.objects.select_for_update().select_related("course__organization").get(pk=exam_id)
    require_learner(actor, exam)
    if normalize_phone(phone) != actor.phone:
        raise PermissionDenied
    display_name = display_name.strip()
    if not display_name or len(display_name) > 150:
        raise ValidationError("نام شرکت‌کننده الزامی و حداکثر ۱۵۰ نویسه است")
    existing = Attempt.objects.select_for_update().filter(exam=exam, user=actor).first()
    if existing:
        if existing.status == Attempt.Status.ACTIVE and timezone.now() >= existing.deadline:
            finish_locked(existing, expired=True)
        return existing
    now = timezone.now()
    require_window(exam, now)
    deadline = min(
        [now + timedelta(minutes=exam.duration_minutes)]
        + [d for d in (exam.closes_at, exam.course.ends_at) if d]
    )
    attempt = Attempt.objects.create(
        exam=exam, user=actor, display_name=display_name, started_at=now, deadline=deadline
    )
    record(actor, "exam_attempt_started", attempt)
    return attempt


def locked_attempt(actor, attempt_id):
    attempt = (
        Attempt.objects.select_for_update()
        .select_related("exam__course__organization")
        .get(pk=attempt_id, user=actor)
    )
    require_learner(actor, attempt.exam)
    return attempt


def normalize_answers(exam, payload):
    if not isinstance(payload, dict):
        raise ValidationError("ساختار پاسخ‌ها معتبر نیست")
    questions = list(exam.questions.prefetch_related("choices"))
    allowed = {str(q.pk): q for q in questions}
    if not set(payload) <= set(allowed):
        raise ValidationError("سؤال متعلق به این آزمون نیست")
    normalized = {}
    for key, selected in payload.items():
        question = allowed[key]
        if not isinstance(selected, list) or len(selected) > 8:
            raise ValidationError("ساختار گزینه‌ها معتبر نیست")
        try:
            ids = sorted({str(uuid.UUID(item)) for item in selected if isinstance(item, str)})
        except ValueError:
            raise ValidationError("شناسه گزینه معتبر نیست") from None
        choices = {str(c.pk) for c in question.choices.all()}
        if (
            len(ids) != len(selected)
            or not set(ids) <= choices
            or (question.kind == Question.Kind.SINGLE and len(ids) > 1)
        ):
            raise ValidationError("گزینه تکراری یا نامعتبر است یا متعلق به سؤال دیگری است")
        normalized[key] = ids
    return {key: normalized.get(key, []) for key in allowed}


def store_answers(attempt, values):
    for key, selected in values.items():
        Answer.objects.update_or_create(
            attempt=attempt, question_id=key, defaults={"selected_ids": selected}
        )
    attempt.revision += 1
    attempt.save(update_fields=["revision"])


def finish_locked(attempt, expired=False):
    if attempt.status != Attempt.Status.ACTIVE:
        return attempt
    answers = {str(a.question_id): set(a.selected_ids) for a in attempt.answers.all()}
    score, total = 0, 0
    for question in attempt.exam.questions.prefetch_related("choices"):
        correct = {str(c.pk) for c in question.choices.all() if c.is_correct}
        total += question.points
        if correct and answers.get(str(question.pk), set()) == correct:
            score += question.points
    if not total:
        raise ValidationError("آزمون فاقد امتیاز معتبر است")
    percent = Decimal(score) * 100 / Decimal(total)
    attempt.status = Attempt.Status.EXPIRED if expired else Attempt.Status.SUBMITTED
    attempt.finished_at = attempt.deadline if expired else timezone.now()
    attempt.score, attempt.total_points = score, total
    attempt.percent = percent.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    attempt.passed = percent >= attempt.exam.pass_percent
    attempt.save()
    record(
        None if expired else attempt.user,
        "exam_attempt_expired" if expired else "exam_attempt_submitted",
        attempt,
    )
    return attempt


@transaction.atomic
def get_attempt(actor, attempt_id):
    attempt = locked_attempt(actor, attempt_id)
    if attempt.status == Attempt.Status.ACTIVE and timezone.now() >= attempt.deadline:
        finish_locked(attempt, expired=True)
    return attempt


@transaction.atomic
def save_answers(actor, attempt_id, payload, revision, submit=False, check_only=False):
    attempt = locked_attempt(actor, attempt_id)
    if attempt.status != Attempt.Status.ACTIVE:
        return attempt
    if timezone.now() >= attempt.deadline:
        return finish_locked(attempt, expired=True)
    if attempt.exam.status != Exam.Status.PUBLISHED:
        raise ValidationError("آزمون برای پاسخ‌گویی فعال نیست")
    if not isinstance(revision, int) or isinstance(revision, bool) or revision != attempt.revision:
        raise RevisionConflict
    values = normalize_answers(attempt.exam, payload)
    if not check_only:
        store_answers(attempt, values)
    return finish_locked(attempt) if submit else attempt


def finalize_expired_attempts():
    ids = list(
        Attempt.objects.filter(status=Attempt.Status.ACTIVE, deadline__lte=timezone.now())
        .order_by("deadline")
        .values_list("pk", flat=True)[:500]
    )
    for pk in ids:
        with transaction.atomic():
            attempt = Attempt.objects.select_for_update().select_related("exam").get(pk=pk)
            if attempt.status == Attempt.Status.ACTIVE and attempt.deadline <= timezone.now():
                finish_locked(attempt, expired=True)
    return len(ids)
