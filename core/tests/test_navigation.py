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
