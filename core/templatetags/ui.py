"""UI components that need Python: slots, csrf or computed markup.
Plain-markup components are includes in templates/components/ (see docs)."""
from django import template
from django.http import QueryDict
from django.template.loader import render_to_string
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()


def _slot(content):
    # Block content always carries whitespace; treat whitespace-only as empty.
    return mark_safe(content.strip())


@register.simple_block_tag
def page_header(content, title, eyebrow="", description="", sections=None):
    """{% page_header title=… eyebrow=… description=… %}<actions>{% endpage_header %}"""
    return render_to_string(
        "components/page_header.html",
        {
            "title": title,
            "eyebrow": eyebrow,
            "description": description,
            "actions": _slot(content),
            "sections": sections or [],
        },
    )


@register.simple_block_tag
def data_table(content, empty="No records yet.", id=""):
    """{% data_table id="x-table" empty="No x yet." %}<thead>…</thead><tbody>…</tbody>{% enddata_table %}

    The id is required when the page adds components/table_filters.html.
    """
    return render_to_string(
        "components/data_table.html",
        {"content": _slot(content), "empty": empty, "id": id},
    )


@register.simple_block_tag
def status_card(content, title, code="", icon="info", tone="brand", action_url="", action_label="", action_icon=""):
    """Centered status card for 403/404/500 and sign-in errors; the body is the message."""
    return render_to_string(
        "components/status_card.html",
        {
            "title": title,
            "code": code,
            "icon": icon,
            "tone": tone,
            "action_url": action_url,
            "action_label": action_label,
            "action_icon": action_icon,
            "body": _slot(content),
        },
    )


@register.simple_tag
def status_badge(active, on="Active", off="Inactive"):
    return format_html(
        '<span class="status-badge{}">{}</span>',
        " status-badge--active" if active else "",
        on if active else off,
    )


@register.inclusion_tag("components/row_actions.html", takes_context=True)
def row_actions(context, edit_url, delete_url="", confirm="Deactivate this item?",
                edit_label="Edit", manage_url="", view_url="", resources_url="", is_active=True):
    """Renders the actions <td>: an optional Manage link, an Edit link and,
    optionally, a confirmed POST deactivation."""
    return {
        "resources_url": resources_url,
        "view_url": view_url,
        "manage_url": manage_url,
        "edit_url": edit_url,
        "edit_label": edit_label,
        "delete_url": delete_url if is_active else "",
        "confirm": confirm,
        "csrf_token": context.get("csrf_token"),
    }


@register.simple_tag(takes_context=True)
def has_perm(context, resource, action=None, cohort=None):
    """Check if the current user has role permission for action on resource.

    Supports:
        {% has_perm "terms" "create" as can_create %}
        {% has_perm "terms:create" as can_create %}
        {% has_perm "terms" "create" cohort as can_create %}
    """
    request = context.get("request")
    user = getattr(request, "user", None) or context.get("user")
    if not user or not getattr(user, "is_authenticated", False):
        return False

    if action is None and ":" in resource:
        resource, action = resource.split(":", 1)
    elif action is None:
        action = "read"

    from core.permissions import has_role_permission

    target_cohort = cohort or context.get("cohort")
    return has_role_permission(user, resource, action, cohort=target_cohort)


@register.inclusion_tag("components/pagination.html", takes_context=True)
def pagination(context, page, param="page", anchor="", label="Records"):
    """Independent section pagination that retains the other page and filter choices."""
    request = context.get("request")

    def url(number):
        query = request.GET.copy() if request else QueryDict(mutable=True)
        query[param] = number
        return (request.path if request else "") + f"?{query.urlencode()}" + (f"#{anchor}" if anchor else "")

    links = []
    for number in page.paginator.get_elided_page_range(page.number, on_each_side=1, on_ends=1):
        links.append({"number": number, "url": url(number) if isinstance(number, int) else "",
                      "current": number == page.number})
    return {
        "page": page, "label": label, "links": links,
        "previous_url": url(page.previous_page_number()) if page.has_previous() else "",
        "next_url": url(page.next_page_number()) if page.has_next() else "",
    }



@register.simple_tag(takes_context=True)
def cohort_home_url(context, cohort):
    from core.navigation import cohort_home

    return cohort_home(context["user"], cohort)
