"""Domain enumerations shared by models, schemas and services."""

from enum import StrEnum


class Role(StrEnum):
    SALES = "SALES"
    ENGINEER = "ENGINEER"
    ADMIN = "ADMIN"
    VIEWER = "VIEWER"


class AssetStatus(StrEnum):
    PENDING_VERIFICATION = "PENDING_VERIFICATION"
    VERIFIED = "VERIFIED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    EXCEPTION = "EXCEPTION"
    RETIRED = "RETIRED"


class TagStatus(StrEnum):
    UNASSIGNED = "UNASSIGNED"
    ACTIVE = "ACTIVE"
    REVOKED = "REVOKED"


class VisitType(StrEnum):
    REGISTRATION = "REGISTRATION"
    VERIFICATION = "VERIFICATION"


class EntryMethod(StrEnum):
    NFC = "NFC"
    LABEL_SCAN = "LABEL_SCAN"
    MANUAL = "MANUAL"  # chosen from the nearby list, or registered without a working tag
    TAG_CODE = "TAG_CODE"  # the tag's printed TG code was typed because the phone couldn't read it


class VisitStatus(StrEnum):
    PENDING = "PENDING"
    VERIFIED = "VERIFIED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    EXCEPTION = "EXCEPTION"


class AlertType(StrEnum):
    LOCATION_MISMATCH = "LOCATION_MISMATCH"
    DATA_MISMATCH = "DATA_MISMATCH"
    IMAGE_ISSUE = "IMAGE_ISSUE"
    MULTIPLE_ANOMALIES = "MULTIPLE_ANOMALIES"
    OVERDUE_VISIT = "OVERDUE_VISIT"
    TAG_REPLACEMENT = "TAG_REPLACEMENT"
    CONDITION_REPORTED = "CONDITION_REPORTED"


class AlertSeverity(StrEnum):
    REVIEW = "REVIEW"
    EXCEPTION = "EXCEPTION"


class AlertStatus(StrEnum):
    OPEN = "OPEN"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"
    DISMISSED = "DISMISSED"


class Condition(StrEnum):
    GOOD = "GOOD"
    NEEDS_SERVICE = "NEEDS_SERVICE"
    DAMAGED = "DAMAGED"


class ImageKind(StrEnum):
    VISIT_PHOTO = "VISIT_PHOTO"  # fresh photo of the console on every visit
    LABEL_PHOTO = "LABEL_PHOTO"  # close-up of the rating label (barcode + OCR) at registration


class HospitalStatus(StrEnum):
    ACTIVE = "ACTIVE"  # from the client's master list or approved by an admin
    PENDING_REVIEW = "PENDING_REVIEW"  # added by field staff during registration


class NotificationChannel(StrEnum):
    EMAIL = "EMAIL"
    SMS = "SMS"


class NotificationStatus(StrEnum):
    PENDING = "PENDING"
    SENT = "SENT"
    FAILED = "FAILED"
