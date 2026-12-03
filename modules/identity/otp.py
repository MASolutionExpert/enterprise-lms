import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django_otp.util import random_number_token
from django_q.tasks import async_task

from modules.audit.service import record
from modules.integrations.crypto import encrypt_secret
from modules.integrations.sms import configured_provider

from .models import SMSDevice, User
from .throttle import allow_attempt


class OTPRateLimited(Exception):
    pass


def eligible_learner(user):
    if not user or not user.is_active or user.is_staff or user.is_superuser:
        return False
    return user.grants.filter(
        is_active=True,
        organization__is_active=True,
        role__is_active=True,
        role__name="learner",
        role__organization__isnull=True,
        role__capabilities__isnull=True,
    ).exists()


def request_code(request, phone):
    configured_provider()
    ip = request.META.get("REMOTE_ADDR", "unknown")
    if not allow_attempt(f"otp-send-ip:{ip}", 20):
        raise OTPRateLimited
    if not allow_attempt(f"otp-send-phone:{phone}", 3):
        raise OTPRateLimited
    if not allow_attempt("otp-send-global", 500):
        raise OTPRateLimited
    challenge = uuid.uuid4()
    code = random_number_token(6)
    token_hash = make_password(salted_hmac("learner-sms-otp", code).hexdigest())
    delivery_ciphertext = encrypt_secret(code)
    with transaction.atomic():
        user = User.objects.select_for_update().filter(phone=phone).first()
        if not eligible_learner(user):
            async_task("modules.identity.delivery.deliver_sms", None, str(challenge))
            return str(challenge)
        device, _ = SMSDevice.objects.get_or_create(user=user, name="learner-sms")
        device = SMSDevice.objects.select_for_update().get(pk=device.pk)
        if not device.generate_is_allowed()[0]:
            if request.session.get("otp_challenge") == str(device.challenge_id):
                return str(device.challenge_id)
            return str(challenge)
        device.challenge_id = challenge
        device.token_hash = token_hash
        device.delivery_ciphertext = delivery_ciphertext
        device.expires_at = timezone.now() + timedelta(seconds=settings.OTP_TTL_SECONDS)
        device.consumed_at = None
        device.delivery = "pending"
        device.cooldown_set(commit=False)
        device.throttle_reset(commit=False)
        device.save()
        async_task("modules.identity.delivery.deliver_sms", device.pk, str(challenge))
    return str(challenge)


@transaction.atomic
def verify_code(request, challenge, code):
    if not allow_attempt(f"otp-verify-ip:{request.META.get('REMOTE_ADDR', 'unknown')}", 50):
        raise OTPRateLimited
    if not isinstance(code, str) or len(code) != 6 or not code.isascii() or not code.isdigit():
        return None
    try:
        challenge_id = uuid.UUID(str(challenge))
    except (ValueError, TypeError, AttributeError):
        return None
    device = SMSDevice.objects.select_for_update().filter(challenge_id=challenge_id).first()
    if not device or not eligible_learner(device.user) or not device.verify_token(code):
        return None
    record(device.user, "otp_verified", device)
    return device
