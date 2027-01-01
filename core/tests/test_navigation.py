import re

from django.test import SimpleTestCase
from django.urls import reverse

from core.models import CohortMembership, CustomUser, ScopeMembership, Term
from core.navigation import ADMIN_NAV, NavItem
from core.tests.base import PlatformTestCase


class NavItemTests(SimpleTestCase):
    def test_every_nav_url_name_reverses(self):
        def walk(items):
            for item in items:
                yield item
                yield from walk(item.children)

        for item in walk(ADMIN_NAV):
            with self.subTest(item=item.label):
                reverse(item.url_name)

    def test_group_is_active_when_child_matches_prefix(self):
        group = NavItem("DREAMS", "configuration_home", children=(
            NavItem("Locations", "location_list", match_prefix="location_"),
        ))
        resolved = group.resolve("location_edit")
        self.assertTrue(resolved["active"])
        self.assertTrue(resolved["children"][0]["active"])
        self.assertFalse(group.resolve("admin_dashboard")["active"])


class SidebarRenderTests(PlatformTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def active_labels(self, url):
        html = self.client.get(url).content.decode()
        return re.findall(r'class="sidebar-(?:link|sublink)[^"]*\bactive\b[^"]*"[^>]*>(?:\s*<span[^>]*>.*?</span>\s*<span class="sidebar-label">)?([^<]+)<', html, re.S), html

    def test_edit_page_opens_dreams_and_marks_locations(self):
        location, _, _ = self.create_cohort()
        labels, html = self.active_labels(reverse("location_edit", args=[location.pk]))
        self.assertIn('class="sidebar-group open"', html)
        self.assertEqual([label.strip() for label in labels], ["DREAMS", "Locations"])

    def test_settings_marks_dreams_and_settings(self):
        labels, _ = self.active_labels(reverse("dreams_settings"))
        self.assertEqual([label.strip() for label in labels], ["DREAMS", "Settings"])

    def test_resources_immediately_precedes_audit_trail(self):
        html = self.client.get(reverse("admin_dashboard")).content.decode()
        labels = re.findall(r'<span class="sidebar-label">([^<]+)</span>', html)
        self.assertEqual(labels.index("Resources") + 1, labels.index("Audit Trail"))

    def test_dashboard_marks_only_dashboard(self):
        labels, html = self.active_labels(reverse("admin_dashboard"))
        self.assertEqual([label.strip() for label in labels], ["Dashboard"])
        self.assertIn('class="sidebar-group open"', html)
        self.assertIn('aria-label="Toggle DREAMS options" aria-expanded="true"', html)

    def test_users_pages_mark_users(self):
        labels, _ = self.active_labels(reverse("platform_user_create"))
        self.assertEqual([label.strip() for label in labels], ["Users"])


class WorkspaceNavigationTests(PlatformTestCase):
    def test_member_shell_on_dashboard_and_related_pages(self):
        user = self.create_member()
        self.client.force_login(user)
        for url in (reverse("workspace_home"), reverse("resource_library"),
                    reverse("user_activity_report", args=[user.pk])):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, 'aria-label="Workspace navigation"')
                self.assertContains(response, 'id="sidebarToggle"')
                self.assertContains(response, 'id="accountButton"')
                self.assertContains(response, 'href="/dreams/workspace/" class="admin-brand"')
                self.assertContains(response, 'href="/dreams/workspace/#reports"')
                self.assertNotContains(response, 'href="/dreams/users/"')
                self.assertNotContains(response, 'href="/dreams/configuration/"')
                self.assertNotContains(response, 'href="/dreams/audit-log/"')
                self.assertNotContains(response, 'href="/dreams/workspace/#mentees"')

    def test_multiple_roles_share_one_cohort_and_keep_role_shortcuts(self):
        cohort = self.create_cohort()[2]
        user = self.create_member(cohort=cohort, role=CohortMembership.MENTOR)
        CohortMembership.objects.create(user=user, cohort=cohort, role=CohortMembership.SENIOR_MEMBER)
        Term.objects.create(cohort=cohort, name="One shared term")
        self.client.force_login(user)
        response = self.client.get(reverse("workspace_home"))
        self.assertContains(response, "One shared term", count=1)
        self.assertContains(response, f'href="/dreams/workspace/#cohort-{cohort.pk}"', count=1)
        self.assertContains(response, 'href="/dreams/workspace/#mentees"')
        self.assertContains(response, 'href="/dreams/workspace/#mentorship"')
        html = response.content.decode()
        self.assertLess(html.index('href="/dreams/resources/"'), html.index('href="/dreams/audit-log/"'))

    def test_location_member_gets_groups_without_cohort_shortcuts(self):
        user = self.create_dreams_user(username="location-member")
        ScopeMembership.objects.create(user=user, location=self.create_cohort()[0], role=CohortMembership.MENTOR)
        self.client.force_login(user)
        response = self.client.get(reverse("workspace_home"))
        self.assertContains(response, "Location: Kochi")
        self.assertContains(response, 'href="/dreams/resources/"')
        self.assertNotContains(response, "My cohorts")
        self.assertNotContains(response, "My reports")
        self.assertNotContains(response, "Prepare Activity Report")


