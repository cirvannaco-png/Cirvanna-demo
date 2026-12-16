from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import re
import struct
import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Annotated, Iterator, Literal

import boto3
import httpx
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, and_, create_engine, func, or_, select, text as sql_text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, aliased, mapped_column, sessionmaker

SERVICE = "cirvanna-asset-service"
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_TWIN_MESH_BYTES = 100 * 1024 * 1024
MAX_GLB_JSON_BYTES = 4 * 1024 * 1024
GLB_CONTENT_TYPE = "model/gltf-binary"
MAX_IMAGE_PIXELS = 25_000_000
ASSET_ID_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
AssetPurpose = Literal[
    "twin_source_image", "twin_person_image", "twin_representation",
    "catalog_garment_image", "wardrobe_garment_image",
    "catalog_garment_flat_lay", "wardrobe_garment_flat_lay", "try_on_output",
    "appearance_source_image", "appearance_render_output",
]
bearer = HTTPBearer(auto_error=False)
app = FastAPI(title="Cirvanna Private Asset Service", version="1.0.0")


class Base(DeclarativeBase):
    pass


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PublicationApprovalIn(StrictInput):
    subject_id: str = Field(min_length=3, max_length=128)
    consent_id: str = Field(min_length=8, max_length=160)
    masking_attestation_id: str = Field(min_length=12, max_length=160)
    target_surface: Literal["public_profile", "community_feed", "marketplace", "merchant_surface", "shared_link"]


class PublicationRevocationIn(StrictInput):
    subject_id: str = Field(min_length=3, max_length=128)
    reason_code: Literal["consent_revoked", "user_request", "policy_changed", "rights_request", "admin_action"]


class AssetReferenceResolveIn(StrictInput):
    asset_reference: str = Field(min_length=36, max_length=36)
    purpose: Literal["image_rights_request"]


class AssetQuarantineIn(StrictInput):
    request_id: str = Field(min_length=36, max_length=36, pattern=ASSET_ID_PATTERN)
    reason_code: Literal["unmasked_face", "possible_minor", "nonconsensual"]
    unpublish_required: Literal[True]


class AssetUnquarantineIn(StrictInput):
    request_id: str = Field(min_length=36, max_length=36, pattern=ASSET_ID_PATTERN)
    resolution_code: str = Field(min_length=3, max_length=64)


