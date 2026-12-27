"""The single access rule for views: function views use @admin_required,
class-based views use AdminRequiredMixin / RoleRequiredMixin / RoleAccessRequiredMixin."""
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.db.models import Q

from core.models import (
    ACTIVE_MEMBERSHIP_FILTER, CohortActivity, CohortMembership, MentorAssignment,
    RolePermission, TermQuestion, TermTask,
)

DEFAULT_ROLE_PERMISSIONS = {
    "community_leader": {
        "cohorts": {"create": False, "read": True, "update": True, "delete": False},
        "terms": {"create": True, "read": True, "update": True, "delete": True},
        "resources": {"create": True, "read": True, "update": True, "delete": True},
        "activities": {"create": True, "read": True, "update": True, "delete": True},
        "tasks": {"create": True, "read": True, "update": True, "delete": True},
        "questions": {"create": True, "read": True, "update": True, "delete": True},
        "members": {"create": True, "read": True, "update": True, "delete": False},
        "audit_log": {"create": False, "read": True, "update": False, "delete": False},
        "reports": {"create": True, "read": True, "update": True, "delete": True},
    },
    "senior_member": {
        "cohorts": {"create": False, "read": True, "update": False, "delete": False},
        "terms": {"create": False, "read": True, "update": False, "delete": False},
        "resources": {"create": True, "read": True, "update": True, "delete": False},
        "activities": {"create": True, "read": True, "update": True, "delete": False},
        "tasks": {"create": True, "read": True, "update": True, "delete": False},
        "questions": {"create": True, "read": True, "update": True, "delete": False},
        "members": {"create": False, "read": True, "update": False, "delete": False},
        "audit_log": {"create": False, "read": True, "update": False, "delete": False},
        "reports": {"create": True, "read": True, "update": True, "delete": False},
    },
    "mentor": {
        "cohorts": {"create": False, "read": True, "update": False, "delete": False},
        "terms": {"create": False, "read": True, "update": False, "delete": False},
        "resources": {"create": False, "read": True, "update": False, "delete": False},
        "activities": {"create": False, "read": True, "update": True, "delete": False},
        "tasks": {"create": True, "read": True, "update": True, "delete": False},
        "questions": {"create": True, "read": True, "update": True, "delete": False},
        "members": {"create": False, "read": True, "update": False, "delete": False},
        "audit_log": {"create": False, "read": False, "update": False, "delete": False},
        "reports": {"create": True, "read": True, "update": True, "delete": False},
    },
    "mentee": {
        "cohorts": {"create": False, "read": True, "update": False, "delete": False},
        "terms": {"create": False, "read": True, "update": False, "delete": False},
        "resources": {"create": False, "read": True, "update": False, "delete": False},
        "activities": {"create": False, "read": True, "update": False, "delete": False},
        "tasks": {"create": False, "read": True, "update": False, "delete": False},
        "questions": {"create": False, "read": True, "update": False, "delete": False},
        "members": {"create": False, "read": True, "update": False, "delete": False},
        "audit_log": {"create": False, "read": False, "update": False, "delete": False},
        "reports": {"create": True, "read": True, "update": True, "delete": False},
    },
}


def has_role_permission(user, resource, action, cohort=None):
    """Check if the user has permission to perform `action` ('create', 'read', 'update', 'delete')
    on `resource` ('terms', 'resources', 'activities', 'members', 'cohorts', 'audit_log')."""
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if getattr(user, "is_platform_admin", False):
        return True

    if cohort is not None:
        roles = list(
            user.cohort_memberships.filter(cohort=cohort, **ACTIVE_MEMBERSHIP_FILTER).values_list("role", flat=True)
        )
    else:
        roles = user.active_role_codes if not callable(user.active_role_codes) else user.active_role_codes()

    if not roles:
        return False

    pure_action = action.replace("can_", "")
    field_name = f"can_{pure_action}"

    db_perms = {
        (perm.role, perm.resource): getattr(perm, field_name, False)
        for perm in RolePermission.objects.filter(role__in=roles, resource=resource)
    }

    for role in roles:
        if (role, resource) in db_perms:
            if db_perms[(role, resource)]:
                return True
        else:
            default = DEFAULT_ROLE_PERMISSIONS.get(role, {}).get(resource, {}).get(pure_action, False)
            if default:
                return True

    return False


