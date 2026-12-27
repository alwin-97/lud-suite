from django import forms
from django.utils import timezone

from core.forms.base import StyledModelForm
from core.models import Cohort, CohortActivity, Term, UserActivityReport


class UserActivityReportForm(StyledModelForm):
    """Form for preparing and submitting an activity report for a participant."""

    field_wrapper_classes = {
        "summary": "form-field--full",
        "reflections": "form-field--full",
        "challenges": "form-field--full",
        "next_steps": "form-field--full",
        "attachment": "form-field--full",
    }

    class Meta:
        model = UserActivityReport
        fields = (
            "cohort",
            "term",
            "activity",
            "title",
            "report_date",
            "hours_spent",
            "progress_status",
            "status",
            "summary",
            "reflections",
            "challenges",
            "next_steps",
            "attachment",
        )
        widgets = {
            "report_date": forms.DateInput(attrs={"type": "date"}),
            "summary": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": "What was achieved or worked on? List deliverables produced, tasks finished, and measurable outcomes.",
                }
            ),
            "reflections": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "What did you learn? Insights gained from mentors, peers, or personal reflections.",
                }
            ),
            "challenges": forms.Textarea(
                attrs={
                    "rows": 2,
                    "placeholder": "What obstacles or bottlenecks were faced and how were they addressed?",
                }
            ),
            "next_steps": forms.Textarea(
                attrs={
                    "rows": 2,
                    "placeholder": "Upcoming commitments, action items, or goals for the next period.",
                }
            ),
        }

    def __init__(self, *args, target_user=None, allowed_ids=None, is_reviewer=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.target_user = target_user

        cohorts = Cohort.objects.filter(pk__in=allowed_ids or ())
        self.fields["cohort"].queryset = cohorts
        if not self.initial.get("cohort") and cohorts.count() == 1:
            self.initial["cohort"] = cohorts.first().pk

        selected = self.data.get("cohort") if self.is_bound else self.initial.get("cohort")
        if selected:
            cohorts = cohorts.filter(pk=selected) if str(selected).isdecimal() else cohorts.none()
        self.fields["term"].queryset = Term.objects.filter(
            cohort__in=cohorts, is_active=True
        ).order_by("cohort", "sequence")
        self.fields["activity"].queryset = CohortActivity.objects.filter(
            cohort__in=cohorts
        ).order_by("cohort", "term__sequence", "sequence")

        # By default non-reviewers only see draft / submitted
        if not is_reviewer:
            self.fields["status"].choices = [
                (UserActivityReport.Status.SUBMITTED, "Submit Report for Review"),
                (UserActivityReport.Status.DRAFT, "Save as Draft"),
            ]

    def clean(self):
        data = super().clean()
        activity, term = data.get("activity"), data.get("term")
        if activity and term and activity.term_id != term.pk:
            self.add_error("activity", "Select an activity from the selected term.")
        return data

    def save(self, commit=True):
        if self.target_user and not self.instance.user_id:
            self.instance.user = self.target_user
        return super().save(commit=commit)


class UserActivityReportReviewForm(StyledModelForm):
    """Form for leaders/mentors/admins to evaluate, provide feedback, and approve activity reports."""

    field_wrapper_classes = {
        "feedback": "form-field--full",
    }

    class Meta:
        model = UserActivityReport
        fields = ("status", "feedback")
        widgets = {
            "feedback": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": "Provide qualitative feedback, evaluation notes, guidance, or commendations for this participant.",
                }
            ),
        }

    def __init__(self, *args, reviewer=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.reviewer = reviewer
        self.fields["status"].choices = [
            (UserActivityReport.Status.APPROVED, "Approve Report"),
            (UserActivityReport.Status.REVIEWED, "Mark as Reviewed (Needs Revisions)"),
            (UserActivityReport.Status.DRAFT, "Return to Draft"),
        ]

    def save(self, commit=True):
        if self.reviewer:
            self.instance.reviewed_by = self.reviewer
        return super().save(commit=commit)
