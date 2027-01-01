from decimal import Decimal

from django.contrib import messages
from django.db import transaction
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.generic import CreateView, DeleteView, DetailView, UpdateView

from core.forms import UserActivityReportForm, UserActivityReportReviewForm
from core.models import (
    ChangeHistory,
    CohortActivity,
    CustomUser,
    UserActivityReport,
    log_change,
)
from core.permissions import (
    audience_filter, can_manage_user_activity_report, report_memberships, reports_for_memberships,
)
from core.views.mixins import DrawerFormMixin


class UserActivityReportDetailView(DetailView):
    """Reports for a participant’s currently active cohort roles."""

    model = CustomUser
    pk_url_kwarg = "user_id"
    template_name = "core/admin/users/activity_report.html"
    context_object_name = "target_user"

    def dispatch(self, request, *args, **kwargs):
        self.target_user = get_object_or_404(CustomUser.objects.dreams_users(), pk=kwargs["user_id"])
        self.memberships = list(report_memberships(request.user, self.target_user).select_related(
            "cohort__chapter__location"
        ))
        if not self.memberships and not getattr(request.user, "is_dreams_admin", False):
            raise PermissionDenied("You do not have permission to view activity reports for this user.")
        return super().dispatch(request, *args, **kwargs)

    def get_object(self):
        return self.target_user

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.target_user

        viewer = self.request.user
        cohorts = {str(m.cohort_id): m.cohort for m in self.memberships}
        roles = {m.role: m.get_role_display() for m in self.memberships}
        cohort = self.request.GET.get("cohort", "").strip()
        role = self.request.GET.get("role", "").strip()
        term = self.request.GET.get("term", "").strip()
        status = self.request.GET.get("status", "").strip()
        if (cohort and cohort not in cohorts) or (role and role not in roles):
            raise PermissionDenied
        if term and (not term.isdecimal() or len(term) > 18):
            raise PermissionDenied

        memberships = [
            m for m in self.memberships
            if (not cohort or str(m.cohort_id) == cohort) and (not role or m.role == role)
        ]
        reports = reports_for_memberships(user, memberships).select_related(
            "cohort", "term", "activity", "reviewed_by"
        )
        if term:
            reports = reports.filter(term_id=term)
        if status:
            reports = reports.filter(status=status)
        reports = list(reports)

        def permitted(action):
            return set(report_memberships(viewer, user, action).values_list("cohort_id", "role"))

        create = permitted("create")
        update = permitted("update")
        delete = permitted("delete")
        for report in reports:
            key = (report.cohort_id, report.role)
            report.can_edit = key in update
            report.can_review = report.can_edit and viewer != user
            report.can_delete = key in delete

        completed = sum(r.progress_status == CohortActivity.Status.COMPLETED for r in reports)
        context.update(
            memberships=memberships, cohorts=list(cohorts.values()), roles=roles,
            reports=reports, total_reports=len(reports), completed_reports=completed,
            completion_rate=round(completed / len(reports) * 100) if reports else 0,
            total_hours=sum((r.hours_spent for r in reports), Decimal("0.0")),
            report_cohort=cohorts.get(cohort),
            selected_cohort=cohort, selected_role=role, selected_term=term, selected_status=status,
            can_create=any((m.cohort_id, m.role) in create for m in memberships),
        )
        return context


