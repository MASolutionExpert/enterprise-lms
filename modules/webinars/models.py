import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q


class Webinar(models.Model):
    course = models.OneToOneField(
        "courses.Course", on_delete=models.PROTECT, related_name="webinar"
    )
    enabled = models.BooleanField("وبینار این دوره فعال باشد", default=False)
    capacity = models.PositiveIntegerField(
        "ظرفیت کلاس", default=100, validators=[MinValueValidator(1), MaxValueValidator(1000)]
    )
    duration_minutes = models.PositiveIntegerField(
        "مدت جلسه (دقیقه)", default=120, validators=[MinValueValidator(1), MaxValueValidator(1440)]
    )
    allow_webcams = models.BooleanField("دوربین فراگیران فعال باشد", default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(capacity__gte=1, capacity__lte=1000), name="webinar_valid_capacity"
            ),
            models.CheckConstraint(
                condition=Q(duration_minutes__gte=1, duration_minutes__lte=1440),
                name="webinar_valid_duration",
            ),
        ]


class WebinarSession(models.Model):
    class State(models.TextChoices):
        UNCERTAIN = "uncertain", "نیازمند بررسی وضعیت"
        ACTIVE = "active", "اتاق آماده ورود"
        ENDED = "ended", "پایان‌یافته"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    webinar = models.ForeignKey(Webinar, on_delete=models.PROTECT, related_name="sessions")
    room_id = models.CharField(max_length=100, unique=True)
    external_sid = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=12, choices=State.choices, default=State.UNCERTAIN)
    server_url = models.URLField(max_length=500)
    client_url = models.URLField(max_length=500)
    api_key_ciphertext = models.TextField(editable=False)
    api_secret_ciphertext = models.TextField(editable=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["webinar"], condition=~Q(state="ended"), name="webinar_one_open_session"
            ),
            models.CheckConstraint(
                condition=Q(state__in=["active", "uncertain", "ended"]),
                name="webinar_session_valid_state",
            ),
        ]


class WebinarParticipant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        WebinarSession, on_delete=models.PROTECT, related_name="participants"
    )
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    is_moderator = models.BooleanField(default=False)
    requested_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["session", "user"], name="webinar_unique_participant")
        ]

    @property
    def external_identity(self):
        return "lms-" + self.pk.hex


class WebinarEvent(models.Model):
    provider_id = models.CharField(max_length=100, unique=True)
    session = models.ForeignKey(WebinarSession, on_delete=models.PROTECT, related_name="events")
    kind = models.CharField(max_length=40)
    occurred_at = models.DateTimeField(db_index=True)
    participant = models.ForeignKey(WebinarParticipant, null=True, on_delete=models.PROTECT)
    participant_sid = models.CharField(max_length=100, blank=True)
    payload_digest = models.CharField(max_length=64)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["session", "occurred_at"], name="webinar_event_report_idx")]
