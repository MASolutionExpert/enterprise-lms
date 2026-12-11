from django import forms
from django.forms import formset_factory

from modules.identity.phones import normalize_phone

from .models import Exam, Question


class ExamForm(forms.ModelForm):
    class Meta:
        model = Exam
        fields = (
            "title",
            "instructions",
            "duration_minutes",
            "pass_percent",
            "opens_at",
            "closes_at",
        )
        widgets = {
            "instructions": forms.Textarea(attrs={"rows": 3}),
            "opens_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
            ),
            "closes_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
            ),
        }


class QuestionForm(forms.ModelForm):
    class Meta:
        model = Question
        fields = ("position", "text", "kind", "points")
        widgets = {"text": forms.Textarea(attrs={"rows": 3})}


class ChoiceForm(forms.Form):
    text = forms.CharField(label="متن گزینه", max_length=1000)
    is_correct = forms.BooleanField(label="پاسخ درست", required=False)


ChoiceFormSet = formset_factory(
    ChoiceForm,
    extra=6,
    min_num=2,
    max_num=8,
    validate_min=True,
    validate_max=True,
    absolute_max=8,
    can_delete=True,
)


class StartForm(forms.Form):
    phone = forms.CharField(
        label="شماره تأییدشده",
        max_length=40,
        widget=forms.TextInput(attrs={"dir": "ltr", "readonly": True}),
    )
    display_name = forms.CharField(label="نام و نام خانوادگی", max_length=150)

    def clean_phone(self):
        return normalize_phone(self.cleaned_data["phone"])


def answer_form_class(exam):
    fields = {"revision": forms.IntegerField(min_value=0, widget=forms.HiddenInput)}
    for question in exam.questions.prefetch_related("choices"):
        choices = [(str(c.pk), c.text) for c in question.choices.all()]
        label = f"{question.position}. {question.text} ({question.points} امتیاز)"
        if question.kind == Question.Kind.SINGLE:
            fields["q_" + question.pk.hex] = forms.ChoiceField(
                label=label, choices=choices, required=False, widget=forms.RadioSelect
            )
        else:
            fields["q_" + question.pk.hex] = forms.MultipleChoiceField(
                label=label, choices=choices, required=False, widget=forms.CheckboxSelectMultiple
            )
    return type("ExamAnswerForm", (forms.Form,), fields)


def form_answers(cleaned_data):
    import uuid

    return {
        str(uuid.UUID(key[2:])): value if isinstance(value, list) else ([value] if value else [])
        for key, value in cleaned_data.items()
        if key.startswith("q_")
    }
