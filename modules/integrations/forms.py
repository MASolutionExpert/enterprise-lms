import re

from django import forms
from django.core.exceptions import ValidationError

from .crypto import decrypt_secret, encrypt_secret
from .models import SMSProvider, WebinarConfig


class SMSConfigForm(forms.ModelForm):
    api_key = forms.CharField(
        label="کلید API کاوه‌نگار",
        required=False,
        max_length=200,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    class Meta:
        model = SMSProvider
        fields = ("template", "enabled")
        labels = {"template": "نام الگوی تأیید", "enabled": "ارسال واقعی OTP فعال باشد"}

    def clean(self):
        data = super().clean()
        key = data.get("api_key")
        if key and not re.fullmatch(r"[A-Za-z0-9]{10,200}", key):
            self.add_error("api_key", "فرمت کلید معتبر نیست")
        elif key:
            self.instance.api_key_ciphertext = encrypt_secret(key)
        if data.get("enabled"):
            if not data.get("template") or not self.instance.api_key_ciphertext:
                raise ValidationError("برای فعال‌سازی، کلید و نام الگو لازم است")
            decrypt_secret(self.instance.api_key_ciphertext)
        return data


class WebinarConfigForm(forms.ModelForm):
    api_key = forms.CharField(
        label="API Key",
        required=False,
        max_length=500,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    api_secret = forms.CharField(
        label="API Secret",
        required=False,
        max_length=500,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    class Meta:
        model = WebinarConfig
        fields = ("server_url", "client_url")
        labels = {"server_url": "نشانی HTTPS سرور PlugNMeet", "client_url": "نشانی HTTPS کلاینت"}

    def clean(self):
        data = super().clean()
        for field in ("api_key", "api_secret"):
            if data.get(field):
                setattr(self.instance, f"{field}_ciphertext", encrypt_secret(data[field]))
        return data
