from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.core.exceptions import ValidationError


def keyring():
    try:
        if not settings.LMS_ENCRYPTION_KEYS:
            raise ValueError
        return MultiFernet([Fernet(key.encode()) for key in settings.LMS_ENCRYPTION_KEYS])
    except (ValueError, TypeError) as exc:
        raise ValidationError("کلید رمزنگاری معتبر در محیط سرور تنظیم نشده است") from exc


def encrypt_secret(value):
    return keyring().encrypt(value.encode()).decode() if value else ""


def decrypt_secret(value):
    if not value:
        return ""
    try:
        return keyring().decrypt(value.encode()).decode()
    except (InvalidToken, UnicodeDecodeError) as exc:
        raise ValidationError("کلید رمزنگاری با داده ذخیره‌شده سازگار نیست") from exc
