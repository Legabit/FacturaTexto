"""Session authentication, invite acceptance, and team governance views."""

from __future__ import annotations

import logging
import uuid
from typing import Any, cast

from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.middleware.csrf import get_token
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.settings import api_settings
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.models import Membership, PortalRole, TeamInvite, User, WhatsAppRole
from apps.accounts.permissions import (
    IsOrgAdmin,
    IsOrgAdminOrSupervisor,
    IsOrgMember,
    get_request_org_id,
)
from apps.accounts.serializers import (
    AcceptInviteSerializer,
    AuthSessionSerializer,
    CsrfTokenSerializer,
    LoginSerializer,
    RegisterOrganizationSerializer,
    SupervisorOptionSerializer,
    TeamMembershipCreateSerializer,
    TeamMembershipSerializer,
    TeamMembershipUpdateSerializer,
)
from apps.core.aws import send_invite_email
from apps.organizations.models import Organization
from apps.tenancy.context import tenant_context, user_context

logger = logging.getLogger(__name__)


def _build_session_payload(request: Request, user: User) -> dict[str, Any]:
    with user_context(user.pk):
        memberships = list(
            Membership.objects.select_related("organization")
            .filter(user_id=user.pk, is_active=True, organization__is_active=True)
            .order_by("organization__name", "id")
        )
    serializer = AuthSessionSerializer(
        {
            "user": user,
            "memberships": memberships,
            "csrfToken": get_token(request),
        }
    )
    return cast(dict[str, Any], serializer.data)


class DynamicScopedRateThrottle(ScopedRateThrottle):
    """ScopedRateThrottle reading current api_settings so override_settings works in tests."""

    def get_rate(self) -> str | None:
        if self.scope is None:
            return None
        rate = api_settings.DEFAULT_THROTTLE_RATES.get(self.scope)
        return str(rate) if rate is not None else None


class CsrfCookieView(APIView):
    """Ensure CSRF cookie is set and return token for SPA memory storage."""

    authentication_classes = ()
    permission_classes = (AllowAny,)

    @extend_schema(responses={200: CsrfTokenSerializer}, auth=[], summary="Issue CSRF token")
    def get(self, request: Request) -> Response:
        return Response({"csrfToken": get_token(request)}, status=status.HTTP_200_OK)