class UserActivityReportCreateView(DrawerFormMixin, CreateView):
    """Prepare and submit a new activity report for a participant."""

    model = UserActivityReport
    form_class = UserActivityReportForm
    template_name = "core/admin/form.html"

    def dispatch(self, request, *args, **kwargs):
        self.target_user = get_object_or_404(CustomUser.objects.dreams_users(), pk=kwargs["user_id"])
        self.memberships = list(report_memberships(request.user, self.target_user, "create"))
        if not self.memberships:
            raise PermissionDenied("You do not have permission to prepare an activity report for this user.")
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["target_user"] = self.target_user
        kwargs["is_reviewer"] = self.request.user.is_dreams_admin or self.request.user.pk != self.target_user.pk
        kwargs["memberships"] = self.memberships
        return kwargs

    def get_initial(self):
        initial = super().get_initial()
        for field in ("cohort", "term"):
            value = self.request.GET.get(field, "")
            if value.isdecimal():
                initial[field] = value
        role = self.request.GET.get("role")
        if role and any(m.role == role for m in self.memberships):
            initial["role"] = role
        activity_id = self.request.GET.get("activity", "")
        if activity_id.isdecimal():
            act = get_object_or_404(CohortActivity, audience_filter(self.memberships), pk=activity_id, term__is_active=True)
            initial.update(activity=act.pk, title=f"Activity Report: {act.title}",
                           term=act.term_id, cohort=act.cohort_id)
        return initial

    def form_valid(self, form):
        response = super().form_valid(form)
        log_change(
            actor=self.request.user,
            action=ChangeHistory.Action.CREATE,
            entity_type="Report",
            entity_name=self.object.title,
            entity_id=self.object.pk,
            cohort=self.object.cohort,
            description=f"Prepared activity report '{self.object.title}' for {self.target_user} ({self.object.hours_spent} hrs, Status: {self.object.get_status_display()}).",
            details={
                "user": self.target_user.email,
                "cohort": self.object.cohort.name,
                "term": self.object.term.name if self.object.term else None,
                "hours_spent": str(self.object.hours_spent),
                "status": self.object.status,
            },
        )
        messages.success(self.request, f"Activity report '{self.object.title}' saved successfully.")
        return response

    def get_success_url(self):
        if self.request.user.pk == self.target_user.pk and not self.request.user.is_dreams_admin:
            return reverse("workspace_home")
        return reverse("user_activity_report", args=[self.target_user.pk])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        cancel_url = reverse("user_activity_report", args=[self.target_user.pk])
        if self.request.user.pk == self.target_user.pk and not self.request.user.is_dreams_admin:
            cancel_url = reverse("workspace_home")

        context.update(
            title=f"Prepare Activity Report for {self.target_user}",
            eyebrow="Activity Reporting & Evaluation",
            description=f"Record deliverables, achievements, reflections, obstacles, and hours invested for {self.target_user.get_full_name() or self.target_user.email}.",
            submit_label="Save Activity Report",
            form_layout="grid",
            cancel_url=cancel_url,
        )
        return context


class UserActivityReportUpdateView(DrawerFormMixin, UpdateView):
    """Edit an existing user activity report."""

    model = UserActivityReport
    form_class = UserActivityReportForm
    pk_url_kwarg = "report_id"
    template_name = "core/admin/form.html"

    def dispatch(self, request, *args, **kwargs):
        self.target_user = get_object_or_404(CustomUser.objects.dreams_users(), pk=kwargs["user_id"])
        self.report = get_object_or_404(UserActivityReport, pk=kwargs["report_id"], user=self.target_user)
        if not can_manage_user_activity_report(request.user, self.target_user, action="update", cohort=self.report.cohort, role=self.report.role):
            raise PermissionDenied("You do not have permission to edit this activity report.")
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return UserActivityReport.active.filter(user=self.target_user)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["memberships"] = report_memberships(self.request.user, self.target_user, "update").filter(
            cohort_id=self.report.cohort_id, role=self.report.role
        )
        kwargs["target_user"] = self.target_user
        kwargs["is_reviewer"] = self.request.user.is_dreams_admin or self.request.user.pk != self.target_user.pk
        return kwargs

    def form_valid(self, form):
        response = super().form_valid(form)
        log_change(
            actor=self.request.user,
            action=ChangeHistory.Action.UPDATE,
            entity_type="Report",
            entity_name=self.object.title,
            entity_id=self.object.pk,
            cohort=self.object.cohort,
            description=f"Updated activity report '{self.object.title}' for {self.target_user}.",
        )
        messages.success(self.request, f"Activity report '{self.object.title}' updated successfully.")
        return response

    def get_success_url(self):
        if self.request.user.pk == self.target_user.pk and not self.request.user.is_dreams_admin:
            return reverse("workspace_home")
        return reverse("user_activity_report", args=[self.target_user.pk])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        cancel_url = reverse("user_activity_report", args=[self.target_user.pk])
        if self.request.user.pk == self.target_user.pk and not self.request.user.is_dreams_admin:
            cancel_url = reverse("workspace_home")

        context.update(
            title=f"Edit Activity Report: {self.object.title}",
            eyebrow=f"{self.target_user} · {self.object.cohort.name}",
            description="Update activity outcomes, reflections, challenges, or attached documentation.",
            submit_label="Update Report",
            form_layout="grid",
            cancel_url=cancel_url,
        )
        return context


