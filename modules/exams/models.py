import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q


class Exam(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "پیش‌نویس"
        PUBLISHED = "published", "منتشرشده"
        ARCHIVED = "archived", "بایگانی"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    course = models.ForeignKey("courses.Course", on_delete=models.PROTECT, related_name="exams")
    title = models.CharField("عنوان آزمون", max_length=200)
    instructions = models.TextField("راهنمای آزمون", blank=True, max_length=10000)
    duration_minutes = models.PositiveIntegerField(
        "زمان پاسخ‌گویی (دقیقه)",
        default=30,
        validators=[MinValueValidator(1), MaxValueValidator(240)],
    )
    pass_percent = models.PositiveIntegerField(
        "درصد قبولی", default=60, validators=[MaxValueValidator(100)]
    )
    opens_at = models.DateTimeField("شروع دسترسی (UTC)", null=True, blank=True)
    closes_at = models.DateTimeField("پایان دسترسی (UTC)", null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(duration_minutes__gte=1, duration_minutes__lte=240),
                name="exam_duration_range",
            ),
            models.CheckConstraint(condition=Q(pass_percent__lte=100), name="exam_pass_range"),
            models.CheckConstraint(
                condition=Q(opens_at__isnull=True)
                | Q(closes_at__isnull=True)
                | Q(closes_at__gt=F("opens_at")),
                name="exam_time_range",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["draft", "published", "archived"]), name="exam_valid_status"
            ),
        ]


class Question(models.Model):
    class Kind(models.TextChoices):
        SINGLE = "single", "تک‌گزینه‌ای"
        MULTIPLE = "multiple", "چندگزینه‌ای"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name="questions")
    position = models.PositiveIntegerField(
        "ترتیب", validators=[MinValueValidator(1), MaxValueValidator(100)]
    )
    text = models.TextField("متن سؤال", max_length=5000)
    kind = models.CharField("نوع سؤال", max_length=10, choices=Kind.choices)
    points = models.PositiveIntegerField(
        "امتیاز", default=1, validators=[MinValueValidator(1), MaxValueValidator(100)]
    )

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["exam", "position"], name="exam_question_position"),
            models.CheckConstraint(
                condition=Q(position__gte=1, position__lte=100), name="exam_question_position_range"
            ),
            models.CheckConstraint(
                condition=Q(points__gte=1, points__lte=100), name="exam_question_points_range"
            ),
            models.CheckConstraint(
                condition=Q(kind__in=["single", "multiple"]), name="exam_question_kind"
            ),
        ]


class Choice(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="choices")
    position = models.PositiveIntegerField()
    text = models.CharField("گزینه", max_length=1000)
    is_correct = models.BooleanField("پاسخ درست", default=False)

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["question", "position"], name="exam_choice_position")
        ]


class Attempt(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "در حال پاسخ‌گویی"
        SUBMITTED = "submitted", "ارسال‌شده"
        EXPIRED = "expired", "پایان زمان"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    exam = models.ForeignKey(Exam, on_delete=models.PROTECT, related_name="attempts")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    display_name = models.CharField(max_length=150)
    started_at = models.DateTimeField()
    deadline = models.DateTimeField(db_index=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    revision = models.PositiveIntegerField(default=0)
    finished_at = models.DateTimeField(null=True)
    score = models.PositiveIntegerField(null=True)
    total_points = models.PositiveIntegerField(null=True)
    percent = models.DecimalField(max_digits=5, decimal_places=2, null=True)
    passed = models.BooleanField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["exam", "user"], name="exam_one_attempt_per_user"),
            models.CheckConstraint(
                condition=Q(deadline__gt=F("started_at")), name="exam_attempt_deadline"
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status="active",
                        finished_at__isnull=True,
                        score__isnull=True,
                        total_points__isnull=True,
                        percent__isnull=True,
                        passed__isnull=True,
                    )
                    | Q(
                        status__in=["submitted", "expired"],
                        finished_at__isnull=False,
                        score__isnull=False,
                        total_points__isnull=False,
                        percent__isnull=False,
                        passed__isnull=False,
                    )
                ),
                name="exam_attempt_finalization",
            ),
            models.CheckConstraint(
                condition=Q(score__isnull=True) | Q(score__lte=F("total_points"), percent__lte=100),
                name="exam_attempt_score_range",
            ),
        ]


class Answer(models.Model):
    attempt = models.ForeignKey(Attempt, on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey(Question, on_delete=models.PROTECT)
    selected_ids = models.JSONField(default=list)
    saved_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["attempt", "question"], name="exam_answer_unique")
        ]