class AssetRow(Base):
    __tablename__ = "asset_objects"
    __table_args__ = (
        Index("ix_asset_owner_parent_status", "owner_user_id", "parent_id", "status"),
        Index("ix_asset_expiry_status", "retention_until", "status"),
        Index("ix_asset_pending_purge", "status", "purge_completed_at", "purge_attempted_at", "retention_until"),
        Index("ix_asset_publication_state", "publication_scope", "publication_state", "status"),
        CheckConstraint("asset_role IN ('unclassified','source','derivative','representation')", name="ck_asset_role"),
        CheckConstraint("publication_scope IN ('private_only','approved_public')", name="ck_asset_publication_scope"),
        CheckConstraint("publication_state IN ('private_only','pending_review','approved','published','revoked')", name="ck_asset_publication_state"),
        CheckConstraint("(publication_state = 'revoked') = (revoked_at IS NOT NULL)", name="ck_asset_publication_revocation"),
        CheckConstraint("publication_state NOT IN ('approved','published') OR (content_type = 'image/png' AND publication_scope = 'approved_public' AND publication_surface IS NOT NULL AND consent_receipt_id IS NOT NULL AND consent_version IS NOT NULL AND masking_attestation_id IS NOT NULL AND masking_model_sha256 IS NOT NULL AND length(masking_model_sha256) = 64 AND human_privacy_review_receipt_id IS NOT NULL AND human_privacy_reviewer_ref IS NOT NULL AND human_privacy_reviewed_at IS NOT NULL)", name="ck_asset_publication_evidence"),
        CheckConstraint("publication_surface IS NULL OR publication_surface IN ('public_profile','community_feed','marketplace','merchant_surface','shared_link')", name="ck_asset_publication_surface"),
    )
    asset_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    purpose: Mapped[str] = mapped_column(String(40), nullable=False)
    parent_id: Mapped[str] = mapped_column(String(160), nullable=False)
    object_key: Mapped[str] = mapped_column(String(240), nullable=False, unique=True)
    content_type: Mapped[str] = mapped_column(String(40), nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    # Lifecycle provenance is fail-closed for pre-migration rows.
    asset_role: Mapped[str] = mapped_column(String(20), nullable=False, default="unclassified")
    source_asset_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    source_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    transformation_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    transformation_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    consent_receipt_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    consent_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    masking_attestation_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    masking_model_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    human_privacy_review_receipt_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    human_privacy_reviewer_ref: Mapped[str | None] = mapped_column(String(160), nullable=True)
    human_privacy_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    publication_scope: Mapped[str] = mapped_column(String(32), nullable=False, default="private_only")
    publication_state: Mapped[str] = mapped_column(String(24), nullable=False, default="private_only")
    publication_surface: Mapped[str | None] = mapped_column(String(32), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    retention_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set only after the object-store provider confirms deletion; NULL means retry is required.
    purge_attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    purge_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Lease scheduled purge work across provider I/O; expired leases recover crashed workers.
    purge_claimed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AssetQuarantineHold(Base):
    __tablename__ = "asset_quarantine_holds"
    __table_args__ = (
        Index("ix_asset_quarantine_holds_active", "asset_id", "released_at"),
        Index("ix_asset_quarantine_holds_request", "request_id"),
        CheckConstraint("reason_code IN ('unmasked_face','possible_minor','nonconsensual')", name="ck_asset_quarantine_reason"),
        CheckConstraint("released_at IS NULL OR resolution_code IS NOT NULL", name="ck_asset_quarantine_release_resolution"),
    )
    asset_id: Mapped[str] = mapped_column(ForeignKey("asset_objects.asset_id", ondelete="CASCADE"), primary_key=True)
    request_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    reason_code: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_code: Mapped[str | None] = mapped_column(String(64), nullable=True)


@lru_cache(maxsize=4)
def _engine(url: str):
    if not url.startswith(("postgresql+psycopg://", "sqlite:///")):
        raise ValueError("ASSET_DATABASE_URL must use PostgreSQL; SQLite is test-only")
    kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite:///"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        # Project binding is only meaningful if the database server identity is
        # authenticated too. Never inherit libpq's default "prefer" mode or
        # accept a weaker sslmode from the URL.
        root_cert = os.getenv("ASSET_DATABASE_SSLROOTCERT", "").strip()
        if not root_cert or not os.path.isfile(root_cert) or not os.access(root_cert, os.R_OK):
            raise ValueError("ASSET_DATABASE_SSLROOTCERT must point to a readable trusted CA certificate")
        kwargs["connect_args"] = {
            "sslmode": "verify-full",
            "sslrootcert": root_cert,
            "gssencmode": "disable",
        }
    return create_engine(url, **kwargs)


@lru_cache(maxsize=4)
def _sessions(url: str):
    return sessionmaker(bind=_engine(url), autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    url = os.getenv("ASSET_DATABASE_URL", "").strip()
    if not url:
        raise HTTPException(503, detail={"code": "ASSET_DATABASE_NOT_CONFIGURED"})
    try:
        db = _sessions(url)()
    except ValueError as exc:
        code = "ASSET_DATABASE_TLS_NOT_CONFIGURED" if "ASSET_DATABASE_SSLROOTCERT" in str(exc) else "ASSET_DATABASE_UNAVAILABLE"
        raise HTTPException(503, detail={"code": code}) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(503, detail={"code": "ASSET_DATABASE_UNAVAILABLE"}) from exc
    try:
        yield db
    finally:
        db.close()


def require_internal_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    expected = os.getenv("ASSET_SERVICE_TOKEN", "").strip()
    if len(expected.encode()) < 32:
        raise HTTPException(503, detail={"code": "ASSET_SERVICE_AUTH_NOT_CONFIGURED"})
    if credentials is None or not hmac.compare_digest(credentials.credentials, expected):
        raise HTTPException(401, detail={"code": "INTERNAL_AUTH_REQUIRED"}, headers={"WWW-Authenticate": "Bearer"})


def _storage_config() -> tuple[str, str, str, str]:
    provider = os.getenv("ASSET_STORAGE_PROVIDER", "s3").strip().lower()
    bucket = os.getenv("ASSET_S3_BUCKET", "").strip()
    access = os.getenv("ASSET_S3_ACCESS_KEY_ID", "").strip()
    secret = os.getenv("ASSET_S3_SECRET_ACCESS_KEY", "").strip()
    region = os.getenv("ASSET_S3_REGION", "").strip() if provider == "supabase" else os.getenv("ASSET_S3_REGION", "us-east-1").strip()
    endpoint = os.getenv("ASSET_S3_ENDPOINT_URL", "").strip()
    if provider not in {"s3", "supabase"}:
        raise HTTPException(503, detail={"code": "ASSET_STORAGE_PROVIDER_UNSUPPORTED"})
    if (
        not bucket or not region or bool(access) != bool(secret)
        or (access and len(secret) < 16)
        or (provider == "supabase" and (not access or not secret or not endpoint))
    ):
        raise HTTPException(503, detail={"code": "ASSET_OBJECT_STORAGE_NOT_CONFIGURED"})
    if endpoint:
        from urllib.parse import urlsplit
        parts = urlsplit(endpoint)
        host = (parts.hostname or "").lower()
        local = host in {"localhost", "127.0.0.1", "::1", "minio"}
        if not host or parts.username or parts.password or parts.query or parts.fragment:
            raise HTTPException(503, detail={"code": "ASSET_STORAGE_ENDPOINT_INVALID"})
        if parts.scheme != "https" and not (parts.scheme == "http" and local):
            raise HTTPException(503, detail={"code": "ASSET_STORAGE_ENDPOINT_MUST_USE_HTTPS"})
        if provider == "supabase":
            storage_suffix = ".storage.supabase.co"
            project_suffix = ".supabase.co"
            if host.endswith(storage_suffix):
                project_ref = host[:-len(storage_suffix)]
            elif host.endswith(project_suffix):
                project_ref = host[:-len(project_suffix)]
            else:
                project_ref = ""
            if (
                not project_ref
                or "." in project_ref
                or parts.path.rstrip("/") != "/storage/v1/s3"
            ):
                raise HTTPException(503, detail={"code": "ASSET_SUPABASE_ENDPOINT_INVALID"})
    return bucket, access, secret, endpoint


def _object_store():
    bucket, access, secret, endpoint = _storage_config()
    options = {
        "endpoint_url": endpoint or None,
        "region_name": os.getenv("ASSET_S3_REGION", "us-east-1"),
    }
    # Empty credentials use the cloud SDK's workload/IAM credential chain.
    if access and secret:
        options.update({"aws_access_key_id": access, "aws_secret_access_key": secret})
    if os.getenv("ASSET_STORAGE_PROVIDER", "s3").strip().lower() == "supabase":
        # Supabase Storage's S3 endpoint requires path-style bucket addressing.
        options["config"] = Config(s3={"addressing_style": "path"})
    return boto3.client("s3", **options), bucket


def _supabase_storage_project_ref(db: Session, client) -> str:
    """Require a clean HTTPS Storage endpoint bound to the database project."""
    bind_url = db.get_bind().url
    db_host = (bind_url.host or "").lower()
    db_user = (bind_url.username or "").lower()
    db_port = getattr(bind_url, "port", None)
    if db_port not in (None, 5432, 6543):
        raise HTTPException(503, detail={"code": "ASSET_STORAGE_PROJECT_IDENTITY_UNVERIFIED"})

    if db_host.startswith("db.") and db_host.endswith(".supabase.co"):
        db_project_ref = db_host[len("db."):-len(".supabase.co")]
        if not db_project_ref or "." in db_project_ref:
            raise HTTPException(503, detail={"code": "ASSET_STORAGE_PROJECT_IDENTITY_UNVERIFIED"})
    elif db_host.endswith(".pooler.supabase.com"):
        # Supavisor's shared pooler routes by the project-qualified username.
        # A matching username on an arbitrary PostgreSQL host is not proof that
        # the database belongs to this Supabase project.
        pooler_cluster = db_host[:-len(".pooler.supabase.com")]
        role, separator, db_project_ref = db_user.rpartition(".")
        if (
            not pooler_cluster
            or "." in pooler_cluster
            or not separator
            or not role
            or not db_project_ref
            or "." in db_project_ref
        ):
            raise HTTPException(503, detail={"code": "ASSET_STORAGE_PROJECT_IDENTITY_UNVERIFIED"})
    else:
        raise HTTPException(503, detail={"code": "ASSET_STORAGE_PROJECT_IDENTITY_UNVERIFIED"})

    from urllib.parse import urlsplit
    endpoint = urlsplit(client.meta.endpoint_url or "")
    # Storage credentials must never be sent to a cleartext, credential-bearing,
    # or nonstandard-port endpoint, even when its hostname looks project-bound.
    if (
        endpoint.scheme.lower() != "https"
        or endpoint.username is not None
        or endpoint.password is not None
        or endpoint.port not in (None, 443)
        or endpoint.query
        or endpoint.fragment
    ):
        raise HTTPException(503, detail={"code": "ASSET_STORAGE_PROJECT_IDENTITY_UNVERIFIED"})
    endpoint_host = (endpoint.hostname or "").lower()
    storage_suffix = ".storage.supabase.co"
    project_suffix = ".supabase.co"
    if endpoint_host.endswith(storage_suffix):
        endpoint_project_ref = endpoint_host[:-len(storage_suffix)]
    elif endpoint_host.endswith(project_suffix):
        endpoint_project_ref = endpoint_host[:-len(project_suffix)]
    else:
        raise HTTPException(503, detail={"code": "ASSET_STORAGE_PROJECT_IDENTITY_UNVERIFIED"})
    if not endpoint_project_ref:
        raise HTTPException(503, detail={"code": "ASSET_STORAGE_PROJECT_IDENTITY_UNVERIFIED"})
    if endpoint_project_ref != db_project_ref:
        raise HTTPException(503, detail={"code": "ASSET_STORAGE_PROJECT_MISMATCH"})
    return db_project_ref


def _supabase_storage_objects_are_private(db: Session) -> bool:
    """Require RLS and no client-applicable read policy on the object catalog."""
    storage_rls_enabled = db.execute(
        sql_text(
            "SELECT relrowsecurity FROM pg_class "
            "WHERE oid = 'storage.objects'::regclass"
        )
    ).scalar_one_or_none()
    if storage_rls_enabled is not True:
        return False
    client_read_policies = db.execute(
        sql_text(
            "SELECT COUNT(*) FROM pg_policies "
            "WHERE schemaname = 'storage' AND tablename = 'objects' "
            "AND cmd IN ('SELECT', 'ALL') "
            "AND ("
            "'public' = ANY(roles) "
            "OR EXISTS ("
            "SELECT 1 FROM unnest(roles) AS policy_roles(role_name) "
            "WHERE policy_roles.role_name <> 'public' "
            "AND (pg_has_role('anon', policy_roles.role_name, 'MEMBER') "
            "OR pg_has_role('authenticated', policy_roles.role_name, 'MEMBER')) "
            "))"
        )
    ).scalar_one_or_none()
    return client_read_policies == 0


def _ensure_bucket_versioning_disabled(db: Session, client, bucket: str) -> None:
    """Fail closed unless the configured storage bucket is safe and project-bound."""
    provider = os.getenv("ASSET_STORAGE_PROVIDER", "s3").strip().lower()
    if provider == "supabase":
        try:
            _supabase_storage_project_ref(db, client)

            row = db.execute(
                sql_text(
                    "SELECT b.public, b.versioning_status, c.relrowsecurity "
                    "FROM storage.buckets AS b CROSS JOIN pg_class AS c "
                    "WHERE b.id = :bucket AND b.name = :bucket "
                    "AND c.oid = 'storage.buckets'::regclass"
                ),
                {"bucket": bucket},
            ).mappings().first()
            objects_private = _supabase_storage_objects_are_private(db)
        except HTTPException:
            raise
        except (SQLAlchemyError, AttributeError, TypeError, ValueError) as exc:
            raise HTTPException(503, detail={"code": "ASSET_BUCKET_VERSIONING_UNVERIFIED"}) from exc
        if (
            row is None
            or row["public"] is not False
            or str(row["versioning_status"] or "").upper() != "DISABLED"
            or row["relrowsecurity"] is not True
        ):
            raise HTTPException(503, detail={"code": "ASSET_BUCKET_VERSIONING_UNSAFE"})
        if not objects_private:
            raise HTTPException(503, detail={"code": "ASSET_STORAGE_OBJECTS_POLICY_UNSAFE"})
        return
    if provider == "s3":
        try:
            versioning = client.get_bucket_versioning(Bucket=bucket)
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(503, detail={"code": "ASSET_BUCKET_VERSIONING_UNVERIFIED"}) from exc
        if versioning.get("Status") not in (None, "Disabled"):
            raise HTTPException(503, detail={"code": "ASSET_BUCKET_VERSIONING_UNSAFE"})
        return
    raise HTTPException(503, detail={"code": "ASSET_STORAGE_PROVIDER_UNSUPPORTED"})


def _delete_object_and_verify(client, bucket: str, key: str, db: Session) -> None:
    """Delete only from a non-versioned bucket, then prove the origin no longer serves it."""
    _ensure_bucket_versioning_disabled(db, client, bucket)
    client.delete_object(Bucket=bucket, Key=key)
    try:
        client.head_object(Bucket=bucket, Key=key)
    except ClientError as exc:
        error_code = str(exc.response.get("Error", {}).get("Code", ""))
        status_code = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if status_code == 404 and error_code in {"404", "NoSuchKey", "NotFound"}:
            return
        raise
    raise ClientError(
        {
            "Error": {
                "Code": "ObjectStillPresent",
                "Message": "Provider acknowledged DeleteObject but HEAD still returns the object",
            },
            "ResponseMetadata": {"HTTPStatusCode": 409},
        },
        "HeadObject",
    )


def _verify_private_bucket(client, bucket: str, db: Session | None = None) -> bool:
    """Verify provider-specific privacy controls; unknown providers fail closed.

    Supabase exposes bucket-level object versioning. Require public=false and
    versioning_status=DISABLED on the exact bucket row; a suspended or unknown state
    is unsafe because DeleteObject may leave recoverable prior versions. The runtime
    deletion path rechecks this state before every upload and purge. The service
    serves bytes only through authenticated, owner-bound, no-store routes.
    """
    provider = os.getenv("ASSET_STORAGE_PROVIDER", "s3").strip().lower()
    if provider == "supabase":
        if db is None:
            return False
        try:
            _supabase_storage_project_ref(db, client)
            bucket_row = db.execute(
                sql_text(
                    "SELECT b.public, b.versioning_status, c.relrowsecurity "
                    "FROM storage.buckets AS b CROSS JOIN pg_class AS c "
                    "WHERE b.id = :bucket AND b.name = :bucket "
                    "AND c.oid = 'storage.buckets'::regclass"
                ),
                {"bucket": bucket},
            ).mappings().first()
            if (
                bucket_row is None
                or bucket_row["public"] is not False
                or str(bucket_row["versioning_status"] or "").upper() != "DISABLED"
                or bucket_row["relrowsecurity"] is not True
            ):
                return False
            # The Asset Service is the only supported read boundary. The same
            # object-catalog policy guard is rechecked on every mutation path.
            return _supabase_storage_objects_are_private(db)
        except (HTTPException, SQLAlchemyError, AttributeError, TypeError, ValueError):
            return False
    if provider != "s3":
        return False
    try:
        access = client.get_public_access_block(Bucket=bucket).get(
            "PublicAccessBlockConfiguration", {}
        )
        if not all(
            access.get(key) is True
            for key in (
                "BlockPublicAcls",
                "IgnorePublicAcls",
                "BlockPublicPolicy",
                "RestrictPublicBuckets",
            )
        ):
            return False

        policy = client.get_bucket_policy_status(Bucket=bucket).get("PolicyStatus", {})
        if policy.get("IsPublic") is not False:
            return False

        # A plain DeleteObject can leave prior object versions recoverable when
        # bucket versioning is Enabled or Suspended. Accept only a bucket that
        # has never enabled versioning (Status omitted) or explicitly reports
        # Disabled. Providers that cannot report this control fail closed.
        versioning = client.get_bucket_versioning(Bucket=bucket)
        if versioning.get("Status") not in (None, "Disabled"):
            return False

        encryption = client.get_bucket_encryption(Bucket=bucket).get("ServerSideEncryptionConfiguration", {})
        rules = encryption.get("Rules", [])
        if not rules or not any(
            rule.get("ApplyServerSideEncryptionByDefault", {}).get("SSEAlgorithm")
            in {"AES256", "aws:kms", "aws:kms:dsse"}
            for rule in rules
        ):
            return False

        ownership = client.get_bucket_ownership_controls(Bucket=bucket).get(
            "OwnershipControls", {}
        )
        if not any(
            rule.get("ObjectOwnership") == "BucketOwnerEnforced"
            for rule in ownership.get("Rules", [])
        ):
            return False
    except (BotoCoreError, ClientError, KeyError, TypeError, AttributeError, ValueError):
        return False
    return True


def _normalize_image(data: bytes, content_type: str) -> bytes:
    if content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise HTTPException(415, detail={"code": "UNSUPPORTED_IMAGE_TYPE"})
    if not data:
        raise HTTPException(400, detail={"code": "EMPTY_IMAGE"})
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(413, detail={"code": "IMAGE_SIZE_LIMIT_EXCEEDED", "maximum_bytes": MAX_IMAGE_BYTES})
    try:
        with Image.open(io.BytesIO(data)) as source:
            if source.format not in {"JPEG", "PNG", "WEBP"}:
                raise HTTPException(415, detail={"code": "UNSUPPORTED_IMAGE_FORMAT"})
            if source.width < 64 or source.height < 64 or source.width * source.height > MAX_IMAGE_PIXELS:
                raise HTTPException(422, detail={"code": "IMAGE_DIMENSIONS_INVALID"})
            source.load()
            normalized = ImageOps.exif_transpose(source).convert("RGB")
            out = io.BytesIO()
            normalized.save(out, format="PNG", optimize=True)
            clean = out.getvalue()
            if not clean or len(clean) > MAX_IMAGE_BYTES:
                raise HTTPException(413, detail={"code": "NORMALIZED_IMAGE_SIZE_LIMIT_EXCEEDED"})
            return clean
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(422, detail={"code": "INVALID_IMAGE_DATA"}) from exc


def _validate_glb(data: bytes, content_type: str) -> bytes:
    """Validate the GLB v2 container and embedded buffer references.

    This is format/container validation only. It is not a mesh-quality, geometry,
    topology, scale, anatomical plausibility or privacy validator; those checks
    must be performed by the independent Twin validator before registry enrollment.
    """
    if content_type != GLB_CONTENT_TYPE:
        raise HTTPException(415, detail={"code": "UNSUPPORTED_TWIN_MESH_TYPE"})
    if not data:
        raise HTTPException(400, detail={"code": "EMPTY_TWIN_MESH"})
    if len(data) > MAX_TWIN_MESH_BYTES:
        raise HTTPException(413, detail={"code": "TWIN_MESH_SIZE_LIMIT_EXCEEDED", "maximum_bytes": MAX_TWIN_MESH_BYTES})
    if len(data) < 20 or data[:4] != b"glTF":
        raise HTTPException(422, detail={"code": "INVALID_GLB_CONTAINER"})

    try:
        version, declared_total = struct.unpack_from("<II", data, 4)
        if version != 2 or declared_total != len(data):
            raise ValueError("GLB version or declared length mismatch")
        json_length, json_type = struct.unpack_from("<II", data, 12)
        if json_type != 0x4E4F534A or json_length < 2 or json_length > MAX_GLB_JSON_BYTES:
            raise ValueError("GLB JSON chunk invalid")
        json_end = 20 + json_length
        if json_end > len(data) or json_length % 4:
            raise ValueError("GLB JSON chunk bounds invalid")
        def reject_nonfinite(_value):
            raise ValueError("Non-finite JSON numbers are not valid glTF values")

        document = json.loads(data[20:json_end].decode("utf-8"), parse_constant=reject_nonfinite)
        if not isinstance(document, dict) or not isinstance(document.get("asset"), dict) or document["asset"].get("version") != "2.0":
            raise ValueError("glTF asset version must be 2.0")

        cursor = json_end
        binary_data = b""
        if cursor < len(data):
            if cursor + 8 > len(data):
                raise ValueError("GLB binary chunk header truncated")
            binary_length, binary_type = struct.unpack_from("<II", data, cursor)
            if binary_type != 0x004E4942 or binary_length % 4 or cursor + 8 + binary_length != len(data):
                raise ValueError("GLB binary chunk invalid")
            binary_data = data[cursor + 8:]
            cursor += 8 + binary_length
        if cursor != len(data):
            raise ValueError("Unexpected trailing GLB data")

        buffers = document.get("buffers")
        views = document.get("bufferViews")
        accessors = document.get("accessors")
        meshes = document.get("meshes")
        if not isinstance(buffers, list) or len(buffers) != 1 or not isinstance(buffers[0], dict):
            raise ValueError("GLB must contain exactly one embedded binary buffer")
        if "uri" in buffers[0]:
            raise ValueError("External buffer URIs are not accepted")
        byte_length = buffers[0].get("byteLength")
        if isinstance(byte_length, bool) or not isinstance(byte_length, int) or byte_length <= 0 or byte_length > len(binary_data) or len(binary_data) - byte_length > 3:
            raise ValueError("GLB binary buffer length does not match its BIN chunk")
        if not isinstance(views, list) or not views or not isinstance(accessors, list) or not accessors:
            raise ValueError("GLB buffer views and accessors are required")
        for view in views:
            if not isinstance(view, dict) or view.get("buffer") != 0:
                raise ValueError("GLB buffer view must reference the embedded buffer")
            offset = view.get("byteOffset", 0)
            length = view.get("byteLength")
            stride = view.get("byteStride", 0)
            if (
                isinstance(offset, bool) or not isinstance(offset, int)
                or isinstance(length, bool) or not isinstance(length, int)
                or offset < 0 or offset % 4 or length <= 0 or offset + length > byte_length
                or (stride and (isinstance(stride, bool) or not isinstance(stride, int) or stride < 4 or stride > 252 or stride % 4))
            ):
                raise ValueError("GLB buffer view is outside the embedded buffer or has invalid alignment")
        for image in document.get("images", []):
            if not isinstance(image, dict) or "uri" in image:
                raise ValueError("External image URIs are not accepted in Twin GLB assets")
        if not isinstance(meshes, list) or not meshes:
            raise ValueError("GLB contains no mesh primitives")
        position_count = 0
        for mesh in meshes:
            if not isinstance(mesh, dict) or not isinstance(mesh.get("primitives"), list):
                raise ValueError("GLB mesh primitive list is invalid")
            for primitive in mesh["primitives"]:
                attributes = primitive.get("attributes") if isinstance(primitive, dict) else None
                position = attributes.get("POSITION") if isinstance(attributes, dict) else None
                if isinstance(position, bool) or not isinstance(position, int) or position < 0 or position >= len(accessors):
                    raise ValueError("GLB primitive must reference a valid POSITION accessor")
                accessor = accessors[position]
                if not isinstance(accessor, dict) or accessor.get("type") != "VEC3" or accessor.get("componentType") != 5126:
                    raise ValueError("GLB POSITION accessor must use float32 VEC3 values")
                view_index = accessor.get("bufferView")
                count = accessor.get("count")
                accessor_offset = accessor.get("byteOffset", 0)
                if (
                    isinstance(view_index, bool) or not isinstance(view_index, int) or view_index < 0 or view_index >= len(views)
                    or isinstance(count, bool) or not isinstance(count, int) or count < 3
                    or isinstance(accessor_offset, bool) or not isinstance(accessor_offset, int) or accessor_offset < 0 or accessor_offset % 4
                ):
                    raise ValueError("GLB POSITION accessor bounds are invalid")
                view = views[view_index]
                stride = view.get("byteStride", 12)
                if isinstance(stride, bool) or not isinstance(stride, int) or stride < 12 or stride % 4:
                    raise ValueError("GLB POSITION accessor stride is invalid")
                if accessor_offset + (count - 1) * stride + 12 > view["byteLength"]:
                    raise ValueError("GLB POSITION accessor exceeds its buffer view")
                position_count += count
        if position_count < 3:
            raise ValueError("GLB contains insufficient position data")
    except HTTPException:
        raise
    except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError, struct.error, RecursionError) as exc:
        raise HTTPException(422, detail={"code": "INVALID_GLB_CONTAINER"}) from exc
    return data


def _asset_role(purpose: str) -> str:
    if purpose in {"twin_source_image", "twin_person_image", "catalog_garment_image", "wardrobe_garment_image", "catalog_garment_flat_lay", "wardrobe_garment_flat_lay", "appearance_source_image"}:
        return "source"
    if purpose == "twin_representation":
        return "representation"
    if purpose in {"try_on_output", "appearance_render_output"}:
        return "derivative"
    return "unclassified"

def _asset_scope_digest(owner_user_id: str, purpose: str, parent_id: str) -> str:
    """Bind an object-only recovery record to its original owner/purpose/parent."""
    value = "\\0".join((owner_user_id, purpose, parent_id)).encode("utf-8")
    return hashlib.sha256(value).hexdigest()


def _lock_preallocated_asset_id(db: Session, asset_id: str) -> None:
    """Serialize caller-preallocated IDs across provider I/O and metadata commit."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(
            sql_text("SELECT pg_advisory_xact_lock(hashtextextended(:asset_id, 0))"),
            {"asset_id": asset_id},
        )


def _lifecycle_metadata(row: AssetRow) -> dict:
    return {
        "asset_role": row.asset_role,
        "source_asset_id": row.source_asset_id,
        "source_sha256": row.source_sha256,
        "transformation_name": row.transformation_name,
        "transformation_version": row.transformation_version,
        "consent_receipt_id": row.consent_receipt_id,
        "consent_version": row.consent_version,
        "masking_attestation_id": row.masking_attestation_id,
        "masking_model_sha256": row.masking_model_sha256,
        "human_privacy_review_receipt_id": row.human_privacy_review_receipt_id,
        "human_privacy_reviewer_ref": row.human_privacy_reviewer_ref,
        "human_privacy_reviewed_at": row.human_privacy_reviewed_at.isoformat() if row.human_privacy_reviewed_at else None,
        "publication_scope": row.publication_scope,
        "publication_state": row.publication_state,
        "publication_surface": row.publication_surface,
        "revoked_at": (
            row.revoked_at.replace(tzinfo=timezone.utc)
            if row.revoked_at and row.revoked_at.tzinfo is None else row.revoked_at
        ).isoformat() if row.revoked_at else None,
    }


def _mark_publication_revoked(row: AssetRow, at: datetime) -> None:
    if row.publication_state != "revoked":
        row.publication_scope = "private_only"
        row.publication_state = "revoked"
        row.revoked_at = at


def _privacy_governance_config() -> tuple[str, str]:
    raw = os.getenv("PRIVACY_GOVERNANCE_API_URL", "").strip().rstrip("/")
    token = os.getenv("PRIVACY_GOVERNANCE_API_TOKEN", "").strip()
    from urllib.parse import urlsplit
    parts = urlsplit(raw)
    host = (parts.hostname or "").lower()
    local = host in {"localhost", "127.0.0.1", "::1"}
    if (
        not raw or len(token.encode("utf-8")) < 32 or not host
        or parts.username or parts.password or parts.query or parts.fragment
        or (parts.scheme != "https" and not (parts.scheme == "http" and local))
    ):
        raise HTTPException(503, detail={"code": "PRIVACY_GOVERNANCE_PROVIDER_NOT_CONFIGURED"})
    return raw, token


async def _evaluate_publication_with_privacy_governance(payload: dict) -> dict:
    base, token = _privacy_governance_config()
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(10.0, connect=3.0),
            trust_env=False,
            follow_redirects=False,
        ) as client:
            response = await client.post(
                base + "/internal/v1/privacy/assets/publication/evaluate",
                json=payload,
                headers={"Authorization": f"Bearer {token}"},
            )
        if response.status_code != 200:
            raise HTTPException(403 if response.status_code in (400, 401, 403, 404, 422) else 503,
                                detail={"code": "PUBLICATION_PRIVACY_GATE_REJECTED"})
        body = response.json()
        if not isinstance(body, dict):
            raise HTTPException(503, detail={"code": "PUBLICATION_PRIVACY_GATE_INVALID_RESPONSE"})
        return body
    except HTTPException:
        raise
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        raise HTTPException(503, detail={"code": "PUBLICATION_PRIVACY_GATE_UNAVAILABLE"}) from exc


def _utc_datetime(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _owned_asset(db: Session, asset_id: str, owner: str, purpose: str, parent_id: str) -> AssetRow:
    row = db.get(AssetRow, asset_id)
    retention_until = _utc_datetime(row.retention_until) if row is not None else None
    if (
        row is None or row.status != "active" or row.owner_user_id != owner
        or row.purpose != purpose or row.parent_id != parent_id
        or (retention_until is not None and retention_until <= datetime.now(timezone.utc))
    ):
        # 404 deliberately prevents cross-tenant and resource-existence probing.
        raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND_OR_NOT_AUTHORIZED"})
    return row


def _lock_asset_descendants(db: Session, root: AssetRow) -> list[AssetRow]:
    """Lock the same-owner derivative tree in stable order for lifecycle transitions."""
    by_id = {root.asset_id: root}
    frontier = {root.asset_id}
    while frontier:
        remaining = 1001 - len(by_id)
        children = list(db.scalars(
            select(AssetRow)
            .where(
                AssetRow.owner_user_id == root.owner_user_id,
                AssetRow.source_asset_id.in_(frontier),
            )
            .order_by(AssetRow.asset_id)
            .limit(remaining)
            .with_for_update()
        ).all())
        frontier = set()
        for child in children:
            if child.asset_id not in by_id:
                by_id[child.asset_id] = child
                frontier.add(child.asset_id)
        if len(by_id) > 1000:
            raise HTTPException(409, detail={"code": "ASSET_DERIVATIVE_TREE_TOO_LARGE"})
    return [by_id[key] for key in sorted(by_id)]


@app.on_event("startup")
def startup() -> None:
    if os.getenv("ASSET_AUTO_CREATE_SCHEMA", "false").lower() == "true":
        url = os.getenv("ASSET_DATABASE_URL", "").strip()
        if not url:
            raise RuntimeError("ASSET_DATABASE_URL is required")
        Base.metadata.create_all(bind=_engine(url))


@app.get("/health")
def health():
    return {"status": "alive", "service": SERVICE}


@app.post("/internal/v1/assets/resolve", dependencies=[Depends(require_internal_token)])
def resolve_asset_reference(
    payload: AssetReferenceResolveIn,
    db: Annotated[Session, Depends(get_db)],
):
    """Resolve an opaque asset reference for the authenticated image-rights workflow.

    Return no owner, purpose, parent, object key, or content metadata. Expired and
    tombstoned assets are deliberately indistinguishable from unknown references.
    """
    reference = payload.asset_reference.strip().lower()
    if not re.fullmatch(ASSET_ID_PATTERN, reference):
        raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})
    now = datetime.now(timezone.utc)
    row = db.scalar(
        select(AssetRow.asset_id).where(
            AssetRow.asset_id == reference,
            AssetRow.status == "active",
            AssetRow.content_type == "image/png",
            AssetRow.asset_role.in_(("source", "derivative")),
            or_(AssetRow.retention_until.is_(None), AssetRow.retention_until > now),
        )
    )
    if row is None:
        raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})
    return {"asset_id": row, "found": True, "active": True}


@app.post("/internal/v1/assets/{asset_id}/quarantine", dependencies=[Depends(require_internal_token)])
def quarantine_asset(
    asset_id: str,
    payload: AssetQuarantineIn,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    """Persist an urgent rights hold and block origin reads/publication for its derivative tree."""
    if not re.fullmatch(ASSET_ID_PATTERN, asset_id):
        raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})
    root = db.execute(
        select(AssetRow).where(AssetRow.asset_id == asset_id).with_for_update()
    ).scalar_one_or_none()
    if root is None:
        raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})
    if root.status == "deleted" or root.purge_completed_at is not None:
        raise HTTPException(409, detail={"code": "ASSET_ALREADY_DELETED"})

    now = datetime.now(timezone.utc)
    affected = _lock_asset_descendants(db, root)
    quarantined_count = 0
    for item in affected:
        if item.status == "deleted" or item.purge_completed_at is not None:
            continue
        hold = db.get(AssetQuarantineHold, (item.asset_id, payload.request_id))
        if hold is not None and hold.reason_code != payload.reason_code:
            raise HTTPException(409, detail={"code": "QUARANTINE_REQUEST_CONFLICT"})
        if hold is not None and hold.released_at is not None:
            raise HTTPException(409, detail={"code": "QUARANTINE_REQUEST_ALREADY_RELEASED"})
        if hold is None:
            db.add(AssetQuarantineHold(
                asset_id=item.asset_id,
                request_id=payload.request_id,
                reason_code=payload.reason_code,
                created_at=now,
            ))
        item.status = "quarantined"
        # Publicly approved bytes return only to review; release never republishes them.
        if item.publication_state in {"approved", "published"}:
            item.publication_state = "pending_review"
        quarantined_count += 1

    if root.status != "quarantined":
        raise HTTPException(409, detail={"code": "ASSET_QUARANTINE_NOT_APPLIED"})
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, detail={"code": "ASSET_QUARANTINE_COMMIT_FAILED"}) from exc
    return {
        "quarantined": True,
        "unpublished": True,
        "origin_unpublished": True,
        "quarantined_asset_count": quarantined_count,
        "origin_only": True,
        "external_propagation_complete": False,
    }


@app.post("/internal/v1/assets/{asset_id}/unquarantine", dependencies=[Depends(require_internal_token)])
def unquarantine_asset(
    asset_id: str,
    payload: AssetUnquarantineIn,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    """Release one request's hold; never undo deletion, expiry, or consent revocation."""
    if not re.fullmatch(ASSET_ID_PATTERN, asset_id):
        raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})
    root = db.execute(
        select(AssetRow).where(AssetRow.asset_id == asset_id).with_for_update()
    ).scalar_one_or_none()
    if root is None:
        raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})
    affected = _lock_asset_descendants(db, root)
    asset_ids = [item.asset_id for item in affected]
    holds = list(db.scalars(
        select(AssetQuarantineHold)
        .where(
            AssetQuarantineHold.request_id == payload.request_id,
            AssetQuarantineHold.asset_id.in_(asset_ids),
        )
        .order_by(AssetQuarantineHold.asset_id)
        .with_for_update()
    ).all())
    root_hold = next((hold for hold in holds if hold.asset_id == root.asset_id), None)
    if root_hold is None:
        raise HTTPException(404, detail={"code": "QUARANTINE_HOLD_NOT_FOUND"})

    now = datetime.now(timezone.utc)
    for hold in holds:
        if hold.released_at is None:
            hold.released_at = now
            hold.resolution_code = payload.resolution_code
    try:
        db.flush()
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, detail={"code": "ASSET_UNQUARANTINE_COMMIT_FAILED"}) from exc

    active_holds_by_asset = {
        asset_id: count
        for asset_id, count in db.execute(
            select(AssetQuarantineHold.asset_id, func.count())
            .where(
                AssetQuarantineHold.asset_id.in_(asset_ids),
                AssetQuarantineHold.released_at.is_(None),
            )
            .group_by(AssetQuarantineHold.asset_id)
        ).all()
    }
    for item in affected:
        active_count = active_holds_by_asset.get(item.asset_id, 0)
        if active_count > 0:
            item.status = "quarantined"
        elif (
            item.status == "quarantined"
            and item.publication_state != "revoked"
            and item.deleted_at is None
            and item.purge_completed_at is None
            and (_utc_datetime(item.retention_until) is None or _utc_datetime(item.retention_until) > now)
        ):
            item.status = "active"

    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, detail={"code": "ASSET_UNQUARANTINE_COMMIT_FAILED"}) from exc

    root_holds = active_holds_by_asset.get(root.asset_id, 0)
    return {
        "unquarantined": True,
        "still_quarantined": root.status == "quarantined",
        "active_quarantine_holds": root_holds,
        "asset_available": root.status == "active",
        "publication_state": root.publication_state,
    }


