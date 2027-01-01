from datetime import date

from django.urls import reverse

from core.models import Chapter, Cohort, CohortMembership, CustomUser, Location
from core.tests.base import PlatformTestCase


class AdminConfigurationViewTests(PlatformTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def test_admin_can_create_location_chapter_and_cohort(self):
        self.client.post(
            reverse("location_create"),
            {"name": "Delhi", "is_active": "on"},
        )
        location = Location.objects.get(name="Delhi")

        self.client.post(
            reverse("chapter_create"),
            {"name": "Delhi Central", "location": location.pk, "is_active": "on"},
        )
        chapter = Chapter.objects.get(name="Delhi Central")

        response = self.client.post(
            reverse("cohort_create"),
            {
                "name": "Cohort 2027",
                "chapter": chapter.pk,
                "start_date": "2027-04-01",
                "end_date": "2028-04-01",
                "is_active": "on",
            },
        )

        self.assertRedirects(response, reverse("cohort_list"))
        cohort = Cohort.objects.get(name="Cohort 2027")
        self.assertEqual(cohort.end_date, date(2028, 4, 1))
        self.assertEqual(cohort.chapter, chapter)

    def test_cohort_accepts_explicit_end_date_and_rejects_earlier_one(self):
        _, chapter, _ = self.create_cohort()
        data = {"name": "Short", "chapter": chapter.pk, "start_date": "2027-04-01", "is_active": "on"}

        bad = self.client.post(reverse("cohort_create"), {**data, "end_date": "2027-03-01"})
        self.assertContains(bad, "must be after the start date")

        self.client.post(reverse("cohort_create"), {**data, "end_date": "2027-10-01"})
        self.assertEqual(Cohort.objects.get(name="Short").end_date, date(2027, 10, 1))

    def test_cohort_description_can_be_created_edited_and_cleared(self):
        _, chapter, _ = self.create_cohort()
        data = {
            "name": "New cohort",
            "chapter": chapter.pk,
            "start_date": "2027-04-01",
            "is_active": "on",
            "description": "A small group focused on community projects.",
        }
        response = self.client.post(reverse("cohort_create"), data)
        self.assertRedirects(response, reverse("cohort_list"))
        cohort = Cohort.objects.get(name="New cohort")
        self.assertEqual(cohort.description, data["description"])
        self.assertContains(self.client.get(reverse("cohort_list")), cohort.description)

        edit_url = reverse("cohort_edit", args=[cohort.pk])
        self.assertContains(self.client.get(edit_url), cohort.description)
        for description in ("Updated description", ""):
            response = self.client.post(edit_url, {**data, "description": description})
            self.assertRedirects(response, reverse("cohort_list"))
            cohort.refresh_from_db()
            self.assertEqual(cohort.description, description)

        response = self.client.post(edit_url, {**data, "description": "x" * 501})
        self.assertEqual(response.status_code, 200)
        self.assertIn("description", response.context["form"].errors)
        cohort.refresh_from_db()
        self.assertEqual(cohort.description, "")

    def test_admin_configuration_pages_render(self):
        _, _, cohort = self.create_cohort()
        user = self.create_dreams_user(
            username="listed@example.com",
            email="listed@example.com",
        )
        CohortMembership.objects.create(
            user=user,
            cohort=cohort,
            role=CohortMembership.MENTEE,
        )

        urls = (
            reverse("configuration_home"),
            reverse("location_list"),
            reverse("location_create"),
            reverse("chapter_list"),
            reverse("chapter_create"),
            reverse("cohort_list"),
            reverse("cohort_create"),
            reverse("platform_user_list"),
            reverse("platform_user_create"),
            reverse("platform_user_edit", args=[user.pk]),
        )
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_configuration_drawer_forms_and_validation(self):
        location, chapter, cohort = self.create_cohort()
        resources = (
            ("location", location),
            ("chapter", chapter), ("cohort", cohort),
        )
        for name, obj in resources:
            for url in (reverse(f"{name}_create"), reverse(f"{name}_edit", args=[obj.pk])):
                with self.subTest(url=url):
                    response = self.client.get(url, HTTP_X_FORM_DRAWER="true")
                    self.assertTemplateUsed(response, "components/forms/drawer_form.html")
                    self.assertContains(response, f'action="{url}"')
                    self.assertNotContains(response, "<!doctype html>")
                    self.assertNotContains(response, "> Cancel</a>")
                    invalid = self.client.post(url, {}, HTTP_X_FORM_DRAWER="true")
                    self.assertEqual(invalid.status_code, 200)
                    self.assertTrue(invalid.context["form"].errors)
                    self.assertTemplateUsed(invalid, "components/forms/drawer_form.html")

    def test_configuration_drawer_saves_and_keeps_success_message(self):
        location, chapter, _ = self.create_cohort()
        resources = (
            ("location", Location, {"name": "Drawer location"}),
            ("chapter", Chapter, {"name": "Drawer chapter", "location": location.pk}),
            ("cohort", Cohort, {"name": "Drawer cohort", "chapter": chapter.pk, "start_date": "2027-01-01"}),
        )
        for name, model, data in resources:
            with self.subTest(resource=name):
                response = self.client.post(reverse(f"{name}_create"), data, HTTP_X_FORM_DRAWER="true")
                self.assertEqual(response.json(), {"saved": True})
                obj = model.objects.get(name=data["name"])
                if name == "cohort":
                    page = self.client.get(reverse("cohort_list"))
                    setup = reverse("cohort_manage", args=[obj.pk])
                    self.assertContains(page, f'href="{setup}">Set up cohort</a>')
                data = {**data, "name": data["name"] + " edited"}
                response = self.client.post(reverse(f"{name}_edit", args=[obj.pk]), data, HTTP_X_FORM_DRAWER="true")
                self.assertEqual(response.json(), {"saved": True})
                obj.refresh_from_db()
                self.assertEqual(obj.name, data["name"])
                page = self.client.get(reverse(f"{name}_list"))
                self.assertContains(page, f"{name.capitalize()} updated successfully.")

    def test_location_deactivation_retains_children(self):
        location, _, _ = self.create_cohort()

        response = self.client.post(
            reverse("location_delete", args=[location.pk]),
            follow=True,
        )

        self.assertContains(response, "Location deactivated")
        location.refresh_from_db()
        self.assertFalse(location.is_active)
        self.assertTrue(location.chapters.get().is_active)

    def test_default_duration_can_be_configured(self):
        self.client.post(reverse("dreams_settings"), {"duration_months": "12"})
        self.assertEqual(self.create_cohort()[2].end_date, date(2027, 6, 1))

    def test_list_pages_omit_program_filter(self):
        self.create_cohort()
        for name in ("location_list", "chapter_list", "cohort_list", "platform_user_list"):
            with self.subTest(page=name):
                self.assertNotContains(self.client.get(reverse(name)), "data-filter-program")

    def test_non_admin_cannot_access_configuration(self):
        _, _, cohort = self.create_cohort()
        user = self.create_dreams_user(
            username="user@example.com",
            email="user@example.com",
        )
        CohortMembership.objects.create(
            user=user,
            cohort=cohort,
            role=CohortMembership.MENTEE,
        )
        self.client.force_login(user)

        response = self.client.get(reverse("configuration_home"))

        self.assertEqual(response.status_code, 403)

    def test_admin_can_provision_user_with_multiple_roles(self):
        _, _, cohort = self.create_cohort()

        response = self.client.post(
            reverse("platform_user_create"),
            {
                "first_name": "Asha",
                "last_name": "Nair",
                "email": "ASHA@example.com",
                "is_active": "on",
                "assignments": [
                    f"{cohort.pk}:{CohortMembership.COMMUNITY_LEADER}",
                    f"{cohort.pk}:{CohortMembership.MENTOR}",
                ],
            },
        )

        self.assertRedirects(response, reverse("platform_user_list"))
        user = CustomUser.objects.get(email="asha@example.com")
        self.assertFalse(user.has_usable_password())
        self.assertEqual(
            set(user.cohort_memberships.values_list("role", flat=True)),
            {CohortMembership.COMMUNITY_LEADER, CohortMembership.MENTOR},
        )
        self.assertTrue(user.is_authorized_user)

    def test_admin_cannot_provision_user_with_overlong_email(self):
        _, _, cohort = self.create_cohort()
        overlong_email = f"{'a' * 145}@example.com"  # 157 characters

        response = self.client.post(
            reverse("platform_user_create"),
            {
                "first_name": "Test",
                "last_name": "Long",
                "email": overlong_email,
                "is_active": "on",
                "assignments": [f"{cohort.pk}:{CohortMembership.MENTEE}"],
            },
        )
        self.assertContains(response, "Email address cannot exceed 150 characters.")
        self.assertFalse(CustomUser.objects.filter(email=overlong_email).exists())

    def test_editing_user_deactivates_previous_role_assignments(self):
        _, _, cohort = self.create_cohort()
        user = self.create_dreams_user(
            username="person@example.com",
            email="person@example.com",
        )
        CohortMembership.objects.create(
            user=user,
            cohort=cohort,
            role=CohortMembership.MENTEE,
        )

        response = self.client.post(
            reverse("platform_user_edit", args=[user.pk]),
            {
                "first_name": "Person",
                "last_name": "One",
                "email": user.email,
                "is_active": "on",
                "assignments": [f"{cohort.pk}:{CohortMembership.MENTOR}"],
            },
        )

        self.assertRedirects(response, reverse("platform_user_list"))
        self.assertEqual(
            list(user.cohort_memberships.filter(is_active=True).values_list("role", flat=True)),
            [CohortMembership.MENTOR],
        )
        self.assertTrue(user.cohort_memberships.filter(role=CohortMembership.MENTEE, is_active=False).exists())


class CohortManageTests(PlatformTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)
        _, _, self.cohort = self.create_cohort()
        self.person = self.create_dreams_user(
            username="p@example.com", email="p@example.com", first_name="Pat"
        )

    def manage_url(self):
        return reverse("cohort_manage", args=[self.cohort.pk])

    def test_manage_page_lists_members_and_is_linked_from_cohort_list(self):
        self.create_member("member@example.com", cohort=self.cohort)
        self.assertContains(self.client.get(self.manage_url()), "member@example.com")
        self.assertContains(self.client.get(reverse("cohort_list")), self.manage_url())

    def test_cohort_list_links_and_actions_target_the_row_cohort(self):
        response = self.client.get(reverse("cohort_list"))
        pk = self.cohort.pk
        self.assertContains(response, f'popovertarget="cohort-options-{pk}"', count=1)
        self.assertContains(response, f'id="cohort-options-{pk}" popover', count=1)
        for route in ("cohort_detail", "tracker", "cohort_edit", "cohort_timeline", "cohort_settings"):
            self.assertContains(response, f'href="{reverse(route, args=[pk])}"')
        self.assertContains(response, f'href="{self.manage_url()}#members"')
        self.assertContains(response, f'action="{reverse("cohort_status", args=[pk])}"')

    def test_admin_can_add_member_and_duplicate_is_rejected(self):
        data = {"user": self.person.pk, "role": CohortMembership.MENTOR}
        self.assertRedirects(self.client.post(self.manage_url(), data), self.manage_url())
        self.assertTrue(self.person.is_authorized_user)

        response = self.client.post(self.manage_url(), data)
        self.assertContains(response, "already a Mentor")
        self.assertEqual(self.cohort.memberships.count(), 1)

    def test_toggle_and_remove_membership(self):
        membership = CohortMembership.objects.create(
            user=self.person, cohort=self.cohort, role=CohortMembership.MENTEE
        )
        self.client.post(reverse("cohort_member_toggle", args=[self.cohort.pk, membership.pk]))
        membership.refresh_from_db()
        self.assertFalse(membership.is_active)

        # Adding the same role again reactivates it instead of duplicating.
        self.client.post(self.manage_url(), {"user": self.person.pk, "role": CohortMembership.MENTEE})
        membership.refresh_from_db()
        self.assertTrue(membership.is_active)

        self.client.post(reverse("cohort_member_remove", args=[self.cohort.pk, membership.pk]))
        membership.refresh_from_db()
        self.assertFalse(membership.is_active)

    def test_membership_of_another_cohort_cannot_be_changed(self):
        other = Cohort.objects.create(
            name="Other", chapter=self.cohort.chapter, start_date=date(2026, 7, 1)
        )
        membership = CohortMembership.objects.create(
            user=self.person, cohort=other, role=CohortMembership.MENTEE
        )
        response = self.client.post(
            reverse("cohort_member_remove", args=[self.cohort.pk, membership.pk])
        )
        self.assertEqual(response.status_code, 404)


class CohortMemberSelectTests(PlatformTestCase):
    def test_user_options_are_grouped_by_location_link(self):
        self.client.force_login(self.admin)
        _, _, cohort = self.create_cohort()
        linked = self.create_member("linked@example.com", cohort=cohort)
        stranger = self.create_dreams_user(username="s@example.com", email="s@example.com")

        html = self.client.get(reverse("cohort_manage", args=[cohort.pk])).content.decode()

        self.assertIn('data-group="Linked to Kochi"', html)
        self.assertIn("linked@example.com", html)
        self.assertIn('data-group="Other users"', html)
        self.assertLess(html.index("linked@example.com"), html.index("s@example.com"))
        self.assertIn("Already in this cohort: Mentee", html)


class UserAssignmentOptionsTests(PlatformTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def test_only_active_location_cohorts_are_offered(self):
        _, _, active = self.create_cohort()
        location = Location.objects.create(name="Hidden", is_active=False)
        chapter = Chapter.objects.create(name="Hidden Chapter", location=location)
        hidden = Cohort.objects.create(name="Hidden Cohort", chapter=chapter, start_date=date(2026, 1, 1))

        html = self.client.get(reverse("platform_user_create")).content.decode()

        self.assertIn(f'value="{active.pk}:mentee"', html)
        self.assertNotIn(f'value="{hidden.pk}:mentee"', html)
        self.assertIn("Kochi", html)
        self.assertNotIn("data-picker-program", html)

    def test_existing_assignment_stays_listed_when_its_location_is_inactive(self):
        _, _, cohort = self.create_cohort()
        user = self.create_member("kept@example.com", cohort=cohort)
        cohort.chapter.location.is_active = False
        cohort.chapter.location.save()

        html = self.client.get(reverse("platform_user_edit", args=[user.pk])).content.decode()

        self.assertIn(f'value="{cohort.pk}:mentee" checked', html)
