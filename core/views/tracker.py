from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from core.forms.tracker import EvaluationForm, ImportForm, MeasureForm, ObservationForm
from core.models import ChangeHistory, Cohort, EvaluationMeasure, log_change
from core.services.tracker import TrackerAccess, analytics
from core.views.mixins import save_notice


SESSIONS_PER_PAGE = 10


@login_required
@require_POST
@transaction.atomic
def cohort_status(request, cohort_id):
    if not request.user.is_dreams_admin:
        raise PermissionDenied
    cohort = get_object_or_404(Cohort.objects.select_for_update(), pk=cohort_id)
    state = request.POST.get("active")
    if state not in ("yes", "no"):
        raise PermissionDenied
    cohort.is_active = state == "yes"
    cohort.save(update_fields=["is_active", "updated_at"])
    action = ChangeHistory.Action.ACTIVATE if cohort.is_active else ChangeHistory.Action.DEACTIVATE
    message = f"{cohort.name} {'activated' if cohort.is_active else 'deactivated'}."
    log_change(request.user, action, "Cohort", cohort.name, message, cohort=cohort, entity_id=cohort.pk)
    messages.success(request, message)
    if request.POST.get("listing"):
        return redirect("cohort_list")
    return redirect("cohort_manage", cohort_id=cohort_id)


def selected_option(request, key, options):
    """Return the option named in the query string, or None when it is absent."""
    value = request.GET.get(key)
    if not value:
        return None
    if not value.isdecimal() or len(value) > 18:
        raise PermissionDenied
    return get_object_or_404(options, pk=value)


def observation_page(request, records, notes):
    """Session feedback and standalone observations, newest first."""
    entries = sorted([*records, *notes], key=lambda entry: (entry.date, entry.created_at), reverse=True)
    return Paginator(entries, SESSIONS_PER_PAGE).get_page(request.GET.get("page"))


def scope(request, cohort_id):
    cohort = get_object_or_404(Cohort.objects.select_related("chapter__location"), pk=cohort_id)
    return TrackerAccess(request.user, cohort)


