from datetime import timedelta

from django.utils import timezone

from .models import LoginWindow, SMSDevice


def clear_expired_security_state():
    now = timezone.now()
    SMSDevice.objects.filter(expires_at__lte=now).exclude(
        token_hash="", delivery_ciphertext=""
    ).update(token_hash="", delivery_ciphertext="", delivery="failed")
    LoginWindow.objects.filter(started_at__lt=now - timedelta(days=1)).delete()
    return None
