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

from core.forms.tracker import EvaluationForm, ImportForm, MeasureForm
from core.models import ChangeHistory, Cohort, EvaluationMeasure, log_change
from core.services.tracker import TrackerAccess, analytics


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


def scope(request, cohort_id):
    cohort = get_object_or_404(Cohort.objects.select_related("chapter__location"), pk=cohort_id)
    return TrackerAccess(request.user, cohort)


@login_required
@never_cache
@require_GET
def tracker(request, cohort_id, observations=False):
    access = scope(request, cohort_id)
    records = access.records
    pairs = access.pairs
    term = person = None
    for key, options in (("term", access.terms), ("mentee", access.people)):
        value = request.GET.get(key)
        if not value:
            continue
        if not value.isdecimal() or len(value) > 18:
            raise PermissionDenied
        selected = get_object_or_404(options, pk=value)
        if key == "term":
            term = selected
            records = records.filter(term=term)
        else:
            person = selected
            records = records.filter(mentee=person)
            pairs = pairs.filter(mentee=person)
    if observations:
        drawer = request.headers.get("X-Form-Drawer") == "true"
        return render(request, "core/tracker/observations.html", {
            "layout": "layouts/observation_drawer.html" if drawer else "layouts/admin.html",
            "drawer": drawer, "cohort": access.cohort, "access": access,
            "term": term, "person": person,
            "page": Paginator(records, 10).get_page(request.GET.get("page")),
        })
    if request.GET.get("export") in ("xlsx", "pdf"):
        from core.services.tracker_exports import export_tracker
        return export_tracker(access.cohort, list(records), request.GET["export"])
    tab = request.GET.get("tab", "feedback")
    if tab not in ("progress", "measures") or (tab == "measures" and not (access.evaluate or access.configure)):
        tab = "feedback"
    context = {
        "cohort": access.cohort, "access": access, "term": term, "person": person, "tab": tab,
    }
    if tab == "progress":
        context["records"] = list(records)
        context["charts"], context["completion"] = analytics(context["records"], pairs)
    elif tab == "feedback":
        context["sessions"] = Paginator(records, 10).get_page(request.GET.get("page"))

    eligible = access.mentees.filter(pk=person.pk) if person else access.mentees
    can_score = access.evaluate and eligible.exists()
    selected_terms = access.terms.filter(pk=term.pk) if term else access.terms
    if tab == "measures":
        terms = list(selected_terms.prefetch_related("measures"))
        for item in terms:
            item.rubric = list(item.measures.all())
        context["terms"] = terms
        if can_score:
            context["scoring_terms"] = [
                item for item in terms if item.is_active and any(m.is_active for m in item.rubric)
            ]
    elif can_score:
        context["scoring_terms"] = list(selected_terms.filter(is_active=True, measures__is_active=True).distinct())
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
    if operation == "evaluate":
        if not access.evaluate or not term.is_active:
            raise PermissionDenied
        measures = list(term.measures.filter(is_active=True))
        if not measures or not access.mentees.exists():
            raise PermissionDenied
        mentees = access.mentees
        selected_id = request.GET.get("mentee")
        if selected_id:
            if not selected_id.isdecimal() or len(selected_id) > 18:
                raise PermissionDenied
            person = get_object_or_404(mentees, pk=selected_id)
            mentees = mentees.filter(pk=person.pk)
        title = f"Score {person}" if selected_id else "Score mentee"
        description += f" · Evaluator {request.user} · All scores and notes are visible to the mentee."
        form = EvaluationForm(data, term=term, mentor=request.user, mentees=mentees,
                              measures=measures, initial={"mentee": request.GET.get("mentee", "")})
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
            entity = "Evaluation" if operation == "evaluate" else "Evaluation measure"
            message, pk = f"{entity} saved for {term.name}.", obj.pk
        log_change(request.user, ChangeHistory.Action.UPDATE if measure_id is not None else ChangeHistory.Action.CREATE,
                   entity, term.name if term else access.cohort.name, message, entity_id=pk, cohort=access.cohort)
        messages.success(request, message)
        return JsonResponse({"saved": True}) if drawer else redirect(destination)
    return render(request, "components/forms/drawer_form.html" if drawer else "core/admin/form.html", {
        "form": form, "title": title, "description": description, "form_layout": "grid",
        "submit_label": {"import": "Import all measures", "evaluate": "Save evaluation"}.get(operation, "Save"),
        "cancel_url": destination, "eyebrow": "Mentee tracker",
    })
