from django.contrib import admin
from django.db.models import ProtectedError
from django.urls import reverse

from core.models import ChangeHistory, CohortMembership, CustomUser, MentorAssignment, log_change
from core.permissions import get_mentor_assigned_mentee_ids
from core.tests.base import PlatformTestCase


class SoftDeleteTests(PlatformTestCase):
    def setUp(self):
        super().setUp()
        self.location, self.chapter, self.cohort = self.create_cohort()
        self.term = self.cohort.terms.create(name="Discovery")
        self.member = self.create_member(cohort=self.cohort)
        self.client.force_login(self.admin)

    def test_parent_deactivation_suspends_access_without_changing_children(self):
        self.client.post(reverse("chapter_delete", args=[self.chapter.pk]))
        self.chapter.refresh_from_db()
        self.assertFalse(self.chapter.is_active)
        self.assertTrue(self.chapter.cohorts.get().is_active)
        self.assertTrue(self.member.cohort_memberships.get().is_active)
        self.assertFalse(self.member.active_role_codes)
        self.chapter.is_active = True
        self.chapter.save()
        self.assertEqual(self.member.active_role_codes, [CohortMembership.MENTEE])

    def test_bulk_user_delete_preserves_grants_membership_and_history(self):
        event = log_change(self.member, "update", "Term", self.term.name, "Changed")
        users = CustomUser.objects.filter(pk=self.member.pk)
        self.assertEqual(users.delete()[0], 1)
        self.assertEqual(users.delete()[0], 0)
        self.member.refresh_from_db()
        event.refresh_from_db()
        self.assertFalse(self.member.is_active)
        self.assertEqual(event.actor_id, self.member.pk)
        self.assertTrue(self.member.app_grants.get().is_active)
        self.assertTrue(self.member.cohort_memberships.get().is_active)
        with self.assertRaises(ProtectedError):
            ChangeHistory.objects.filter(pk=event.pk).delete()

    def test_admin_disables_cascade_delete_and_can_find_inactive_rows(self):
        self.admin.is_staff = self.admin.is_superuser = True
        self.admin.save()
        activity = self.term.activities.create(cohort=self.cohort, title="Teamwork")
        activity.delete()
        args = [activity.pk]
        self.assertEqual(self.client.get(reverse("admin:core_cohortactivity_change", args=args)).status_code, 200)
        self.assertEqual(self.client.post(reverse("admin:core_cohortactivity_delete", args=args)).status_code, 403)
        for model, model_admin in admin.site._registry.items():
            if model._meta.app_label == "core":
                self.assertFalse(model_admin.has_delete_permission(None))

    def test_activity_removed_from_timeline_but_kept_for_history(self):
        activity = self.term.activities.create(cohort=self.cohort, title="Teamwork")
        self.client.post(reverse("cohort_activity_delete", args=[self.cohort.pk, activity.pk]))
        activity.refresh_from_db()
        self.assertFalse(activity.is_active)
        self.assertFalse(self.term.activities.exists())
        page = self.client.get(reverse("cohort_timeline", args=[self.cohort.pk]))
        self.assertEqual(page.context["total_activities"], 0)
        self.assertTrue(ChangeHistory.objects.filter(
            entity_type="Activity", entity_id=activity.pk, action="deactivate",
        ).exists())

    def test_last_unassignment_does_not_restore_cohort_wide_access(self):
        mentor = self.create_member("mentor@example.org", CohortMembership.MENTOR, self.cohort)
        pair = MentorAssignment.objects.create(cohort=self.cohort, mentor=mentor, mentee=self.member)
        self.client.post(reverse("cohort_mentor_unassign", args=[self.cohort.pk, pair.pk]))
        self.assertEqual(get_mentor_assigned_mentee_ids(mentor, self.cohort), set())

    def test_work_and_responses_are_retained(self):
        for kind, work, answers in (
            ("task", self.term.tasks.create(title="Task"), "submissions"),
            ("question", self.term.questions.create(title="Question"), "responses"),
        ):
            with self.subTest(kind=kind):
                self.client.force_login(self.admin)
                records = getattr(work, answers)
                old = records.create(user=self.member, text_response="First")
                old.delete()
                new = records.create(user=self.member, text_response="Second")
                self.assertEqual(records.get(), new)
                args = [self.cohort.pk, self.term.pk, work.pk]
                self.client.post(reverse(f"cohort_term_{kind}_delete", args=args))
                work.refresh_from_db()
                old.refresh_from_db()
                self.assertFalse(work.is_active)
                self.assertFalse(old.is_active)
                self.assertEqual(old.text_response, "First")
                self.assertEqual(records.get().text_response, "Second")
                self.client.force_login(self.member)
                self.assertEqual(self.client.get(reverse(f"cohort_term_{kind}_detail", args=args)).status_code, 404)
