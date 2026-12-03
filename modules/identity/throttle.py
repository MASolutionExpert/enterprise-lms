import hashlib
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import LoginWindow


@transaction.atomic
def allow_attempt(value, limit):
    key = hashlib.sha256(value.encode()).hexdigest()
    now = timezone.now()
    LoginWindow.objects.get_or_create(key=key, defaults={"started_at": now})
    row = LoginWindow.objects.select_for_update().get(pk=key)
    if row.started_at <= now - timedelta(minutes=15):
        row.started_at = now
        row.attempts = 0
    if row.attempts >= limit:
        return False
    row.attempts += 1
    row.save(update_fields=["started_at", "attempts"])
    return True


def allow_login(request, phone):
    ip = request.META.get("REMOTE_ADDR", "unknown")
    ip_allowed = allow_attempt(f"ip:{ip}", 50)
    phone_allowed = allow_attempt(f"phone:{phone}", 10)
    return ip_allowed and phone_allowed
