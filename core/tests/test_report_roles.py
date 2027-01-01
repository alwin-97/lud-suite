from django.urls import reverse

from core.models import CohortActivity, CohortMembership, UserActivityReport
from core.tests.base import PlatformTestCase


class ReportRoleTests(PlatformTestCase):
    def setUp(self):
        super().setUp()
        self.cohort = self.create_cohort()[2]
        self.member = self.create_member(cohort=self.cohort)
        self.url = reverse("user_activity_report", args=[self.member.pk])
        self.create = reverse("user_activity_report_create", args=[self.member.pk])
        self.client.force_login(self.admin)
        self.mentee_report = self.member.activity_reports.create(
            cohort=self.cohort, title="Learning notes", hours_spent=2, summary="Practice",
        )
        self.mentor = self.member.cohort_memberships.create(
            cohort=self.cohort, role=CohortMembership.MENTOR,
        )
        self.mentor_report = self.member.activity_reports.create(
            cohort=self.cohort, role=self.mentor.role, title="Mentoring notes", hours_spent=5,
        )

    def test_role_switch_hides_old_reports_from_admin_and_workspace(self):
        self.mentor.is_active = False
        self.mentor.save()
        for viewer in (self.admin, self.member):
            self.client.force_login(viewer)
            response = self.client.get(self.url)
            self.assertContains(response, self.mentee_report.title)
            self.assertNotContains(response, self.mentor_report.title)
            self.assertEqual(response.context["total_hours"], 2)
            self.assertEqual(self.client.get(self.url, {"role": "mentor"}).status_code, 403)
            for action in ("edit", "review", "delete"):
                url = reverse(f"user_activity_report_{action}", args=[self.member.pk, self.mentor_report.pk])
                self.assertEqual(self.client.post(url).status_code, 403)
        self.assertNotContains(self.client.get(reverse("workspace_home")), self.mentor_report.title)
        self.mentor.is_active = True
        self.mentor.save()
        self.assertContains(self.client.get(self.url), self.mentor_report.title)

    def test_deactivation_preserves_report_and_excludes_it_from_hours(self):
        args = [self.member.pk, self.mentor_report.pk]
        self.assertRedirects(self.client.post(reverse("user_activity_report_delete", args=args)), self.url)
        self.mentor_report.refresh_from_db()
        self.assertFalse(self.mentor_report.is_active)
        self.assertEqual(self.mentor_report.hours_spent, 5)
        self.assertEqual(self.client.get(self.url).context["total_hours"], 2)
        self.assertEqual(self.client.get(reverse("user_activity_report_edit", args=args)).status_code, 404)

    def test_multiple_roles_are_scoped_to_their_own_cohort(self):
        other = self.create_cohort(name="Another cohort")[2]
        self.member.cohort_memberships.create(cohort=other, role=CohortMembership.MENTEE)
        self.member.activity_reports.create(cohort=other, title="Other notes", role="mentor")
        self.assertEqual(self.client.get(self.url).context["total_reports"], 2)
        response = self.client.get(self.url, {"role": "mentor"})
        self.assertEqual(response.context["reports"], [self.mentor_report])
        self.assertEqual(response.context["total_hours"], 5)
        self.assertNotContains(response, "Platform Activity Trail")
        mentor = self.create_member("coach@example.org", CohortMembership.MENTOR, self.cohort)
        self.client.force_login(mentor)
        self.assertEqual(self.client.get(self.url).context["reports"], [self.mentee_report])

    def test_form_requires_a_matching_active_role(self):
        term = self.cohort.terms.create(name="Research")
        activity = CohortActivity.objects.create(
            cohort=self.cohort, term=term, title="Coaching", target_audience="mentors",
        )
        data = dict(cohort=self.cohort.pk, title="Practice", report_date="2026-12-01",
                    progress_status="completed", status="submitted", summary="Summary", hours_spent=1)
        for role in ("", "community_leader"):
            invalid = self.client.post(self.create, {**data, "role": role})
            self.assertIn("role", invalid.context["form"].errors)
        invalid = self.client.post(self.create, {**data, "role": "mentee", "activity": activity.pk})
        self.assertIn("activity", invalid.context["form"].errors)
        response = self.client.post(self.create, {**data, "role": "mentor"}, HTTP_X_FORM_DRAWER="true")
        self.assertEqual(response.json(), {"saved": True})
        self.assertEqual(UserActivityReport.objects.get(title="Practice").role, "mentor")