@app.get("/ready")
def ready(db: Annotated[Session, Depends(get_db)]):
    try:
        db.execute(select(AssetRow.asset_id).limit(1))
        client, bucket = _object_store()
        client.head_bucket(Bucket=bucket)
        if not _verify_private_bucket(client, bucket, db):
            raise HTTPException(
                503,
                detail={
                    "status": "not_ready",
                    "service": SERVICE,
                    "ready": False,
                    "reason": "private_bucket_controls_unverified",
                },
            )
    except HTTPException:
        raise
    except (BotoCoreError, ClientError, SQLAlchemyError, ValueError) as exc:
        raise HTTPException(503, detail={"status": "not_ready", "service": SERVICE, "ready": False, "reason": "storage_or_database_unavailable"}) from exc
    return {
        "status": "ready",
        "service": SERVICE,
        "database": "reachable",
        "object_storage": "reachable",
        "object_versioning": (
            "not_supported" if os.getenv("ASSET_STORAGE_PROVIDER", "s3").strip().lower() == "supabase"
            else "disabled"
        ),
        "storage_provider": os.getenv("ASSET_STORAGE_PROVIDER", "s3").strip().lower(),
        "private_access": "verified",
        "ready": True,
    }


@app.post("/internal/v1/assets", dependencies=[Depends(require_internal_token)], status_code=201)
async def upload_asset(
    owner_user_id: Annotated[str, Form(min_length=3, max_length=128)],
    purpose: Annotated[AssetPurpose, Form()],
    parent_id: Annotated[str, Form(min_length=3, max_length=160)],
    file: Annotated[UploadFile, File()],
    retention_days: Annotated[int | None, Form(ge=1, le=3650)] = None,
    source_asset_id: Annotated[str | None, Form(min_length=36, max_length=36)] = None,
    asset_id: Annotated[str | None, Form(min_length=36, max_length=36)] = None,
    db: Session = Depends(get_db),
):
    owner = owner_user_id.strip()
    parent = parent_id.strip()
    if purpose == "twin_representation":
        await file.close()
        raise HTTPException(422, detail={"code": "MESH_UPLOAD_REQUIRES_GLB_ENDPOINT"})
    source_row = None
    if source_asset_id is not None:
        if _asset_role(purpose) != "derivative":
            await file.close()
            raise HTTPException(422, detail={"code": "SOURCE_ASSET_NOT_ALLOWED_FOR_PURPOSE"})
        # Serialize derivative creation against expiry/deletion workers. The source
        # row lock is held through object upload and metadata commit, so a purge
        # worker cannot tombstone the source between validation and child creation.
        source_row = db.scalar(
            select(AssetRow)
            .where(AssetRow.asset_id == source_asset_id.strip(), AssetRow.owner_user_id == owner)
            .with_for_update()
        )
        if (
            source_row is None or source_row.owner_user_id != owner
            or source_row.status != "active" or source_row.asset_role not in {"source", "derivative"}
            or (_utc_datetime(source_row.retention_until) is not None and _utc_datetime(source_row.retention_until) <= datetime.now(timezone.utc))
        ):
            await file.close()
            raise HTTPException(404, detail={"code": "SOURCE_ASSET_NOT_FOUND_OR_NOT_AUTHORIZED"})
    try:
        raw = await file.read(MAX_IMAGE_BYTES + 1)
    finally:
        await file.close()
    normalized = _normalize_image(raw, file.content_type or "")
    asset_id_value = asset_id.strip().lower() if asset_id is not None else str(uuid.uuid4())
    if not re.fullmatch(ASSET_ID_PATTERN, asset_id_value):
        raise HTTPException(422, detail={"code": "ASSET_ID_INVALID"})
    digest = hashlib.sha256(normalized).hexdigest()
    caller_preallocated_asset_id = asset_id is not None
    if caller_preallocated_asset_id:
        # A missing row cannot be locked with SELECT FOR UPDATE. Serialize the
        # preallocated key before HEAD/PUT so concurrent replays cannot overwrite
        # provider bytes while another transaction is committing metadata.
        _lock_preallocated_asset_id(db, asset_id_value)
    existing = db.scalar(
        select(AssetRow).where(AssetRow.asset_id == asset_id_value).with_for_update()
    )
    if existing is not None:
        if (
            existing.owner_user_id == owner
            and existing.purpose == purpose
            and existing.parent_id == parent
            and existing.content_type == "image/png"
            and existing.sha256 == digest
            and existing.status == "active"
            and existing.source_asset_id == (source_row.asset_id if source_row is not None else None)
        ):
            return {
                "asset_id": existing.asset_id, "owner_user_id": owner, "purpose": purpose,
                "parent_id": parent, "content_type": existing.content_type,
                "byte_size": existing.byte_size, "sha256": existing.sha256,
                "asset_role": existing.asset_role, "source_asset_id": existing.source_asset_id,
                "source_sha256": existing.source_sha256,
                "publication_scope": existing.publication_scope, "publication_state": existing.publication_state,
                "status": existing.status,
                "retention_until": existing.retention_until.isoformat() if existing.retention_until else None,
            }
        raise HTTPException(409, detail={"code": "ASSET_IDEMPOTENCY_CONFLICT"})
    asset_id = asset_id_value
    object_key = f"private/{asset_id[:2]}/{asset_id}.png"
    source_digest = hashlib.sha256(raw).hexdigest() if _asset_role(purpose) == "source" else None
    now = datetime.now(timezone.utc)
    retention_until = now + timedelta(days=retention_days) if retention_days else None
    client, bucket = _object_store()
    scope_digest = _asset_scope_digest(owner, purpose, parent)
    try:
        _ensure_bucket_versioning_disabled(db, client, bucket)
        # A prior upload may have written the deterministic object key but failed
        # before its metadata transaction committed. Recover only when the exact
        # asset ID, normalized-byte digest and owner/purpose/parent scope match.
        try:
            existing_object = client.head_object(Bucket=bucket, Key=object_key)
        except ClientError as exc:
            error_code = str(exc.response.get("Error", {}).get("Code", ""))
            status_code = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if status_code == 404 and error_code in {"404", "NoSuchKey", "NotFound"}:
                existing_object = None
            else:
                raise
        if existing_object is not None:
            metadata = existing_object.get("Metadata", {})
            if (
                metadata.get("asset-id") != asset_id
                or metadata.get("sha256") != digest
                or metadata.get("scope-sha256") != scope_digest
            ):
                raise HTTPException(409, detail={"code": "ASSET_IDEMPOTENCY_CONFLICT"})
        else:
            client.put_object(
                Bucket=bucket, Key=object_key, Body=normalized,
                ContentType="image/png", CacheControl="private, no-store, max-age=0",
                Metadata={
                    "sha256": digest,
                    "asset-id": asset_id,
                    "scope-sha256": scope_digest,
                },
            )
    except HTTPException:
        raise
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(503, detail={"code": "ASSET_OBJECT_WRITE_FAILED"}) from exc
    row = AssetRow(
        asset_id=asset_id, owner_user_id=owner, purpose=purpose, parent_id=parent,
        object_key=object_key, content_type="image/png", byte_size=len(normalized),
        sha256=digest, source_sha256=source_row.sha256 if source_row is not None else source_digest,
        source_asset_id=source_row.asset_id if source_row is not None else None,
        asset_role=_asset_role(purpose),
        publication_scope="private_only", publication_state="private_only",
        status="active", created_at=now, retention_until=retention_until,
    )
    try:
        db.add(row)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        # A caller-preallocated ID may have a retry waiting on the advisory lock.
        # Do not race that retry by deleting its deterministic object after rollback;
        # the caller knows the ID and can retry or invoke the scoped orphan purge.
        if not caller_preallocated_asset_id:
            try:
                _delete_object_and_verify(client, bucket, object_key, db)
            except Exception:
                pass
        raise HTTPException(503, detail={"code": "ASSET_METADATA_WRITE_FAILED"}) from exc
    return {
        "asset_id": asset_id, "owner_user_id": owner, "purpose": purpose,
        "parent_id": parent, "content_type": row.content_type,
        "byte_size": row.byte_size, "sha256": row.sha256,
        "asset_role": row.asset_role, "source_asset_id": row.source_asset_id,
        "source_sha256": row.source_sha256,
        "publication_scope": row.publication_scope, "publication_state": row.publication_state,
        "status": row.status, "retention_until": retention_until.isoformat() if retention_until else None,
    }


