from django import forms

from modules.exams.models import Exam
from modules.webinars.models import WebinarSession


class ReportFilterForm(forms.Form):
    q = forms.CharField(label="نام یا شماره", required=False, max_length=150)
    enrollment = forms.ChoiceField(
        label="ثبت‌نام",
        choices=[("all", "همه"), ("active", "فعال"), ("revoked", "لغوشده")],
        required=False,
    )
    session = forms.ModelChoiceField(
        label="جلسه",
        queryset=WebinarSession.objects.none(),
        required=False,
        empty_label="همه جلسات",
    )
    exam = forms.ModelChoiceField(
        label="آزمون", queryset=Exam.objects.none(), required=False, empty_label="همه آزمون‌ها"
    )

    def __init__(self, *args, course, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["session"].queryset = WebinarSession.objects.filter(webinar__course=course)
        self.fields["exam"].queryset = Exam.objects.filter(course=course).exclude(status="draft")
        self.fields["exam"].label_from_instance = lambda exam: exam.title
        self.fields["session"].label_from_instance = lambda session: (
            f"{session.created_at:%Y-%m-%d %H:%M} UTC — {session.get_state_display()}"
        )
