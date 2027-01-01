from django.urls import reverse

from core.models import Cohort, DefaultTerm, DefaultMeasure
from core.tests.base import PlatformTestCase


class CohortDefaultTests(PlatformTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)
        _, self.chapter, self.existing = self.create_cohort()
        self.settings_url = reverse("dreams_settings")
        self.term = DefaultTerm.objects.get(sequence=1)
        self.term_data = dict(name="Discovery", sequence=1, is_active="on",
                              topics="Teamwork\nListening", description="Introduction")

    def create(self, name, **data):
        response = self.client.post(reverse("cohort_create"), {
            "name": name, "chapter": self.chapter.pk, "start_date": "2027-01-01",
            "is_active": "on", **data,
        })
        self.assertRedirects(response, reverse("cohort_list"))
        return Cohort.objects.get(name=name)

    def test_copies_curriculum_once_and_preserves_existing_cohorts(self):
        self.assertContains(self.client.get(self.settings_url), "Session Engagement")
        self.assertEqual(DefaultMeasure.objects.count(), 15)
        response = self.client.post(reverse("default_term_edit", args=[self.term.pk]), self.term_data,
                                    HTTP_X_FORM_DRAWER="true")
        self.assertEqual(response.json(), {"saved": True})
        self.assertFalse(self.existing.terms.exists())
        cohort = self.create("New group")
        self.assertEqual(cohort.terms.count(), 3)
        term = cohort.terms.get(sequence=1)
        self.assertEqual(term.description, "Introduction")
        self.assertEqual(list(term.activities.values_list("title", flat=True)), ["Teamwork", "Listening"])
        self.assertEqual(term.measures.count(), 5)
        self.assertEqual(term.measures.first().criteria, self.term.measures.first().criteria)
        self.client.post(reverse("default_term_remove", args=[self.term.pk]))
        self.client.post(reverse("cohort_edit", args=[cohort.pk]), {
            "name": "Updated", "chapter": self.chapter.pk, "start_date": "2027-01-01",
        })
        self.assertEqual(cohort.terms.count(), 3)
        self.assertEqual(term.measures.count(), 5)
        self.assertEqual(self.create("Later").terms.count(), 2)
        self.assertFalse(self.create("Blank", choose_defaults="True").terms.exists())

    def test_custom_parameters_and_optional_terms(self):
        new = {**self.term_data, "sequence": 4}
        self.assertRedirects(self.client.post(reverse("default_term_create"), new), self.settings_url)
        term = DefaultTerm.objects.get(sequence=4)
        data = dict(name="Listening", sequence=1, guidance="Listens to peers", is_active="on")
        data.update({f"rating_{i}": f"Level {i}" for i in range(1, 6)})
        url = reverse("default_measure_create", args=[term.pk])
        self.assertRedirects(self.client.post(url, data), self.settings_url)
        self.assertIn("name", self.client.post(url, data).context["form"].errors)
        self.assertEqual(self.create("Fourth term").terms.get(sequence=4).measures.get().rating_5, "Level 5")
        measure = term.measures.get()
        data.pop("is_active")
        self.client.post(reverse("default_measure_edit", args=[term.pk, measure.pk]), data)
        self.assertFalse(self.create("Inactive measure").terms.get(sequence=4).measures.exists())
        term.is_active = False
        term.save()
        self.assertEqual(self.create("Inactive term").terms.count(), 3)

    def test_admin_access_and_validation(self):
        self.client.force_login(self.create_dreams_user(username="local", dreams_admin=True))
        url = reverse("default_term_edit", args=[self.term.pk])
        for topics in ("A\na", "x" * 201):
            response = self.client.post(url, {**self.term_data, "topics": topics})
            self.assertIn("topics", response.context["form"].errors)
        self.client.force_login(self.create_member())
        self.assertEqual(self.client.get(self.settings_url).status_code, 403)
        self.assertEqual(self.client.post(url, self.term_data).status_code, 403)
        self.assertEqual(self.client.post(reverse("default_term_remove", args=[self.term.pk])).status_code, 403)

    def test_selective_creation_and_local_changes_are_isolated(self):
        self.term.topics = "Listening\nTeamwork"
        self.term.save()
        cohort = self.create("Local", choose_defaults="True", default_terms=[self.term.pk])
        other = self.create("Other")
        term = cohort.terms.get()
        other_term = other.terms.get(sequence=1)
        local = reverse("term_settings", args=[cohort.pk, term.pk])
        self.assertContains(self.client.get(local), "Edit parameter")
        self.assertContains(self.client.get(reverse("cohort_settings", args=[cohort.pk])), "Listening")
        measure = term.measures.first()
        data = {key: getattr(measure, key) for key in ["name", "sequence", "guidance", *[f"rating_{i}" for i in range(1, 6)]]}
        data.update(rating_5="Local behaviour", is_active="on")
        response = self.client.post(reverse("measure_edit", args=[cohort.pk, term.pk, measure.pk]),
                                    data, HTTP_X_FORM_DRAWER="true")
        self.assertEqual(response.json(), {"saved": True})
        self.term.topics += "\nNew topic"
        self.term.save()
        copy_url = reverse("term_copy_defaults", args=[cohort.pk, term.pk])
        for _ in range(2):
            self.assertRedirects(self.client.post(copy_url, {"source": self.term.pk}), local)
        self.assertEqual(term.activities.count(), 3)
        self.assertEqual(term.measures.count(), 5)
        self.assertEqual(term.measures.first().rating_5, "Local behaviour")
        self.assertNotEqual(self.term.measures.first().rating_5, "Local behaviour")
        self.assertEqual(other_term.activities.count(), 2)
        self.assertEqual(other_term.measures.first().rating_5, self.term.measures.first().rating_5)
        self.assertEqual(self.client.get(reverse("term_settings", args=[other.pk, term.pk])).status_code, 404)
        self.client.force_login(self.create_member(cohort=cohort))
        self.assertEqual(self.client.get(local).status_code, 403)
        self.assertEqual(self.client.post(copy_url, {"source": self.term.pk}).status_code, 403)

    def test_settings_keep_selected_term_and_recover_from_stale_links(self):
        second = DefaultTerm.objects.get(sequence=2)
        url = reverse("dreams_settings", query={"term": second.pk})
        page = self.client.get(url)
        self.assertEqual(page.context["term"], second)
        self.assertContains(page, reverse("default_term_edit", args=[second.pk]))
        self.assertNotContains(page, reverse("default_term_edit", args=[self.term.pk]))
        self.assertContains(page, 'aria-current="page"')
        self.assertRedirects(self.client.post(url, {"duration_months": 24}), url)
        invalid = self.client.post(url, {"duration_months": 0})
        self.assertEqual(invalid.context["term"], second)
        self.assertIn("duration_months", invalid.context["form"].errors)
        stale = reverse("dreams_settings", query={"term": 999999})
        self.assertEqual(self.client.get(stale).context["term"], self.term)
        second.delete()
        self.assertFalse(self.client.get(url).context["term"].is_active)
        DefaultTerm.objects.all().delete()
        self.assertFalse(DefaultTerm.objects.filter(is_active=True).exists())
        self.assertContains(self.client.get(url), "Excluded")
