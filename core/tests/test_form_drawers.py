from django.urls import reverse

from core.models import Term, TermQuestion, TermTask
from core.tests.base import PlatformTestCase


class FormDrawerTests(PlatformTestCase):
    headers = {"HTTP_X_FORM_DRAWER": "true"}

    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)
        self.cohort = self.create_cohort()[2]
        self.member = self.create_member(cohort=self.cohort)
        self.term = Term.objects.create(cohort=self.cohort, name="First", sequence=1)
        self.task = TermTask.objects.create(term=self.term, title="Write about the visit")
        self.question = TermQuestion.objects.create(term=self.term, title="What did you learn?")

    def test_drawer_links_also_work_as_standalone_pages(self):
        cohort = self.cohort.pk
        term = self.term.pk
        for name, args in (
            ("platform_user_create", []),
            ("platform_user_edit", [self.member.pk]),
            ("cohort_term_create", [cohort]),
            ("cohort_term_edit", [cohort, term]),
            ("cohort_member_reallocate", [cohort, self.cohort.memberships.get().pk]),
            ("cohort_term_task_create", [cohort, term]),
            ("cohort_term_task_edit", [cohort, term, self.task.pk]),
            ("cohort_term_question_create", [cohort, term]),
            ("cohort_term_question_edit", [cohort, term, self.question.pk]),
            ("user_activity_report_create", [self.member.pk]),
        ):
            with self.subTest(view=name):
                url = reverse(name, args=args)
                self.assertTemplateUsed(self.client.get(url), "core/admin/form.html")
                response = self.client.get(url, **self.headers)
                self.assertTemplateUsed(response, "components/forms/drawer_form.html")
                self.assertContains(response, f'action="{url}"')
                self.assertNotContains(response, "<!doctype html>")

    def test_activity_keeps_selected_term_after_validation(self):
        second = Term.objects.create(cohort=self.cohort, name="Second", sequence=2)
        url = reverse("cohort_activity_create", args=[self.cohort.pk]) + f"?term={second.pk}"
        response = self.client.get(url, **self.headers)
        self.assertEqual(response.context["form"]["term"].value(), second.pk)
        invalid = self.client.post(url, {"term": second.pk}, **self.headers)
        self.assertContains(invalid, f'action="{url}"')
        self.assertTrue(invalid.context["form"].errors)

    def test_term_save_and_inline_validation(self):
        url = reverse("cohort_term_edit", args=[self.cohort.pk, self.term.pk])
        response = self.client.post(url, {"name": "Updated", "sequence": 1, "is_active": "on"}, **self.headers)
        self.assertEqual(response.json(), {"saved": True})
        self.term.refresh_from_db()
        self.assertEqual(self.term.name, "Updated")
        for name in ("cohort_manage", "cohort_mentor_allocate"):
            response = self.client.post(reverse(name, args=[self.cohort.pk]), {}, **self.headers)
            self.assertTrue(response.json()["errors"])

    def test_member_can_submit_and_resubmit_without_admin_access(self):
        self.client.force_login(self.member)
        url = reverse("cohort_term_task_detail", args=[self.cohort.pk, self.term.pk, self.task.pk])
        self.assertContains(self.client.get(url), "data-inline-drawer")
        self.assertTrue(self.client.post(url, {}, **self.headers).json()["errors"])
        for text in ("First attempt", "Revised work"):
            response = self.client.post(url, {"text_response": text}, **self.headers)
            self.assertEqual(response.json(), {"saved": True})
            self.assertEqual(self.task.submissions.get().text_response, text)
        denied = self.client.post(reverse("platform_user_create"), {}, **self.headers)
        self.assertIn(denied.status_code, (302, 403))

    def test_review_errors_and_zero_score(self):
        submission = self.task.submissions.create(user=self.member, text_response="My work")
        args = [self.cohort.pk, self.term.pk, self.task.pk]
        url = reverse("task_submission_review", args=[*args, submission.pk])
        self.assertTrue(self.client.post(url, {}, **self.headers).json()["errors"])
        response = self.client.post(url, {"status": "reviewed", "score": 0}, **self.headers)
        self.assertEqual(response.json(), {"saved": True})
        submission.refresh_from_db()
        self.assertEqual(submission.score, 0)
        detail = self.client.get(reverse("cohort_term_task_detail", args=args))
        self.assertContains(detail, "Review work by member@example.com")
