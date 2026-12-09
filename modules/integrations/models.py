from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.db import models


def validate_public_https(value):
    if not value:
        return
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValidationError("نشانی HTTPS بدون نام کاربری، رمز یا query لازم است")
    if parsed.hostname.lower() == "localhost" or "." not in parsed.hostname:
        raise ValidationError("نام دامنه عمومی لازم است")
    import ipaddress

    try:
        address = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        return
    if not address.is_global:
        raise ValidationError("آدرس شبکه داخلی پذیرفته نیست")


class SMSProvider(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    provider = models.CharField(max_length=30, default="kavenegar", editable=False)
    api_key_ciphertext = models.TextField(blank=True, editable=False)
    template = models.SlugField(max_length=100, blank=True)
    enabled = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return "SMS provider configuration"


class WebinarConfig(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    server_url = models.URLField(max_length=500, blank=True, validators=[validate_public_https])
    client_url = models.URLField(max_length=500, blank=True, validators=[validate_public_https])
    api_key_ciphertext = models.TextField(blank=True, editable=False)
    api_secret_ciphertext = models.TextField(blank=True, editable=False)
    enabled = models.BooleanField(default=False)
    last_tested_at = models.DateTimeField(null=True, blank=True, editable=False)
    last_test_ok = models.BooleanField(null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return "PlugNMeet configuration"