@app.post("/internal/v1/twin-meshes", dependencies=[Depends(require_internal_token)], status_code=201)
async def upload_twin_mesh(
    owner_user_id: Annotated[str, Form(min_length=3, max_length=128)],
    parent_id: Annotated[str, Form(min_length=3, max_length=160)],
    file: Annotated[UploadFile, File()],
    db: Session = Depends(get_db),
):
    """Store a private GLB representation; validation of geometry happens elsewhere."""
    owner = owner_user_id.strip()
    parent = parent_id.strip()
    if not owner or not parent:
        await file.close()
        raise HTTPException(422, detail={"code": "TWIN_MESH_OWNER_OR_PARENT_INVALID"})
    try:
        raw = await file.read(MAX_TWIN_MESH_BYTES + 1)
    finally:
        await file.close()
    validated = _validate_glb(raw, file.content_type or "")
    asset_id = str(uuid.uuid4())
    object_key = f"private/{asset_id[:2]}/{asset_id}.glb"
    digest = hashlib.sha256(validated).hexdigest()
    now = datetime.now(timezone.utc)
    client, bucket = _object_store()
    try:
        _ensure_bucket_versioning_disabled(db, client, bucket)
        client.put_object(
            Bucket=bucket, Key=object_key, Body=validated,
            ContentType=GLB_CONTENT_TYPE, CacheControl="private, no-store, max-age=0",
            Metadata={"sha256": digest, "asset-id": asset_id},
        )
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(503, detail={"code": "ASSET_OBJECT_WRITE_FAILED"}) from exc
    row = AssetRow(
        asset_id=asset_id, owner_user_id=owner, purpose="twin_representation", parent_id=parent,
        object_key=object_key, content_type=GLB_CONTENT_TYPE, byte_size=len(validated),
        sha256=digest, asset_role="representation",
        publication_scope="private_only", publication_state="private_only",
        status="active", created_at=now, retention_until=None,
    )
    try:
        db.add(row)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        try:
            _delete_object_and_verify(client, bucket, object_key, db)
        except Exception:
            pass
        raise HTTPException(503, detail={"code": "ASSET_METADATA_WRITE_FAILED"}) from exc
    return {
        "asset_id": asset_id, "owner_user_id": owner, "purpose": row.purpose,
        "parent_id": parent, "content_type": row.content_type,
        "byte_size": row.byte_size, "sha256": row.sha256,
        "asset_role": row.asset_role, "source_sha256": row.source_sha256,
        "publication_scope": row.publication_scope, "publication_state": row.publication_state,
        "status": row.status, "retention_until": None,
    }


