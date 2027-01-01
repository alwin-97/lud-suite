from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Exists, F, OuterRef, Prefetch, Q, prefetch_related_objects
from django.shortcuts import redirect, render

from core.models import (
    ACTIVE_MEMBERSHIP_FILTER,
    CohortActivity,
    CohortMembership,
    MentorAssignment,
    QuestionResponse,
    TaskSubmission,
    Term,
    TermQuestion,
    TermTask,
)
from core.navigation import can_manage_cohort
from core.views.dashboard import dashboard_items
from core.services.resources import ResourceAccess
from core.permissions import (
    ROLE_AUDIENCES, audience_filter, get_mentor_assigned_mentee_ids, has_role_permission, report_cohort_ids,
    mark_report_links, report_memberships, reports_for_memberships, visible_terms, visible_work,
)


def mentorship_members(cohort, roles):
    return CohortMembership.objects.filter(
        cohort=cohort, role__in=roles, is_active=True, user__is_active=True,
    ).select_related("user", "cohort").annotate(
        report_count=Count("user__activity_reports", distinct=True, filter=Q(
            user__activity_reports__is_active=True, user__activity_reports__cohort=F("cohort"),
            user__activity_reports__role=F("role"),
        )),
        task_count=Count("user__task_submissions", distinct=True, filter=Q(
            user__task_submissions__is_active=True, user__task_submissions__task__term__cohort=F("cohort"),
            user__task_submissions__task__is_active=True, user__task_submissions__task__term__is_active=True,
        )),
        answer_count=Count("user__question_responses", distinct=True, filter=Q(
            user__question_responses__is_active=True, user__question_responses__question__term__cohort=F("cohort"),
            user__question_responses__question__is_active=True, user__question_responses__question__term__is_active=True,
        )),
    )


def workspace_work(user, cohort, model):
    """Attach only this viewer's active submission to each visible item."""
    work = visible_work(user, cohort, model.objects.filter(is_active=True))
    if model is TermTask:
        answers = TaskSubmission.active.filter(task_id=OuterRef("pk"))
    else:
        answers = QuestionResponse.active.filter(question_id=OuterRef("pk"))
    return work.annotate(my_status=answers.filter(user=user).values("status")[:1])


def mark_work(terms, roles, kind):
    audiences = {ROLE_AUDIENCES[role] for role in roles} | {CohortActivity.TargetAudience.ALL}
    for term in terms:
        for relation, model in (("tasks", TaskSubmission), ("questions", QuestionResponse)):
            if kind in ("terms", "tasks", "questions") and kind != relation:
                continue
            for item in getattr(term, relation).all():
                item.needs_action = False
                if item.target_audience not in audiences:
                    continue
                if item.my_status:
                    item.status_label = model.Status(item.my_status).label
                    item.needs_action = item.my_status == TaskSubmission.Status.NEEDS_REVISION
                elif relation == "questions" and not item.is_required:
                    item.status_label = "Optional"
                else:
                    item.status_label = "Not submitted"
                    item.needs_action = True


