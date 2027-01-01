import json
from collections import defaultdict
from pathlib import Path

from django import forms
from django.utils.crypto import salted_hmac
from django.utils.html import format_html, format_html_join

from core.forms.base import StyledModelForm
from core.forms.renderers import ProjectFormRenderer
from core.models import EvaluationMeasure, MenteeEvaluation, MenteeObservation, Term

SCALE = ("Strongly disagree", "Disagree", "Neutral", "Agree", "Strongly agree")
TEMPLATES = json.loads((Path(__file__).parents[1] / "data/dreams.json").read_text(encoding="utf-8"))


class MeasureForm(StyledModelForm):
    class Meta:
        model = EvaluationMeasure
        exclude = ("term",)
        widgets = {key: forms.Textarea(attrs={"rows": 3}) for key in (
            "guidance", "rating_1", "rating_2", "rating_3", "rating_4", "rating_5",
        )}

    def clean_name(self):
        name = self.cleaned_data["name"]
        if self.instance.term.measures.exclude(pk=self.instance.pk).filter(name__iexact=name).exists():
            raise forms.ValidationError("This term already has a measure with that name.")
        return name


class ImportForm(forms.Form):
    default_renderer = ProjectFormRenderer
    source = forms.ChoiceField(label="Copy all measures from", widget=forms.Select(attrs={"class": "form-control"}))

    def __init__(self, *args, cohort, sources, term=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.term = term
        self.cohort = cohort
        self.sources = defaultdict(list)
        options = {}
        for t in sources:
            key = str(t.pk if term else t.cohort_id)
            self.sources[key].append(t)
            label = f"{t.cohort.chapter} · {t.cohort.name}"
            options[key] = f"{label} · {t.name}" if term else label
        templates = [(f"year-{y}", f"DREAMS · Year {y}") for y in TEMPLATES] if term else [
            ("dreams", "DREAMS · All three years")
        ]
        self.fields["source"].choices = [
            ("", "Select source"), ("Templates", templates),
            ("Cohort terms" if term else "Cohorts", list(options.items())),
        ]

    def clean_source(self):
        source = self.cleaned_data["source"]
        if source == "dreams":
            sets = [(int(year), f"Year {year}", rows) for year, rows in TEMPLATES.items()]
        elif source.startswith("year-"):
            sets = [(self.term.sequence, self.term.name, TEMPLATES[source[5:]])]
        else:
            fields = [f.name for f in EvaluationMeasure._meta.fields if f.name not in ("id", "term")]
            sets = [(t.sequence, t.name, list(t.measures.values(*fields))) for t in self.sources[source]]
        destinations = defaultdict(list)
        names = set()
        for t in self.cohort.terms.select_for_update():
            destinations[t.sequence].append(t)
            names.add(t.name.casefold())
        self.plan = []
        used = set()
        for number, name, rows in sets:
            if not self.term and (number in used or len(destinations[number]) > 1):
                raise forms.ValidationError(f"Term sequence {number} is ambiguous. Import one term at a time.")
            used.add(number)
            target = self.term or next(iter(destinations[number]), None)
            if not target:
                if name.casefold() in names:
                    raise forms.ValidationError(f"{name} already exists at a different sequence.")
                target = Term(cohort=self.cohort, name=name, sequence=number)
                names.add(name.casefold())
            existing = {m.name.casefold() for m in target.measures.all()} if target.pk else set()
            if not rows or any(row["name"].casefold() in existing for row in rows):
                raise forms.ValidationError(
                    f"{target.name} has a matching measure or the source is empty. No measures were copied."
                )
            self.plan.append((target, rows))
        return source

    def save(self):
        copies = []
        for term, rows in self.plan:
            if not term.pk:
                term.save()
            copies.extend(EvaluationMeasure(term=term, **row) for row in rows)
        EvaluationMeasure.objects.bulk_create(copies)
        return len(copies)


class RatingScale(forms.RadioSelect):
    is_rating_scale = True
    template_name = "components/forms/rating_scale.html"

    def __init__(self, criteria):
        super().__init__()
        self.criteria = criteria

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["criteria"] = json.dumps(self.criteria)
        return context


def mentee_label(user):
    return " · ".join(filter(None, [
        str(user), user.email if str(user) != user.email else "", user.grade, user.school,
    ]))


class ObservationForm(StyledModelForm):
    field_wrapper_classes = {"note": "form-field--full"}

    class Meta:
        model = MenteeObservation
        fields = ("mentee", "term", "date", "note")
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}),
            "note": forms.Textarea(attrs={"rows": 5, "placeholder": "What did you notice?"}),
        }

    def __init__(self, *args, author, author_role, mentees, terms, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.author = author
        self.instance.author_role = author_role
        self.fields["mentee"].queryset = mentees
        self.fields["mentee"].label_from_instance = mentee_label
        self.fields["term"].queryset = terms
        self.fields["term"].label_from_instance = lambda term: term.name


class EvaluationForm(StyledModelForm):
    rubric = forms.CharField(widget=forms.HiddenInput)
    field_wrapper_classes = {"remarks": "form-field--full", "action_plan": "form-field--full"}

    class Meta:
        model = MenteeEvaluation
        fields = ("mentee", "date", "session_type", "activity", "topic", "beginning_mood",
                  "ending_mood", "remarks", "action_plan")
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}),
            "remarks": forms.Textarea(attrs={"rows": 3}),
            "action_plan": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, term, mentor, mentees, measures, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.mentor = mentor
        self.instance.term = term
        self.measures = measures
        self.fields["mentee"].queryset = mentees
        self.fields["mentee"].label_from_instance = mentee_label
        self.fields["activity"].queryset = term.activities.all()
        self.fields["activity"].empty_label = "No linked activity"
        self.fields["topic"].required = False
        self.fields["topic"].help_text = "Leave blank to use the linked activity title."
        self.initial["rubric"] = salted_hmac("tracker", repr([(m.pk, m.name, m.guidance, m.criteria) for m in measures])).hexdigest()
        self.field_wrapper_classes = self.field_wrapper_classes.copy()
        for measure in measures:
            key = f"score_{measure.pk}"
            guidance = format_html_join("", "<li>{}</li>", ((v,) for v in measure.guidance.splitlines() if v.strip()))
            criteria = format_html_join("", "<li>{}</li>", ((v,) for v in measure.criteria))
            self.fields[key] = forms.TypedChoiceField(
                label=measure.name, coerce=int,
                choices=[(n, label) for n, label in enumerate(SCALE, 1)],
                widget=RatingScale(criteria=measure.criteria),
                help_text=format_html(
                    '<span class="rating-hint" aria-live="polite"></span>'
                    '<ul class="rating-observations">{}</ul><details><summary>Rating guide</summary><ol>{}</ol></details>',
                    guidance, criteria,
                ),
            )
            note = f"observation_{measure.pk}"
            self.fields[note] = forms.CharField(
                required=False, label=f"Observation · {measure.name} (optional)", max_length=1000,
                widget=forms.Textarea(attrs={"rows": 2, "class": "form-control",
                                             "placeholder": "What did you notice during the session?"}),
            )
            self.field_wrapper_classes[key] = "form-field--full score-field"
            self.field_wrapper_classes[note] = "form-field--full observation-field"
        self.order_fields([key for key in self.fields if key not in ("remarks", "action_plan")])

    def clean(self):
        data = super().clean()
        if not data.get("topic") and data.get("activity"):
            data["topic"] = data["activity"].title
        if not data.get("topic"):
            self.add_error("topic", "Enter a topic or select an activity.")
        if data.get("rubric") != self.initial["rubric"]:
            raise forms.ValidationError("The measures changed. Reopen the tracker before saving.")
        return data

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.grade, obj.school = obj.mentee.grade, obj.mentee.school
        obj.ratings = [
            {"name": m.name, "guidance": m.guidance, "criteria": m.criteria,
             "score": self.cleaned_data[f"score_{m.pk}"],
             "observation": self.cleaned_data[f"observation_{m.pk}"],
             "description": m.criteria[self.cleaned_data[f"score_{m.pk}"] - 1]}
            for m in self.measures
        ]
        if commit:
            obj.save()
        return obj
