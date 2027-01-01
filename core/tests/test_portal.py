from django.urls import reverse

from core.models import Application, CustomUser
from core.tests.base import PlatformTestCase


class LauncherTests(PlatformTestCase):
    def setUp(self):
        super().setUp()
        self.app = Application.objects.get(slug="dreams")
        self.local = self.create_dreams_user(username="local", email="local@example.com", dreams_admin=True)
        self.account = CustomUser.objects.create_user(username="shared", email="shared@example.com")

    def test_management_cards_are_platform_admin_only(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse("launcher"))
        self.assertContains(page, 'class="launch-card ', count=5)
        for slug, route in (("users", "central_users"), ("applications", "applications")):
            self.assertContains(page, f'class="launch-card launch-{slug}" href="{reverse(route)}"')
        self.client.force_login(self.local)
        page = self.client.get(reverse("launcher"))
        self.assertContains(page, 'class="launch-card ', count=3)
        self.assertNotContains(page, reverse("applications"))
        self.assertNotContains(page, reverse("central_users"))

    def test_launcher_and_grants_are_independent_of_membership(self):
        self.client.force_login(self.account)
        home = self.client.get(reverse("launcher"))
        self.assertContains(home, 'target="_blank"', count=4)
        self.assertContains(home, "Access required")
        self.assertNotContains(home, "sidebarToggle")
        self.assertNotContains(home, reverse("central_users"))
        self.assertEqual(self.client.get(reverse("workspace_home")).status_code, 403)
        grant = self.app.grant(self.account)
        self.assertRedirects(self.client.get(reverse("dreams")), reverse("workspace_home"))
        grant.delete()
        self.assertEqual(self.client.get(reverse("workspace_home")).status_code, 403)

    def test_dreams_admin_provisions_only_dreams(self):
        self.client.force_login(self.local)
        self.assertRedirects(self.client.get(reverse("dreams")), reverse("admin_dashboard"))
        for name in ("central_users", "central_create", "applications", "app_create"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403)
        self.assertEqual(self.client.get(reverse("platform_user_edit", args=[self.account.pk])).status_code, 404)
        result = self.client.post(reverse("platform_user_create"), {
            "username": "new", "email": "new@example.com", "role": "admin", "dreams_admin": "on",
            "password1": "Unique-example43!", "password2": "Unique-example43!",
        })
        self.assertRedirects(result, reverse("platform_user_list"))
        person = self.app.users.get(username="new")
        self.assertTrue(person.is_active)
        self.assertFalse(person.is_dreams_admin)
        self.assertFalse(person.is_platform_admin)
        result = self.client.post(reverse("platform_user_edit", args=[person.pk]), {
            "email": "changed@example.com", "username": "changed", "grade": "9",
            "password1": "Changed-example43!", "password2": "Changed-example43!",
        })
        self.assertRedirects(result, reverse("platform_user_list"))
        person.refresh_from_db()
        self.assertEqual(person.email, "new@example.com")
        self.assertTrue(person.check_password("Unique-example43!"))
        self.assertEqual(person.grade, "9")

    def test_platform_controls_access_without_touching_roles(self):
        member = self.create_member()
        self.client.force_login(self.admin)
        url = reverse("central_edit", args=[member.pk])
        data = {"email": member.email, "username": member.username, "is_active": "on"}
        self.assertRedirects(self.client.post(url, data), reverse("central_users"))
        self.assertFalse(self.app.users.filter(pk=member.pk).exists())
        grant = member.app_grants.get(application=self.app)
        self.assertFalse(grant.is_active)
        self.assertTrue(member.cohort_memberships.get().is_active)
        self.assertRedirects(self.client.post(url, {**data, "applications": [self.app.pk]}), reverse("central_users"))
        self.assertTrue(self.app.users.filter(pk=member.pk).exists())
        grant.refresh_from_db()
        self.assertTrue(grant.is_active)

    def test_disabled_application_blocks_admin_and_direct_requests(self):
        self.client.force_login(self.admin)
        self.app.is_active = False
        self.app.save()
        self.assertContains(self.client.get(reverse("launcher")), "Inactive")
        self.assertEqual(self.client.post(reverse("location_create"), {"name": "Blocked"}).status_code, 403)
        self.assertEqual(self.client.get(reverse("applications")).status_code, 200)

    def test_registry_and_legacy_links(self):
        self.client.force_login(self.admin)
        response = self.client.get("/admin/configuration/cohorts/?page=2")
        self.assertEqual(response.url, "/dreams/configuration/cohorts/?page=2")
        data = dict(name="Events", slug="events", description="New app", order=4, is_active="on")
        for unsafe in ("javascript:alert(1)", "//example.org/", "/platform/"):
            response = self.client.post(reverse("app_create"), {**data, "url": unsafe})
            self.assertIn("url", response.context["form"].errors)
        self.assertRedirects(self.client.post(reverse("app_create"), {**data, "url": "/events/"}), reverse("applications"))
        self.assertContains(self.client.get(reverse("launcher")), 'href="/events/"')
