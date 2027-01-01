from io import BytesIO

from django.test import Client
from django.urls import reverse
from openpyxl import load_workbook

from core.models import CohortMembership as Role, EvaluationMeasure, MenteeEvaluation, MenteeObservation, MentorAssignment
from core.tests.base import PlatformTestCase


class TrackerTests(PlatformTestCase):
    drawer = {"HTTP_X_FORM_DRAWER": "true"}

    def setUp(self):
        super().setUp()
        self.c = self.create_cohort()[2]
        self.t = self.c.terms.create(name="Discovery")
        self.mentor = self.create_member("mentor@example.org", Role.MENTOR, self.c)
        self.child = self.create_member(cohort=self.c)
        self.child.grade, self.child.school = "7", "Hill School"
        self.child.save()
        self.other = self.create_member("other@example.org", cohort=self.c)
        self.pair = MentorAssignment.objects.create(cohort=self.c, mentor=self.mentor, mentee=self.child)
        second = self.create_member("second@example.org", Role.MENTOR, self.c)
        MentorAssignment.objects.create(cohort=self.c, mentor=second, mentee=self.other)
        self.mentor_clients = {self.child.pk: Client(), self.other.pk: Client()}
        self.mentor_clients[self.child.pk].force_login(self.mentor)
        self.mentor_clients[self.other.pk].force_login(second)
        self.page = reverse("tracker", args=[self.c.pk])
        self.evaluate = reverse("evaluation_create", args=[self.c.pk, self.t.pk])
        self.configure = reverse("measure_import", args=[self.c.pk, self.t.pk])
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(self.configure, {"source": "year-1"}, **self.drawer).json(), {"saved": True})

    def score(self, data):
        """Save an evaluation as the mentee's own mentor."""
        response = self.mentor_clients[data["mentee"]].post(self.evaluate, data, **self.drawer)
        self.assertEqual(response.json(), {"saved": True})

    def payload(self):
        response = self.mentor_clients[self.child.pk].get(self.evaluate, **self.drawer)
        form = response.context["form"]
        return {
            "mentee": self.child.pk, "date": "2026-06-10", "session_type": "camp",
            "topic": "Teamwork", "beginning_mood": "Okay", "ending_mood": "Happy",
            "remarks": "A useful observation", "action_plan": "Follow up next week",
            "rubric": form.initial["rubric"],
            **{f"score_{m.pk}": i for i, m in enumerate(self.t.measures.all(), 1)},
        }

    def test_backdated_evaluation_notice_opens_the_saved_session(self):
        self.client.force_login(self.mentor)
        data = self.payload()
        for _ in range(10):
            self.client.post(self.evaluate, data, **self.drawer)
        self.client.post(self.evaluate, {**data, "date": "2026-05-01"}, **self.drawer)
        record = self.t.evaluations.latest("pk")
        destination = reverse("tracker", args=[self.c.pk], query={
            "term": self.t.pk, "mentee": self.child.pk, "page": 2,
        }, fragment=f"session-{record.pk}")
        page = self.client.get(reverse("workspace_home"))
        self.assertContains(page, f'href="{destination.replace("&", "&amp;")}">View evaluation</a>')
        self.assertContains(self.client.get(destination), f'id="session-{record.pk}"')

    def test_scoring_guidance_follows_access_and_setup(self):
        self.t.measures.all().update(is_active=False)
        self.assertContains(self.client.get(self.page), "Set up measures")
        self.client.force_login(self.mentor)
        self.assertContains(self.client.get(self.page), "activate evaluation measures")
        self.pair.deactivate()
        self.assertContains(self.client.get(self.page), "assign you an active mentee")
        self.client.force_login(self.child)
        self.assertNotContains(self.client.get(self.page), "Set up measures")

    def test_term_deactivation_keeps_evaluations_and_restores_access(self):
        data = self.payload()
        self.score(data)
        record = self.t.evaluations.get()
        self.client.post(reverse("cohort_term_delete", args=[self.c.pk, self.t.pk]))
        self.t.refresh_from_db()
        self.assertFalse(self.t.is_active)
        self.assertEqual(self.t.evaluations.get(), record)
        self.client.force_login(self.child)
        self.assertNotContains(self.client.get(self.page), data["remarks"])
        self.t.is_active = True
        self.t.save()
        self.assertContains(self.client.get(self.page), data["remarks"])

    def test_assigned_only_and_repeated_sessions(self):
        self.client.force_login(self.mentor)
        data = self.payload()
        invalid = self.client.post(self.evaluate, {**data, "mentee": self.other.pk})
        self.assertIn("mentee", invalid.context["form"].errors)
        key = next(key for key in data if key.startswith("score_"))
        for score in ("", 0, 6):
            invalid = self.client.post(self.evaluate, {**data, key: score})
            self.assertIn(key, invalid.context["form"].errors)
        self.assertFalse(MenteeEvaluation.objects.exists())
        for _ in range(2):
            self.assertEqual(self.client.post(self.evaluate, data, **self.drawer).json(), {"saved": True})
        self.assertEqual(self.t.evaluations.count(), 2)
        record = self.t.evaluations.first()
        self.assertEqual((record.grade, record.school, record.mentor, record.average), ("7", "Hill School", self.mentor, 3))
        result = self.client.get(self.page, {"tab": "progress"})
        self.assertEqual(result.context["completion"], [(self.mentor, 1, 1)])
        self.assertContains(result, "3.00")
        self.pair.delete()
        self.assertEqual(self.client.get(self.evaluate).status_code, 403)
        self.assertNotContains(self.client.get(self.page), data["remarks"])

    def test_mentee_sees_only_own_feedback_and_exports(self):
        data = self.payload()
        self.score(data)
        self.score({**data, "mentee": self.other.pk, "remarks": "Other feedback"})
        self.client.force_login(self.child)
        page = self.client.get(self.page)
        self.assertContains(page, data["remarks"])
        self.assertContains(page, data["action_plan"])
        self.assertNotContains(page, "Other feedback")
        self.assertEqual(self.client.get(self.page, {"mentee": self.other.pk, "export": "xlsx"}).status_code, 404)
        self.assertEqual(self.client.get(self.evaluate).status_code, 403)
        self.assertEqual(self.client.post(self.configure, {"source": "year-2"}).status_code, 403)
        sheet = load_workbook(BytesIO(self.client.get(self.page, {"export": "xlsx"}).content)).active
        self.assertEqual(sheet.max_row, 4)
        self.assertEqual(sheet["O4"].value, 3)
        self.assertEqual(sheet["P4"].value, data["remarks"])
        self.assertTrue(self.client.get(self.page, {"export": "pdf"}).content.startswith(b"%PDF"))

    def test_whole_cohort_import_and_conflicts_are_atomic(self):
        destination = self.create_cohort(name="Destination")[2]
        url = reverse("tracker_import", args=[destination.pk])
        self.score(self.payload())
        response = self.client.post(url, {"source": self.c.pk}, **self.drawer)
        self.assertEqual(response.json(), {"saved": True})
        term = destination.terms.get()
        self.assertEqual(term.measures.count(), 5)
        self.assertFalse(term.evaluations.exists())
        self.t.measures.update(rating_1="Changed")
        self.assertNotEqual(term.measures.first().rating_1, "Changed")
        self.assertNotEqual(self.t.evaluations.get().ratings[0]["description"], "Changed")
        invalid = self.client.post(url, {"source": "dreams"})
        self.assertIn("source", invalid.context["form"].errors)
        self.assertEqual(destination.terms.count(), 1)
        self.assertEqual(term.measures.count(), 5)

    def test_import_dreams_and_preserve_existing_term(self):
        new = self.create_cohort(name="New")[2]
        existing = new.terms.create(name="Orientation")
        self.client.post(reverse("tracker_import", args=[new.pk]), {"source": "dreams"})
        self.assertEqual(new.terms.count(), 3)
        self.assertEqual(EvaluationMeasure.objects.filter(term__cohort=new).count(), 15)
        self.assertEqual(existing.measures.count(), 5)
        self.assertFalse(existing.measures.filter(rating_5="").exists())

    def test_access_and_cohort_reactivation(self):
        status = reverse("cohort_status", args=[self.c.pk])
        for role, configure in ((Role.COMMUNITY_LEADER, 200), (Role.SENIOR_MEMBER, 403)):
            person = self.create_member(f"{role}@example.org", role, self.c)
            self.client.force_login(person)
            self.assertEqual(self.client.get(self.configure).status_code, configure)
            self.assertEqual(self.client.get(self.evaluate).status_code, 403)
            self.assertEqual(self.client.post(status, {"active": "no"}).status_code, 403)
        self.client.force_login(self.admin)
        self.score(self.payload())
        mentor = self.mentor_clients[self.child.pk]
        self.assertEqual(mentor.get(self.evaluate).status_code, 200)
        self.client.post(status, {"active": "no"})
        self.assertEqual(mentor.get(self.evaluate).status_code, 403)
        self.client.force_login(self.child)
        self.assertEqual(self.client.get(self.page).status_code, 403)
        self.client.force_login(self.admin)
        self.client.post(status, {"active": "yes"})
        self.client.force_login(self.child)
        self.assertContains(self.client.get(self.page), "A useful observation")

    def test_manual_configuration_and_stale_form(self):
        data = self.payload()
        url = reverse("measure_create", args=[self.c.pk, self.t.pk])
        fields = dict(name="Cooperation", guidance="Shares materials", sequence=6, is_active="on",
                      **{f"rating_{i}": f"Behavior {i}" for i in range(1, 6)})
        self.assertEqual(self.client.post(url, fields, **self.drawer).json(), {"saved": True})
        self.assertContains(self.mentor_clients[self.child.pk].post(self.evaluate, data), "measures changed")
        measure = self.t.measures.get(name="Cooperation")
        fields.pop("is_active")
        edit = reverse("measure_edit", args=[self.c.pk, self.t.pk, measure.pk])
        self.client.post(edit, fields)
        measure.refresh_from_db()
        self.assertFalse(measure.is_active)
        self.assertFalse(self.t.evaluations.exists())

    def test_workspace_scoring_and_role_scoped_observations(self):
        self.client.force_login(self.mentor)
        link = self.evaluate + f"?mentee={self.child.pk}"
        self.assertContains(self.client.get(reverse("workspace_home")), link)
        page = self.client.get(link, **self.drawer)
        self.assertContains(page, 'role="radiogroup"', count=5)
        self.assertContains(page, 'type="radio"', count=25)
        self.assertEqual(self.client.get(self.evaluate, {"mentee": self.other.pk}).status_code, 404)
        measure = self.t.measures.first()
        note = "Invited a quieter teammate to share."
        data = {**self.payload(), f"observation_{measure.pk}": note}
        self.assertEqual(self.client.post(link, data, **self.drawer).json(), {"saved": True})
        self.assertEqual(self.t.evaluations.get().ratings[0]["observation"], note)
        senior = self.create_member("senior@example.org", Role.SENIOR_MEMBER, self.c)
        leader = self.create_member("leader@example.org", Role.COMMUNITY_LEADER, self.c)
        for viewer in [self.child, self.mentor, senior, leader, self.admin]:
            self.client.force_login(viewer)
            response = self.client.get(self.page, {"mentee": self.child.pk})
            self.assertContains(response, note)
            self.assertContains(response, "A useful observation")
            self.assertContains(response, "1/5")
        sheet = load_workbook(BytesIO(self.client.get(self.page, {"export": "xlsx"}).content)).active
        self.assertEqual(sheet["J4"].comment.text, note)
        self.assertTrue(self.client.get(self.page, {"export": "pdf"}).content.startswith(b"%PDF"))
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(self.page), note)
        self.assertEqual(self.client.get(self.page, {"mentee": self.other.pk}).status_code, 200)
        unrelated = self.create_member("unrelated@example.org", Role.MENTOR, self.c)
        self.client.force_login(unrelated)
        self.assertNotContains(self.client.get(self.page), note)
        self.assertNotContains(self.client.get(reverse("workspace_home")), link)

    def test_cohort_observations_drawer_is_filtered_and_permission_scoped(self):
        url = reverse("cohort_observations", args=[self.c.pk])
        self.assertContains(self.client.get(reverse("cohort_list")), f'href="{url}"')
        self.assertContains(self.client.get(url), "No observations recorded")
        data = self.payload()
        data[f"observation_{self.t.measures.first().pk}"] = "Shared a personal example."
        self.score(data)
        self.score({**data, "mentee": self.other.pk, "remarks": "Different participant"})
        result = self.client.get(url, {"mentee": self.child.pk, "term": self.t.pk}, **self.drawer)
        for value in ["data-drawer-title", data["remarks"], data["action_plan"], "Shared a personal example.", "3.00 / 5"]:
            self.assertContains(result, value)
        self.assertNotContains(result, "Different participant")
        self.assertNotContains(result, "sidebarToggle")
        self.client.force_login(self.mentor)
        self.assertContains(self.client.get(url), data["remarks"])
        self.assertNotContains(self.client.get(url), "Different participant")
        self.assertEqual(self.client.get(url, {"mentee": self.other.pk}, **self.drawer).status_code, 404)
        self.client.force_login(self.child)
        self.assertNotContains(self.client.get(url, **self.drawer), "Different participant")
        self.client.force_login(self.create_member("outsider@example.org", cohort=self.create_cohort(name="Other")[2]))
        self.assertEqual(self.client.get(url, **self.drawer).status_code, 403)

    def test_tracker_tabs_and_session_pages(self):
        data = self.payload()
        for _ in range(11):
            self.score(data)
        filters = {"term": self.t.pk, "mentee": self.child.pk}
        page = self.client.get(self.page, filters)
        self.assertContains(page, 'class="tracker-record"', count=10)
        self.assertContains(page, "Page 1 of 2")
        self.assertNotContains(page, "Score mentee")
        self.assertContains(self.mentor_clients[self.child.pk].get(self.page, filters), "Score mentee")
        self.assertNotContains(page, "Mentor completion")
        self.assertNotContains(page, "Import across terms")
        self.assertContains(self.client.get(self.page, {**filters, "page": 2}), 'class="tracker-record"', count=1)
        progress = self.client.get(self.page, {**filters, "tab": "progress"})
        self.assertContains(progress, "Mentor completion")
        self.assertEqual(len(progress.context["records"]), 11)
        self.assertContains(self.client.get(self.page, {**filters, "tab": "measures"}), "Import across terms")
        self.client.force_login(self.child)
        restricted = self.client.get(self.page, {"tab": "measures"})
        self.assertNotContains(restricted, "Import across terms")
        self.assertNotContains(restricted, "Score mentee")
        self.assertContains(restricted, "A useful observation")

    def test_supporters_share_observations_but_only_mentors_score(self):
        add = reverse("observation_create", args=[self.c.pk])
        shared = reverse("cohort_observations", args=[self.c.pk])
        senior = self.create_member("senior@example.org", Role.SENIOR_MEMBER, self.c)
        leader = self.create_member("leader@example.org", Role.COMMUNITY_LEADER, self.c)
        evaluation = self.payload()
        writers = [(self.mentor, "Mentor"), (senior, "Senior Mentor / Member"),
                   (leader, "Community Leader"), (self.admin, "Administrator")]
        for person, role in writers:
            self.client.force_login(person)
            self.assertContains(self.client.get(self.page), "Add observation")
            if person != self.mentor:
                self.assertEqual(self.client.post(self.evaluate, evaluation).status_code, 403)
                self.assertNotContains(self.client.get(self.page), "Score mentee")
            data = {"mentee": self.child.pk, "term": self.t.pk, "date": "2026-06-11", "note": f"Note from {role}"}
            self.assertEqual(self.client.post(add, data, **self.drawer).json(), {"saved": True})
            note = MenteeObservation.objects.get(author=person)
            self.assertEqual((note.author_role, note.mentee), (role, self.child))
        self.assertFalse(MenteeEvaluation.objects.exists())
        self.score(evaluation)
        for viewer in [self.mentor, senior, leader, self.admin, self.child]:
            self.client.force_login(viewer)
            for response in (self.client.get(self.page, {"tab": "observations"}), self.client.get(shared, **self.drawer)):
                self.assertContains(response, evaluation["remarks"])
                for _, role in writers:
                    self.assertContains(response, f"Note from {role}")

        self.client.force_login(self.child)
        self.assertNotContains(self.client.get(self.page), "Add observation")
        self.assertEqual(self.client.get(add).status_code, 403)
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(shared), "Note from")
        second = self.mentor_clients[self.other.pk]
        self.assertNotContains(second.get(shared), "Note from")
        self.assertEqual(second.get(add, {"mentee": self.child.pk}).status_code, 404)
        invalid = second.post(add, {"mentee": self.child.pk, "term": self.t.pk, "date": "2026-06-11", "note": "No"})
        self.assertIn("mentee", invalid.context["form"].errors)
        self.assertEqual(MenteeObservation.objects.count(), 4)

    def test_supervising_mentor_scores_only_assigned_mentees(self):
        self.c.memberships.create(user=self.mentor, role=Role.COMMUNITY_LEADER)
        self.client.force_login(self.mentor)
        data = self.payload()
        invalid = self.client.post(self.evaluate, {**data, "mentee": self.other.pk})
        self.assertIn("mentee", invalid.context["form"].errors)
        self.assertEqual(self.client.get(self.evaluate, {"mentee": self.other.pk}).status_code, 404)
        self.assertEqual(self.client.post(self.evaluate, data, **self.drawer).json(), {"saved": True})
