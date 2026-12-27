from allauth.account.adapter import get_adapter as get_account_adapter
from allauth.socialaccount.adapter import get_adapter as get_social_adapter
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST


LOGIN_TEMPLATE = "core/auth/login.html"


def _destination_for(user):
    return "admin_dashboard" if user.is_platform_admin else "workspace_home"


def _password_login_redirect():
    return redirect(f"{reverse('login')}?method=password")


@sensitive_post_parameters("password")
def login_view(request):
    if request.user.is_authenticated and request.user.is_authorized_user:
        return redirect(_destination_for(request.user))

    if request.user.is_authenticated:
        logout(request)

    if request.method == "POST":
        # Older sign-in forms posted the identifier under "email".
        identifier = request.POST.get("username", request.POST.get("email", "")).strip()
        password = request.POST.get("password", "")
        if not identifier or not password:
            messages.error(request, "Enter your username or email and password.")
            return _password_login_redirect()

        try:
            user = get_account_adapter(request).authenticate(
                request, username=identifier, password=password
            )
        except ValidationError as error:
            messages.error(request, error.messages[0])
            return _password_login_redirect()

        if user is None or not user.is_authorized_user:
            messages.error(request, "Invalid username, email or password.")
            return _password_login_redirect()

        login(request, user)
        return redirect(_destination_for(user))

    google_login_enabled = bool(
        get_social_adapter(request).list_apps(request, provider="google")
    )
    return render(
        request,
        LOGIN_TEMPLATE,
        {"google_login_enabled": google_login_enabled},
    )


@login_required
def role_redirect_view(request):
    if request.user.is_authorized_user:
        return redirect(_destination_for(request.user))

    logout(request)
    messages.error(request, "Your account has not been provisioned for access.")
    return redirect("login")


@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, "You have been signed out.")
    return redirect("login")
