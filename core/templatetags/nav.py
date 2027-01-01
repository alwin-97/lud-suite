from django import template

from core.navigation import ADMIN_NAV, member_nav

register = template.Library()


@register.inclusion_tag("components/shell/sidebar.html", takes_context=True)
def admin_sidebar(context, items=None):
    request = context.get("request")
    match = getattr(request, "resolver_match", None)
    current = match.url_name if match else None
    user = context.get("user")
    if current in {"tracker", "tracker_import", "measure_create", "measure_edit", "measure_import",
                   "evaluation_create", "term_settings", "term_copy_defaults"}:
        current = "cohort_manage"
    admin = user.is_dreams_admin
    if items is None:
        items = ADMIN_NAV if admin else member_nav(user)
    return {
        "items": [item.resolve(current) for item in items],
        "navigation_label": "Admin navigation" if admin else "Workspace navigation",
    }


@register.simple_tag
def launcher_apps(user):
    from core.models import Application
    grants = set(user.applications.values_list("pk", flat=True))
    apps = list(Application.objects.all())
    for app in apps:
        app.available = app.is_active and (app.public or user.is_platform_admin or app.pk in grants)
    return apps
