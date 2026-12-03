"""Organization fiscal profile and private S3 logo upload views."""

from __future__ import annotations

import io
from typing import Any

from django.core.files.uploadedfile import UploadedFile
from drf_spectacular.utils import extend_schema
from PIL import Image, UnidentifiedImageError
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsOrgAdmin, IsOrgMember, get_request_org_id
from apps.core.aws import generate_presigned_get_url, upload_private_object
from apps.organizations.models import Organization
from apps.organizations.serializers import (
    OrganizationLogoResponseSerializer,
    OrganizationLogoUploadSerializer,
    OrganizationProfileSerializer,
)

_MAX_LOGO_BYTES = 2 * 1024 * 1024
_ALLOWED_IMAGE_FORMATS: dict[str, tuple[str, str]] = {
    "PNG": ("png", "image/png"),
    "JPEG": ("jpg", "image/jpeg"),
    "WEBP": ("webp", "image/webp"),
}


class OrganizationProfileView(APIView):
    """Retrieve or update the active Organization's fiscal profile."""

    def get_permissions(self) -> list[Any]:
        if self.request.method == "GET":
            return [IsOrgMember()]
        return [IsOrgAdmin()]

    @extend_schema(
        responses={200: OrganizationProfileSerializer},
        summary="Get active organization fiscal profile",
    )
    def get(self, request: Request) -> Response:
        org_id = get_request_org_id(request)
        org = Organization.objects.get(id=org_id)
        return Response(OrganizationProfileSerializer(org).data, status=status.HTTP_200_OK)

    @extend_schema(
        request=OrganizationProfileSerializer,
        responses={200: OrganizationProfileSerializer},
        summary="Update active organization fiscal profile",
    )
    def patch(self, request: Request) -> Response:
        org_id = get_request_org_id(request)
        org = Organization.objects.get(id=org_id)
        serializer = OrganizationProfileSerializer(org, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)


class OrganizationLogoUploadView(APIView):
    """Upload validated PNG/JPEG/WEBP logo directly to private S3."""

    permission_classes = (IsOrgAdmin,)
    parser_classes = (MultiPartParser,)
    throttle_scope = "logo_upload"

    @extend_schema(
        request=OrganizationLogoUploadSerializer,
        responses={200: OrganizationLogoResponseSerializer},
        summary="Upload organization logo to private S3",
    )
    def post(self, request: Request) -> Response:
        serializer = OrganizationLogoUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        uploaded: UploadedFile[Any] = serializer.validated_data["file"]

        if uploaded.size is None or uploaded.size <= 0:
            return Response(
                {"file": ["Logo file cannot be empty."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if uploaded.size > _MAX_LOGO_BYTES:
            return Response(
                {"file": ["Logo file must not exceed 2 MB."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        raw_bytes = uploaded.read(_MAX_LOGO_BYTES + 1)
        if len(raw_bytes) > _MAX_LOGO_BYTES:
            return Response(
                {"file": ["Logo file must not exceed 2 MB."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                img_format = (img.format or "").upper()
                img.verify()
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
            return Response(
                {"file": ["Invalid or corrupted image file. Upload PNG, JPEG, or WebP."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if img_format not in _ALLOWED_IMAGE_FORMATS:
            return Response(
                {"file": ["Unsupported image format. Only PNG, JPEG, and WebP are allowed."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ext, content_type = _ALLOWED_IMAGE_FORMATS[img_format]
        org_id = get_request_org_id(request)
        org = Organization.objects.get(id=org_id)
        s3_key = f"tenants/{org.id}/assets/logo.{ext}"

        upload_private_object(key=s3_key, data=raw_bytes, content_type=content_type)
        org.logo_s3_key = s3_key
        org.save(update_fields=["logo_s3_key", "updated_at"])

        return Response(
            {
                "logo_s3_key": s3_key,
                "logo_url": generate_presigned_get_url(key=s3_key, expires_in=60),
            },
            status=status.HTTP_200_OK,
        )
