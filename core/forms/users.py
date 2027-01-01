from django import forms
from django.contrib.auth.forms import SetPasswordMixin, UsernameField
from django.db import transaction
from django.db.models import Q

from core.forms.base import StyledModelForm
from core.models import ACTIVE_COHORT_CHAIN_FILTER, Application, Cohort, CohortMembership, CustomUser


class AssignmentPicker(forms.CheckboxSelectMultiple):
    """Location -> cohort role picker.

    ``locations`` is built by the form: a list of dicts with name and
    cohorts (each with its role options). Every checkbox stays in the page, so
    choices made under one location survive switching to another; the
    static/js/components/assignment-picker.js script only shows one location
    at a time. Without JavaScript every location is listed.
    """

    template_name = "components/forms/assignment_picker.html"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.locations = []

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        selected = {str(item) for item in (value or [])}
        locations = []
        for location in self.locations:
            cohorts = [
                {
                    **cohort,
                    "roles": [
                        {**role, "checked": role["value"] in selected}
                        for role in cohort["roles"]
                    ],
                }
                for cohort in location["cohorts"]
            ]
            locations.append({**location, "cohorts": cohorts})
        context["widget"]["locations"] = locations
        context["widget"]["selected_count"] = len(selected)
        return context


class AccountForm(SetPasswordMixin, StyledModelForm):
    password1, password2 = SetPasswordMixin.create_password_fields("New password", "Confirm password")

    class Meta:
        model = CustomUser
        fields = ("first_name", "last_name", "email", "username", "grade", "school", "password1", "password2", "is_active")
        field_classes = {"username": UsernameField}
        help_texts = {
            "username": "Optional. Leave blank to use the email address as the username.",
            "is_active": "Inactive users cannot sign in, even if they have cohort roles.",
        }

    def __init__(self, *args, **kwargs):
        self.actor = kwargs.pop("actor", None)
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True
        self.fields["username"].required = False
        self.fields["password1"].required = self.fields["password2"].required = False
        self.fields["password2"].help_text = (
            "Leave both fields blank to keep the current password."
            if self.instance.has_usable_password() and self.instance.pk
            else "Leave both fields blank for Google sign-in only."
        )

    def clean_email(self):
        if self.fields["email"].disabled:
            return self.instance.email
        email = self.cleaned_data["email"].strip().lower()
        if len(email) > 150:
            raise forms.ValidationError("Email address cannot exceed 150 characters.")
        existing = CustomUser.objects.filter(Q(email__iexact=email) | Q(username__iexact=email))
        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise forms.ValidationError("A user with this email address already exists.")
        return email

    def clean_username(self):
        if self.fields["username"].disabled:
            return self.instance.username
        username = self.cleaned_data["username"]
        if "username" not in self.data:
            username = self.instance.username
        if not username or username == self.instance.email:
            username = self.cleaned_data.get("email", "")
        others = CustomUser.objects.exclude(pk=self.instance.pk)
        if username and others.filter(Q(username__iexact=username) | Q(email__iexact=username)).exists():
            raise forms.ValidationError("This username is already in use.")
        return username

    def clean(self):
        data = super().clean()
        if bool(data.get("password1")) != bool(data.get("password2")):
            self.add_error("password2", "Enter the new password in both fields.")
        self.validate_passwords()
        return data

    def _post_clean(self):
        super()._post_clean()
        self.validate_password_for_user(self.instance)

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        if self.cleaned_data["password1"]:
            self.set_password_and_save(user, commit=False)
        elif not user.pk:
            user.set_unusable_password()

        if not commit:
            return user

        user.save()
        self.save_m2m()
        return user