@app.post("/internal/v1/assets/{asset_id}/publication/approve", dependencies=[Depends(require_internal_token)])
async def approve_asset_publication(
    asset_id: str,
    payload: PublicationApprovalIn,
    db: Session = Depends(get_db),
) -> dict:
    owner = payload.subject_id.strip()
    consent_id = payload.consent_id
    attestation_id = payload.masking_attestation_id
    surface = payload.target_surface
    row = db.execute(
        select(AssetRow).where(AssetRow.asset_id == asset_id).with_for_update()
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    retention_until = _utc_datetime(row.retention_until) if row is not None else None
    if (
        row is None or row.owner_user_id != owner
        or row.status != "active" or row.content_type != "image/png"
        or (retention_until is not None and retention_until <= now)
    ):
        raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})
    if row.publication_state == "revoked":
        raise HTTPException(409, detail={"code": "ASSET_PUBLICATION_REVOKED"})
    decision = await _evaluate_publication_with_privacy_governance({
        "asset_id": row.asset_id,
        "asset_sha256": row.sha256,
        "subject_id": owner,
        "consent_id": consent_id,
        "masking_attestation_id": attestation_id,
        "target_surface": surface,
    })
    reviewed_at_value = decision.get("human_privacy_reviewed_at")
    try:
        reviewed_at = datetime.fromisoformat(str(reviewed_at_value).replace("Z", "+00:00"))
        reviewed_at_valid = reviewed_at.tzinfo is not None and reviewed_at <= datetime.now(timezone.utc)
    except (TypeError, ValueError):
        reviewed_at_valid = False
        reviewed_at = None
    consent_version = decision.get("consent_version")
    model_digest = decision.get("masking_model_sha256")
    review_receipt_id = decision.get("human_privacy_review_receipt_id")
    reviewer_ref = decision.get("human_privacy_reviewer_ref")
    if not (
        decision.get("decision") == "PASS"
        and decision.get("asset_id") == row.asset_id
        and decision.get("asset_sha256") == row.sha256
        and decision.get("subject_id") == owner
        and decision.get("consent_id") == consent_id
        and decision.get("consent_resource_id") == row.asset_id
        and decision.get("photographed_people_status") in {"no_people", "adults_only"}
        and decision.get("masking_attestation_id") == attestation_id
        and decision.get("target_surface") == surface
        and decision.get("human_privacy_review_passed") is True
        and isinstance(consent_version, str) and 1 <= len(consent_version) <= 80
        and isinstance(model_digest, str) and re.fullmatch(r"[0-9a-f]{64}", model_digest)
        and isinstance(review_receipt_id, str) and 12 <= len(review_receipt_id) <= 160
        and isinstance(reviewer_ref, str) and 8 <= len(reviewer_ref) <= 160
        and reviewed_at_valid
    ):
        raise HTTPException(403, detail={"code": "PUBLICATION_PRIVACY_DECISION_MISMATCH"})
    row.consent_receipt_id = consent_id
    row.consent_version = consent_version
    row.masking_attestation_id = attestation_id
    row.masking_model_sha256 = model_digest
    row.human_privacy_review_receipt_id = review_receipt_id
    row.human_privacy_reviewer_ref = reviewer_ref
    row.human_privacy_reviewed_at = reviewed_at
    row.publication_scope = "approved_public"
    row.publication_state = "approved"
    row.publication_surface = surface
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, detail={"code": "ASSET_PUBLICATION_METADATA_COMMIT_FAILED"}) from exc
    return {"asset_id": row.asset_id, "decision": "APPROVED", **_lifecycle_metadata(row)}