ROLE_AUDIENCES = {
    CohortMembership.MENTEE: CohortActivity.TargetAudience.MENTEES,
    CohortMembership.MENTOR: CohortActivity.TargetAudience.MENTORS,
    CohortMembership.SENIOR_MEMBER: CohortActivity.TargetAudience.SENIOR_MEMBERS,
    CohortMembership.COMMUNITY_LEADER: CohortActivity.TargetAudience.COMMUNITY_LEADERS,
}


def audience_filter(memberships):
    """Match each audience only in the cohort where the role is held."""
    result = Q(pk__in=[])
    for membership in memberships:
        result |= Q(cohort_id=membership.cohort_id, target_audience__in=[
            CohortActivity.TargetAudience.ALL, ROLE_AUDIENCES[membership.role],
        ])
    return result


def visible_work(user, cohort, queryset, *, submitting=False):
    """Managers may inspect all work. Submissions require an active audience role."""
    resource = {TermTask: RolePermission.Resource.TASKS, TermQuestion: RolePermission.Resource.QUESTIONS}[queryset.model]
    queryset = queryset.filter(term__cohort=cohort)
    if not has_role_permission(user, resource, "read", cohort):
        return queryset.none()
    if not submitting and has_role_permission(user, resource, "update", cohort):
        return queryset
    roles = user.cohort_memberships.filter(
        cohort=cohort, **ACTIVE_MEMBERSHIP_FILTER
    ).values_list("role", flat=True)
    audiences = {ROLE_AUDIENCES[role] for role in roles}
    if audiences:
        audiences.add(CohortActivity.TargetAudience.ALL)
    return queryset.filter(is_active=True, term__is_active=True, target_audience__in=audiences)


def get_mentor_assigned_mentee_ids(mentor_user, cohort):
    """Use the cohort-wide fallback only until that cohort has assignments."""
    if not mentor_user.cohort_memberships.filter(
        cohort=cohort, role=CohortMembership.MENTOR, **ACTIVE_MEMBERSHIP_FILTER
    ).exists():
        return set()
    assignments = MentorAssignment.objects.filter(cohort=cohort, is_active=True)
    mentees = CohortMembership.objects.filter(
        cohort=cohort, role=CohortMembership.MENTEE, is_active=True, user__is_active=True
    )
    if assignments.exists():
        mentees = mentees.filter(user_id__in=assignments.filter(mentor=mentor_user).values("mentee_id"))
    return set(mentees.values_list("user_id", flat=True))


def get_senior_mentor_scoped_user_ids(senior_user, cohort):
    if not senior_user.cohort_memberships.filter(
        cohort=cohort, role=CohortMembership.SENIOR_MEMBER, **ACTIVE_MEMBERSHIP_FILTER
    ).exists():
        return set()
    return set(CohortMembership.objects.filter(
        cohort=cohort, is_active=True, user__is_active=True,
        role__in=[CohortMembership.MENTEE, CohortMembership.MENTOR],
    ).values_list("user_id", flat=True))


