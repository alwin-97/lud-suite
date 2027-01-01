from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render
from django.views.generic import TemplateView

from core.models import (
    ACTIVE_COHORT_CHAIN_FILTER,
    ChangeHistory,
    Chapter,
    Cohort,
    CohortActivity,
    CustomUser,
    Location,
)
from core.permissions import AdminRequiredMixin


def dashboard_items(request, kind, items):
    return render(request, "core/dashboard_items.html", {
        "drawer": request.headers.get("X-Form-Drawer") == "true",
        "kind": kind,
        "title": "Active terms" if kind == "terms" else kind.title(),
        "page": Paginator(items, 20).get_page(request.GET.get("page")),
    })


def active_activities():
    return CohortActivity.active.filter(
        term__is_active=True, cohort__in=Cohort.objects.filter(**ACTIVE_COHORT_CHAIN_FILTER),
    )


class AdminDashboardView(AdminRequiredMixin, TemplateView):
    template_name = "core/admin/dashboard.html"

    def get(self, request, *args, **kwargs):
        if request.GET.get("view") == "activities":
            items = active_activities().select_related("cohort", "term").order_by(
                "cohort__name", "term__sequence", "sequence", "pk",
            )
            return dashboard_items(request, "activities", items)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        first_name = self.request.user.first_name
        active_cohorts = Cohort.objects.filter(**ACTIVE_COHORT_CHAIN_FILTER)
        context.update(
            title=f"Welcome, {first_name}." if first_name else "Welcome.",
            location_count=Location.objects.filter(is_active=True).count(),
            chapter_count=Chapter.objects.filter(is_active=True, location__is_active=True).count(),
            cohort_count=active_cohorts.count(),
            activity_count=active_activities().count(),
            user_count=CustomUser.objects.dreams_users().filter(is_active=True).filter(
                Q(cohort_memberships__is_active=True, cohort_memberships__cohort__in=active_cohorts)
                | Q(scope_memberships__is_active=True, scope_memberships__location__is_active=True)
                | Q(scope_memberships__is_active=True, scope_memberships__chapter__is_active=True,
                    scope_memberships__chapter__location__is_active=True)
            ).distinct().count(),
            recent_history=list(
                ChangeHistory.objects.select_related("actor", "cohort")[:8]
            ),
        )
        return context
