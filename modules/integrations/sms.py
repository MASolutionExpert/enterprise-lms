import re

import requests
from django.core.exceptions import ValidationError

from .crypto import decrypt_secret
from .models import SMSProvider


class SMSUnavailable(Exception):
    pass


def configured_provider():
    config = SMSProvider.objects.filter(pk=1, enabled=True).first()
    if not config or not config.template or not config.api_key_ciphertext:
        raise SMSUnavailable("SMS provider is not configured")
    try:
        key = decrypt_secret(config.api_key_ciphertext)
    except ValidationError:
        raise SMSUnavailable("SMS encryption key is unavailable") from None
    if not re.fullmatch(r"[A-Za-z0-9]{10,200}", key):
        raise SMSUnavailable("SMS provider credential is invalid")
    return config, key


def send_code(phone, code, provider=None):
    config, key = provider or configured_provider()
    url = f"https://api.kavenegar.com/v1/{key}/verify/lookup.json"
    try:
        with requests.Session() as session:
            session.trust_env = False
            response = session.post(
                url,
                data={"receptor": phone, "token": code, "template": config.template, "type": "sms"},
                timeout=(5, 10),
                allow_redirects=False,
            )
            response.raise_for_status()
            if response.status_code != 200:
                raise ValueError
            body = response.json()
        entries = body.get("entries")
        if (
            body.get("return", {}).get("status") != 200
            or not isinstance(entries, list)
            or not entries
        ):
            raise ValueError
        entry = entries[0]
        if entry.get("status") not in (1, 2, 4, 5, 10) or not entry.get("messageid"):
            raise ValueError
        return str(entry.get("messageid", ""))[:100]
    except (requests.RequestException, ValueError, TypeError, AttributeError, KeyError):
        raise SMSUnavailable("SMS provider rejected or could not receive the request") from None