@app.post("/internal/v1/assets/{asset_id}/publication/revoke", dependencies=[Depends(require_internal_token)])
def revoke_asset_publication(asset_id: str, payload: PublicationRevocationIn, db: Session = Depends(get_db)) -> dict:
    owner = payload.subject_id.strip()
    reason = payload.reason_code
    row = db.execute(
        select(AssetRow).where(AssetRow.asset_id == asset_id).with_for_update()
    ).scalar_one_or_none()
    if row is None or row.owner_user_id != owner:
        raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})
    if row.publication_state != "revoked":
        row.publication_scope = "private_only"
        row.publication_state = "revoked"
        row.revoked_at = datetime.now(timezone.utc)
        try:
            db.commit()
        except SQLAlchemyError as exc:
            db.rollback()
            raise HTTPException(503, detail={"code": "ASSET_PUBLICATION_REVOCATION_COMMIT_FAILED"}) from exc
    return {"asset_id": row.asset_id, "decision": "REVOKED", "reason_code": reason, **_lifecycle_metadata(row)}


@app.post("/internal/v1/assets/authorize", dependencies=[Depends(require_internal_token)])
def authorize_asset(
    payload: dict,
    db: Annotated[Session, Depends(get_db)],
):
    owner = payload.get("subject_id")
    purpose = payload.get("purpose")
    if not isinstance(owner, str) or not owner.strip() or not isinstance(purpose, str):
        raise HTTPException(422, detail={"code": "ASSET_AUTHORIZATION_INPUT_INVALID"})

    # Twin registry bulk contract. Asset purpose is checked independently from
    # the consent purpose, and all references must belong to one parent record.
    if "asset_ids" in payload:
        asset_ids = payload.get("asset_ids")
        parent_id = payload.get("parent_id")
        if (
            purpose != "virtual_twin_storage"
            or not isinstance(asset_ids, list) or not asset_ids
            or any(not isinstance(x, str) or not x.strip() for x in asset_ids)
            or len(set(asset_ids)) != len(asset_ids)
            or not isinstance(parent_id, str) or not parent_id.strip()
        ):
            raise HTTPException(422, detail={"code": "ASSET_AUTHORIZATION_INPUT_INVALID"})
        rows = []
        for asset_id in asset_ids:
            row = db.get(AssetRow, asset_id.strip())
            if row is None or row.owner_user_id != owner.strip() or row.status != "active":
                raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})
            if row.purpose not in {"twin_source_image", "twin_person_image", "twin_representation"}:
                raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})
            if row.parent_id != parent_id.strip():
                raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})
            row = _owned_asset(db, row.asset_id, owner.strip(), row.purpose, row.parent_id)
            rows.append(row)
        parents = {row.parent_id for row in rows}
        mesh_rows = [row for row in rows if row.purpose == "twin_representation"]
        source_rows = [row for row in rows if row.purpose in {"twin_source_image", "twin_person_image"}]
        if (
            len(parents) != 1
            or len(mesh_rows) != 1
            or not source_rows
            or mesh_rows[0].content_type != "model/gltf-binary"
            or any(row.content_type != "image/png" for row in source_rows)
        ):
            raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})
        return {
            "authorized": True, "subject_id": owner.strip(),
            "authorized_asset_ids": sorted(row.asset_id for row in rows),
            "assets": [
                {"asset_id": row.asset_id, **_lifecycle_metadata(row)}
                for row in sorted(rows, key=lambda item: item.asset_id)
            ],
            "parent_id": next(iter(parents)), "purpose": purpose,
        }

    asset_id = payload.get("asset_id")
    parent_id = payload.get("parent_id")
    if not all(isinstance(x, str) and x.strip() for x in (asset_id, parent_id)):
        raise HTTPException(422, detail={"code": "ASSET_AUTHORIZATION_INPUT_INVALID"})
    row = _owned_asset(db, asset_id.strip(), owner.strip(), purpose.strip(), parent_id.strip())
    return {
        "authorized": True, "active": True, "subject_id": owner.strip(),
        "asset_id": row.asset_id, "purpose": row.purpose, "parent_id": row.parent_id,
        "content_type": row.content_type, "byte_size": row.byte_size, "sha256": row.sha256,
        **_lifecycle_metadata(row),
    }


