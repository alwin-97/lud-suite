from datetime import date

from django.db import IntegrityError, transaction
from django.test import TestCase

from core.models import Chapter, Cohort, CohortMembership, CustomUser, Location, DreamsSettings


class ConfigurationModelTests(TestCase):
    def setUp(self):
        self.settings = DreamsSettings.objects.get(pk=1)

    def make_cohort(self, start_date, location_name="Pune"):
        location = Location.objects.create(name=location_name)
        chapter = Chapter.objects.create(name="Chapter", location=location)
        return Cohort.objects.create(name="Group", chapter=chapter, start_date=start_date)

    def test_cohort_end_date_follows_default_duration(self):
        self.settings.duration_months = 6
        self.settings.save()

        cohort = self.make_cohort(date(2026, 8, 31))

        self.assertEqual(cohort.end_date, date(2027, 2, 28))

    def test_explicit_end_date_is_kept_when_default_duration_changes(self):
        calculated = self.make_cohort(date(2026, 8, 15), "Pune")
        custom = self.make_cohort(date(2026, 8, 15), "Goa")
        custom.end_date = date(2027, 1, 31)
        custom.save()

        self.settings.duration_months = 24
        self.settings.save()

        calculated.refresh_from_db()
        custom.refresh_from_db()
        self.assertEqual(calculated.end_date, date(2029, 8, 15))
        self.assertEqual(custom.end_date, date(2027, 1, 31))

    def test_changing_default_duration_preserves_cohort_end_dates(self):
        cohort = self.make_cohort(date(2026, 8, 15))

        self.settings.duration_months = 24
        self.settings.save()

        cohort.refresh_from_db()
        self.assertEqual(cohort.end_date, date(2029, 8, 15))

    def test_location_names_are_unique(self):
        Location.objects.create(name="Lavasa")

        with self.assertRaises(IntegrityError), transaction.atomic():
            Location.objects.create(name="Lavasa")

    def test_membership_in_inactive_location_loses_roles(self):
        cohort = self.make_cohort(date(2026, 1, 1))
        user = CustomUser.objects.create_user(username="m@example.com", email="m@example.com")
        CohortMembership.objects.create(user=user, cohort=cohort, role=CohortMembership.MENTEE)
        self.assertTrue(user.is_authorized_user)

        cohort.chapter.location.is_active = False
        cohort.chapter.location.save()
        self.assertEqual(user.active_role_codes, [])

    def test_cohort_end_date_is_three_years_after_start_date(self):
        location = Location.objects.create(name="Thrissur")
        chapter = Chapter.objects.create(name="City Chapter", location=location)

        cohort = Cohort.objects.create(
            name="2026 Group",
            chapter=chapter,
            start_date=date(2026, 8, 15),
        )

        self.assertEqual(cohort.end_date, date(2029, 8, 15))

    def test_leap_day_cohort_uses_february_28_end_date(self):
        location = Location.objects.create(name="Bengaluru")
        chapter = Chapter.objects.create(name="North Chapter", location=location)

        cohort = Cohort.objects.create(
            name="Leap Group",
            chapter=chapter,
            start_date=date(2024, 2, 29),
        )

        self.assertEqual(cohort.end_date, date(2027, 2, 28))

    def test_user_can_hold_multiple_roles_in_the_same_cohort(self):
        location = Location.objects.create(name="Chennai")
        chapter = Chapter.objects.create(name="East Chapter", location=location)
        cohort = Cohort.objects.create(
            name="2026 Group",
            chapter=chapter,
            start_date=date(2026, 1, 1),
        )
        user = CustomUser.objects.create_user(
            username="multi@example.com",
            email="multi@example.com",
        )

        CohortMembership.objects.create(
            user=user,
            cohort=cohort,
            role=CohortMembership.COMMUNITY_LEADER,
        )
        CohortMembership.objects.create(
            user=user,
            cohort=cohort,
            role=CohortMembership.MENTOR,
        )

        self.assertEqual(user.cohort_memberships.count(), 2)
        self.assertTrue(user.is_authorized_user)
