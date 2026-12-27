from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.utils.deprecation import MiddlewareMixin

from core.models import Application


class ApplicationAccess(MiddlewareMixin):
    """Check application grants on direct links and form posts, including open sessions."""

    def process_view(self, request, view_func, view_args, view_kwargs):
        root = "/" + request.path_info.strip("/").split("/")[0] + "/"
        if root in {"/home/", "/platform/", "//", "/accounts/", "/logout/", "/django-admin/"}:
            return
        app = Application.objects.filter(external=False, url=root).first()
        if not app and root != "/dreams/":
            return
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not app or not app.allows(request.user):
            raise PermissionDenied
