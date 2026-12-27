from datetime import date, timedelta
from secrets import token_urlsafe

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.timezone import localdate

from core.forms.tracker import TEMPLATES
from core.models import (
    Application, Chapter, Cohort, CohortActivity, CohortMembership, CustomUser,
    EvaluationMeasure, Location, MenteeEvaluation, MentorAssignment, Term,
    TermQuestion, TermTask, UserActivityReport, add_months, log_change,
)


class Command(BaseCommand):
    help = "Populate an empty installation with demo accounts. Redirect output to a private file."

    @transaction.atomic
    def handle(self, **options):
        if CustomUser.objects.exists() or Location.objects.exists():
            raise CommandError("Sample data requires an empty installation.")
        dreams = Application.objects.get(slug="dreams")
        users = {}
        for username, name in (
            ("platform", "Alex Joseph"), ("dreams", "Maya Thomas"), ("leader", "Anita Paul"),
            ("senior", "Ravi Das"), ("mentor", "Meera Nair"), ("mentee", "Anu Roy"),
            ("student", "Dev Kumar"), ("visitor", "Sam John"),
        ):
            password = token_urlsafe(18)
            first, last = name.split()
            user = CustomUser.objects.create_user(
                username=username, email=f"{username}@example.com", password=password,
                first_name=first, last_name=last, role="admin" if username == "platform" else "",
                dreams_admin=username == "dreams",
            )
            if username != "visitor":
                dreams.users.add(user)
            users[username] = user
            self.stdout.write(f"{username}\t{password}")
        year = localdate().year
        start = date(year, 1, 1)
        for city, chapter_name, offset in [("Kochi", "Central", 0), ("Bengaluru", "North", -3)]:
            location = Location.objects.create(name=city)
            chapter = Chapter.objects.create(location=location, name=f"{city} {chapter_name}")
            cohort = Cohort.objects.create(chapter=chapter, name=f"{city} {year+offset}",
                start_date=date(year+offset, 1, 1), is_active=offset == 0)
            log_change(users["dreams"], "create", "Cohort", cohort.name, "Created cohort.", cohort=cohort, entity_id=cohort.pk)
            for number, measures in TEMPLATES.items():
                seq = int(number)
                begins = add_months(cohort.start_date, 12 * (seq-1))
                term = Term.objects.create(cohort=cohort, name=f"Year {seq}", sequence=seq,
                    start_date=begins, end_date=add_months(begins, 12)-timedelta(days=1))
                EvaluationMeasure.objects.bulk_create([EvaluationMeasure(term=term, **row) for row in measures])
            if offset:
                continue
            term = cohort.terms.get(sequence=1)
            activity = CohortActivity.objects.create(cohort=cohort, term=term, title="Finding my strengths",
                start_date=start, end_date=start, status="completed")
            TermTask.objects.create(term=term, title="My strengths journal",
                description="Describe a time you used a strength to help someone.", created_by=users["mentor"])
            TermQuestion.objects.create(term=term, title="Teamwork",
                prompt="What helped you feel included today?", created_by=users["mentor"])
            for username, role in [("leader", "community_leader"), ("senior", "senior_member"),
                                   ("mentor", "mentor"), ("mentee", "mentee"), ("student", "mentee")]:
                user = users[username]
                CohortMembership.objects.create(cohort=cohort, user=user, role=role)
                if role != "mentee":
                    continue
                user.grade, user.school = "8", "Green Valley School"
                user.save()
                MentorAssignment.objects.create(cohort=cohort, mentor=users["mentor"], mentee=user, assigned_by=users["leader"])
                for index, score in enumerate([3, 4]):
                    MenteeEvaluation.objects.create(term=term, mentee=user, mentor=users["mentor"],
                        grade=user.grade, school=user.school, session_type="follow_up" if index else "camp",
                        date=min(start+timedelta(days=index*30), localdate()), topic=activity.title,
                        beginning_mood="Anxious", ending_mood="Happy", remarks="Shared an example with the group.",
                        action_plan="Lead the next paired discussion.", ratings=[
                            dict(name=m.name, guidance=m.guidance, criteria=m.criteria,
                                 score=score, description=m.criteria[score-1]) for m in term.measures.all()
                        ])
            UserActivityReport.objects.create(user=users["mentor"], role="mentor", cohort=cohort, term=term,
                activity=activity, title="Strengths workshop", summary="Facilitated a paired reflection.", hours_spent=2)
