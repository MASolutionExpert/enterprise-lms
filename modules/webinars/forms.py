from django import forms

from .models import Webinar


class WebinarForm(forms.ModelForm):
    class Meta:
        model = Webinar
        fields = ("enabled", "capacity", "duration_minutes", "allow_webcams")
