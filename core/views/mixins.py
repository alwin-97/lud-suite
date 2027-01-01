"""Shared behaviour for admin CRUD views. Resource views stay explicit, thin
subclasses (see core/views/configuration.py) so each one is easy to grep."""
from django.contrib import messages
from django.http import HttpResponseRedirect, JsonResponse
from django.db import transaction
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.html import format_html
from django.views.generic import CreateView, DeleteView, UpdateView

from core.permissions import AdminRequiredMixin


def save_notice(request, message, destination, label):
    """Offer the next step without forcing users out of a batch of edits."""
    if request.headers.get("X-Form-Drawer") == "true" and destination:
        message = format_html('{} <a class="text-link" href="{}">{}</a>', message, destination, label)
    messages.success(request, message)


class DrawerResponseMixin:
    """Keep successful saves on the originating page, after access checks."""

    def is_drawer_request(self):
        return self.request.headers.get("X-Form-Drawer") == "true"

    def dispatch(self, request, *args, **kwargs):
        response = super().dispatch(request, *args, **kwargs)
        if request.method == "POST" and self.is_drawer_request() and isinstance(response, HttpResponseRedirect):
            return JsonResponse({"saved": True})
        return response

    def drawer_errors(self, form):
        # Keep inline inputs (including selected files) in the browser.
        errors = list(form.non_field_errors())
        for field in form:
            errors.extend(f"{field.label}: {message}" for message in field.errors)
        return JsonResponse({"errors": errors})


class DrawerFormMixin(DrawerResponseMixin):
    def get_template_names(self):
        if self.is_drawer_request():
            return ["components/forms/drawer_form.html"]
        return super().get_template_names()


class AdminFormMixin(AdminRequiredMixin, DrawerFormMixin):
    """Create/update page rendered by core/admin/form.html.

    Subclasses set model, form_class and list_url_name; page copy comes from
    eyebrow / description / submit_label / form_layout ("stack" or "grid").
    """

    template_name = "core/admin/form.html"
    list_url_name = None
    eyebrow = "Configuration"
    description = ""
    submit_label = "Save"
    form_layout = "stack"
    title_verb = ""
    success_verb = ""
    success_message = ""

    def supports_members(self):
        return self.model._meta.model_name in {"location", "chapter", "cohort"}

    def get_members_form(self):
        if not hasattr(self, "members_form"):
            from core.forms.memberships import ResourceMembersForm
            self.members_form = ResourceMembersForm(
                self.request.POST if self.request.method == "POST" and self.request.POST.get("members_present") == "1" else None,
                prefix="members", actor=self.request.user, scope=getattr(self, "object", None),
            )
        return self.members_form

    def verbose_name(self):
        return self.model._meta.verbose_name

    def get_title(self):
        return f"{self.title_verb} {self.verbose_name()}"

    def get_success_url(self):
        return reverse(self.list_url_name)

    def get_success_message(self):
        return self.success_message or (
            f"{self.verbose_name().capitalize()} {self.success_verb} successfully."
        )

    @transaction.atomic
    def form_valid(self, form):
        before, before_scopes = {}, {}
        if self.supports_members():
            from core.services.audit import configuration_values, scope_ids
            previous = self.model.objects.filter(pk=form.instance.pk).first()
            if previous:
                before = configuration_values(previous, form._meta.fields)
                before_scopes = scope_ids(previous)
        members_form = self.get_members_form() if self.supports_members() else None
        if members_form and members_form.is_bound and not members_form.is_valid():
            return self.form_invalid(form)
        response = super().form_valid(form)
        if members_form and members_form.is_bound:
            members_form.save(self.object, self.request.user)
        if self.supports_members():
            from core.services.resources import add_resource
            for upload in form.cleaned_data.get("resource_files", []):
                add_resource(self.object, upload, self.request.user)
        from core.models import ChangeHistory, Cohort, log_change
        action = (
            ChangeHistory.Action.CREATE
            if self.title_verb == "Add"
            else ChangeHistory.Action.UPDATE
        )
        cohort = self.object if isinstance(self.object, Cohort) else getattr(self.object, "cohort", None)
        audit_details = {}
        if self.supports_members():
            after = configuration_values(self.object, form._meta.fields)
            audit_details = {
                "changes": {name: {"before": before.get(name), "after": value}
                            for name, value in after.items() if before.get(name) != value},
                "scope_ids": scope_ids(self.object), "before_scope_ids": before_scopes,
            }
        log_change(
            actor=self.request.user,
            action=action,
            entity_type=self.verbose_name().capitalize(),
            entity_name=str(self.object),
            entity_id=getattr(self.object, "pk", None),
            cohort=cohort,
            description=self.get_success_message(),
            details=audit_details,
        )
        if isinstance(self.object, Cohort) and action == ChangeHistory.Action.CREATE:
            save_notice(self.request, self.get_success_message(),
                        reverse("cohort_manage", args=[self.object.pk]), "Set up cohort")
        else:
            messages.success(self.request, self.get_success_message())
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            title=self.get_title(),
            eyebrow=self.eyebrow,
            description=self.description,
            submit_label=self.submit_label,
            form_layout=self.form_layout,
            cancel_url=reverse(self.list_url_name),
        )
        if self.supports_members():
            from core.models import ChangeHistory
            context["members_form"] = self.get_members_form()
            if getattr(self, "object", None):
                history = ChangeHistory.objects.filter(entity_type="Member")
                if self.model._meta.model_name == "cohort":
                    history = history.filter(cohort=self.object)
                else:
                    history = history.filter(details__scope_type=self.model._meta.model_name,
                                             details__scope_id=self.object.pk)
                context["member_history"] = history.select_related("actor")[:20]
        return context


class AdminCreateView(AdminFormMixin, CreateView):
    title_verb = "Add"
    success_verb = "created"


class AdminUpdateView(AdminFormMixin, UpdateView):
    title_verb = "Edit"
    success_verb = "updated"


class AdminDeleteView(AdminRequiredMixin, DeleteView):
    """Retain children and audit links when a scope becomes inactive."""

    http_method_names = ["post"]
    list_url_name = None

    @transaction.atomic
    def form_valid(self, form):
        from core.models import ChangeHistory, log_change
        from core.services.audit import scope_ids

        label = self.model._meta.verbose_name.capitalize()
        self.object.deactivate()
        log_change(
            actor=self.request.user,
            action=ChangeHistory.Action.DEACTIVATE,
            entity_type=label,
            entity_name=str(self.object),
            entity_id=self.object.pk,
            description=f"{label} '{self.object}' deactivated.",
            details={"scope_ids": scope_ids(self.object)},
        )
        messages.success(self.request, f"{label} deactivated. Related records were retained.")
        return redirect(self.list_url_name)
