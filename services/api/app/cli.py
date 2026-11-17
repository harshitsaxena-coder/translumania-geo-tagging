"""Operational commands.

    python -m app.cli create-admin --email admin@example.com --name "Ops Admin"
    python -m app.cli seed-demo [--email-domain example.com]     # local/staging only
    python -m app.cli create-tags --count 10 --out tags.csv     # code,url for tag writing
    python -m app.cli init-storage                              # create the image bucket
    python -m app.cli cleanup-uploads [--older-than-hours 24]  # delete unattached photos
    python -m app.cli flag-overdue                              # daily: overdue-visit alerts
    python -m app.cli send-notifications                        # send due alert email/SMS once
    python -m app.cli test-notification --email you@x.com       # check SMTP / SMS settings

Passwords are read from an environment variable (GEO_BOOTSTRAP_PASSWORD / GEO_DEMO_PASSWORD) or
prompted for, never passed as a command-line argument (which would leak into shell history
and `ps`).
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import getpass
import os
import sys
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select

from app.core import db
from app.core.config import Environment, get_settings
from app.core.logging import configure_logging, get_logger
from app.core.rules import verification_rules
from app.core.security import hash_password
from app.core.storage import get_storage
from app.models import Hospital, User
from app.models.enums import Role
from app.modules.alerts.generation import flag_overdue
from app.modules.audit import service as audit
from app.modules.notifications.channels import (
    DeliveryError,
    email_configured,
    send_email,
    send_sms,
    sms_configured,
)
from app.modules.notifications.service import dispatch_due
from app.modules.registrations import service as registration_service
from app.modules.retention.service import purge_expired
from app.modules.tags import service as tag_service
from app.modules.tags.schemas import MAX_BATCH
from app.modules.users.schemas import UserCreate

logger = get_logger("cli")


async def _create_admin(email: str, name: str, password: str) -> int:
    try:
        data = UserCreate(email=email, full_name=name, role=Role.ADMIN, password=password)
    except ValidationError as exc:
        print(f"Invalid input: {exc}", file=sys.stderr)
        return 2
    db.init_engine(get_settings())
    try:
        async with db.get_sessionmaker()() as session:
            exists = (
                await session.execute(
                    select(User.id).where(func.lower(User.email) == data.email.lower())
                )
            ).scalar_one_or_none()
            if exists:
                print("A user with this email already exists.", file=sys.stderr)
                return 1
            user = User(
                email=data.email.lower(),
                full_name=data.full_name,
                role=Role.ADMIN,
                password_hash=await hash_password(data.password),
                password_changed_at=datetime.now(UTC),
            )
            session.add(user)
            await session.flush()
            audit.record(
                session,
                action="user.created",
                entity_type="user",
                entity_id=user.id,
                actor_id=None,
                after={"email": user.email, "role": "ADMIN", "via": "cli"},
            )
            await session.commit()
            logger.info("admin created via cli", extra={"user_id": str(user.id)})
            print(f"Admin created: {user.email}")
            return 0
    finally:
        await db.dispose_engine()


# Demo data for local/staging only. Clearly fictitious names in real cities, so map and
# geofence features have realistic coordinates. Extended as later epics add tags and assets.
DEMO_HOSPITALS: tuple[dict[str, Any], ...] = (
    {"name": "Demo City Hospital", "city": "New Delhi", "state": "Delhi", "region": "North",
     "lat": 28.5672, "lng": 77.2100},
    {"name": "Demo Heart Institute", "city": "Mumbai", "state": "Maharashtra", "region": "West",
     "lat": 19.0176, "lng": 72.8562},
    {"name": "Demo General Hospital", "city": "Bengaluru", "state": "Karnataka", "region": "South",
     "lat": 12.9592, "lng": 77.6974},
    {"name": "Demo Medical College", "city": "Kolkata", "state": "West Bengal", "region": "East",
     "lat": 22.5390, "lng": 88.3966},
    {"name": "Demo Cardiac Centre", "city": "Chennai", "state": "Tamil Nadu", "region": "South",
     "lat": 13.0604, "lng": 80.2496},
)  # fmt: skip
DEMO_USERS: tuple[tuple[str, str, Role, str], ...] = (
    ("demo.sales1", "Demo Sales One", Role.SALES, "North"),
    ("demo.sales2", "Demo Sales Two", Role.SALES, "South"),
    ("demo.engineer1", "Demo Engineer One", Role.ENGINEER, "North"),
    ("demo.engineer2", "Demo Engineer Two", Role.ENGINEER, "South"),
    ("demo.viewer", "Demo Client Viewer", Role.VIEWER, "North"),
)


async def _seed_demo(email_domain: str, password: str) -> int:
    settings = get_settings()
    if settings.environment == Environment.PRODUCTION:
        print("Refusing to seed demo data in production.", file=sys.stderr)
        return 2
    try:
        accounts = [
            UserCreate(
                email=f"{local}@{email_domain}",
                full_name=name,
                role=role,
                region=region,
                password=password,
            )
            for local, name, role, region in DEMO_USERS
        ]
    except ValidationError as exc:
        print(f"Invalid input: {exc}", file=sys.stderr)
        return 2

    db.init_engine(settings)
    created_users = created_hospitals = 0
    try:
        async with db.get_sessionmaker()() as session:
            for spec in DEMO_HOSPITALS:
                exists = (
                    await session.execute(
                        select(Hospital.id).where(
                            func.lower(Hospital.name) == spec["name"].lower(),
                            func.lower(Hospital.city) == spec["city"].lower(),
                        )
                    )
                ).scalar_one_or_none()
                if exists:
                    continue
                hospital = Hospital(**spec)
                session.add(hospital)
                await session.flush()
                audit.record(
                    session,
                    action="hospital.created",
                    entity_type="hospital",
                    entity_id=hospital.id,
                    actor_id=None,
                    after={**spec, "via": "cli-seed-demo"},
                )
                created_hospitals += 1

            password_hash = await hash_password(password)
            for data in accounts:
                exists = (
                    await session.execute(
                        select(User.id).where(func.lower(User.email) == data.email.lower())
                    )
                ).scalar_one_or_none()
                if exists:
                    continue
                user = User(
                    email=data.email.lower(),
                    full_name=data.full_name,
                    role=data.role,
                    region=data.region,
                    password_hash=password_hash,
                    password_changed_at=datetime.now(UTC),
                )
                session.add(user)
                await session.flush()
                audit.record(
                    session,
                    action="user.created",
                    entity_type="user",
                    entity_id=user.id,
                    actor_id=None,
                    after={"email": user.email, "role": user.role.value, "via": "cli-seed-demo"},
                )
                created_users += 1
            await session.commit()
    finally:
        await db.dispose_engine()

    logger.info(
        "demo data seeded",
        extra={"hospitals_created": created_hospitals, "users_created": created_users},
    )
    print(
        f"Demo data: {created_hospitals} hospitals and {created_users} users created "
        f"({len(DEMO_HOSPITALS) - created_hospitals} and {len(accounts) - created_users} "
        "already existed)."
    )
    return 0


async def _create_tags(count: int, out: str) -> int:
    if not 1 <= count <= MAX_BATCH:
        print(f"--count must be between 1 and {MAX_BATCH}.", file=sys.stderr)
        return 2
    try:
        # Exclusive create, owner-only: the file holds the secret tag URLs.
        fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print(f"{out} already exists; choose a new file name.", file=sys.stderr)
        return 1

    settings = get_settings()
    db.init_engine(settings)
    try:
        async with db.get_sessionmaker()() as session:
            batch = await tag_service.create_batch(session, settings, count, None, None)
    except BaseException:
        os.close(fd)
        os.unlink(out)
        raise
    finally:
        await db.dispose_engine()

    with os.fdopen(fd, "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["code", "url"])
        writer.writerows((tag.code, tag.url) for tag in batch.tags)

    print(f"Created {batch.count} tags {batch.first_code}..{batch.last_code} -> {out}")
    if batch.test_tags:
        print(
            f"TEST TAGS (environment={settings.environment.value}, {batch.tag_base_url}): "
            "label them TEST and never install them on consoles."
        )
    print("This file is the only copy of the tag URLs. Store it securely; delete it once written.")
    return 0


async def _init_storage() -> int:
    settings = get_settings()
    storage = get_storage(settings)
    # Storage may still be starting (e.g. right after `make storage-up`): retry for ~30 s.
    for attempt in range(30):
        try:
            created = await storage.ensure_bucket()
            break
        except Exception as exc:
            if attempt == 29:
                print(
                    f"Storage not reachable at {settings.s3_endpoint_url}: {exc}", file=sys.stderr
                )
                return 1
            await asyncio.sleep(1)
    print(f"Bucket {settings.s3_bucket}: {'created' if created else 'already exists'}")
    return 0


async def _cleanup_uploads(older_than_hours: int) -> int:
    settings = get_settings()
    db.init_engine(settings)
    try:
        async with db.get_sessionmaker()() as session:
            removed = await registration_service.cleanup_unattached(
                session, get_storage(settings), older_than_hours
            )
    finally:
        await db.dispose_engine()
    print(f"Removed {removed} unattached photo(s) older than {older_than_hours} h")
    return 0


async def _flag_overdue() -> int:
    settings = get_settings()
    db.init_engine(settings)
    try:
        async with db.get_sessionmaker()() as session:
            created = await flag_overdue(session, settings, await verification_rules(session))
    finally:
        await db.dispose_engine()
    print(f"Created {created} overdue-visit alert(s)")
    return 0


async def _purge_expired() -> int:
    settings = get_settings()
    db.init_engine(settings)
    try:
        async with db.get_sessionmaker()() as session:
            counts = await purge_expired(session)
    finally:
        await db.dispose_engine()
    print(f"Deleted {counts['notifications']} old alert message(s) and "
          f"{counts['sessions']} expired session(s)")  # fmt: skip
    return 0


async def _send_notifications() -> int:
    settings = get_settings()
    db.init_engine(settings)
    try:
        async with db.get_sessionmaker()() as session:
            counts = await dispatch_due(session, settings, limit=200)
    finally:
        await db.dispose_engine()
    print(f"Notifications: {counts['sent']} sent, {counts['retry']} to retry, "
          f"{counts['failed']} failed")  # fmt: skip
    return 0


async def _test_notification(email: str | None, phone: str | None) -> int:
    """Send one test message per given channel directly (no database), to check the settings."""
    settings = get_settings()
    status = 0
    if email and not email_configured(settings):
        print("Email: not configured (set GEO_SMTP_HOST and related settings)")
        status, email = 1, None
    if phone and not sms_configured(settings):
        print("SMS: not configured (set GEO_SMS_GATEWAY_URL and related settings)")
        status, phone = 1, None
    if email:
        try:
            await send_email(settings, email, "[Geo Tagging] Test email",
                             "This is a test of Geo Tagging alert emails. No action is needed.\n")  # fmt: skip
            print("Email: sent")
        except DeliveryError as exc:
            print(f"Email: failed ({exc})")
            status = 1
    if phone:
        try:
            await send_sms(settings, phone, "Geo Tagging test SMS. No action is needed.")
            print("SMS: sent")
        except DeliveryError as exc:
            print(f"SMS: failed ({exc})")
            status = 1
    return status


def main() -> int:
    configure_logging(get_settings().log_level)
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-admin", help="Create an administrator account")
    create.add_argument("--email", required=True)
    create.add_argument("--name", required=True)
    seed = sub.add_parser(
        "seed-demo",
        help="Create demo hospitals and one account per field/viewer role (not in production)",
    )
    seed.add_argument("--email-domain", default="example.com")
    sub.add_parser("init-storage", help="Create the image bucket if it doesn't exist")
    cleanup = sub.add_parser(
        "cleanup-uploads", help="Delete photos never attached to a visit (run hourly from cron)"
    )
    cleanup.add_argument("--older-than-hours", type=int, default=24)
    sub.add_parser(
        "flag-overdue",
        help="Raise an alert for consoles with no visit in the overdue period (daily)",
    )
    sub.add_parser(
        "purge-expired",
        help="Delete old alert messages and expired sessions per the retention setting (daily)",
    )
    sub.add_parser("send-notifications", help="Send due alert emails/SMS once (if not in-process)")
    test = sub.add_parser("test-notification", help="Send a test email and/or SMS")
    test.add_argument("--email")
    test.add_argument("--phone", help="E.164, e.g. +919800000000")
    tags = sub.add_parser(
        "create-tags", help="Create unassigned NFC tags and write code,url to a new CSV file"
    )
    tags.add_argument("--count", type=int, required=True)
    tags.add_argument("--out", required=True, help="new CSV file (refuses to overwrite)")
    args = parser.parse_args()

    if args.command == "test-notification" and not args.email and not args.phone:
        parser.error("give --email and/or --phone")
    commands: dict[str, Callable[[], Coroutine[Any, Any, int]]] = {
        "create-admin": lambda: _create_admin(
            args.email, args.name,
            os.environ.get("GEO_BOOTSTRAP_PASSWORD") or getpass.getpass("Password: "),
        ),
        "seed-demo": lambda: _seed_demo(
            args.email_domain,
            os.environ.get("GEO_DEMO_PASSWORD") or getpass.getpass("Demo password: "),
        ),
        "cleanup-uploads": lambda: _cleanup_uploads(max(1, args.older_than_hours)),
        "flag-overdue": _flag_overdue,
        "send-notifications": _send_notifications,
        "purge-expired": _purge_expired,
        "test-notification": lambda: _test_notification(args.email, args.phone),
        "init-storage": _init_storage,
        "create-tags": lambda: _create_tags(args.count, args.out),
    }  # fmt: skip
    return asyncio.run(commands[args.command]())


if __name__ == "__main__":
    raise SystemExit(main())
