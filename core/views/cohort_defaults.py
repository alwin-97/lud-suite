from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Max
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from core.forms.cohort_defaults import DefaultMeasureForm, DefaultTermForm
from core.models import Cohort, DefaultMeasure, DefaultTerm, DreamsSettings, log_change
from core.services.cohort_defaults import copy_term_content
from core.views.portal import SettingsForm, save_form


@login_required
@require_http_methods(["GET", "POST"])
def settings_view(request):
    if not request.user.is_dreams_admin:
        raise PermissionDenied
    settings, _ = DreamsSettings.objects.get_or_create(pk=1)
    form = SettingsForm(request.POST if request.method == "POST" else None, instance=settings)
    terms = list(DefaultTerm.objects.prefetch_related("measures"))
    selected = next((t for t in terms if str(t.pk) == request.GET.get("term")), None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Default cohort length saved.")
        if selected:
            return redirect(reverse("dreams_settings", query={"term": selected.pk}))
        return redirect("dreams_settings")
    return render(request, "core/admin/configuration/settings.html", {
        "form": form, "terms": terms, "term": selected or (terms[0] if terms else None),
    })


@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def edit(request, term_id=None, measure_id=None, measure=False):
    if not request.user.is_dreams_admin:
        raise PermissionDenied
    term = get_object_or_404(DefaultTerm, pk=term_id) if term_id else None
    if measure:
        instance = get_object_or_404(term.measures, pk=measure_id) if measure_id else DefaultMeasure(term=term)
        form_class, records, label = DefaultMeasureForm, term.measures, f"parameter · {term.name}"
    else:
        instance = term or DefaultTerm()
        form_class, records, label = DefaultTermForm, DefaultTerm.objects, "default term"
    creating = not instance.pk
    initial = {"sequence": (records.aggregate(last=Max("sequence"))["last"] or 0) + 1} if creating else {}
    form = form_class(request.POST if request.method == "POST" else None, instance=instance, initial=initial)
    title = f"{'Add' if creating else 'Edit'} {label}"
    response = save_form(request, form, title, "dreams_settings", portal=False)
    if request.method == "POST" and form.is_valid():
        log_change(request.user, "create" if creating else "update", "DREAMS settings", instance.name,
                   f"{title} · {instance.name}", entity_id=instance.pk)
    return response


@login_required
@require_POST
@transaction.atomic
def remove(request, term_id, measure_id=None):
    if not request.user.is_dreams_admin:
        raise PermissionDenied
    term = get_object_or_404(DefaultTerm, pk=term_id)
    obj = get_object_or_404(term.measures, pk=measure_id) if measure_id else term
    label = "parameter" if measure_id else "term"
    message = f"Deactivated default {label} “{obj.name}”."
    log_change(request.user, "deactivate", "DREAMS settings", obj.name, message, entity_id=obj.pk)
    obj.deactivate()
    messages.success(request, message)
    if measure_id:
        return redirect(reverse("dreams_settings", query={"term": term.pk}))
    return redirect("dreams_settings")


@login_required
@require_http_methods(["GET"])
def local_settings(request, cohort_id, term_id=None):
    if not request.user.is_dreams_admin:
        raise PermissionDenied
    cohort = get_object_or_404(Cohort, pk=cohort_id)
    terms = cohort.terms.prefetch_related("activities", "measures")
    term = get_object_or_404(terms, pk=term_id) if term_id else None
    return render(request, "core/admin/configuration/local_settings.html", {
        "cohort": cohort, "selected": term, "terms": [term] if term else terms,
        "defaults": DefaultTerm.objects.filter(is_active=True),
    })


@login_required
@require_POST
@transaction.atomic
def copy_defaults(request, cohort_id, term_id):
    if not request.user.is_dreams_admin:
        raise PermissionDenied
    cohort = get_object_or_404(Cohort, pk=cohort_id)
    term = get_object_or_404(cohort.terms.select_for_update(), pk=term_id)
    source_id = request.POST.get("source", "")
    if not source_id.isdecimal() or len(source_id) > 18:
        return redirect("term_settings", cohort.pk, term.pk)
    source = get_object_or_404(DefaultTerm, is_active=True, pk=source_id)
    topics, measures = copy_term_content(source, term)
    message = f"Added {topics} topics and {measures} parameters to {term.name}. Matching names were skipped."
    log_change(request.user, "update", "Term", term.name, message, entity_id=term.pk, cohort=cohort)
    messages.success(request, message)
    return redirect("term_settings", cohort.pk, term.pk)
