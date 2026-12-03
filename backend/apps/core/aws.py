"""AWS / LocalStack S3 and SES client helpers."""

from __future__ import annotations

import contextlib
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from django.conf import settings


def _boto_kwargs(*, endpoint_override: str | None = None) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "region_name": settings.AWS_REGION,
        "config": Config(signature_version="s3v4"),
    }
    endpoint = endpoint_override if endpoint_override is not None else settings.AWS_ENDPOINT_URL
    if endpoint:
        kwargs["endpoint_url"] = endpoint
        kwargs["aws_access_key_id"] = settings.AWS_ACCESS_KEY_ID
        kwargs["aws_secret_access_key"] = settings.AWS_SECRET_ACCESS_KEY
    return kwargs


def get_s3_client(*, for_presign: bool = False) -> Any:
    """Return a configured S3 client (LocalStack in dev/test, IAM role in prod)."""
    endpoint = settings.AWS_S3_PUBLIC_ENDPOINT_URL if for_presign else settings.AWS_ENDPOINT_URL
    return boto3.client("s3", **_boto_kwargs(endpoint_override=endpoint))


def get_ses_client() -> Any:
    """Return a configured SES client."""
    return boto3.client("ses", **_boto_kwargs())


def ensure_local_bucket(client: Any, bucket: str) -> None:
    """Ensure S3 bucket exists when running against LocalStack."""
    if not settings.AWS_ENDPOINT_URL:
        return
    try:
        client.head_bucket(Bucket=bucket)
    except ClientError:
        client.create_bucket(Bucket=bucket)


def upload_private_object(*, key: str, data: bytes, content_type: str) -> None:
    """Upload bytes to the private fiscal S3 bucket."""
    bucket = settings.AWS_S3_FISCAL_BUCKET
    client = get_s3_client()
    ensure_local_bucket(client, bucket)
    put_kwargs: dict[str, Any] = {
        "Bucket": bucket,
        "Key": key,
        "Body": data,
        "ContentType": content_type,
    }
    if not settings.AWS_ENDPOINT_URL:
        put_kwargs["ServerSideEncryption"] = "aws:kms"
    client.put_object(**put_kwargs)


def generate_presigned_get_url(*, key: str, expires_in: int = 60) -> str:
    """Generate a short-lived presigned GET URL for an S3 object."""
    client = get_s3_client(for_presign=True)
    return str(
        client.generate_presigned_url(
            "get_object",
            Params={"Bucket": settings.AWS_S3_FISCAL_BUCKET, "Key": key},
            ExpiresIn=expires_in,
        )
    )


def send_invite_email(*, to_email: str, org_name: str, invite_url: str) -> str:
    """Send a team invitation email via SES (LocalStack or AWS)."""
    client = get_ses_client()
    sender = settings.AWS_SES_FROM_EMAIL
    if settings.AWS_ENDPOINT_URL:
        with contextlib.suppress(ClientError):
            client.verify_email_identity(EmailAddress=sender)
    response = client.send_email(
        Source=f"FacturaTexto <{sender}>",
        Destination={"ToAddresses": [to_email]},
        Message={
            "Subject": {"Data": f"Invitacion a {org_name} en FacturaTexto", "Charset": "UTF-8"},
            "Body": {
                "Text": {
                    "Data": (
                        f"Has sido invitado a colaborar en {org_name} en FacturaTexto.\n\n"
                        f"Activa tu cuenta y define tu contrasena aqui:\n{invite_url}\n\n"
                        "Este enlace expira en 72 horas y solo puede usarse una vez."
                    ),
                    "Charset": "UTF-8",
                }
            },
        },
    )
    return str(response["MessageId"])