def can_user_view_member_data(viewer_user, target_user, cohort=None):
    """Determine if viewer_user can view target_user's submissions, reports, and data.
    - User can always view their own data.
    - Platform admin: can view all.
    - Community leader: can view all members in cohort.
    - Senior mentor (senior_member): can view all mentees and mentors in cohort.
    - Mentor: can view their assigned mentees in cohort.
    """
    if not viewer_user or not getattr(viewer_user, "is_authenticated", False):
        return False
    if getattr(viewer_user, "is_platform_admin", False):
        return True
    if viewer_user.pk == target_user.pk:
        return True

    shared_memberships = viewer_user.cohort_memberships.filter(
        **ACTIVE_MEMBERSHIP_FILTER,
        cohort__memberships__user=target_user,
        cohort__memberships__is_active=True,
    )
    if cohort:
        target_cohort_id = cohort.pk if hasattr(cohort, "pk") else cohort
        shared_memberships = shared_memberships.filter(cohort_id=target_cohort_id)

    if not shared_memberships.exists():
        return False

    for vm in shared_memberships:
        cid = vm.cohort_id
        # Community leader can view all cohort members
        if vm.role == CohortMembership.COMMUNITY_LEADER:
            return True

        # Senior Mentor can view all mentees and mentors in cohort scope
        if vm.role == CohortMembership.SENIOR_MEMBER:
            target_is_mentee_or_mentor = CohortMembership.objects.filter(
                cohort_id=cid,
                user=target_user,
                is_active=True,
                role__in=[CohortMembership.MENTEE, CohortMembership.MENTOR],
            ).exists()
            if target_is_mentee_or_mentor:
                return True

        # Mentor can view only their assigned mentees
        if vm.role == CohortMembership.MENTOR:
            mentee_ids = get_mentor_assigned_mentee_ids(viewer_user, cohort=cid)
            if target_user.pk in mentee_ids:
                return True

    return False


def report_cohort_ids(user, target_user, action="read"):
    """Require both the relationship and the action permission in the same cohort."""
    if not user.is_authenticated or not user.is_active:
        return set()
    memberships = target_user.cohort_memberships.filter(**ACTIVE_MEMBERSHIP_FILTER)
    if user.is_platform_admin:
        return set(target_user.cohort_memberships.filter(is_active=True).values_list("cohort_id", flat=True))
    if user == target_user and action == "delete":
        return set()
    return {
        cid for cid in memberships.order_by().values_list("cohort_id", flat=True).distinct()
        if can_user_view_member_data(user, target_user, cohort=cid)
        and has_role_permission(user, "reports", action, cohort=cid)
    }


def can_manage_user_activity_report(user, target_user, action="read", cohort=None):
    if getattr(user, "is_platform_admin", False):
        return True
    allowed = report_cohort_ids(user, target_user, action)
    return bool(allowed) if cohort is None else getattr(cohort, "pk", cohort) in allowed


def check_access(request, *, admin_only=False, required_roles=()):
    """Return a login redirect for anonymous users, raise PermissionDenied when
    the user lacks access, or return None when the request may proceed."""
    user = request.user
    if not user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    if admin_only and not user.is_platform_admin:
        raise PermissionDenied
    if required_roles:
        role_codes = user.active_role_codes() if callable(user.active_role_codes) else user.active_role_codes
        if not set(required_roles) & set(role_codes):
            raise PermissionDenied
    return None


class RoleRequiredMixin:
    """Grant access when the user holds any of required_roles in an active cohort."""

    admin_only = False
    required_roles = ()

    def dispatch(self, request, *args, **kwargs):
        denied = check_access(
            request,
            admin_only=self.admin_only,
            required_roles=self.required_roles,
        )
        if denied is not None:
            return denied
        return super().dispatch(request, *args, **kwargs)


class AdminRequiredMixin(RoleRequiredMixin):
    admin_only = True


class RoleAccessRequiredMixin:
    """Enforce granular role-based access for CRUD operations."""

    permission_resource = ""
    permission_action = "read"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())

        cohort = getattr(self, "cohort", None) or kwargs.get("cohort_id")
        if not has_role_permission(
            request.user,
            self.permission_resource,
            self.permission_action,
            cohort=cohort,
        ):
            raise PermissionDenied(
                f"You do not have permission to {self.permission_action} {self.permission_resource}."
            )

        return super().dispatch(request, *args, **kwargs)

