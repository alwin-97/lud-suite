from django.urls import include, path, re_path

from core.views import cohort_defaults, portal, auth, configuration, dashboard, reports, tasks_questions, tracker, users, workspace
from core.views.resource_details import ConfigurationDetailView
from core.views import resources
from core.models import Location, Chapter, Cohort


def crud_urls(route, name, list_view, create_view, update_view, delete_view=None, pk_kwarg=None):
    """list / new / <id>/edit / <id>/delete for one resource.

    URL names are <name>_list, <name>_create, <name>_edit, <name>_delete and the
    object id kwarg is <name>_id unless pk_kwarg is given, e.g. location_edit(location_id).
    """
    pk = pk_kwarg or f"{name}_id"
    patterns = [
        path(route, list_view.as_view(), name=f"{name}_list"),
        path(f"{route}new/", create_view.as_view(), name=f"{name}_create"),
        path(f"{route}<int:{pk}>/edit/", update_view.as_view(pk_url_kwarg=pk), name=f"{name}_edit"),
    ]
    if delete_view is not None:
        patterns.append(
            path(f"{route}<int:{pk}>/delete/", delete_view.as_view(pk_url_kwarg=pk), name=f"{name}_delete")
        )
    return patterns


configuration_patterns = [
    path("settings/", cohort_defaults.settings_view, name="dreams_settings"),
    path("settings/terms/new/", cohort_defaults.edit, name="default_term_create"),
    path("settings/terms/<int:term_id>/edit/", cohort_defaults.edit, name="default_term_edit"),
    path("settings/terms/<int:term_id>/remove/", cohort_defaults.remove, name="default_term_remove"),
    path("settings/terms/<int:term_id>/parameters/new/", cohort_defaults.edit,
         {"measure": True}, name="default_measure_create"),
    path("settings/terms/<int:term_id>/parameters/<int:measure_id>/edit/", cohort_defaults.edit,
         {"measure": True}, name="default_measure_edit"),
    path("settings/terms/<int:term_id>/parameters/<int:measure_id>/remove/", cohort_defaults.remove,
         name="default_measure_remove"),
    path("cohorts/<int:cohort_id>/settings/", cohort_defaults.local_settings, name="cohort_settings"),
    path("cohorts/<int:cohort_id>/terms/<int:term_id>/settings/", cohort_defaults.local_settings,
         name="term_settings"),
    path("cohorts/<int:cohort_id>/terms/<int:term_id>/defaults/", cohort_defaults.copy_defaults,
         name="term_copy_defaults"),
    path("cohorts/<int:cohort_id>/status/", tracker.cohort_status, name="cohort_status"),
    path("cohorts/<int:cohort_id>/tracker/import/", tracker.tracker_form,
         {"operation": "import"}, name="tracker_import"),
    path("cohorts/<int:cohort_id>/observations/", tracker.tracker,
         {"observations": True}, name="cohort_observations"),
    path("cohorts/<int:cohort_id>/observations/new/", tracker.tracker_form,
         {"operation": "observe"}, name="observation_create"),
    path("cohorts/<int:cohort_id>/tracker/", tracker.tracker, name="tracker"),
    path("cohorts/<int:cohort_id>/terms/<int:term_id>/measures/new/", tracker.tracker_form,
         {"operation": "measure"}, name="measure_create"),
    path("cohorts/<int:cohort_id>/terms/<int:term_id>/measures/<int:measure_id>/edit/", tracker.tracker_form,
         {"operation": "measure"}, name="measure_edit"),
    path("cohorts/<int:cohort_id>/terms/<int:term_id>/measures/import/", tracker.tracker_form,
         {"operation": "import"}, name="measure_import"),
    path("cohorts/<int:cohort_id>/terms/<int:term_id>/evaluate/", tracker.tracker_form,
         {"operation": "evaluate"}, name="evaluation_create"),
    *[
        path(f"{route}/<int:pk>/", ConfigurationDetailView.as_view(model=model, resource_name=name), name=f"{name}_detail")
        for route, name, model in (("locations", "location", Location),
                                   ("chapters", "chapter", Chapter), ("cohorts", "cohort", Cohort))
    ],
    path("", configuration.ConfigurationHomeView.as_view(), name="configuration_home"),
    *crud_urls(
        "locations/", "location",
        configuration.LocationListView, configuration.LocationCreateView,
        configuration.LocationUpdateView, configuration.LocationDeleteView,
    ),
    *crud_urls(
        "chapters/", "chapter",
        configuration.ChapterListView, configuration.ChapterCreateView,
        configuration.ChapterUpdateView, configuration.ChapterDeleteView,
    ),
    *crud_urls(
        "cohorts/", "cohort",
        configuration.CohortListView, configuration.CohortCreateView,
        configuration.CohortUpdateView, configuration.CohortDeleteView,
    ),
    path("cohorts/<int:cohort_id>/manage/", configuration.CohortManageView.as_view(), name="cohort_manage"),
    path(
        "cohorts/<int:cohort_id>/members/<int:membership_id>/toggle/",
        configuration.CohortMemberActionView.as_view(action="toggle"),
        name="cohort_member_toggle",
    ),
    path(
        "cohorts/<int:cohort_id>/members/<int:membership_id>/remove/",
        configuration.CohortMemberActionView.as_view(action="remove"),
        name="cohort_member_remove",
    ),
    path(
        "cohorts/<int:cohort_id>/members/<int:membership_id>/reallocate/",
        configuration.CohortMemberReallocateView.as_view(),
        name="cohort_member_reallocate",
    ),
    path(
        "cohorts/<int:cohort_id>/mentors/allocate/",
        configuration.CohortMentorAllocateView.as_view(),
        name="cohort_mentor_allocate",
    ),
    path(
        "cohorts/<int:cohort_id>/mentors/<int:assignment_id>/remove/",
        configuration.CohortMentorUnassignView.as_view(),
        name="cohort_mentor_unassign",
    ),
    path(
        "cohorts/<int:cohort_id>/timeline/",
        configuration.CohortTimelineView.as_view(),
        name="cohort_timeline",
    ),
    path(
        "cohorts/<int:cohort_id>/activities/new/",
        configuration.CohortActivityCreateView.as_view(),
        name="cohort_activity_create",
    ),
    path(
        "cohorts/<int:cohort_id>/activities/<int:activity_id>/edit/",
        configuration.CohortActivityUpdateView.as_view(),
        name="cohort_activity_edit",
    ),
    path(
        "cohorts/<int:cohort_id>/activities/<int:activity_id>/delete/",
        configuration.CohortActivityDeleteView.as_view(),
        name="cohort_activity_delete",
    ),
    path(
        "cohorts/<int:cohort_id>/terms/new/",
        configuration.CohortTermCreateView.as_view(),
        name="cohort_term_create",
    ),
    path(
        "cohorts/<int:cohort_id>/terms/<int:term_id>/",
        configuration.CohortTermDetailView.as_view(),
        name="cohort_term_detail",
    ),
    path(
        "cohorts/<int:cohort_id>/terms/<int:term_id>/edit/",
        configuration.CohortTermUpdateView.as_view(),
        name="cohort_term_edit",
    ),
    path(
        "cohorts/<int:cohort_id>/terms/<int:term_id>/delete/",
        configuration.CohortTermDeleteView.as_view(),
        name="cohort_term_delete",
    ),
    path(
        "cohorts/<int:cohort_id>/terms/<int:term_id>/resources/<int:resource_id>/delete/",
        configuration.CohortTermResourceDeleteView.as_view(),
        name="cohort_term_resource_delete",
    ),
    # Term Tasks
    path(
        "cohorts/<int:cohort_id>/terms/<int:term_id>/tasks/new/",
        tasks_questions.CohortTermTaskCreateView.as_view(),
        name="cohort_term_task_create",
    ),
    path(
        "cohorts/<int:cohort_id>/terms/<int:term_id>/tasks/<int:task_id>/",
        tasks_questions.CohortTermTaskDetailView.as_view(),
        name="cohort_term_task_detail",
    ),
    path(
        "cohorts/<int:cohort_id>/terms/<int:term_id>/tasks/<int:task_id>/edit/",
        tasks_questions.CohortTermTaskUpdateView.as_view(),
        name="cohort_term_task_edit",
    ),
    path(
        "cohorts/<int:cohort_id>/terms/<int:term_id>/tasks/<int:task_id>/delete/",
        tasks_questions.CohortTermTaskDeleteView.as_view(),
        name="cohort_term_task_delete",
    ),
    path(
        "cohorts/<int:cohort_id>/terms/<int:term_id>/tasks/<int:task_id>/submissions/<int:submission_id>/review/",
        tasks_questions.TaskSubmissionReviewView.as_view(),
        name="task_submission_review",
    ),
    # Term Questions
    path(
        "cohorts/<int:cohort_id>/terms/<int:term_id>/questions/new/",
        tasks_questions.CohortTermQuestionCreateView.as_view(),
        name="cohort_term_question_create",
    ),
    path(
        "cohorts/<int:cohort_id>/terms/<int:term_id>/questions/<int:question_id>/",
        tasks_questions.CohortTermQuestionDetailView.as_view(),
        name="cohort_term_question_detail",
    ),
    path(
        "cohorts/<int:cohort_id>/terms/<int:term_id>/questions/<int:question_id>/edit/",
        tasks_questions.CohortTermQuestionUpdateView.as_view(),
        name="cohort_term_question_edit",
    ),
    path(
        "cohorts/<int:cohort_id>/terms/<int:term_id>/questions/<int:question_id>/delete/",
        tasks_questions.CohortTermQuestionDeleteView.as_view(),
        name="cohort_term_question_delete",
    ),
    path(
        "cohorts/<int:cohort_id>/terms/<int:term_id>/questions/<int:question_id>/responses/<int:response_id>/review/",
        tasks_questions.QuestionResponseReviewView.as_view(),
        name="question_response_review",
    ),
    path(
        "permissions/",
        configuration.RolePermissionMatrixView.as_view(),
        name="role_permissions_matrix",
    ),
]