@app.get("/internal/v1/assets/{asset_id}/content", dependencies=[Depends(require_internal_token)])
def read_asset_content(
    asset_id: str,
    subject_id: str,
    purpose: str,
    parent_id: str,
    db: Annotated[Session, Depends(get_db)],
):
    row = _owned_asset(db, asset_id, subject_id, purpose, parent_id)
    client, bucket = _object_store()
    if os.getenv("ASSET_STORAGE_PROVIDER", "s3").strip().lower() == "supabase":
        try:
            _supabase_storage_project_ref(db, client)
        except HTTPException:
            raise
        except (SQLAlchemyError, AttributeError, TypeError, ValueError) as exc:
            raise HTTPException(
                503, detail={"code": "ASSET_STORAGE_PROJECT_IDENTITY_UNVERIFIED"}
            ) from exc
        # Readiness is not a durable authorization decision: bucket privacy and
        # client-readable object policies must still be safe at the read boundary.
        if not _verify_private_bucket(client, bucket, db):
            raise HTTPException(503, detail={"code": "ASSET_BUCKET_PRIVACY_UNVERIFIED"})
    max_bytes = MAX_TWIN_MESH_BYTES if row.purpose == "twin_representation" else MAX_IMAGE_BYTES
    try:
        response = client.get_object(Bucket=bucket, Key=row.object_key)
        data = response["Body"].read(max_bytes + 1)
    except (BotoCoreError, ClientError, KeyError) as exc:
        raise HTTPException(503, detail={"code": "ASSET_OBJECT_READ_FAILED"}) from exc
    if not data or len(data) > max_bytes or hashlib.sha256(data).hexdigest() != row.sha256:
        raise HTTPException(502, detail={"code": "ASSET_OBJECT_INTEGRITY_FAILED"})
    if row.purpose == "twin_representation":
        _validate_glb(data, row.content_type)
    return Response(content=data, media_type=row.content_type, headers={"Cache-Control": "no-store, private", "X-Content-Type-Options": "nosniff"})


@app.delete("/v1/assets/{asset_id}", dependencies=[Depends(require_internal_token)], status_code=204)
def delete_asset(
    asset_id: str,
    owner_user_id: Annotated[str, Header(alias="X-Asset-Owner-ID", min_length=3, max_length=128)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)],
    db: Annotated[Session, Depends(get_db)],
    expected_purpose: Annotated[str | None, Header(alias="X-Asset-Expected-Purpose")] = None,
    expected_parent_id: Annotated[str | None, Header(alias="X-Asset-Expected-Parent-ID")] = None,
):
    """Idempotently delete an owner-scoped asset or a preallocated try-on orphan."""
    owner = owner_user_id.strip()
    if not re.fullmatch(ASSET_ID_PATTERN, asset_id):
        raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})
    row = db.execute(
        select(AssetRow).where(AssetRow.asset_id == asset_id).with_for_update()
    ).scalar_one_or_none()
    if row is None:
        # Virtual Try-On persists a client-generated opaque ID before object upload.
        # If its upload failed after writing bytes but before metadata commit, the
        # deterministic private key can still be purged and HEAD-verified. This
        # recovery path is restricted to that exact purpose and parent-bound call.
        if expected_purpose != "try_on_output" or not expected_parent_id or len(expected_parent_id) > 160:
            raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})
        client, bucket = _object_store()
        orphan_key = f"private/{asset_id[:2]}/{asset_id}.png"
        try:
            # Even a missing current object must not be reported as fully purged
            # until versioning and provider/project privacy controls are verified.
            # A versioned bucket can return HEAD 404 while older object versions
            # remain recoverable behind a delete marker.
            _ensure_bucket_versioning_disabled(db, client, bucket)
            try:
                head = client.head_object(Bucket=bucket, Key=orphan_key)
            except ClientError as exc:
                error_code = str(exc.response.get("Error", {}).get("Code", ""))
                status_code = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
                if status_code == 404 and error_code in {"404", "NoSuchKey", "NotFound"}:
                    return Response(status_code=204)
                raise
            expected_scope = _asset_scope_digest(owner, expected_purpose, expected_parent_id)
            metadata = head.get("Metadata", {})
            if (
                metadata.get("asset-id") != asset_id
                or metadata.get("scope-sha256") != expected_scope
            ):
                raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})
            _delete_object_and_verify(client, bucket, orphan_key, db)
        except HTTPException:
            raise
        except (BotoCoreError, ClientError, SQLAlchemyError) as exc:
            raise HTTPException(503, detail={"code": "ASSET_ORPHAN_DELETE_UNCONFIRMED"}) from exc
        return Response(status_code=204)
    if row.owner_user_id != owner:
        raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})
    if expected_purpose is not None and row.purpose != expected_purpose:
        raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})
    if expected_parent_id is not None and row.parent_id != expected_parent_id:
        raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})

    # Lock the source first. Derivative uploads take the same lock through their
    # metadata commit, so this query sees every derivative committed before us;
    # uploads arriving later will observe the tombstone and fail closed.
    by_id = {row.asset_id: row}
    frontier = {row.asset_id}
    while frontier:
        children = list(db.scalars(
            select(AssetRow)
            .where(
                AssetRow.owner_user_id == owner,
                AssetRow.source_asset_id.in_(frontier),
            )
            .order_by(AssetRow.asset_id)
            .with_for_update()
        ).all())
        frontier = set()
        for child in children:
            if child.asset_id not in by_id:
                by_id[child.asset_id] = child
                frontier.add(child.asset_id)
    rows = [by_id[key] for key in sorted(by_id)]

    now = datetime.now(timezone.utc)
    pending_rows = []
    for item in rows:
        if item.status != "deleted":
            item.status = "deleted"
            item.deleted_at = now
        if item.publication_state != "revoked":
            _mark_publication_revoked(item, now)
        if item.purge_completed_at is None:
            item.purge_attempted_at = now
            pending_rows.append(item)
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, detail={"code": "ASSET_DELETION_TOMBSTONE_FAILED"}) from exc

    if not pending_rows:
        return Response(status_code=204)
    client, bucket = _object_store()
    failed = []
    for item in pending_rows:
        try:
            _delete_object_and_verify(client, bucket, item.object_key, db)
            item.purge_completed_at = datetime.now(timezone.utc)
        except (BotoCoreError, ClientError):
            failed.append(item.asset_id)
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        # Provider deletion may already have succeeded. Leave completion NULL
        # so the scheduled reconciler safely retries the idempotent DeleteObject.
        raise HTTPException(503, detail={"code": "ASSET_PURGE_RESULT_COMMIT_FAILED"}) from exc
    if failed:
        raise HTTPException(503, detail={"code": "ASSET_OBJECT_DELETE_PENDING", "failed_asset_ids": failed})
    return Response(status_code=204)


@app.post("/internal/v1/assets/delete", dependencies=[Depends(require_internal_token)])
def delete_assets(
    payload: dict,
    db: Annotated[Session, Depends(get_db)],
):
    """Idempotently delete all Twin and derived assets for one owner-scoped parent."""
    owner = payload.get("subject_id")
    asset_ids = payload.get("asset_ids")
    purpose = payload.get("purpose")
    cascade = payload.get("cascade_derived_assets")
    idempotency_key = payload.get("idempotency_key")
    parent_id = payload.get("parent_id")
    if (
        not isinstance(owner, str) or not owner.strip()
        or not isinstance(asset_ids, list) or not asset_ids
        or any(not isinstance(x, str) or not x.strip() for x in asset_ids)
        or len(set(asset_ids)) != len(asset_ids)
        or purpose != "virtual_twin_deletion" or cascade is not True
        or not isinstance(parent_id, str) or not parent_id.strip()
        or not isinstance(idempotency_key, str) or len(idempotency_key.strip()) < 8
    ):
        raise HTTPException(422, detail={"code": "ASSET_DELETION_INPUT_INVALID"})
    requested = sorted(x.strip() for x in asset_ids)
    rows = list(db.scalars(
        select(AssetRow).where(AssetRow.asset_id.in_(requested))
        .order_by(AssetRow.asset_id).with_for_update()
    ).all())
    if len(rows) != len(requested) or any(row.owner_user_id != owner.strip() for row in rows):
        raise HTTPException(404, detail={"code": "ASSET_NOT_FOUND"})
    parents = {row.parent_id for row in rows}
    if len(parents) != 1 or next(iter(parents)) != parent_id.strip():
        raise HTTPException(404, detail={"code": "ASSET_PARENT_MISMATCH"})
    parent_id = parent_id.strip()
    parent_rows = list(db.scalars(select(AssetRow).where(
        AssetRow.owner_user_id == owner.strip(), AssetRow.parent_id == parent_id,
    ).order_by(AssetRow.asset_id).with_for_update()).all())
    allowed_purposes = {
        "twin_source_image", "twin_person_image", "twin_representation", "try_on_output",
        "appearance_source_image", "appearance_render_output",
    }
    if any(row.purpose not in allowed_purposes for row in parent_rows):
        raise HTTPException(409, detail={"code": "ASSET_PARENT_CONTAINS_UNRELATED_PURPOSE"})

    # Follow explicit source_asset_id edges as well as same-parent membership.
    # Every hop is constrained to the same owner; never cascade across tenants.
    cascade_rows = {row.asset_id: row for row in parent_rows}
    frontier = {row.asset_id for row in parent_rows}
    while frontier:
        children = list(db.scalars(select(AssetRow).where(
            AssetRow.owner_user_id == owner.strip(),
            AssetRow.source_asset_id.in_(frontier),
        ).order_by(AssetRow.asset_id).with_for_update()).all())
        frontier = set()
        for child in children:
            if child.asset_id in cascade_rows:
                continue
            if child.purpose not in allowed_purposes:
                raise HTTPException(409, detail={"code": "ASSET_DERIVATIVE_CONTAINS_UNRELATED_PURPOSE"})
            cascade_rows[child.asset_id] = child
            frontier.add(child.asset_id)
    parent_rows = list(cascade_rows.values())

    now = datetime.now(timezone.utc)
    pending_rows: list[AssetRow] = []
    deleted_ids: list[str] = []
    for row in parent_rows:
        if row.status != "deleted":
            row.status = "deleted"
            row.deleted_at = now
        if row.publication_state != "revoked":
            _mark_publication_revoked(row, now)
        if row.purge_completed_at is not None:
            deleted_ids.append(row.asset_id)
        else:
            row.purge_attempted_at = now
            pending_rows.append(row)
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, detail={"code": "ASSET_PARENT_DELETE_TOMBSTONE_FAILED"}) from exc

    failed_ids: list[str] = []
    if pending_rows:
        client, bucket = _object_store()
        for row in pending_rows:
            try:
                _delete_object_and_verify(client, bucket, row.object_key, db)
                row.purge_completed_at = datetime.now(timezone.utc)
                deleted_ids.append(row.asset_id)
            except (BotoCoreError, ClientError):
                failed_ids.append(row.asset_id)
        try:
            db.commit()
        except SQLAlchemyError as exc:
            db.rollback()
            raise HTTPException(503, detail={"code": "ASSET_PURGE_RESULT_COMMIT_FAILED"}) from exc

    if failed_ids or not set(requested).issubset(set(deleted_ids)):
        raise HTTPException(503, detail={
            "code": "ASSET_PARENT_DELETE_INCOMPLETE",
            "deleted_asset_ids": sorted(deleted_ids),
            "failed_asset_ids": sorted(failed_ids),
        })
    return {
        "deleted": True, "subject_id": owner.strip(),
        "deleted_asset_ids": sorted(deleted_ids),
        "idempotency_key": idempotency_key.strip(),
    }