@login_required
@never_cache
@require_GET
def tracker(request, cohort_id, observations=False):
    access = scope(request, cohort_id)
    records, notes, pairs = access.records, access.notes, access.pairs
    term = selected_option(request, "term", access.terms)
    person = selected_option(request, "mentee", access.people)
    selected_terms, mentees, scorable = access.terms, access.mentees, access.scorable
    if term:
        records, notes = records.filter(term=term), notes.filter(term=term)
        selected_terms = selected_terms.filter(pk=term.pk)
    if person:
        records, notes = records.filter(mentee=person), notes.filter(mentee=person)
        pairs = pairs.filter(mentee=person)
        mentees, scorable = mentees.filter(pk=person.pk), scorable.filter(pk=person.pk)
    has_mentees = access.observe and mentees.exists()
    can_observe = has_mentees and selected_terms.filter(is_active=True).exists()
    if observations:
        drawer = request.headers.get("X-Form-Drawer") == "true"
        return render(request, "core/tracker/observations.html", {
            "layout": "layouts/observation_drawer.html" if drawer else "layouts/admin.html",
            "drawer": drawer, "cohort": access.cohort, "access": access,
            "term": term, "person": person, "can_observe": can_observe,
            "page": observation_page(request, records, notes),
        })
    if request.GET.get("export") in ("xlsx", "pdf"):
        from core.services.tracker_exports import export_tracker
        return export_tracker(access.cohort, list(records), request.GET["export"])
    tab = request.GET.get("tab", "feedback")
    if tab not in ("observations", "progress", "measures") or (
        tab == "measures" and not (access.observe or access.configure)
    ):
        tab = "feedback"
    context = {
        "cohort": access.cohort, "access": access, "term": term, "person": person, "tab": tab,
        "can_observe": can_observe,
    }
    if tab == "progress":
        context["records"] = list(records)
        context["charts"], context["completion"] = analytics(context["records"], pairs)
    elif tab == "observations":
        context["page"] = observation_page(request, records, notes)
    elif tab == "feedback":
        context["sessions"] = Paginator(records, SESSIONS_PER_PAGE).get_page(request.GET.get("page"))

    can_score = access.evaluate and scorable.exists()
    ready_terms = []
    if tab == "measures":
        terms = list(selected_terms.prefetch_related("measures"))
        for item in terms:
            item.rubric = list(item.measures.all())
        context["terms"] = terms
        ready_terms = [item for item in terms if item.is_active and any(m.is_active for m in item.rubric)]
    elif access.observe:
        ready_terms = list(selected_terms.filter(is_active=True, measures__is_active=True).distinct())
    if can_score:
        context["scoring_terms"] = ready_terms
    # Supervisors do not score, but they fix the setup that mentors depend on.
    if access.evaluate or (access.supervise and access.active):
        if not (can_score if access.evaluate else has_mentees):
            context["scoring_block"] = "mentee"
        elif ready_terms:
            pass
        elif not selected_terms.filter(is_active=True).exists():
            context["scoring_block"] = "term"
        else:
            context["scoring_block"] = "measures"
    return render(request, "core/tracker/index.html", context)


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
@transaction.atomic
def tracker_form(request, cohort_id, operation, term_id=None, measure_id=None):
    access = scope(request, cohort_id)
    term = get_object_or_404(access.terms.select_for_update(), pk=term_id) if term_id is not None else None
    data = request.POST if request.method == "POST" else None
    drawer = request.headers.get("X-Form-Drawer") == "true"
    destination = reverse("tracker", args=[cohort_id])
    description = access.cohort.name
    if term:
        destination += f"?term={term.pk}"
        description += f" · {term.name}"
    if operation not in ("evaluate", "observe"):
        destination += ("&" if term else "?") + "tab=measures"
    if operation == "evaluate":
        if not access.evaluate or not term.is_active:
            raise PermissionDenied
        measures = list(term.measures.filter(is_active=True))
        mentees = access.scorable
        if not measures or not mentees.exists():
            raise PermissionDenied
        person = selected_option(request, "mentee", mentees)
        if person:
            mentees = mentees.filter(pk=person.pk)
            destination += f"&mentee={person.pk}"
        title = f"Score {person}" if person else "Score mentee"
        description += f" · Evaluator {request.user} · All scores and notes are visible to the mentee."
        form = EvaluationForm(data, term=term, mentor=request.user, mentees=mentees,
                              measures=measures, initial={"mentee": request.GET.get("mentee", "")})
    elif operation == "observe":
        mentees, terms = access.mentees, access.terms.filter(is_active=True)
        if not access.observe or not mentees.exists() or not terms.exists():
            raise PermissionDenied
        person = selected_option(request, "mentee", mentees)
        selected_term = selected_option(request, "term", terms) or (terms.get() if terms.count() == 1 else None)
        destination += "?tab=observations"
        if person:
            mentees = mentees.filter(pk=person.pk)
            destination += f"&mentee={person.pk}"
        title = f"Add observation · {person}" if person else "Add observation"
        description += " · Visible to the mentee, their mentor and the cohort's leaders."
        form = ObservationForm(data, author=request.user, author_role=access.author_role, mentees=mentees,
                               terms=terms, initial={"mentee": person, "term": selected_term})
    elif not access.configure:
        raise PermissionDenied
    elif operation == "import":
        title = "Import measures"
        description += " · Copy the entire set, including guidance and rating descriptions. Existing measures stay in place."
        if not term:
            description += " Terms are matched by sequence. Missing terms will be created without dates."
        form = ImportForm(data, cohort=access.cohort, term=term, sources=access.sources(term))
    else:
        title = "Edit measure" if measure_id is not None else "Add measure"
        instance = get_object_or_404(term.measures, pk=measure_id) if measure_id is not None else EvaluationMeasure(term=term)
        form = MeasureForm(data, instance=instance)
        if not measure_id:
            form.initial["sequence"] = (term.measures.order_by("-sequence").values_list("sequence", flat=True).first() or 0) + 1
    if form.is_valid():
        if operation == "import":
            count = form.save()
            message = f"Imported {count} measures into {term.name if term else access.cohort.name}."
            entity, pk = "Evaluation measures", term.pk if term else cohort_id
        else:
            obj = form.save()
            term = obj.term
            entity = {"evaluate": "Evaluation", "observe": "Observation"}.get(operation, "Evaluation measure")
            message, pk = f"{entity} saved for {term.name}.", obj.pk
        log_change(request.user, ChangeHistory.Action.UPDATE if measure_id is not None else ChangeHistory.Action.CREATE,
                   entity, term.name if term else access.cohort.name, message, entity_id=pk, cohort=access.cohort)
        if operation == "evaluate":
            # Sessions are newest first, even when a mentor enters a past date.
            newer = access.records.filter(term=term, mentee=obj.mentee, date__gt=obj.date).count()
            destination = reverse("tracker", args=[cohort_id], query={
                "term": term.pk, "mentee": obj.mentee_id, "page": newer // SESSIONS_PER_PAGE + 1,
            }, fragment=f"session-{obj.pk}")
            save_notice(request, message, destination, "View evaluation")
        elif operation == "observe":
            destination = reverse("tracker", args=[cohort_id], query={
                "tab": "observations", "mentee": obj.mentee_id,
            })
            save_notice(request, message, destination, "View observations")
        else:
            messages.success(request, message)
        return JsonResponse({"saved": True}) if drawer else redirect(destination)
    return render(request, "components/forms/drawer_form.html" if drawer else "core/admin/form.html", {
        "form": form, "title": title, "description": description, "form_layout": "grid",
        "submit_label": {"import": "Import all measures", "evaluate": "Save evaluation",
                         "observe": "Save observation"}.get(operation, "Save"),
        "cancel_url": destination, "eyebrow": "Mentee tracker",
    })
