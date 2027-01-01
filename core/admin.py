from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from core.models import (
    ChangeHistory,
    Chapter,
    Cohort,
    CohortActivity,
    CohortMembership,
    CustomUser,
    Location,
    MentorAssignment,
    QuestionResponse,
    RolePermission,
    TaskSubmission,
    Term,
    TermQuestion,
    TermResource,
    TermTask,
    UserActivityReport,
)


class RetainRecords:
    """Use the active checkbox instead of Django's cascading delete screen."""

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if self.model._default_manager.name != "active" or not self.has_view_or_change_permission(request):
            return queryset
        # Include inactive records so administrators can restore them.
        return self.model.objects.order_by(*self.get_ordering(request))


class CohortMembershipInline(RetainRecords, admin.TabularInline):
    model = CohortMembership
    extra = 0


@admin.register(CustomUser)
class CustomUserAdmin(RetainRecords, UserAdmin):
    list_display = (
        "username",
        "email",
        "role",
        "is_active",
        "is_superuser",
    )
    list_filter = ("role", "is_active", "is_superuser")
    search_fields = ("username", "email", "first_name", "last_name")
    inlines = (CohortMembershipInline,)

    fieldsets = UserAdmin.fieldsets + (
        ("Platform access", {"fields": ("role",)}),
        ("Education", {"fields": ("grade", "school")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Platform access", {"fields": ("email", "role")}),
        ("Education", {"fields": ("grade", "school")}),
    )


@admin.register(Location)
class LocationAdmin(RetainRecords, admin.ModelAdmin):
    list_display = ("name", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name",)


@admin.register(Chapter)
class ChapterAdmin(RetainRecords, admin.ModelAdmin):
    list_display = ("name", "location", "is_active")
    list_filter = ("location", "is_active")
    search_fields = ("name", "location__name")


@admin.register(Cohort)
class CohortAdmin(RetainRecords, admin.ModelAdmin):
    def save_model(self, request, obj, form, change):
        from core.services.cohort_defaults import apply_cohort_defaults

        super().save_model(request, obj, form, change)
        if not change:
            apply_cohort_defaults(obj)

    list_display = ("name", "chapter", "start_date", "end_date", "is_active")
    list_filter = ("chapter", "is_active")
    search_fields = ("name", "chapter__name", "chapter__location__name")


@admin.register(CohortMembership)
class CohortMembershipAdmin(RetainRecords, admin.ModelAdmin):
    list_display = ("user", "cohort", "role", "is_active")
    list_filter = ("role", "is_active", "cohort__chapter")
    search_fields = ("user__email", "user__first_name", "user__last_name")


class TermResourceInline(RetainRecords, admin.TabularInline):
    model = TermResource
    extra = 1


@admin.register(Term)
class TermAdmin(RetainRecords, admin.ModelAdmin):
    list_display = ("name", "cohort", "sequence", "start_date", "end_date", "is_active")
    list_filter = ("is_active", "cohort__chapter")
    search_fields = ("name", "cohort__name")
    inlines = (TermResourceInline,)


@admin.register(TermResource)
class TermResourceAdmin(RetainRecords, admin.ModelAdmin):
    list_display = ("is_active", "title", "term", "resource_type", "created_at")
    list_filter = ("is_active", "resource_type", "term__cohort")
    search_fields = ("title", "term__name", "description")


@admin.register(ChangeHistory)
class ChangeHistoryAdmin(RetainRecords, admin.ModelAdmin):
    list_display = ("created_at", "actor", "action", "entity_type", "entity_name", "cohort")
    list_filter = ("action", "entity_type", "created_at")
    search_fields = ("entity_name", "description", "actor__email", "actor__first_name", "actor__last_name")
    readonly_fields = ("created_at", "actor", "action", "entity_type", "entity_id", "entity_name", "cohort", "description", "details")


@admin.register(CohortActivity)
class CohortActivityAdmin(RetainRecords, admin.ModelAdmin):
    list_display = ("is_active", "title", "cohort", "term", "status", "target_audience", "start_date", "end_date")
    list_filter = ("is_active", "status", "target_audience", "term__cohort")
    search_fields = ("title", "description", "cohort__name", "term__name")


@admin.register(RolePermission)
class RolePermissionAdmin(RetainRecords, admin.ModelAdmin):
    list_display = ("is_active", "role", "resource", "can_create", "can_read", "can_update", "can_delete")
    list_filter = ("is_active", "role", "resource")
    list_editable = ("can_create", "can_read", "can_update", "can_delete")


@admin.register(UserActivityReport)
class UserActivityReportAdmin(RetainRecords, admin.ModelAdmin):
    list_display = ("is_active", "title", "user", "cohort", "role", "term", "status", "hours_spent", "report_date")
    list_filter = ("is_active", "status", "progress_status", "cohort", "role")
    search_fields = ("title", "summary", "user__email", "user__first_name", "user__last_name")


class TaskSubmissionInline(RetainRecords, admin.TabularInline):
    model = TaskSubmission
    extra = 0
    readonly_fields = ("user", "submitted_at", "updated_at")


@admin.register(TermTask)
class TermTaskAdmin(RetainRecords, admin.ModelAdmin):
    list_display = ("title", "term", "target_audience", "due_date", "points", "is_active")
    list_filter = ("target_audience", "is_active", "term__cohort")
    search_fields = ("title", "description", "term__name")
    inlines = (TaskSubmissionInline,)


@admin.register(TaskSubmission)
class TaskSubmissionAdmin(RetainRecords, admin.ModelAdmin):
    list_display = ("is_active", "task", "user", "status", "score", "submitted_at", "reviewed_by")
    list_filter = ("is_active", "status", "task__term__cohort")
    search_fields = ("user__email", "user__first_name", "task__title")


class QuestionResponseInline(RetainRecords, admin.TabularInline):
    model = QuestionResponse
    extra = 0
    readonly_fields = ("user", "submitted_at", "updated_at")


@admin.register(TermQuestion)
class TermQuestionAdmin(RetainRecords, admin.ModelAdmin):
    list_display = ("title", "term", "target_audience", "is_required", "due_date", "is_active")
    list_filter = ("target_audience", "is_required", "is_active", "term__cohort")
    search_fields = ("title", "prompt", "term__name")
    inlines = (QuestionResponseInline,)


@admin.register(QuestionResponse)
class QuestionResponseAdmin(RetainRecords, admin.ModelAdmin):
    list_display = ("is_active", "question", "user", "status", "submitted_at", "reviewed_by")
    list_filter = ("is_active", "status", "question__term__cohort")
    search_fields = ("user__email", "user__first_name", "question__title")


@admin.register(MentorAssignment)
class MentorAssignmentAdmin(RetainRecords, admin.ModelAdmin):
    list_display = ("mentor", "mentee", "cohort", "is_active", "created_at", "assigned_by")
    list_filter = ("is_active", "cohort")
    search_fields = ("mentor__email", "mentor__first_name", "mentee__email", "mentee__first_name")





