from django import forms
from django.db.models import Q

from modules.access.models import Capability, Role
from modules.access.services import actor_capabilities
from modules.identity.phones import DIGITS, normalize_phone
from modules.organizations.models import Organization


class PhoneForm(forms.Form):
    phone = forms.CharField(
        label="شماره همراه",
        max_length=40,
        widget=forms.TextInput(
            attrs={
                "inputmode": "tel",
                "autocomplete": "tel",
                "placeholder": "۰۹۱۲ ۱۲۳ ۴۵۶۷",
                "dir": "ltr",
            }
        ),
    )

    def clean_phone(self):
        return normalize_phone(self.cleaned_data["phone"])


class ManagementLoginForm(PhoneForm):
    password = forms.CharField(
        label="رمز عبور",
        max_length=1024,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )


class OTPForm(forms.Form):
    code = forms.CharField(
        label="کد تأیید شش‌رقمی",
        min_length=6,
        max_length=6,
        widget=forms.TextInput(
            attrs={
                "inputmode": "numeric",
                "autocomplete": "one-time-code",
                "dir": "ltr",
                "placeholder": "— — — — — —",
            }
        ),
    )

    def clean_code(self):
        code = self.cleaned_data["code"].translate(DIGITS)
        if not code.isascii() or not code.isdigit():
            raise forms.ValidationError("کد شش‌رقمی معتبر وارد کنید")
        return code


def available_roles(actor, organization):
    codes = actor_capabilities(actor, organization)
    candidates = Role.objects.filter(is_active=True).filter(
        Q(organization=organization) | Q(organization__isnull=True)
    )
    ids = [
        r.pk
        for r in candidates.prefetch_related("capabilities")
        if set(r.capabilities.values_list("code", flat=True)) <= codes
        and ("roles.manage" in codes or not r.capabilities.exists())
    ]
    return candidates.filter(pk__in=ids)


class MemberForm(PhoneForm):
    first_name = forms.CharField(label="نام", max_length=150, required=False)
    last_name = forms.CharField(label="نام خانوادگی", max_length=150, required=False)
    role = forms.ModelChoiceField(label="نقش", queryset=Role.objects.none())
    password = forms.CharField(
        label="رمز عضو مدیریتی جدید",
        required=False,
        max_length=1024,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="برای فراگیر رمز ثبت نمی‌شود؛ مشخصات حساب موجود تغییر نمی‌کند.",
    )

    def __init__(self, *args, actor, organization, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["role"].queryset = available_roles(actor, organization)


class RoleForm(forms.Form):
    name = forms.CharField(label="نام نقش", max_length=100)
    capabilities = forms.ModelMultipleChoiceField(
        label="مجوزها",
        queryset=Capability.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, actor, organization, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["capabilities"].queryset = Capability.objects.filter(
            code__in=actor_capabilities(actor, organization)
        )


class OrganizationForm(forms.ModelForm):
    class Meta:
        model = Organization
        fields = ("name", "slug")
        labels = {"name": "نام سازمان", "slug": "شناسه انگلیسی یکتا"}
