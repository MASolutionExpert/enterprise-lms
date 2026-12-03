import uuid

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from modules.audit.service import record
from modules.integrations.crypto import decrypt_secret
from modules.integrations.sms import SMSUnavailable, send_code

from .models import SMSDevice
from .otp import eligible_learner


def deliver_sms(device_id, challenge):
    if device_id is None:
        return None
    challenge_id = uuid.UUID(str(challenge))
    with transaction.atomic():
        device = (
            SMSDevice.objects.select_for_update()
            .filter(pk=device_id, challenge_id=challenge_id, delivery="pending")
            .first()
        )
        if not device:
            return None
        if (
            not device.expires_at
            or timezone.now() >= device.expires_at
            or not eligible_learner(device.user)
        ):
            device.delivery = "failed"
            device.delivery_ciphertext = ""
            device.token_hash = ""
            device.save()
            return None
        try:
            code = decrypt_secret(device.delivery_ciphertext)
        except ValidationError:
            device.delivery = "failed"
            device.delivery_ciphertext = ""
            device.token_hash = ""
            device.save()
            record(None, "otp_delivery_failed", device)
            return None
        phone = device.user.phone
        device.delivery = "sending"
        device.delivery_ciphertext = ""
        device.save()
    try:
        send_code(phone, code)
        outcome = "sent"
    except SMSUnavailable:
        outcome = "failed"
    with transaction.atomic():
        device = (
            SMSDevice.objects.select_for_update()
            .filter(pk=device_id, challenge_id=challenge_id, delivery="sending")
            .first()
        )
        if device:
            device.delivery = outcome
            if outcome == "failed":
                device.token_hash = ""
            device.save()
            record(None, "otp_sent" if outcome == "sent" else "otp_delivery_failed", device)
    return None