@login_required
def workspace_home_view(request):
    if not request.user.is_authorized_user:
        logout(request)
        messages.error(request, "Your account has not been provisioned for access.")
        return redirect("login")
    if request.user.is_dreams_admin:
        return redirect("admin_dashboard")

    memberships = request.user.cohort_memberships.filter(
        **ACTIVE_MEMBERSHIP_FILTER
    ).select_related(
        "cohort", "cohort__chapter", "cohort__chapter__location"
    )
    by_cohort = {}
    for membership in memberships:
        by_cohort.setdefault(membership.cohort_id, []).append(membership)

    kind = request.GET.get("view")
    shortcut = kind in ("terms", "tasks", "questions")
    resource_access = ResourceAccess(request.user)
    cohort_groups = []
    active_terms = []
    mentor_mentees = []
    senior_ids = set()
    scoped_members = []
    for cid, group in by_cohort.items():
        cohort = group[0].cohort
        roles = {m.role for m in group}
        related = []
        if not shortcut:
            activities = CohortActivity.active.filter(audience_filter(group))
            can_view_timeline = has_role_permission(request.user, "activities", "read", cohort)
            if not can_view_timeline:
                activities = activities.none()
            related.extend(["resources", Prefetch("activities", queryset=activities)])
        for relation, model in (("tasks", TermTask), ("questions", TermQuestion)):
            if not shortcut or kind == relation:
                work = workspace_work(request.user, cohort, model)
                related.append(Prefetch(relation, queryset=work))
        terms = visible_terms(request.user, cohort).filter(is_active=True).prefetch_related(
            *related
        ).order_by("sequence", "start_date", "pk")
        prefetch_related_objects(group, Prefetch("cohort__terms", queryset=terms))
        mark_work(cohort.terms.all(), roles, kind)
        active_terms.extend(cohort.terms.all())
        if shortcut:
            continue
        cohort_groups.append({
            "cohort": cohort,
            "roles": [m.get_role_display() for m in group],
            "is_mentee": roles == {CohortMembership.MENTEE},
            "can_view_timeline": can_view_timeline,
            "can_view_resources": resource_access.allows(cohort),
            "can_manage": can_manage_cohort(request.user, cohort),
        })
        if CohortMembership.MENTOR in roles:
            assigned = get_mentor_assigned_mentee_ids(request.user, cohort)
            scoring_terms = list(Term.objects.filter(
                cohort=cohort, is_active=True, measures__is_active=True,
            ).distinct().order_by("sequence", "pk"))
            members = mentorship_members(cohort, [CohortMembership.MENTEE]).filter(user_id__in=assigned).annotate(
                tracker_assigned=Exists(MentorAssignment.objects.filter(
                    cohort=cohort, mentor=request.user, mentee_id=OuterRef("user_id"), is_active=True,
                ))
            )
            for member in members:
                if member.tracker_assigned:
                    member.scoring_terms = scoring_terms
                mentor_mentees.append(member)
        if CohortMembership.SENIOR_MEMBER in roles:
            senior_ids.add(cid)
            scoped_members.extend(mentorship_members(
                cohort, [CohortMembership.MENTOR, CohortMembership.MENTEE]
            ))

    # The shortcuts use the same prefetched, permission-scoped rows as the totals.
    if kind == "terms":
        return dashboard_items(request, kind, active_terms)
    if kind in ("tasks", "questions"):
        items = [item for term in active_terms for item in getattr(term, kind).all()]
        if request.GET.get("pending") == "1":
            items = [item for item in items if item.needs_action]
        items.sort(key=lambda item: (
            not item.needs_action, item.due_date is None, item.due_date, item.pk,
        ))
        return dashboard_items(request, kind, items)

    mark_report_links(request.user, mentor_mentees + scoped_members)
    report_roles = list(report_memberships(request.user, request.user))
    reports = reports_for_memberships(request.user, report_roles).select_related("cohort", "term", "activity").order_by("-report_date", "-created_at")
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
            "pending_tasks": sum(task.needs_action for term in active_terms for task in term.tasks.all()),
            "pending_questions": sum(q.needs_action for term in active_terms for q in term.questions.all()),
            "task_count": sum(len(term.tasks.all()) for term in active_terms),
            "question_count": sum(len(term.questions.all()) for term in active_terms),
            "scope_memberships": [
                m for m in request.user.scope_memberships.filter(is_active=True).select_related(
                    "user", "location", "chapter__location"
                ) if m.is_effectively_active
            ],
            "can_read_reports": bool(report_roles),
            "can_create_reports": bool(report_cohort_ids(request.user, request.user, "create")),
            "reports": reports,
            "is_mentor": any(m.role == CohortMembership.MENTOR for m in memberships),
            "mentor_mentees": mentor_mentees,
            "is_senior_mentor": bool(senior_ids),
            "senior_mentorship": senior_mentorship,
        },
    )