@method_decorator(csrf_protect, name="dispatch")
class RegisterOrganizationView(APIView):
    """Self-service tenant signup creating User, Organization, and ADMIN Membership."""

    authentication_classes = ()
    permission_classes = (AllowAny,)
    throttle_classes = (DynamicScopedRateThrottle,)
    throttle_scope = "auth_register"

    @extend_schema(
        request=RegisterOrganizationSerializer,
        responses={201: AuthSessionSerializer},
        auth=[],
        summary="Register new organization and admin user",
    )
    def post(self, request: Request) -> Response:
        serializer = RegisterOrganizationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        with transaction.atomic():
            org = Organization.objects.create(
                name=data["organization_name"].strip(),
                rfc=data["rfc"],
                tax_regime=data["tax_regime"],
                postal_code=data["postal_code"],
            )
            user = User.objects.create_user(
                email=data["email"],
                password=data["password"],
                full_name=data["full_name"].strip(),
                phone_number=data.get("phone_number") or None,
            )
            with tenant_context(org.id):
                Membership.objects.create(
                    user=user,
                    organization=org,
                    portal_role=PortalRole.ADMIN,
                    whatsapp_role=WhatsAppRole.NONE,
                    is_active=True,
                )

        login(request, user)
        return Response(_build_session_payload(request, user), status=status.HTTP_201_CREATED)


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    """Authenticate user credentials and establish HttpOnly session cookie."""

    authentication_classes = ()
    permission_classes = (AllowAny,)
    throttle_classes = (DynamicScopedRateThrottle,)
    throttle_scope = "auth_login"

    @extend_schema(
        request=LoginSerializer,
        responses={
            200: AuthSessionSerializer,
            401: OpenApiResponse(description="Invalid credentials"),
        },
        auth=[],
        summary="Login with email and password",
    )
    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"].strip().lower()
        password = serializer.validated_data["password"]

        user = authenticate(request, username=email, password=password)
        if user is None or not user.is_active:
            return Response(
                {"detail": "Invalid email or password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        login(request, user)
        return Response(_build_session_payload(request, user), status=status.HTTP_200_OK)


class LogoutView(APIView):
    """Invalidate current session cookie (CSRF-protected)."""

    permission_classes = (IsAuthenticated,)

    @extend_schema(request=None, responses={204: None}, summary="Logout current session")
    def post(self, request: Request) -> Response:
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    """Return authenticated user identity and active organization memberships."""

    permission_classes = (IsAuthenticated,)

    @extend_schema(responses={200: AuthSessionSerializer}, summary="Current user profile")
    def get(self, request: Request) -> Response:
        user = cast(User, request.user)
        return Response(_build_session_payload(request, user), status=status.HTTP_200_OK)


@method_decorator(csrf_protect, name="dispatch")
class AcceptInviteView(APIView):
    """Set initial Argon2 password using a single-use SHA-256-hashed team invite token."""

    authentication_classes = ()
    permission_classes = (AllowAny,)
    throttle_classes = (DynamicScopedRateThrottle,)
    throttle_scope = "auth_invite"

    @extend_schema(
        request=AcceptInviteSerializer,
        responses={200: OpenApiResponse(description="Invite accepted")},
        auth=[],
        summary="Accept team invite and set password",
    )
    def post(self, request: Request) -> Response:
        serializer = AcceptInviteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        org_id = serializer.validated_data["organization_id"]
        raw_token = serializer.validated_data["token"]
        new_password = serializer.validated_data["password"]
        token_hash = TeamInvite.hash_token(raw_token)

        with tenant_context(org_id):
            invite = (
                TeamInvite.objects.select_for_update()
                .select_related("user")
                .filter(organization_id=org_id, token_hash=token_hash)
                .first()
            )
            if invite is None or invite.used_at is not None or invite.expires_at <= timezone.now():
                return Response(
                    {"detail": "Invite token is invalid or has expired."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            invited_user = invite.user
            invited_user.set_password(new_password)
            invited_user.save(update_fields=["password", "updated_at"])
            invite.used_at = timezone.now()
            invite.save(update_fields=["used_at", "updated_at"])

        return Response(
            {"detail": "Password configured successfully."},
            status=status.HTTP_200_OK,
        )


def _format_integrity_or_validation_error(exc: Exception) -> serializers.ValidationError:
    if isinstance(exc, DjangoValidationError):
        if hasattr(exc, "message_dict"):
            return serializers.ValidationError(exc.message_dict)
        return serializers.ValidationError({"detail": exc.messages})
    msg = str(exc)
    if "active Generators remain linked" in msg:
        return serializers.ValidationError(
            {
                "detail": (
                    "Cannot deactivate or demote a Supervisor while active Generators "
                    "remain linked."
                )
            }
        )
    if "chk_membership_generator_requires_supervisor" in msg:
        return serializers.ValidationError(
            {"supervisor_membership": "Active Generators must have an assigned Supervisor."}
        )
    if "Assigned supervisor must be active" in msg:
        return serializers.ValidationError(
            {
                "supervisor_membership": (
                    "Assigned supervisor must be active and hold Admin or Supervisor authority."
                )
            }
        )
    return serializers.ValidationError({"detail": "Membership violates governance constraints."})


class TeamMembershipListCreateView(APIView):
    """List or create organization team memberships and WhatsApp/Portal roles."""

    def get_permissions(self) -> list[Any]:
        if self.request.method == "GET":
            return [IsOrgAdminOrSupervisor()]
        return [IsOrgAdmin()]

    @extend_schema(
        responses={200: TeamMembershipSerializer(many=True)},
        summary="List organization memberships",
    )
    def get(self, request: Request) -> Response:
        org_id = get_request_org_id(request)
        memberships = (
            Membership.objects.select_related("user", "supervisor_membership__user")
            .filter(organization_id=org_id)
            .order_by("user__email", "id")
        )
        return Response(TeamMembershipSerializer(memberships, many=True).data)

    @extend_schema(
        request=TeamMembershipCreateSerializer,
        responses={201: TeamMembershipSerializer},
        summary="Add or invite a team member",
    )
    def post(self, request: Request) -> Response:
        serializer = TeamMembershipCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        org_id = get_request_org_id(request)
        org = Organization.objects.get(id=org_id)
        actor = cast(User, request.user)

        email: str = data["email"]
        phone: str | None = data["phone_number"]
        full_name: str = data["full_name"].strip()
        sup_id: uuid.UUID | None = data["supervisor_membership"]

        supervisor: Membership | None = None
        if sup_id is not None:
            supervisor = Membership.objects.filter(id=sup_id, organization_id=org.id).first()
            if supervisor is None:
                raise serializers.ValidationError(
                    {"supervisor_membership": "Supervisor must belong to the active organization."}
                )

        if phone is not None:
            conflicting_phone_user = User.objects.filter(phone_number=phone).exclude(email=email)
            if conflicting_phone_user.exists():
                raise serializers.ValidationError(
                    {"phone_number": "This phone number is already registered to another user."}
                )

        created_user = False
        try:
            with transaction.atomic():
                user = User.objects.filter(email=email).first()
                if user is None:
                    user = User(
                        email=email,
                        full_name=full_name,
                        phone_number=phone,
                    )
                    user.set_unusable_password()
                    user.save()
                    created_user = True
                else:
                    if Membership.objects.filter(user=user, organization=org).exists():
                        raise serializers.ValidationError(
                            {"email": "This user is already a member of the active organization."}
                        )
                    update_fields: list[str] = []
                    if full_name and not user.full_name:
                        user.full_name = full_name
                        update_fields.append("full_name")
                    if phone and not user.phone_number:
                        user.phone_number = phone
                        update_fields.append("phone_number")
                    if update_fields:
                        update_fields.append("updated_at")
                        user.save(update_fields=update_fields)

                membership = Membership(
                    user=user,
                    organization=org,
                    portal_role=data["portal_role"],
                    whatsapp_role=data["whatsapp_role"],
                    supervisor_membership=supervisor,
                    is_active=True,
                )
                membership.full_clean()
                membership.save()

                invite_url: str | None = None
                if (
                    created_user
                    and data["send_invite"]
                    and membership.portal_role != PortalRole.NONE
                ):
                    _, raw_token = TeamInvite.issue(
                        organization=org,
                        user=user,
                        invited_by=actor,
                    )
                    invite_url = (
                        f"{settings.FRONTEND_APP_URL}/accept-invite?org={org.id}&token={raw_token}"
                    )
        except (DjangoValidationError, IntegrityError) as exc:
            raise _format_integrity_or_validation_error(exc) from exc

        if invite_url is not None:
            try:
                send_invite_email(to_email=user.email, org_name=org.name, invite_url=invite_url)
            except (ClientError, BotoCoreError) as exc:
                logger.warning("Failed to dispatch team invite email: %s", exc)

        membership = Membership.objects.select_related("user", "supervisor_membership__user").get(
            id=membership.id
        )
        return Response(TeamMembershipSerializer(membership).data, status=status.HTTP_201_CREATED)


class TeamMembershipDetailView(APIView):
    """Update or remove a membership while enforcing 1-to-1 supervisor governance."""

    permission_classes = (IsOrgAdmin,)

    def _get_membership(self, request: Request, membership_id: uuid.UUID) -> Membership | None:
        org_id = get_request_org_id(request)
        return (
            Membership.objects.select_related("user", "supervisor_membership__user")
            .filter(id=membership_id, organization_id=org_id)
            .first()
        )

    @extend_schema(
        request=TeamMembershipUpdateSerializer,
        responses={200: TeamMembershipSerializer},
        summary="Update team member roles or supervisor assignment",
    )
    def patch(self, request: Request, membership_id: uuid.UUID) -> Response:
        membership = self._get_membership(request, membership_id)
        if membership is None:
            return Response({"detail": "Membership not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = TeamMembershipUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if "supervisor_membership" in data:
            sup_id = data["supervisor_membership"]
            if sup_id is None:
                membership.supervisor_membership = None
            else:
                supervisor = Membership.objects.filter(
                    id=sup_id, organization_id=membership.organization_id
                ).first()
                if supervisor is None:
                    raise serializers.ValidationError(
                        {
                            "supervisor_membership": (
                                "Supervisor must belong to the active organization."
                            )
                        }
                    )
                membership.supervisor_membership = supervisor

        if "portal_role" in data:
            membership.portal_role = data["portal_role"]
        if "whatsapp_role" in data:
            membership.whatsapp_role = data["whatsapp_role"]
        if "is_active" in data:
            membership.is_active = data["is_active"]

        try:
            with transaction.atomic():
                if "full_name" in data or "phone_number" in data:
                    target_user = membership.user
                    user_fields: list[str] = []
                    if "full_name" in data:
                        target_user.full_name = data["full_name"].strip()
                        user_fields.append("full_name")
                    if "phone_number" in data:
                        phone = data["phone_number"]
                        if (
                            phone is not None
                            and User.objects.filter(phone_number=phone)
                            .exclude(id=target_user.id)
                            .exists()
                        ):
                            raise serializers.ValidationError(
                                {"phone_number": "Phone number already belongs to another user."}
                            )
                        target_user.phone_number = phone
                        user_fields.append("phone_number")
                    if user_fields:
                        user_fields.append("updated_at")
                        target_user.save(update_fields=user_fields)

                membership.full_clean()
                membership.save()
        except (DjangoValidationError, IntegrityError) as exc:
            raise _format_integrity_or_validation_error(exc) from exc

        membership.refresh_from_db()
        return Response(TeamMembershipSerializer(membership).data, status=status.HTTP_200_OK)

    @extend_schema(responses={204: None}, summary="Delete a team membership")
    def delete(self, request: Request, membership_id: uuid.UUID) -> Response:
        membership = self._get_membership(request, membership_id)
        if membership is None:
            return Response({"detail": "Membership not found."}, status=status.HTTP_404_NOT_FOUND)
        if membership.user_id == request.user.pk:
            raise serializers.ValidationError(
                {"detail": "You cannot remove your own active membership."}
            )
        try:
            with transaction.atomic():
                membership.delete()
        except IntegrityError as exc:
            raise _format_integrity_or_validation_error(exc) from exc
        return Response(status=status.HTTP_204_NO_CONTENT)


class SupervisorListView(APIView):
    """List active memberships eligible to supervise Generators in the active org."""

    permission_classes = (IsOrgMember,)

    @extend_schema(
        responses={200: SupervisorOptionSerializer(many=True)},
        summary="List eligible supervisors in active organization",
    )
    def get(self, request: Request) -> Response:
        org_id = get_request_org_id(request)
        supervisors = (
            Membership.objects.select_related("user")
            .filter(organization_id=org_id, is_active=True)
            .filter(
                Q(portal_role__in=[PortalRole.ADMIN, PortalRole.SUPERVISOR])
                | Q(whatsapp_role=WhatsAppRole.SUPERVISOR)
            )
            .order_by("user__email", "id")
        )
        return Response(SupervisorOptionSerializer(supervisors, many=True).data)