class CohortJourneyTests(PlatformTestCase):
    def setUp(self):
        super().setUp()
        self.cohort = self.create_cohort()[2]
        self.term = self.cohort.terms.create(name="First term")
        self.list_url = reverse("cohort_list")
        self.workspace = reverse("workspace_home")
        self.manage = reverse("cohort_manage", args=[self.cohort.pk])
        self.tracker = reverse("tracker", args=[self.cohort.pk])
        self.timeline = reverse("cohort_timeline", args=[self.cohort.pk])

    def test_list_access_is_scoped_to_role(self):
        self.assertEqual(self.client.get(self.list_url).status_code, 302)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(self.list_url), self.manage)
        self.client.force_login(self.create_dreams_user(username="no-cohort"))
        self.assertEqual(self.client.get(self.list_url).status_code, 403)

    def test_cohort_actions_and_return_links_for_each_role(self):
        other = self.create_cohort(name="Unrelated group")[2]
        for role, label in CohortMembership.ROLE_CHOICES:
            with self.subTest(role=role):
                user = self.create_member(f"{role}@example.org", role, self.cohort)
                self.client.force_login(user)
                response = self.client.get(self.list_url, follow=True)
                self.assertRedirects(response, self.workspace + "#cohorts")
                self.assertContains(response, label)
                self.assertNotContains(response, other.name)
                self.assertNotContains(response, reverse("cohort_create"))
                self.assertContains(response, f'href="{self.tracker}"', count=1)
                self.assertContains(response, f'href="{self.timeline}"')
                leader = role == CohortMembership.COMMUNITY_LEADER
                self.assertEqual(self.manage in response.content.decode(), leader)
                target = self.manage if leader else f"{self.workspace}#cohort-{self.cohort.pk}"
                for url in [self.tracker, self.timeline,
                            reverse("cohort_term_detail", args=[self.cohort.pk, self.term.pk])]:
                    page = self.client.get(url)
                    self.assertContains(page, f'href="{target}" class="button button--secondary"')
                    self.assertContains(page, "Back to cohort")
                self.assertEqual(self.client.get(self.manage).context["show_people"], leader)

    def test_admin_section_links_have_destinations(self):
        self.client.force_login(self.admin)
        term = reverse("cohort_term_detail", args=[self.cohort.pk, self.term.pk])
        for url, sections in (
            (self.manage, ["terms", "members", "pairings", "history"]),
            (term, ["resources", "tasks", "questions", "activities"]),
        ):
            page = self.client.get(url)
            for section in sections:
                self.assertContains(page, f'href="#{section}"')
                self.assertContains(page, f'id="{section}"', count=1)

    def test_cohort_specific_actions_and_inactive_roles(self):
        second = self.create_cohort(name="Second cohort")[2]
        user = self.create_member(role=CohortMembership.MENTEE, cohort=self.cohort)
        leader = user.cohort_memberships.create(cohort=second, role=CohortMembership.COMMUNITY_LEADER)
        self.client.force_login(user)
        response = self.client.get(self.workspace)
        self.assertContains(response, "My scores &amp; feedback")
        self.assertNotContains(response, self.manage)
        self.assertContains(response, reverse("cohort_manage", args=[second.pk]))
        leader.deactivate()
        self.assertNotContains(self.client.get(self.workspace), second.name)

    def test_permission_overrides_hide_dead_links(self):
        from core.models import RolePermission

        role = CohortMembership.COMMUNITY_LEADER
        user = self.create_member(role=role, cohort=self.cohort)
        member = self.create_member("child@example.org", cohort=self.cohort)
        self.client.force_login(user)
        report = reverse("user_activity_report", args=[member.pk])
        self.assertContains(self.client.get(self.manage), report)
        for resource in ("activities", "resources", "reports"):
            RolePermission.objects.create(role=role, resource=resource, can_read=False)
        workspace = self.client.get(self.workspace)
        self.assertNotContains(workspace, self.timeline)
        self.assertNotContains(workspace, reverse("scope_resources", args=["cohort", self.cohort.pk]))
        self.assertNotContains(self.client.get(self.manage), report)

    def test_workspace_shortcuts_only_show_visible_work(self):
        self.client.force_login(self.create_member(cohort=self.cohort))
        other = self.create_cohort(name="Other cohort")[2].terms.create(name="Private term")
        self.cohort.terms.create(name="Archived term", is_active=False)
        terms = self.client.get(self.workspace, {"view": "terms"})
        self.assertContains(terms, self.term.name)
        self.assertNotContains(terms, other.name)
        self.assertNotContains(terms, "Archived term")
        for kind, route in (("tasks", "cohort_term_task_detail"), ("questions", "cohort_term_question_detail")):
            with self.subTest(kind=kind):
                work = getattr(self.term, kind)
                item = work.create(title="Shared work")
                work.create(title="Inactive work", is_active=False)
                work.create(title="Mentors only", target_audience="mentors")
                getattr(other, kind).create(title="Private work")
                response = self.client.get(self.workspace, {"view": kind}, HTTP_X_FORM_DRAWER="true")
                self.assertContains(response, "data-drawer-title")
                self.assertContains(response, reverse(route, args=[self.cohort.pk, self.term.pk, item.pk]))
                for hidden in ("Inactive work", "Mentors only", "Private work"):
                    self.assertNotContains(response, hidden)

    def test_activity_shortcut_opens_active_timeline_entries_for_admins(self):
        url = reverse("admin_dashboard")
        self.client.force_login(self.create_member(cohort=self.cohort))
        self.assertEqual(self.client.get(url, {"view": "activities"}).status_code, 403)
        self.client.force_login(self.admin)
        item = self.term.activities.create(cohort=self.cohort, title="Workshop")
        self.term.activities.create(cohort=self.cohort, title="Cancelled workshop", is_active=False)
        response = self.client.get(url, {"view": "activities"})
        self.assertContains(response, f"{self.timeline}#activity-{item.pk}")
        self.assertNotContains(response, "Cancelled workshop")
        self.assertContains(self.client.get(self.timeline), f'id="activity-{item.pk}"')

    def test_to_do_tracks_submissions_revisions_and_role_scope(self):
        member = self.create_member(cohort=self.cohort)
        self.client.force_login(member)
        task = self.term.tasks.create(title="Journal", allow_text=True)
        question = self.term.questions.create(title="Reflection")
        self.term.questions.create(title="Extra reading", is_required=False)
        pending_questions = self.client.get(self.workspace, {"view": "questions", "pending": 1})
        self.assertNotContains(pending_questions, "Extra reading")
        self.assertContains(pending_questions, "Reflection")
        self.term.tasks.create(title="Supervisor task", target_audience="mentors")
        other = self.create_member("peer@example.org", cohort=self.cohort)
        task.submissions.create(user=other, text_response="Another answer")
        pending = {"view": "tasks", "pending": "1"}
        page = self.client.get(self.workspace, pending)
        self.assertContains(page, "Journal")
        self.assertContains(page, "Not submitted")
        self.assertNotContains(page, "Supervisor task")
        detail = reverse("cohort_term_task_detail", args=[self.cohort.pk, self.term.pk, task.pk])
        self.assertContains(self.client.get(detail, {"from": "tasks", "pending": "1"}), "Back to to-do list")
        self.client.post(detail, {"text_response": "My work"}, HTTP_X_FORM_DRAWER="true")
        self.assertNotContains(self.client.get(self.workspace, pending), "<strong>Journal</strong>")
        task.submissions.filter(user=member).update(status="needs_revision")
        self.assertContains(self.client.get(self.workspace, pending), "Needs Revision")
        question.responses.create(user=member, status="reviewed")
        self.assertNotContains(self.client.get(self.workspace, {"view": "questions", "pending": 1}), "Reflection")
        self.assertContains(self.client.get(self.workspace, {"view": "questions"}), "Reviewed")
        leader = self.create_member("lead@example.org", CohortMembership.COMMUNITY_LEADER, self.cohort)
        self.client.force_login(leader)
        self.assertContains(self.client.get(self.workspace, {"view": "tasks"}), "Supervisor task")
        self.assertNotContains(self.client.get(self.workspace, pending), "Supervisor task")
