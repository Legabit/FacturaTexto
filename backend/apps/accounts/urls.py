"""Authentication URL routes."""

from django.urls import path

from apps.accounts.views import (
    AcceptInviteView,
    CsrfCookieView,
    LoginView,
    LogoutView,
    MeView,
    RegisterOrganizationView,
)

urlpatterns = [
    path("csrf/", CsrfCookieView.as_view(), name="auth-csrf"),
    path("register/", RegisterOrganizationView.as_view(), name="auth-register"),
    path("login/", LoginView.as_view(), name="auth-login"),
    path("logout/", LogoutView.as_view(), name="auth-logout"),
    path("me/", MeView.as_view(), name="auth-me"),
    path("accept-invite/", AcceptInviteView.as_view(), name="auth-accept-invite"),
]
