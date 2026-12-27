from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.db.models import Count, F, Prefetch, Q, prefetch_related_objects
from django.shortcuts import redirect, render

from core.models import (
    ACTIVE_MEMBERSHIP_FILTER,
    CohortMembership,
    MentorAssignment,
    CohortActivity,
    TermQuestion,
    TermTask,
    Term,
)
from core.permissions import (
    audience_filter, get_mentor_assigned_mentee_ids, report_cohort_ids, visible_work,
)


def mentorship_members(cohort, roles):
    return CohortMembership.objects.filter(
        cohort=cohort, role__in=roles, is_active=True, user__is_active=True,
    ).select_related("user", "cohort").annotate(
        report_count=Count("user__activity_reports", distinct=True,
                           filter=Q(user__activity_reports__cohort=F("cohort"))),
        task_count=Count("user__task_submissions", distinct=True,
                         filter=Q(user__task_submissions__task__term__cohort=F("cohort"))),
        answer_count=Count("user__question_responses", distinct=True,
                           filter=Q(user__question_responses__question__term__cohort=F("cohort"))),
    )


@login_required
def workspace_home_view(request):
    if not request.user.is_authorized_user:
        logout(request)
        messages.error(request, "Your account has not been provisioned for access.")
        return redirect("login")
    if request.user.is_platform_admin:
        return redirect("admin_dashboard")

    memberships = request.user.cohort_memberships.filter(
        **ACTIVE_MEMBERSHIP_FILTER
    ).select_related(
        "cohort", "cohort__chapter", "cohort__chapter__location", "cohort__chapter__location__program"
    )
    by_cohort = {}
    for membership in memberships:
        by_cohort.setdefault(membership.cohort_id, []).append(membership)

    cohort_groups = []
    active_terms = []
    mentor_mentees = []
    senior_ids = set()
    scoped_members = []
    for cid, group in by_cohort.items():
        cohort = group[0].cohort
        roles = {m.role for m in group}
        terms = Term.objects.filter(is_active=True).prefetch_related(
            "resources",
            Prefetch("activities", queryset=CohortActivity.objects.filter(audience_filter(group))),
            Prefetch("tasks", queryset=visible_work(request.user, cohort, TermTask.objects.all())),
            Prefetch("questions", queryset=visible_work(request.user, cohort, TermQuestion.objects.all())),
        ).order_by("sequence", "start_date")
        prefetch_related_objects(group, Prefetch("cohort__terms", queryset=terms))
        active_terms.extend(cohort.terms.all())
        cohort_groups.append({
            "cohort": cohort,
            "roles": [m.get_role_display() for m in group],
        })
        if CohortMembership.MENTOR in roles:
            assigned = get_mentor_assigned_mentee_ids(request.user, cohort)
            mentor_mentees.extend(
                mentorship_members(cohort, [CohortMembership.MENTEE]).filter(user_id__in=assigned)
            )
        if CohortMembership.SENIOR_MEMBER in roles:
            senior_ids.add(cid)
            scoped_members.extend(mentorship_members(
                cohort, [CohortMembership.MENTOR, CohortMembership.MENTEE]
            ))

    report_ids = report_cohort_ids(request.user, request.user)
    reports = request.user.activity_reports.filter(
        cohort_id__in=report_ids
    ).select_related("cohort", "term", "activity").order_by("-report_date", "-created_at")
    senior_mentorship = None
    if senior_ids:
        senior_mentorship = {
            "mentors": [m for m in scoped_members if m.role == CohortMembership.MENTOR],
            "mentees": [m for m in scoped_members if m.role == CohortMembership.MENTEE],
            "pairings": MentorAssignment.objects.filter(
                cohort_id__in=senior_ids, is_active=True,
            ).select_related("mentor", "mentee", "cohort"),
        }

    return render(
        request,
        "core/workspace/dashboard.html",
        {
            "title": f"Welcome, {request.user.first_name}." if request.user.first_name else "Welcome.",
            "cohort_groups": cohort_groups,
            "term_count": len(active_terms),
            "task_count": sum(len(term.tasks.all()) for term in active_terms),
            "question_count": sum(len(term.questions.all()) for term in active_terms),
            "scope_memberships": [
                m for m in request.user.scope_memberships.filter(is_active=True).select_related(
                    "user", "program", "location__program", "chapter__location__program"
                ) if m.is_effectively_active
            ],
            "can_read_reports": bool(report_ids),
            "can_create_reports": bool(report_cohort_ids(request.user, request.user, "create")),
            "reports": reports,
            "is_mentor": any(m.role == CohortMembership.MENTOR for m in memberships),
            "mentor_mentees": mentor_mentees,
            "is_senior_mentor": bool(senior_ids),
            "senior_mentorship": senior_mentorship,
        },
    )
