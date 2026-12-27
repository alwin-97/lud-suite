from django import forms

from core.forms.base import StyledModelForm
from core.forms.tracker import MeasureForm
from core.models import DefaultMeasure, DefaultTerm


class DefaultTermForm(StyledModelForm):
    field_wrapper_classes = {"description": "form-field--full", "topics": "form-field--full"}

    class Meta:
        model = DefaultTerm
        fields = ("name", "sequence", "description", "topics", "is_active")
        widgets = {
            "description": forms.Textarea(attrs={"rows": 2}),
            "topics": forms.Textarea(attrs={"rows": 5, "placeholder": "Finding my strengths\nWorking as a team"}),
        }

    def clean_name(self):
        name = self.cleaned_data["name"]
        if DefaultTerm.objects.exclude(pk=self.instance.pk).filter(name__iexact=name).exists():
            raise forms.ValidationError("A default term already has this name.")
        return name

    def clean_topics(self):
        topics = [line.strip() for line in self.cleaned_data["topics"].splitlines() if line.strip()]
        if any(len(title) > 200 for title in topics):
            raise forms.ValidationError("Each topic must fit within 200 characters.")
        if len({title.casefold() for title in topics}) != len(topics):
            raise forms.ValidationError("Enter each topic only once per term.")
        if len(topics) > 32767:
            raise forms.ValidationError("A term can have up to 32,767 planned activities.")
        return "\n".join(topics)


class DefaultMeasureForm(MeasureForm):
    field_wrapper_classes = {"guidance": "form-field--full"}

    class Meta(MeasureForm.Meta):
        model = DefaultMeasure
        labels = {"is_active": "Include in new cohorts", "guidance": "Observation guidance"}