class CentralUserForm(AccountForm):
    applications = forms.ModelMultipleChoiceField(
        queryset=Application.objects.filter(public=False), required=False,
        widget=forms.CheckboxSelectMultiple, help_text="Public applications are available to everyone.",
    )

    class Meta(AccountForm.Meta):
        fields = ("first_name", "last_name", "email", "username", "password1", "password2",
                  "is_active", "role", "applications", "dreams_admin")
        labels = {"role": "Platform role"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["applications"].widget.attrs["class"] = "grant-options"
        self.fields["dreams_admin"].help_text = "Includes access to DREAMS. Clear both checkboxes to revoke access."
        if self.instance.pk:
            self.initial["applications"] = list(self.instance.applications.values_list("pk", flat=True))
            if self.actor == self.instance or self.instance.is_staff or self.instance.is_superuser:
                self.fields["role"].disabled = True
                self.fields["is_active"].disabled = True

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            apps = list(self.cleaned_data["applications"])
            if user.dreams_admin:
                apps.append(Application.objects.get(slug="dreams"))
            user.app_grants.exclude(application__in=apps).deactivate()
            for app in set(apps):
                app.grant(user)
        return user


class PlatformUserForm(AccountForm):
    assignments = forms.MultipleChoiceField(
        label="Cohort roles",
        required=False,
        widget=AssignmentPicker,
        help_text=(
            "Choose a location, then tick every role this person holds in "
            "that location's cohorts. Only active locations are offered."
        ),
    )

    field_wrapper_classes = {"assignments": "form-field--full assignment-field"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.actor and not self.actor.is_platform_admin:
            self.fields.pop("is_active")
            if self.instance.pk:
                for name in ("username", "email", "first_name", "last_name", "password1", "password2"):
                    self.fields[name].disabled = True
                self.fields["password2"].help_text = "Credentials are managed by a platform administrator."
        current_cohort_ids = set()
        if self.instance.pk:
            self.initial["assignments"] = [
                f"{cohort_id}:{role}"
                for cohort_id, role in self.instance.cohort_memberships.filter(is_active=True).values_list(
                    "cohort_id", "role"
                )
            ]
            current_cohort_ids = {
                int(value.split(":", 1)[0]) for value in self.initial["assignments"]
            }

        choices, locations = self._assignment_options(current_cohort_ids)
        self.fields["assignments"].choices = choices
        self.fields["assignments"].widget.locations = locations

    @staticmethod
    def _assignment_options(current_cohort_ids):
        """Cohorts a role can be given in: the whole chain (location,
        chapter, cohort) must be active. Cohorts the user already belongs to
        stay listed so saving never silently drops them."""
        cohorts = (
            Cohort.objects.filter(
                Q(**ACTIVE_COHORT_CHAIN_FILTER) | Q(pk__in=current_cohort_ids)
            )
            .select_related("chapter", "chapter__location")
            .order_by(
                "chapter__location__name",
                "chapter__name",
                "-start_date",
                "name",
            )
        )
        choices = []
        locations = {}
        for cohort in cohorts:
            location = cohort.chapter.location
            entry = locations.setdefault(
                location.pk,
                {
                    "key": location.pk,
                    "name": location.name,
                    "cohorts": [],
                },
            )
            roles = []
            for role, role_label in CohortMembership.ROLE_CHOICES:
                value = f"{cohort.pk}:{role}"
                choices.append((value, f"{cohort.name} — {role_label}"))
                roles.append({"value": value, "label": role_label})
            entry["cohorts"].append(
                {
                    "id": cohort.pk,
                    "name": cohort.name,
                    "chapter": cohort.chapter.name,
                    "dates": f"{cohort.start_date:%d %b %Y} – {cohort.end_date:%d %b %Y}",
                    "active": cohort.is_active and cohort.chapter.is_active,
                    "roles": roles,
                }
            )
        return choices, list(locations.values())

    @transaction.atomic
    def save(self, commit=True):
        creating = not self.instance.pk
        user = super().save(commit=commit)
        if not commit:
            return user
        if creating:
            Application.objects.get(slug="dreams").grant(user)
        selected_assignments = {
            (int(value.split(":", 1)[0]), value.split(":", 1)[1])
            for value in self.cleaned_data["assignments"]
        }
        from core.services.memberships import add_membership, set_membership_active
        existing = {
            (membership.cohort_id, membership.role): membership
            for membership in user.cohort_memberships.all()
        }
        for key, membership in existing.items():
            if key not in selected_assignments:
                set_membership_active(membership, False, self.actor)

        for cohort_id, role in selected_assignments:
            add_membership(Cohort.objects.get(pk=cohort_id), user, role, self.actor)

        return user