class UserActivityReportDeleteView(DeleteView):
    """Deactivate an activity report."""

    model = UserActivityReport
    pk_url_kwarg = "report_id"
    http_method_names = ["post"]

    def dispatch(self, request, *args, **kwargs):
        self.target_user = get_object_or_404(CustomUser.objects.dreams_users(), pk=kwargs["user_id"])
        self.report = get_object_or_404(UserActivityReport, pk=kwargs["report_id"], user=self.target_user)
        if not can_manage_user_activity_report(request.user, self.target_user, action="delete", cohort=self.report.cohort, role=self.report.role):
            raise PermissionDenied("You do not have permission to deactivate this activity report.")
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return UserActivityReport.active.filter(user=self.target_user)

    @transaction.atomic
    def form_valid(self, form):
        title = self.object.title
        cohort = self.object.cohort
        self.object.deactivate()
        log_change(
            actor=self.request.user,
            action=ChangeHistory.Action.DEACTIVATE,
            entity_type="Report",
            entity_name=title,
            entity_id=self.object.pk,
            cohort=cohort,
            description=f"Deactivated activity report '{title}' for {self.target_user}.",
        )
        messages.success(self.request, f"Activity report '{title}' deactivated.")
        if self.request.user.pk == self.target_user.pk and not self.request.user.is_dreams_admin:
            return redirect("workspace_home")
        return redirect("user_activity_report", user_id=self.target_user.pk)


class UserActivityReportReviewView(DrawerFormMixin, UpdateView):
    """Leader or Admin evaluation and feedback on a submitted activity report."""

    model = UserActivityReport
    form_class = UserActivityReportReviewForm
    pk_url_kwarg = "report_id"
    template_name = "core/admin/form.html"

    def dispatch(self, request, *args, **kwargs):
        self.target_user = get_object_or_404(CustomUser.objects.dreams_users(), pk=kwargs["user_id"])
        self.report = get_object_or_404(UserActivityReport, pk=kwargs["report_id"], user=self.target_user)
        if request.user.pk == self.target_user.pk and not request.user.is_dreams_admin:
            raise PermissionDenied("You cannot review your own activity report.")
        if not can_manage_user_activity_report(request.user, self.target_user, action="update", cohort=self.report.cohort, role=self.report.role):
            raise PermissionDenied("You do not have permission to review activity reports for this user.")
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return UserActivityReport.active.filter(user=self.target_user)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["reviewer"] = self.request.user
        return kwargs

    def form_valid(self, form):
        response = super().form_valid(form)
        log_change(
            actor=self.request.user,
            action=ChangeHistory.Action.UPDATE,
            entity_type="Report",
            entity_name=self.object.title,
            entity_id=self.object.pk,
            cohort=self.object.cohort,
            description=f"Reviewed activity report '{self.object.title}' for {self.target_user} (Status: {self.object.get_status_display()}).",
            details={"status": self.object.status, "feedback": self.object.feedback},
        )
        messages.success(self.request, f"Activity report reviewed as '{self.object.get_status_display()}'.")
        return response

    def get_success_url(self):
        return reverse("user_activity_report", args=[self.target_user.pk])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            title=f"Review Report: {self.object.title}",
            eyebrow=f"Review & Evaluation · {self.target_user}",
            description=f"Provide evaluation feedback and approve or request revisions for {self.target_user}'s report on '{self.object.title}'.",
            submit_label="Save Evaluation & Feedback",
            form_layout="stack",
            cancel_url=reverse("user_activity_report", args=[self.target_user.pk]),
        )
        return context