@app.delete("/internal/v1/assets/by-parent/{parent_id}", dependencies=[Depends(require_internal_token)])
def delete_parent_assets(
    parent_id: str,
    owner_user_id: Annotated[str, Query(min_length=3, max_length=128)],
    db: Annotated[Session, Depends(get_db)],
):
    """Remove every asset attached to one owner's Twin/wardrobe parent record."""
    rows = list(db.scalars(select(AssetRow).where(
        AssetRow.owner_user_id == owner_user_id.strip(),
        AssetRow.parent_id == parent_id,
        AssetRow.status.in_({"active", "quarantined", "deleted"}),
    ).order_by(AssetRow.asset_id).with_for_update()).all())
    if not rows:
        return {"status": "deleted", "deleted_count": 0}

    # Include source-linked derivatives even when they were stored under a
    # different parent (for example, a separate try-on render session).
    by_id = {row.asset_id: row for row in rows}
    frontier = set(by_id)
    while frontier:
        descendants = list(db.scalars(select(AssetRow).where(
            AssetRow.owner_user_id == owner_user_id.strip(),
            AssetRow.source_asset_id.in_(frontier),
        ).order_by(AssetRow.asset_id).with_for_update()).all())
        frontier = set()
        for descendant in descendants:
            if descendant.asset_id not in by_id:
                by_id[descendant.asset_id] = descendant
                frontier.add(descendant.asset_id)
    rows = list(by_id.values())

    now = datetime.now(timezone.utc)
    pending_rows: list[AssetRow] = []
    completed = 0
    for row in rows:
        if row.status != "deleted":
            row.status = "deleted"
            row.deleted_at = now
        if row.publication_state != "revoked":
            _mark_publication_revoked(row, now)
        if row.purge_completed_at is not None:
            completed += 1
        else:
            row.purge_attempted_at = now
            pending_rows.append(row)
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, detail={"code": "ASSET_PARENT_DELETE_TOMBSTONE_FAILED"}) from exc

    failed = 0
    deleted = completed
    if pending_rows:
        client, bucket = _object_store()
        for row in pending_rows:
            try:
                _delete_object_and_verify(client, bucket, row.object_key, db)
                row.purge_completed_at = datetime.now(timezone.utc)
                deleted += 1
            except (BotoCoreError, ClientError):
                failed += 1
        try:
            db.commit()
        except SQLAlchemyError as exc:
            db.rollback()
            raise HTTPException(503, detail={"code": "ASSET_PURGE_RESULT_COMMIT_FAILED"}) from exc
    if failed:
        raise HTTPException(503, detail={
            "code": "ASSET_PARENT_DELETE_INCOMPLETE",
            "deleted_count": deleted,
            "failed_count": failed,
        })
    return {"status": "deleted", "deleted_count": deleted}


def _pending_asset_purge_query(now: datetime):
    """Return bounded, fair work for expired assets and incomplete tombstone purges."""
    deleted_source = aliased(AssetRow)
    pending = or_(
        and_(AssetRow.status == "deleted", AssetRow.purge_completed_at.is_(None)),
        and_(
            AssetRow.status.in_({"active", "quarantined"}),
            AssetRow.retention_until.is_not(None),
            AssetRow.retention_until <= now,
        ),
        # A same-owner child whose source was tombstoned by another worker (or
        # prior bounded batch) is pending even when its own retention is longer.
        and_(
            AssetRow.status.in_({"active", "quarantined"}),
            AssetRow.source_asset_id.in_(
                select(deleted_source.asset_id).where(
                    deleted_source.status == "deleted",
                    deleted_source.owner_user_id == AssetRow.owner_user_id,
                )
            ),
        ),
    )
    return (
        select(AssetRow)
        .where(
            pending,
            or_(AssetRow.purge_claimed_until.is_(None), AssetRow.purge_claimed_until <= now),
        )
        # Lock only rows this worker can claim; persisted lease protects them after commit.
        .order_by(AssetRow.purge_attempted_at.asc().nulls_first(), AssetRow.deleted_at, AssetRow.retention_until)
        .limit(1000)
        .with_for_update(skip_locked=True)
    )


@app.post("/internal/v1/assets/purge-expired", dependencies=[Depends(require_internal_token)])
def purge_expired_assets(
    cron_token: Annotated[str, Header(alias="X-Asset-Cron-Token", min_length=32)],
    db: Annotated[Session, Depends(get_db)],
):
    """Physically delete expired short-lived assets; caller is a dedicated cron identity."""
    expected = os.getenv("ASSET_CRON_TOKEN", "").strip()
    if len(expected.encode("utf-8")) < 32 or not hmac.compare_digest(cron_token, expected):
        raise HTTPException(401, detail={"code": "ASSET_CRON_AUTH_REQUIRED"})
    now = datetime.now(timezone.utc)
    candidates = list(db.scalars(_pending_asset_purge_query(now)).all())
    if not candidates:
        return {"status": "complete", "purged_count": 0, "failed_count": 0}

    # Expand each claimed source/deleted asset to its same-owner derivative
    # descendants. Lock and lease every discovered row in this transaction.
    # The bounded batch may leave locked/capped descendants for a later run;
    # _pending_asset_purge_query also discovers active children of tombstones.
    seen_ids = {row.asset_id for row in candidates}
    frontier = [(row.asset_id, row.owner_user_id) for row in candidates]
    while frontier and len(candidates) < 1000:
        next_frontier = []
        owners = {}
        for asset_id, owner_id in frontier:
            owners.setdefault(owner_id, []).append(asset_id)
        for owner_id, source_ids in owners.items():
            remaining = 1000 - len(candidates)
            children = list(db.scalars(
                select(AssetRow)
                .where(
                    AssetRow.source_asset_id.in_(source_ids),
                    AssetRow.owner_user_id == owner_id,
                    AssetRow.status.in_({"active", "quarantined"}),
                    or_(AssetRow.purge_claimed_until.is_(None), AssetRow.purge_claimed_until <= now),
                )
                .order_by(AssetRow.created_at, AssetRow.asset_id)
                .limit(remaining)
                .with_for_update(skip_locked=True)
            ).all())
            for child in children:
                if child.asset_id in seen_ids:
                    continue
                seen_ids.add(child.asset_id)
                candidates.append(child)
                next_frontier.append((child.asset_id, child.owner_user_id))
        frontier = next_frontier

    # Access revocation is the durable first step for expiry-driven deletion too.
    # Commit before any provider I/O so a storage outage cannot leave expired data readable.
    for row in candidates:
        if row.status != "deleted":
            row.status = "deleted"
            row.deleted_at = now
            _mark_publication_revoked(row, now)
        row.purge_attempted_at = now
        row.purge_claimed_until = now + timedelta(minutes=5)
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, detail={"code": "ASSET_PURGE_TOMBSTONE_FAILED"}) from exc

    client, bucket = _object_store()
    purged = 0
    failed = 0
    for row in candidates:
        try:
            _delete_object_and_verify(client, bucket, row.object_key, db)
            row.purge_completed_at = datetime.now(timezone.utc)
            row.purge_claimed_until = None
            purged += 1
        except (BotoCoreError, ClientError):
            # Release failed work for immediate retry; crashed workers expire after five minutes.
            row.purge_claimed_until = None
            failed += 1
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        # Provider deletion may already have succeeded. The NULL marker makes the
        # next run safely repeat DeleteObject under the required non-versioned bucket contract.
        raise HTTPException(503, detail={"code": "ASSET_PURGE_RESULT_COMMIT_FAILED"}) from exc
    return {"status": "complete" if failed == 0 else "partial", "purged_count": purged, "failed_count": failed}
