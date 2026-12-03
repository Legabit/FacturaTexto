"""Locked-down internal Superadmin site (never exposed to tenant accounts)."""

from django.contrib.admin import AdminSite
from django.http import HttpRequest


class SuperuserAdminSite(AdminSite):
    """Django Admin restricted exclusively to active internal Superadmins."""

    site_header = "FacturaTexto Internal Operations"
    site_title = "FacturaTexto Superadmin"
    index_title = "Platform Administration"

    def has_permission(self, request: HttpRequest) -> bool:
        user = getattr(request, "user", None)
        return bool(
            user is not None
            and user.is_authenticated
            and user.is_active
            and user.is_staff
            and user.is_superuser
        )


superuser_admin_site = SuperuserAdminSite(name="internal_admin")
