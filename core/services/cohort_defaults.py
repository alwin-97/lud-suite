from django.db import transaction

from core.models import CohortActivity, DefaultTerm, EvaluationMeasure, MeasureFields, Term


def copy_term_content(template, term):
    """Add missing topics and parameters without changing local edits or past evaluations."""
    fields = [field.name for field in MeasureFields._meta.fields]
    existing = {item.name.casefold() for item in term.measures.all()}
    measures = [
        EvaluationMeasure(term=term, **{key: getattr(item, key) for key in fields})
        for item in template.measures.all() if item.is_active and item.name.casefold() not in existing
    ]
    activities = list(term.activities.all())
    titles = {item.title.casefold() for item in activities}
    sequence = max((item.sequence for item in activities), default=0)
    missing = [title for title in template.topic_list if title.casefold() not in titles]
    CohortActivity.objects.bulk_create([
        CohortActivity(cohort_id=term.cohort_id, term=term, title=title, sequence=index)
        for index, title in enumerate(missing, sequence + 1)
    ])
    EvaluationMeasure.objects.bulk_create(measures)
    return len(missing), len(measures)


@transaction.atomic
def apply_cohort_defaults(cohort, selected=None):
    templates = DefaultTerm.objects.filter(is_active=True)
    if selected is not None:
        templates = templates.filter(pk__in=selected)
    for template in templates.prefetch_related("measures"):
        term = Term.objects.create(
            cohort=cohort, name=template.name, sequence=template.sequence, description=template.description,
        )
        copy_term_content(template, term)
