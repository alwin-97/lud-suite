import re

from django import forms
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.validators import URLValidator
from django.db import transaction
from django.db.models import Prefetch
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.debug import sensitive_post_parameters

from core.forms.base import StyledModelForm
from core.forms.users import CentralUserForm
from core.models import Application, ApplicationGrant, CustomUser, DreamsSettings


class ApplicationForm(StyledModelForm):
    class Meta:
        model = Application
        fields = ("name", "slug", "description", "logo", "url", "external", "public", "is_active", "order")
        labels = {"url": "Destination", "logo": "Logo URL"}
        help_texts = {"url": "Use an HTTPS address or an installed application path such as /events/."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["slug"].disabled = True
            if not self.instance.external:
                self.fields["url"].disabled = self.fields["external"].disabled = True
            if self.instance.slug == "dreams":
                self.fields["public"].disabled = True

    def clean(self):
        data = super().clean()
        url = data.get("url", "")
        if data.get("external"):
            try:
                URLValidator(schemes=["https", "http"])(url)
            except forms.ValidationError as error:
                self.add_error("url", error)
        elif not re.fullmatch(r"/[a-z][a-z0-9_-]*/", url) or url in {
            "/home/", "/platform/", "/accounts/", "/logout/", "/role-redirect/",
            "/django-admin/", "/admin/", "/workspace/", "/dashboard/", "/resources/",
        }:
            self.add_error("url", "Enter an application root such as /events/.")
        return data


class ProfileForm(StyledModelForm):
    class Meta:
        model = CustomUser
        fields = ("first_name", "last_name", "username", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("username", "email"):
            self.fields[name].disabled = True
            self.fields[name].help_text = "Managed by your platform administrator."


@login_required
def profile(request):
    form = ProfileForm(request.POST if request.method == "POST" else None, instance=request.user)
    return save_form(request, form, "My profile", "launcher")


class SettingsForm(StyledModelForm):
    class Meta:
        model = DreamsSettings
        fields = ("duration_months",)
        help_texts = {"duration_months": "Used when the cohort end date is left blank. Existing dates are preserved."}


def legacy(request, old):
    target = "/dreams/" + old.removeprefix("admin/")
    if request.META["QUERY_STRING"]:
        target += "?" + request.META["QUERY_STRING"]
    return HttpResponseRedirect(target, preserve_request=request.method != "GET")


@login_required
def launcher(request):
    return render(request, "core/portal/home.html", {"portal": True})


@login_required
def dreams(request):
    return redirect("admin_dashboard" if request.user.is_dreams_admin else "workspace_home")


@login_required
def directory(request, applications=False):
    if not request.user.is_platform_admin:
        raise PermissionDenied
    rows = (Application.objects.all() if applications else
            CustomUser.objects.prefetch_related(Prefetch(
                "app_grants", queryset=ApplicationGrant.objects.filter(is_active=True).select_related("application"),
                to_attr="active_grants",
            )).order_by("username"))
    return render(request, "core/portal/directory.html", {
        "portal": True, "applications": applications, "rows": rows,
        "title": "Applications" if applications else "Platform users",
        "create": "app_create" if applications else "central_create",
        "edit": "app_edit" if applications else "central_edit",
    })


def save_form(request, form, title, back, portal=True):
    drawer = request.headers.get("X-Form-Drawer") == "true"
    if request.method == "POST" and form.is_valid():
        obj = form.save()
        if obj == request.user:
            update_session_auth_hash(request, obj)
        messages.success(request, "Changes saved.")
        return JsonResponse({"saved": True}) if drawer else redirect(back)
    return render(request, "components/forms/drawer_form.html" if drawer else "core/admin/form.html", {
        "portal": portal, "title": title, "form": form, "form_layout": "grid",
        "eyebrow": "Platform" if portal else "DREAMS", "cancel_url": reverse(back),
    })


@login_required
@sensitive_post_parameters("password1", "password2")
@transaction.atomic
def edit(request, pk=None, applications=False):
    if not request.user.is_platform_admin:
        raise PermissionDenied
    model = Application if applications else CustomUser
    instance = get_object_or_404(model, pk=pk) if pk else None
    data = request.POST if request.method == "POST" else None
    verb = "Edit" if pk else "Add"
    if applications:
        return save_form(request, ApplicationForm(data, instance=instance), f"{verb} application", "applications")
    form = CentralUserForm(data, instance=instance, actor=request.user)
    return save_form(request, form, f"{verb} platform user", "central_users")
