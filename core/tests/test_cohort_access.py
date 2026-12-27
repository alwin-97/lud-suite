from unittest.mock import patch

from django.urls import reverse

from core.models import (
    ChangeHistory, CohortMembership, QuestionResponse, RolePermission, TaskSubmission,
    Term, TermQuestion, TermTask, UserActivityReport,
)
from core.tests.base import PlatformTestCase


class CohortAccessTests(PlatformTestCase):
    def setUp(self):
        super().setUp()
        self.cohort = self.create_cohort()[2]
        self.other = self.create_cohort(name="Other")[2]
        self.member = self.create_member(cohort=self.cohort)
        self.mentor = self.create_member("mentor@example.com", CohortMembership.MENTOR, self.cohort)
        self.term = Term.objects.create(cohort=self.cohort, name="Term")
        self.task = TermTask.objects.create(term=self.term, title="Restricted research task")
        self.question = TermQuestion.objects.create(term=self.term, title="Archived reflections question")
        self.urls = [
            reverse(f"cohort_term_{kind}_detail", args=[self.cohort.pk, self.term.pk, obj.pk])
            for kind, obj in [("task", self.task), ("question", self.question)]
        ]
        self.client.force_login(self.member)

    def assert_work_denied(self, status):
        for url in self.urls:
            self.assertEqual(self.client.get(url).status_code, status)
            self.assertEqual(self.client.post(url, {"text_response": "Answer"}).status_code, status)
        self.assertFalse(TaskSubmission.objects.exists())
        self.assertFalse(QuestionResponse.objects.exists())

    def test_unrelated_member_cannot_view_or_submit(self):
        self.client.force_login(self.create_member("outside@example.com", cohort=self.other))
        self.assert_work_denied(403)

    def test_inactive_parent_revokes_access(self):
        program = self.cohort.chapter.location.program
        program.is_active = False
        program.save()
        self.assert_work_denied(403)
        url = reverse("user_activity_report", args=[self.member.pk])
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_audience_and_inactive_work_are_enforced_on_lists_and_detail(self):
        self.task.target_audience = "mentors"
        self.task.save()
        self.question.is_active = False
        self.question.save()
        self.assert_work_denied(404)
        for url in [reverse("workspace_home"),
                    reverse("cohort_term_detail", args=[self.cohort.pk, self.term.pk])]:
            response = self.client.get(url)
            self.assertNotContains(response, self.task.title)
            self.assertNotContains(response, self.question.title)

    def test_disabled_read_permission_blocks_submission(self):
        for resource in ("tasks", "questions"):
            RolePermission.objects.update_or_create(
                role=CohortMembership.MENTEE, resource=resource, defaults={"can_read": False}
            )
        self.assert_work_denied(403)

    def test_mentor_scope_does_not_follow_participant_to_another_cohort(self):
        for user in (self.member, self.mentor):
            CohortMembership.objects.create(user=user, cohort=self.other, role=CohortMembership.MENTEE)
        report = UserActivityReport.objects.create(
            user=self.member, cohort=self.other, title="Other report", summary="Private summary"
        )
        ChangeHistory.objects.create(
            actor=self.member, cohort=self.other, action=ChangeHistory.Action.CREATE,
            entity_name="Other history", description="Private event",
        )
        self.client.force_login(self.mentor)
        url = reverse("user_activity_report", args=[self.member.pk])
        response = self.client.get(url)
        self.assertNotContains(response, report.title)
        self.assertNotContains(response, "Private event")
        self.assertEqual(self.client.get(url, {"cohort": self.other.pk}).status_code, 403)
        create = reverse("user_activity_report_create", args=[self.member.pk])
        form = self.client.get(create).context["form"]
        self.assertEqual(list(form.fields["cohort"].queryset), [self.cohort])
        response = self.client.post(create, {
            "cohort": self.other.pk, "title": "Wrong cohort", "report_date": "2026-07-01",
            "hours_spent": "1", "status": "submitted", "progress_status": "completed",
            "summary": "Work",
        })
        self.assertIn("cohort", response.context["form"].errors)
        self.assertEqual(UserActivityReport.objects.count(), 1)
        workspace = self.client.get(reverse("workspace_home"))
        rows = workspace.context["mentor_mentees"]
        self.assertEqual([(m.cohort_id, m.report_count) for m in rows], [(self.cohort.pk, 0)])

    def test_failed_audit_rolls_back_review(self):
        submission = TaskSubmission.objects.create(task=self.task, user=self.member, text_response="Work")
        url = reverse("task_submission_review", args=[
            self.cohort.pk, self.term.pk, self.task.pk, submission.pk,
        ])
        self.client.force_login(self.mentor)
        with patch("core.views.tasks_questions.log_change", side_effect=RuntimeError("audit failed")):
            with self.assertRaisesRegex(RuntimeError, "audit failed"):
                self.client.post(url, {"status": "approved", "score": "90", "feedback": "Good"})
        submission.refresh_from_db()
        self.assertEqual(submission.status, TaskSubmission.Status.SUBMITTED)
        self.assertIsNone(submission.reviewed_by)