user_patterns = crud_urls(
    "", "platform_user",
    users.PlatformUserListView, users.PlatformUserCreateView, users.PlatformUserUpdateView,
    pk_kwarg="user_id",
)

urlpatterns = [
    path("home/profile/", portal.profile, name="profile"),
    path("home/", portal.launcher, name="launcher"),
    path("dreams/", portal.dreams, name="dreams"),
    path("platform/users/", portal.directory, name="central_users"),
    path("platform/users/new/", portal.edit, name="central_create"),
    path("platform/users/<int:pk>/edit/", portal.edit, name="central_edit"),
    path("platform/applications/", portal.directory, {"applications": True}, name="applications"),
    path("platform/applications/new/", portal.edit, {"applications": True}, name="app_create"),
    path("platform/applications/<int:pk>/edit/", portal.edit, {"applications": True}, name="app_edit"),
    re_path(r"^(?P<old>admin/(?:configuration|users|audit-log)/.*|(?:workspace|dashboard|resources)/.*)$", portal.legacy),
    path("dreams/resources/", resources.resource_library, name="resource_library"),
    path("dreams/resources/files/<int:resource_id>/", resources.resource_file, name="resource_file"),
    path("dreams/resources/files/<int:resource_id>/remove/", resources.resource_remove, name="resource_remove"),
    path("dreams/resources/<str:scope_type>/<int:scope_id>/", resources.resource_library, name="scope_resources"),
    path("", auth.login_view, name="login"),
    path("dreams/dashboard/", dashboard.AdminDashboardView.as_view(), name="admin_dashboard"),
    path("dreams/workspace/", workspace.workspace_home_view, name="workspace_home"),
    path("role-redirect/", auth.role_redirect_view, name="role-redirect"),
    path("logout/", auth.logout_view, name="logout"),
    path("dreams/configuration/", include(configuration_patterns)),
    path("dreams/users/", include(user_patterns)),
    path("dreams/users/<int:user_id>/activity-report/", reports.UserActivityReportDetailView.as_view(), name="user_activity_report"),
    path("dreams/users/<int:user_id>/activity-report/new/", reports.UserActivityReportCreateView.as_view(), name="user_activity_report_create"),
    path("dreams/users/<int:user_id>/activity-report/<int:report_id>/edit/", reports.UserActivityReportUpdateView.as_view(), name="user_activity_report_edit"),
    path("dreams/users/<int:user_id>/activity-report/<int:report_id>/delete/", reports.UserActivityReportDeleteView.as_view(), name="user_activity_report_delete"),
    path("dreams/users/<int:user_id>/activity-report/<int:report_id>/review/", reports.UserActivityReportReviewView.as_view(), name="user_activity_report_review"),
    path("dreams/audit-log/", configuration.AuditTrailReviewView.as_view(), name="audit_log"),
]
