from django import template

from core.navigation import ADMIN_NAV, member_nav

register = template.Library()


@register.inclusion_tag("components/shell/sidebar.html", takes_context=True)
def admin_sidebar(context, items=None):
    request = context.get("request")
    match = getattr(request, "resolver_match", None)
    current = match.url_name if match else None
    user = context.get("user")
    admin = user.is_platform_admin
    if items is None:
        items = ADMIN_NAV if admin else member_nav(user)
    return {
        "items": [item.resolve(current) for item in items],
        "navigation_label": "Admin navigation" if admin else "Workspace navigation",
    }
