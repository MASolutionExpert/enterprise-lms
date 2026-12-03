from django.conf import settings
from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.hashers import check_password
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django_otp.models import CooldownMixin, Device, ThrottlingMixin

from .phones import normalize_phone


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, phone, password=None, **extra_fields):
        user = self.model(phone=normalize_phone(phone), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, phone, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if not extra_fields["is_staff"] or not extra_fields["is_superuser"] or not password:
            raise ValueError("Superadmin requires staff, superuser and a password")
        return self.create_user(phone, password, **extra_fields)


class User(AbstractUser):
    username = None
    phone = models.CharField(max_length=16, unique=True)
    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = []
    objects = UserManager()

    def clean(self):
        super().clean()
        self.phone = normalize_phone(self.phone)

    def save(self, *args, **kwargs):
        self.phone = normalize_phone(self.phone)
        if self.is_superuser and not self.is_staff:
            raise ValidationError("Superadmin must be staff")
        super().save(*args, **kwargs)

    def __str__(self):
        return self.phone


class LoginWindow(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    started_at = models.DateTimeField()
    attempts = models.PositiveIntegerField(default=0)


class SMSDevice(CooldownMixin, ThrottlingMixin, Device):
    challenge_id = models.UUIDField(null=True, blank=True, unique=True)
    token_hash = models.CharField(max_length=256, blank=True)
    delivery_ciphertext = models.TextField(blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    consumed_at = models.DateTimeField(null=True, blank=True)
    delivery = models.CharField(
        max_length=10,
        default="none",
        choices=[
            ("none", "None"),
            ("pending", "Pending"),
            ("sending", "Sending"),
            ("sent", "Sent"),
            ("failed", "Failed"),
        ],
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "name"], name="sms_device_user_name")
        ]

    def get_cooldown_duration(self):
        return settings.OTP_SEND_COOLDOWN_SECONDS

    def get_throttle_factor(self):
        return settings.OTP_THROTTLE_FACTOR

    def verify_token(self, token):
        allowed, _ = self.verify_is_allowed()
        if not allowed or self.throttling_failure_count >= settings.OTP_MAX_ATTEMPTS:
            return False
        if (
            self.delivery != "sent"
            or self.consumed_at
            or not self.expires_at
            or timezone.now() >= self.expires_at
            or not self.token_hash
        ):
            return False
        digest = salted_hmac("learner-sms-otp", token).hexdigest()
        if not check_password(digest, self.token_hash):
            self.throttle_increment()
            return False
        self.consumed_at = timezone.now()
        self.token_hash = ""
        self.throttle_reset(commit=False)
        self.save()
        return True
