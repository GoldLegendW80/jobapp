"""The person's notifications: the kinds, the devices they are sent to, and the outbox. The caller
commits. Lock order: the person's `push_settings` row first, then their devices."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.identity.models import Session as UserSession
from app.identity.models import User
from app.notifications.models import (
    BODY_MAX,
    TITLE_MAX,
    PushDevice,
    PushMessage,
    PushSettings,
    PushTold,
)

# Devices of one person; one more forgets the one not seen for longest.
DEVICES_MAX = 10
DAY = timedelta(days=1)


@dataclass(frozen=True)
class Kind:
    key: str
    title: str
    sentence: str
    # How long the message is worth delivering to a phone that is off.
    worth: timedelta = DAY
    urgent: bool = False


NEEDS_YOU = Kind(
    "needs_you",
    "An application needs you",
    "A form to approve, a question, a sign in or a code. The assistant waits a few minutes only.",
    worth=timedelta(hours=1),
    urgent=True,
)
APPLICATIONS = Kind("applications", "An application ended", "It was sent, or it could not be.")
SEARCHES = Kind(
    "searches",
    "A job search ended",
    "With its count of new postings. A scheduled search that adds none stays silent.",
)
DOCUMENTS = Kind(
    "documents",
    "Something you asked for is ready",
    "A CV, a letter, an interview preparation, your documents read for your profile.",
)
FOLLOW_UPS = Kind(
    "follow_ups", "A follow up is due", "Once a day at most, in the morning, when one is due."
)
# In the order the settings show them.
KINDS = (NEEDS_YOU, APPLICATIONS, SEARCHES, DOCUMENTS, FOLLOW_UPS)
BY_KEY = {kind.key: kind for kind in KINDS}


@dataclass(frozen=True)
class Notice:
    """One thing to tell. `key` names the event: a person is told of it once."""

    kind: Kind
    key: str
    title: str
    body: str
    path: str


def _cut(text: str, most: int) -> str:
    said = " ".join(text.split())
    return said if len(said) <= most else said[: most - 1].rstrip() + "\u2026"


def live_devices(now: datetime) -> sa.Select[tuple[PushDevice]]:
    """The devices whose session is still good, of active accounts."""
    return (
        sa.select(PushDevice)
        .join(UserSession, UserSession.id == PushDevice.session_id)
        .join(User, User.id == PushDevice.user_id)
        .where(UserSession.expires_at > now, User.is_active)
    )


def devices(db: Session, user_id: uuid.UUID, now: datetime) -> Sequence[sa.Row[tuple[object, ...]]]:
    """The person's devices, newest first, each with what its browser says it is."""
    return db.execute(
        live_devices(now)
        .add_columns(UserSession.user_agent)
        .where(PushDevice.user_id == user_id)
        .order_by(PushDevice.created_at.desc(), PushDevice.id)
    ).all()


def settings_row(db: Session, user_id: uuid.UUID, now: datetime) -> PushSettings:
    """The person's row, made when there is none, locked until the transaction ends."""
    db.execute(insert(PushSettings).values(user_id=user_id, since=now).on_conflict_do_nothing())
    return db.scalars(
        sa.select(PushSettings).where(PushSettings.user_id == user_id).with_for_update()
    ).one()


def kinds_off(db: Session, user_id: uuid.UUID) -> set[str]:
    return set(
        db.scalar(sa.select(PushSettings.kinds_off).where(PushSettings.user_id == user_id)) or ()
    )


def set_kind(db: Session, user_id: uuid.UUID, kind: Kind, on: bool, now: datetime) -> None:
    row = settings_row(db, user_id, now)
    off = {key for key in row.kinds_off if key in BY_KEY} - {kind.key}
    row.kinds_off = sorted(off if on else off | {kind.key})


def turn_on(
    db: Session,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    endpoint: str,
    p256dh: bytes,
    auth: bytes,
    now: datetime,
) -> PushDevice:
    """This browser receives the person's notifications, for as long as this session lasts. Also
    how a browser that receives them already says so again: its session or its keys may be new.
    When nothing received them until now (this browser's own session may have expired), the person
    starts afresh: what ended or waited before is not told."""
    row = settings_row(db, user_id, now)
    # Two people of one browser at the same moment: one after the other.
    db.execute(sa.select(sa.func.pg_advisory_xact_lock(sa.func.hashtextextended(endpoint, 0))))
    live = db.scalars(live_devices(now).where(PushDevice.user_id == user_id)).all()
    others = [other for other in live if other.endpoint != endpoint]
    device = db.scalar(
        sa.select(PushDevice).where(PushDevice.endpoint == endpoint).with_for_update()
    )
    if device is not None and device.user_id != user_id:
        # The same browser, another person: what was on its way to the first goes with the row.
        db.delete(device)
        db.flush()
        device = None
    if not live:
        row.since, row.seeded = now, False
        db.execute(sa.delete(PushTold).where(PushTold.user_id == user_id))
    if device is None:
        device = PushDevice(user_id=user_id, endpoint=endpoint, created_at=now)
        db.add(device)
    device.session_id, device.p256dh, device.auth = session_id, p256dh, auth
    device.seen_at = now
    # A session is one browser: an address it had before is replaced, not one more device.
    kept = [other for other in others if other.session_id != session_id]
    extra = max(0, len(kept) + 1 - DEVICES_MAX)
    for old in [other for other in others if other.session_id == session_id] + sorted(
        kept, key=lambda one: one.seen_at
    )[:extra]:
        db.delete(old)
    db.flush()
    return device


def turn_off(db: Session, user_id: uuid.UUID, device_id: uuid.UUID) -> None:
    db.execute(
        sa.delete(PushDevice).where(PushDevice.id == device_id, PushDevice.user_id == user_id)
    )


def put(db: Session, device_id: uuid.UUID, notice: Notice, now: datetime) -> None:
    """In the outbox, for one device."""
    db.add(
        PushMessage(
            device_id=device_id,
            tag=notice.key,
            title=_cut(notice.title, TITLE_MAX),
            body=_cut(notice.body, BODY_MAX),
            path=notice.path,
            urgent=notice.kind.urgent,
            created_at=now,
            next_at=now,
            expires_at=now + notice.kind.worth,
        )
    )


def test_notice(now: datetime) -> Notice:
    return Notice(
        NEEDS_YOU,
        f"test:{now.timestamp()}",
        "Notifications work",
        "This is the test you asked for. A tap opens jobapp.",
        "/settings/account#notifications",
    )
