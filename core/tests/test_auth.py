from types import SimpleNamespace
from unittest.mock import Mock

from django.core.exceptions import PermissionDenied
from django.test import RequestFactory
from django.urls import reverse

from core.adapters import SocialAccountAdapter
from core.models import CohortMembership, CustomUser, ScopeMembership
from core.permissions import check_access
from core.tests.base import PlatformTestCase


class AdminAuthenticationTests(PlatformTestCase):
    def test_login_page_makes_google_the_primary_option(self):
        response = self.client.get(reverse("login"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Continue with Google")
        self.assertContains(response, "Recommended sign-in")
        self.assertContains(response, "Username or email")
        self.assertContains(response, 'name="username" type="text" autocomplete="username"')

        html = response.content.decode()
        self.assertLess(html.index("Continue with Google"), html.index("login-form"))

    def test_login_page_works_before_google_is_configured(self):
        self.google_app.delete()

        response = self.client.get(reverse("login"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Continue with Google")
        self.assertContains(response, "Google sign-in has not been configured yet")

    def test_admin_can_sign_in_with_password(self):
        response = self.client.post(
            reverse("login"),
            {"email": "admin@example.com", "password": "testpass123"},
        )

        self.assertRedirects(response, reverse("admin_dashboard"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.admin.pk)

    def test_invalid_credentials_reopen_password_fallback(self):
        response = self.client.post(
            reverse("login"),
            {"email": "admin@example.com", "password": "incorrect"},
            follow=True,
        )

        self.assertContains(response, "Invalid username, email or password.")
        self.assertEqual(response.request["QUERY_STRING"], "method=password")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_dashboard_requires_authentication(self):
        response = self.client.get(reverse("admin_dashboard"))

        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('admin_dashboard')}",
        )

    def test_provisioned_user_reaches_workspace(self):
        _, _, cohort = self.create_cohort()
        user = CustomUser.objects.create_user(
            username="leader@example.com",
            email="leader@example.com",
        )
        CohortMembership.objects.create(
            user=user,
            cohort=cohort,
            role=CohortMembership.COMMUNITY_LEADER,
        )
        self.client.force_login(user)

        response = self.client.get(reverse("role-redirect"))

        self.assertRedirects(response, reverse("workspace_home"))

    def test_member_can_sign_in_by_username_or_email_without_google(self):
        self.google_app.delete()
        member = self.create_member()
        member.username = "mentor.one"
        member.set_password("testpass123")
        member.save()
        for identifier in (member.username, member.email.upper()):
            with self.subTest(identifier=identifier):
                response = self.client.post(reverse("login"), {
                    "username": identifier, "password": "testpass123",
                })
                self.assertRedirects(response, reverse("workspace_home"))
                self.assertEqual(int(self.client.session["_auth_user_id"]), member.pk)
                self.assertEqual(self.client.get(reverse("admin_dashboard")).status_code, 403)
                self.client.logout()

    def test_scope_only_member_can_use_password(self):
        member = CustomUser.objects.create_user(
            username="regional", email="regional@example.com", password="testpass123",
        )
        ScopeMembership.objects.create(
            user=member, program=self.create_program(), role=CohortMembership.MENTOR,
        )
        response = self.client.post(reverse("login"), {
            "username": member.username, "password": "testpass123",
        })
        self.assertRedirects(response, reverse("workspace_home"))

    def test_password_does_not_override_provisioning(self):
        member = CustomUser.objects.create_user(
            username="participant", email="participant@example.com", password="testpass123",
        )
        credentials = {"username": member.username, "password": "testpass123"}
        self.client.post(reverse("login"), credentials)
        self.assertNotIn("_auth_user_id", self.client.session)
        location, _, cohort = self.create_cohort()
        CohortMembership.objects.create(user=member, cohort=cohort, role=CohortMembership.MENTEE)
        location.is_active = False
        location.save()
        self.client.post(reverse("login"), credentials)
        self.assertNotIn("_auth_user_id", self.client.session)
        location.is_active = True
        location.save()
        member.is_active = False
        member.save()
        self.client.post(reverse("login"), credentials)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_unprovisioned_user_is_not_authorized(self):
        user = CustomUser.objects.create_user(
            username="unknown@example.com",
            email="unknown@example.com",
        )

        self.assertFalse(user.is_authorized_user)

    def test_inactive_location_revokes_user_access(self):
        location, _, cohort = self.create_cohort()
        user = CustomUser.objects.create_user(
            username="inactive-location@example.com",
            email="inactive-location@example.com",
        )
        CohortMembership.objects.create(
            user=user,
            cohort=cohort,
            role=CohortMembership.MENTEE,
        )
        location.is_active = False
        location.save(update_fields=["is_active"])

        self.assertFalse(user.is_authorized_user)

    def test_google_adapter_accepts_only_provisioned_email(self):
        _, _, cohort = self.create_cohort()
        user = CustomUser.objects.create_user(
            username="mentee@example.com",
            email="mentee@example.com",
        )
        CohortMembership.objects.create(
            user=user,
            cohort=cohort,
            role=CohortMembership.MENTEE,
        )
        sociallogin = SimpleNamespace(
            is_existing=False,
            account=SimpleNamespace(extra_data={"email": user.email}),
            user=SimpleNamespace(email=user.email),
            connect=Mock(),
        )

        SocialAccountAdapter().pre_social_login(RequestFactory().get("/"), sociallogin)

        sociallogin.connect.assert_called_once()

        unknown_login = SimpleNamespace(
            is_existing=False,
            account=SimpleNamespace(extra_data={"email": "unknown@example.com"}),
            user=SimpleNamespace(email="unknown@example.com"),
            connect=Mock(),
        )
        with self.assertRaises(PermissionDenied):
            SocialAccountAdapter().pre_social_login(
                RequestFactory().get("/"),
                unknown_login,
            )

    def test_role_check_access_with_required_roles(self):
        _, _, cohort = self.create_cohort()
        user = CustomUser.objects.create_user(
            username="mentor@example.com",
            email="mentor@example.com",
        )
        CohortMembership.objects.create(
            user=user,
            cohort=cohort,
            role=CohortMembership.MENTOR,
        )
        request = RequestFactory().get("/")
        request.user = user

        # Allowed when holding the required role
        self.assertIsNone(
            check_access(request, required_roles=[CohortMembership.MENTOR])
        )
        # Denied when not holding the required role
        with self.assertRaises(PermissionDenied):
            check_access(request, required_roles=[CohortMembership.COMMUNITY_LEADER])

class PlatformCredentialsTests(PlatformTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)
        cohort = self.create_cohort()[2]
        self.data = {
            "username": "asha.nair", "email": "asha@example.com", "is_active": "on",
            "assignments": [f"{cohort.pk}:mentee"],
        }

    def test_provision_change_and_preserve_password(self):
        password = "Frosted-Canyon-79"
        response = self.client.post(reverse("platform_user_create"), {
            **self.data, "password1": password, "password2": password,
        })
        self.assertRedirects(response, reverse("platform_user_list"))
        member = CustomUser.objects.get(email=self.data["email"])
        self.assertTrue(member.check_password(password))
        url = reverse("platform_user_edit", args=[member.pk])
        self.assertNotContains(self.client.get(url), member.password)
        self.client.post(url, self.data)
        member.refresh_from_db()
        self.assertTrue(member.check_password(password))
        self.assertEqual(member.username, self.data["username"])
        new_password = "River-Birch-975"
        self.client.post(url, {**self.data, "password1": new_password, "password2": new_password})
        member.refresh_from_db()
        self.assertFalse(member.check_password(password))
        self.client.logout()
        response = self.client.post(reverse("login"), {
            "username": self.data["username"], "password": new_password,
        })
        self.assertRedirects(response, reverse("workspace_home"))

    def test_existing_google_only_user_can_be_given_a_password(self):
        member = self.create_member(email=self.data["email"])
        self.assertFalse(member.has_usable_password())
        password = "Maple-Creek-802"
        response = self.client.post(reverse("platform_user_edit", args=[member.pk]), {
            **self.data, "username": "", "password1": password, "password2": password,
        })
        self.assertRedirects(response, reverse("platform_user_list"))
        member.refresh_from_db()
        self.assertEqual(member.username, member.email)
        self.client.logout()
        response = self.client.post(reverse("login"), {"username": member.email, "password": password})
        self.assertRedirects(response, reverse("workspace_home"))

    def test_password_validation_and_identifier_conflicts(self):
        for fields, field in [
            ({"password1": "Blue-Stream-71"}, "password2"),
            ({"password1": "Blue-Stream-71", "password2": "other"}, "password2"),
            ({"password1": "123", "password2": "123"}, "password2"),
            ({"username": self.admin.email.upper()}, "username"),
            ({"username": self.admin.username.upper()}, "username"),
        ]:
            with self.subTest(field=field):
                response = self.client.post(reverse("platform_user_create"), {**self.data, **fields})
                self.assertIn(field, response.context["form"].errors)
                self.assertFalse(CustomUser.objects.filter(email=self.data["email"]).exists())
