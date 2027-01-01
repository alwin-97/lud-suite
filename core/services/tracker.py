from collections import defaultdict
from statistics import mean

from django.core.exceptions import PermissionDenied
from django.db.models import Q

from core.models import (
    ACTIVE_COHORT_CHAIN_FILTER, ACTIVE_MEMBERSHIP_FILTER, Cohort, CohortMembership as Role,
    CustomUser, MenteeEvaluation, MenteeObservation, MentorAssignment, Term,
)


class TrackerAccess:
    def __init__(self, user, cohort):
        self.cohort = cohort
        self.user = user
        self.active = Cohort.objects.filter(pk=cohort.pk, **ACTIVE_COHORT_CHAIN_FILTER).exists()
        roles = set(cohort.memberships.filter(user=user, is_active=True).values_list("role", flat=True))
        admin = user.is_dreams_admin
        if not user.is_active or (not admin and (not self.active or not roles)):
            raise PermissionDenied
        self.configure = admin or Role.COMMUNITY_LEADER in roles
        self.supervise = self.configure or Role.SENIOR_MEMBER in roles
        # Only mentors score. Everyone supporting mentees can write observations.
        self.evaluate = self.active and Role.MENTOR in roles
        self.observe = self.active and (self.supervise or Role.MENTOR in roles)
        self.author_role = next(
            (label for role, label in Role.ROLE_CHOICES if role in roles and role != Role.MENTEE), "Administrator"
        )
        self.terms = cohort.terms.all()
        if not self.configure:
            self.terms = self.terms.filter(is_active=True)

        self.pairs = MentorAssignment.objects.filter(
            cohort=cohort, is_active=True, mentor__is_active=True, mentee__is_active=True,
            mentor__cohort_memberships__cohort=cohort, mentor__cohort_memberships__role=Role.MENTOR,
            mentor__cohort_memberships__is_active=True, mentee__cohort_memberships__cohort=cohort,
            mentee__cohort_memberships__role=Role.MENTEE, mentee__cohort_memberships__is_active=True,
        ).select_related("mentor", "mentee")
        participants = CustomUser.objects.filter(
            is_active=True, cohort_memberships__cohort=cohort, cohort_memberships__is_active=True,
            cohort_memberships__role=Role.MENTEE,
        )
        self.records = MenteeEvaluation.active.filter(term__in=self.terms).select_related(
            "mentor", "mentee", "term", "term__cohort", "activity"
        )
        self.notes = MenteeObservation.active.filter(term__in=self.terms).select_related("author", "mentee", "term")
        own_pairs = self.pairs.filter(mentor=user) if Role.MENTOR in roles else self.pairs.none()
        # A mentor who also supervises the cohort still scores only their own mentees.
        self.scorable = participants.filter(pk__in=own_pairs.values("mentee_id")).order_by(
            "first_name", "last_name", "email"
        )
        if not self.supervise:
            self.pairs = own_pairs
            participants = participants.filter(pk__in=self.pairs.values("mentee_id"))
            visible = Q(mentee__in=participants)
            if Role.MENTEE in roles:
                visible |= Q(mentee=user)
            self.records = self.records.filter(visible)
            self.notes = self.notes.filter(visible)
        self.mentees = participants.order_by("first_name", "last_name", "email")
        visible_people = (Q(pk__in=participants) | Q(pk__in=self.records.values("mentee_id"))
                          | Q(pk__in=self.notes.values("mentee_id")))
        if Role.MENTEE in roles:
            visible_people |= Q(pk=user.pk)
        self.people = CustomUser.objects.filter(visible_people).order_by("first_name", "last_name", "email")

    def sources(self, term):
        terms = Term.objects.filter(measures__isnull=False)
        terms = terms.exclude(pk=term.pk) if term else terms.exclude(cohort=self.cohort)
        if not self.user.is_dreams_admin:
            ids = self.user.cohort_memberships.filter(
                role=Role.COMMUNITY_LEADER, **ACTIVE_MEMBERSHIP_FILTER
            ).values("cohort_id")
            terms = terms.filter(cohort_id__in=ids)
        return terms.distinct().select_related("cohort__chapter__location")


def analytics(records, pairs):
    groups = {name: defaultdict(list) for name in ("terms", "years", "measures", "moods", "progress")}
    observed = set()
    moods = {mood: index for index, (_, values) in enumerate(MenteeEvaluation.MOODS, 1) for mood in values}
    for record in reversed(records):
        observed.add((record.mentor_id, record.mentee_id))
        groups["terms"][record.term].append(record.average)
        groups["years"][record.date.year].append(record.average)
        groups["progress"][record.date].append(record.average)
        groups["moods"]["Beginning"].append(moods[record.beginning_mood])
        groups["moods"]["End"].append(moods[record.ending_mood])
        for rating in record.ratings:
            groups["measures"][rating["name"]].append(rating["score"])
    charts = []
    for key, label in (("progress", "Progress by date"), ("terms", "Term averages"),
                       ("years", "Calendar year averages"), ("measures", "Measure averages"),
                       ("moods", "Mood category averages")):
        values = groups[key]
        if key == "terms":
            values = {t.name: values[t] for t in sorted(values, key=lambda t: t.sequence)}
        charts.append((label, [(name, round(mean(scores), 2)) for name, scores in values.items()]))
    completion = defaultdict(list)
    for pair in pairs:
        completion[pair.mentor].append((pair.mentor_id, pair.mentee_id) in observed)
    return charts, [(person, sum(done), len(done)) for person, done in completion.items()]
