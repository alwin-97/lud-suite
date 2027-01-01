"""Sidebar navigation, declared once and rendered by {% admin_sidebar %}.

Active state is decided by URL name (never by request.path): an item is active
when the current url_name equals its url_name or starts with match_prefix.
Groups start expanded. Member shortcuts can target sections of the workspace.
"""
from dataclasses import dataclass, field

from django.urls import reverse


def can_manage_cohort(user, cohort):
    from core.permissions import has_role_permission

    return user.is_dreams_admin or (
        has_role_permission(user, "cohorts", "read", cohort)
        and (has_role_permission(user, "terms", "update", cohort)
             or has_role_permission(user, "members", "update", cohort))
    )


def cohort_home(user, cohort):
    """Choose the same return destination on every cohort subpage."""
    if can_manage_cohort(user, cohort):
        return reverse("cohort_manage", args=[cohort.pk])
    return reverse("workspace_home", fragment=f"cohort-{cohort.pk}")


@dataclass(frozen=True)
class NavItem:
    label: str
    url_name: str
    icon: str = ""  # Flaticon UIcons regular-rounded name, e.g. "apps" -> fi-rr-apps
    match_prefix: str = ""
    children: tuple = field(default_factory=tuple)
    fragment: str = ""

    def is_active(self, current):
        if not current:
            return False
        if current == self.url_name and not self.fragment:
            return True
        return bool(self.match_prefix) and current.startswith(self.match_prefix)

    def resolve(self, current):
        children = [child.resolve(current) for child in self.children]
        active = self.is_active(current) or any(child["active"] for child in children)
        return {
            "label": self.label,
            "url": reverse(self.url_name, fragment=self.fragment or None),
            "icon": self.icon,
            "active": active,
            "children": children,
        }


ADMIN_NAV = (
    NavItem("Application launcher", "launcher", icon="apps"),
    NavItem("Dashboard", "admin_dashboard", icon="apps"),
    NavItem(
        "DREAMS",
        "configuration_home",
        icon="settings-sliders",
        children=(
            NavItem("Settings", "dreams_settings"),
            NavItem("Locations", "location_list", match_prefix="location_"),
            NavItem("Chapters", "chapter_list", match_prefix="chapter_"),
            NavItem("Cohorts", "cohort_list", match_prefix="cohort_"),
            NavItem("Permissions Matrix", "role_permissions_matrix", match_prefix="role_permissions_"),
        ),
    ),
    NavItem("Users", "platform_user_list", icon="users", match_prefix="platform_user_"),
    NavItem("Resources", "resource_library", icon="folder", match_prefix="scope_resources"),
    NavItem("Audit Trail", "audit_log", icon="time-past"),
)


def member_nav(user):
    from core.models import ACTIVE_MEMBERSHIP_FILTER, CohortMembership
    from core.permissions import has_role_permission

    memberships = user.cohort_memberships.filter(**ACTIVE_MEMBERSHIP_FILTER).values_list(
        "cohort_id", "cohort__name", "role"
    ).order_by("cohort__name", "cohort_id")
    cohorts = {}
    roles = set()
    for cid, name, role in memberships:
        cohorts[cid] = name
        roles.add(role)

    items = [NavItem("Application launcher", "launcher", icon="apps"), NavItem("Dashboard", "workspace_home", icon="apps")]
    if cohorts:
        items.append(NavItem(
            "My cohorts", "workspace_home", icon="book-alt", fragment="cohorts",
            match_prefix="cohort_", children=tuple(
                NavItem(name, "workspace_home", fragment=f"cohort-{cid}")
                for cid, name in cohorts.items()
            ),
        ))
    if CohortMembership.MENTOR in roles:
        items.append(NavItem("My mentees", "workspace_home", icon="users-alt", fragment="mentees"))
    if CohortMembership.SENIOR_MEMBER in roles:
        items.append(NavItem("Mentorship", "workspace_home", icon="network", fragment="mentorship"))
    if has_role_permission(user, "reports", "read"):
        items.append(NavItem("My reports", "workspace_home", icon="document-signed",
                             fragment="reports", match_prefix="user_activity_report"))
    items.append(NavItem("Resources", "resource_library", icon="folder", match_prefix="scope_resources"))
    if has_role_permission(user, "audit_log", "read"):
        items.append(NavItem("Audit Trail", "audit_log", icon="time-past"))
    return items
