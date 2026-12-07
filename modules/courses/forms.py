from django import forms
from django.core.exceptions import ValidationError

from .importing import MAX_UPLOAD, parse_phones
from .models import Course


class CourseForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = ["title", "description", "starts_at", "ends_at", "status"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "starts_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
            ),
            "ends_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
            ),
        }

    def clean(self):
        values = super().clean()
        if (
            values.get("starts_at")
            and values.get("ends_at")
            and values["ends_at"] <= values["starts_at"]
        ):
            raise ValidationError("زمان پایان باید پس از شروع باشد")
        return values


class EnrollmentForm(forms.Form):
    single = forms.CharField(label="شماره تکی", required=False, max_length=40)
    multiple = forms.CharField(
        label="فهرست شماره‌ها",
        required=False,
        max_length=200000,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text="با کاما، ویرگول فارسی یا خط جدید جدا کنید",
    )
    uploaded = forms.FileField(
        label="Excel تک‌ستونی (.xlsx)",
        required=False,
        help_text="تا ۲ مگابایت و ۵۰۰۰ شماره؛ ترجیحاً سلول‌ها Text باشند",
    )

    def clean_uploaded(self):
        uploaded = self.cleaned_data.get("uploaded")
        if uploaded and uploaded.size > MAX_UPLOAD:
            raise ValidationError("فایل بیش از حد بزرگ است")
        return uploaded

    def clean(self):
        values = super().clean()
        if not self.errors:
            values["result"] = parse_phones(
                values.get("single", ""), values.get("multiple", ""), values.get("uploaded")
            )
        return values
