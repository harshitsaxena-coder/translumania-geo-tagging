"""All Phase 1 tables.

Kept in one module so relationships and indexes are easy to review together. Indexes are
chosen for the dashboard's hot queries: latest visits per asset, open alerts by recency,
assets by status/hospital, and audit trail per entity.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Timestamps, UUIDPrimaryKey, str_enum
from app.models.enums import (
    AlertSeverity,
    AlertStatus,
    AlertType,
    AssetStatus,
    Condition,
    EntryMethod,
    HospitalStatus,
    ImageKind,
    NotificationChannel,
    NotificationStatus,
    Role,
    TagStatus,
    VisitStatus,
    VisitType,
)

_LAT = "BETWEEN -90 AND 90"
_LNG = "BETWEEN -180 AND 180"


class User(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(254), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    mobile: Mapped[str | None] = mapped_column(String(20))
    role: Mapped[Role] = mapped_column(str_enum(Role, "user_role"), nullable=False)
    region: Mapped[str | None] = mapped_column(String(60))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    password_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    failed_login_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        # Case-insensitive uniqueness without the citext extension.
        Index("uq_users_email_lower", func.lower(email), unique=True),
    )


class RefreshToken(UUIDPrimaryKey, Base):
    """Opaque refresh tokens, stored only as SHA-256 hashes.

    Tokens rotate on every use. ``family_id`` links a rotation chain so that re-use of an
    already-rotated token (a strong theft signal) revokes the whole family.
    """

    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    family_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    user_agent: Mapped[str | None] = mapped_column(String(300))
    ip: Mapped[str | None] = mapped_column(INET)
    # Set when this token was rotated: the token that replaced it (grace-window retries).
    replaced_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("refresh_tokens.id", ondelete="SET NULL")
    )
    # False when the user did not tick "Keep me signed in": browser-session cookie, short TTL.
    persistent: Mapped[bool] = mapped_column(
        nullable=False, default=True, server_default=text("true")
    )

    __table_args__ = (
        Index("ix_refresh_tokens_user_id", "user_id"),
        Index("ix_refresh_tokens_family_id", "family_id"),
    )


class Hospital(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "hospitals"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str | None] = mapped_column(String(100))
    pincode: Mapped[str | None] = mapped_column(String(10))
    address: Mapped[str | None] = mapped_column(Text)
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    region: Mapped[str | None] = mapped_column(String(60))
    status: Mapped[HospitalStatus] = mapped_column(
        str_enum(HospitalStatus, "hospital_status"),
        nullable=False,
        server_default=HospitalStatus.ACTIVE.value,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )

    __table_args__ = (
        Index("uq_hospitals_name_city", func.lower(name), func.lower(city), unique=True),
        CheckConstraint(f"lat IS NULL OR lat {_LAT}", name="lat_range"),
        CheckConstraint(f"lng IS NULL OR lng {_LNG}", name="lng_range"),
    )


class Asset(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "assets"

    serial_number: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    ref_number: Mapped[str | None] = mapped_column(String(32))
    mfg_date: Mapped[date | None] = mapped_column(Date)
    model: Mapped[str | None] = mapped_column(String(64))
    hospital_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("hospitals.id", ondelete="RESTRICT")
    )
    status: Mapped[AssetStatus] = mapped_column(
        str_enum(AssetStatus, "asset_status"),
        nullable=False,
        server_default=AssetStatus.PENDING_VERIFICATION.value,
    )
    baseline_lat: Mapped[float | None] = mapped_column(Float)
    baseline_lng: Mapped[float | None] = mapped_column(Float)
    geofence_radius_m: Mapped[int | None] = mapped_column(Integer)
    floor: Mapped[str | None] = mapped_column(String(40))
    room: Mapped[str | None] = mapped_column(String(80))
    exact_location: Mapped[str | None] = mapped_column(String(200))
    condition: Mapped[Condition | None] = mapped_column(str_enum(Condition, "asset_condition"))
    registered_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    registered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_visit_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    extra: Mapped[dict[str, Any]] = mapped_column(
        nullable=False, server_default=text("'{}'::jsonb")
    )

    hospital: Mapped[Hospital | None] = relationship(lazy="raise")

    __table_args__ = (
        Index("ix_assets_status", "status"),
        Index("ix_assets_hospital_id", "hospital_id"),
        Index("ix_assets_last_visit_at", "last_visit_at"),
        CheckConstraint(f"baseline_lat IS NULL OR baseline_lat {_LAT}", name="baseline_lat_range"),
        CheckConstraint(f"baseline_lng IS NULL OR baseline_lng {_LNG}", name="baseline_lng_range"),
        CheckConstraint(
            "geofence_radius_m IS NULL OR geofence_radius_m BETWEEN 10 AND 5000",
            name="geofence_range",
        ),
    )


class NfcTag(UUIDPrimaryKey, Timestamps, Base):
    """Physical NFC tag. The URL token is stored only as a SHA-256 hash, like an API key:
    the plaintext is shown once at creation (for writing tags) and never again."""

    __tablename__ = "nfc_tags"

    code: Mapped[str] = mapped_column(String(16), nullable=False, unique=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    chip_uid: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[TagStatus] = mapped_column(
        str_enum(TagStatus, "tag_status"), nullable=False, server_default=TagStatus.UNASSIGNED.value
    )
    asset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("assets.id", ondelete="RESTRICT"))
    assigned_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoke_reason: Mapped[str | None] = mapped_column(String(300))
    # Set when this tag was replaced: the tag that took over its asset.
    replaced_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("nfc_tags.id", ondelete="SET NULL")
    )

    asset: Mapped[Asset | None] = relationship(lazy="raise", foreign_keys=[asset_id])

    __table_args__ = (
        # An asset has at most one ACTIVE tag at a time.
        Index(
            "uq_nfc_tags_active_asset",
            "asset_id",
            unique=True,
            postgresql_where=text("status = 'ACTIVE'"),
        ),
        CheckConstraint(
            "(status = 'ACTIVE') = (asset_id IS NOT NULL) OR status = 'REVOKED'",
            name="active_has_asset",
        ),
    )


class Visit(UUIDPrimaryKey, Base):
    __tablename__ = "visits"

    asset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False
    )
    tag_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("nfc_tags.id", ondelete="SET NULL"))
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    type: Mapped[VisitType] = mapped_column(str_enum(VisitType, "visit_type"), nullable=False)
    entry_method: Mapped[EntryMethod] = mapped_column(
        str_enum(EntryMethod, "entry_method"), nullable=False
    )
    manual_reason: Mapped[str | None] = mapped_column(String(300))
    # Label scans (E10): did the serial the server read from the label photo match the console?
    serial_match: Mapped[bool | None] = mapped_column()
    status: Mapped[VisitStatus] = mapped_column(
        str_enum(VisitStatus, "visit_status"), nullable=False
    )

    client_captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    gps_accuracy_m: Mapped[float | None] = mapped_column(Float)
    distance_m: Mapped[float | None] = mapped_column(Float)

    hospital_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("hospitals.id", ondelete="RESTRICT")
    )
    floor: Mapped[str | None] = mapped_column(String(40))
    room: Mapped[str | None] = mapped_column(String(80))
    exact_location: Mapped[str | None] = mapped_column(String(200))
    condition: Mapped[Condition | None] = mapped_column(str_enum(Condition, "visit_condition"))
    observations: Mapped[str | None] = mapped_column(Text)
    extra: Mapped[dict[str, Any]] = mapped_column(
        nullable=False, server_default=text("'{}'::jsonb")
    )

    ocr_raw: Mapped[dict[str, Any] | None] = mapped_column()
    ocr_fields: Mapped[dict[str, Any] | None] = mapped_column()
    corrected_fields: Mapped[dict[str, Any] | None] = mapped_column()
    validation: Mapped[dict[str, Any]] = mapped_column(
        nullable=False, server_default=text("'{}'::jsonb")
    )

    device_info: Mapped[str | None] = mapped_column(String(300))
    ip: Mapped[str | None] = mapped_column(INET)
    # Chosen by the phone per submission: a retried submit returns the first result (idempotent).
    client_submission_id: Mapped[uuid.UUID | None] = mapped_column(unique=True)

    __table_args__ = (
        Index("ix_visits_asset_created", "asset_id", text("created_at DESC")),
        Index("ix_visits_user_created", "user_id", text("created_at DESC")),
        Index("ix_visits_created", text("created_at DESC")),
        Index("ix_visits_status", "status"),
        CheckConstraint(f"lat IS NULL OR lat {_LAT}", name="lat_range"),
        CheckConstraint(f"lng IS NULL OR lng {_LNG}", name="lng_range"),
        CheckConstraint("(lat IS NULL) = (lng IS NULL)", name="lat_lng_together"),
        CheckConstraint("gps_accuracy_m IS NULL OR gps_accuracy_m >= 0", name="accuracy_positive"),
        CheckConstraint(
            "entry_method <> 'MANUAL' OR manual_reason IS NOT NULL", name="manual_reason"
        ),
    )


class VisitImage(UUIDPrimaryKey, Base):
    """A photo in object storage. Created when an upload completes (``visit_id`` NULL = pending),
    attached when the registration/visit that uses it is submitted (E8/E9)."""

    __tablename__ = "visit_images"

    visit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("visits.id", ondelete="CASCADE"))
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    kind: Mapped[ImageKind] = mapped_column(
        str_enum(ImageKind, "image_kind"),
        nullable=False,
        server_default=ImageKind.VISIT_PHOTO.value,
    )
    brightness: Mapped[float | None] = mapped_column(Float)
    storage_key: Mapped[str] = mapped_column(String(300), nullable=False, unique=True)
    content_type: Mapped[str] = mapped_column(String(50), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    phash: Mapped[int | None] = mapped_column(BigInteger)
    blur_score: Mapped[float | None] = mapped_column(Float)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    exif_taken_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checks: Mapped[dict[str, Any]] = mapped_column(
        nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_visit_images_visit_id", "visit_id"),
        Index("ix_visit_images_sha256", "sha256"),
        Index("ix_visit_images_uploaded_by_id", "uploaded_by_id"),
        CheckConstraint("size_bytes > 0", name="size_positive"),
    )


class Alert(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "alerts"

    type: Mapped[AlertType] = mapped_column(str_enum(AlertType, "alert_type"), nullable=False)
    severity: Mapped[AlertSeverity] = mapped_column(
        str_enum(AlertSeverity, "alert_severity"), nullable=False
    )
    status: Mapped[AlertStatus] = mapped_column(
        str_enum(AlertStatus, "alert_status"), nullable=False, server_default=AlertStatus.OPEN.value
    )
    asset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"))
    visit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("visits.id", ondelete="SET NULL"))
    subject_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(
        nullable=False, server_default=text("'{}'::jsonb")
    )
    dedupe_key: Mapped[str | None] = mapped_column(String(200))
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    resolved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution_note: Mapped[str | None] = mapped_column(String(1000))

    __table_args__ = (
        Index("ix_alerts_status_created", "status", text("created_at DESC")),
        Index("ix_alerts_asset_id", "asset_id"),
        # Only one open alert per dedupe key (e.g. "IMAGE_ISSUE:<asset>"), so repeats don't pile up.
        Index(
            "uq_alerts_open_dedupe",
            "dedupe_key",
            unique=True,
            postgresql_where=text("status IN ('OPEN', 'ACKNOWLEDGED') AND dedupe_key IS NOT NULL"),
        ),
        CheckConstraint(
            "status NOT IN ('RESOLVED', 'DISMISSED') OR resolution_note IS NOT NULL",
            name="resolution_note",
        ),
    )


class Notification(UUIDPrimaryKey, Base):
    """Outbox of alert emails/SMS (E11-11): written in the alert's transaction, sent in the
    background with retries, so a slow mail or SMS service never slows down or breaks a visit."""

    __tablename__ = "notifications"

    alert_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("alerts.id", ondelete="CASCADE"), nullable=False
    )
    channel: Mapped[NotificationChannel] = mapped_column(
        str_enum(NotificationChannel, "notification_channel"), nullable=False
    )
    recipient: Mapped[str] = mapped_column(String(320), nullable=False)  # email or E.164 number
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[NotificationStatus] = mapped_column(
        str_enum(NotificationStatus, "notification_status"),
        nullable=False,
        server_default=NotificationStatus.PENDING.value,
    )
    attempts: Mapped[int] = mapped_column(nullable=False, server_default=text("0"))
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_error: Mapped[str | None] = mapped_column(String(300))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index(
            "ix_notifications_due",
            "next_attempt_at",
            postgresql_where=text("status = 'PENDING'"),
        ),
        Index("ix_notifications_alert_id", "alert_id"),
        CheckConstraint("attempts >= 0", name="attempts_positive"),
    )


class GeocodeCache(Base):
    """Address lookups (E13-2), cached so repeated imports never call the geocoder twice."""

    __tablename__ = "geocode_cache"

    query_key: Mapped[str] = mapped_column(String(64), primary_key=True)  # SHA-256 of the query
    query: Mapped[str] = mapped_column(String(500), nullable=False)
    found: Mapped[bool] = mapped_column(nullable=False)
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    display_name: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AuditLog(Base):
    """Append-only. UPDATE and DELETE are blocked by a database trigger (see migration)."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64))
    before: Mapped[dict[str, Any] | None] = mapped_column()
    after: Mapped[dict[str, Any] | None] = mapped_column()
    ip: Mapped[str | None] = mapped_column(INET)
    request_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_audit_entity", "entity_type", "entity_id", text("created_at DESC")),
        Index("ix_audit_actor_created", "actor_id", text("created_at DESC")),
    )


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(nullable=False)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


__all__ = [
    "Alert",
    "AppSetting",
    "Asset",
    "AuditLog",
    "Hospital",
    "NfcTag",
    "RefreshToken",
    "User",
    "Visit",
    "VisitImage",
]
