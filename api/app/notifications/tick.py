"""The worker's tick (every TICK_SECONDS, on the sweeps queue for its free slots): reads what there
is to tell each person with a device (watch.py), puts it in the outbox, and sends the outbox.

Told once: `push_told` and the outbox are written in one transaction, under the lock of the
person's settings row, which a second tick skips. Sent at least once: a message is taken before it
is sent (its next try is set), so a worker that dies in between sends it again, and the device
replaces the first by its tag. One person's error, or one device's, never stops the others.

Logged: counts, ids, and the host of a push service. Never an address of a device, nor what a
message says.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

import httpx
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from app.agents.crypto import Keyring
from app.notifications import keys, service, watch, webpush
from app.notifications.models import PushDevice, PushMessage, PushSettings, PushTold
from app.notifications.webpush import Answer, Outcome, ServerKey

logger = logging.getLogger(__name__)

TICK_SECONDS = 10
TICK_TIMEOUT_S = 50
# What ended while the worker was down is told for this long, then left to the app's pages.
LATE = timedelta(hours=1)
TOLD_KEPT = timedelta(days=30)
# One tick's messages, and the requests at once.
BATCH = 40
AT_ONCE = 10
TRIES_MAX = 6
FIRST_WAIT = timedelta(seconds=60)
LONGEST_WAIT = timedelta(hours=1)


# --- reading ------------------------------------------------------------------------------------


def _tell(db: Session, user_id: uuid.UUID, keys_: list[str], now: datetime) -> set[str]:
    """Marks these as told, and answers the ones that were not."""
    if not keys_:
        return set()
    return set(
        db.scalars(
            insert(PushTold)
            .values([{"user_id": user_id, "key": key, "at": now} for key in sorted(set(keys_))])
            .on_conflict_do_nothing()
            .returning(PushTold.key)
        )
    )


def _forget_waits(db: Session, user_id: uuid.UUID, still: list[str]) -> None:
    """A wait that is over may come again: the same form to approve after a change is told again."""
    db.execute(
        sa.delete(PushTold).where(
            PushTold.user_id == user_id,
            PushTold.key.startswith(watch.WAIT, autoescape=True),
            PushTold.key.not_in(still),
        )
    )


def notices(db: Session, row: PushSettings, now: datetime) -> list[service.Notice]:
    """What to tell this person now, marked as told. The caller holds `row`'s lock and commits."""
    user_id = row.user_id
    waits = watch.waiting(db, user_id)
    _forget_waits(db, user_id, [wait.key for wait in waits])
    new = _tell(db, user_id, [wait.key for wait in waits], now)
    found = watch.together([wait for wait in waits if wait.key in new])
    day = watch.today_key(db, user_id, now)
    if not row.seeded:
        # Turned on just now: what waits already is on the screen the person looks at.
        row.seeded = True
        if day is not None:
            _tell(db, user_id, [day], now)
        return []
    ends = watch.ended(db, user_id, max(row.since, now - LATE), now)
    new = _tell(db, user_id, [end.key for end in ends], now)
    found += [end for end in ends if end.key in new]
    if day is not None and _tell(db, user_id, [day], now):
        follow_up = watch.due(db, user_id, day, now)
        found += [follow_up] if follow_up else []
    off = set(row.kinds_off)
    return [notice for notice in found if notice.kind.key not in off]


def _read_one(db: Session, user_id: uuid.UUID, now: datetime) -> int:
    row = db.scalar(
        sa.select(PushSettings)
        .where(PushSettings.user_id == user_id)
        .with_for_update(skip_locked=True)
    )
    if row is None:
        return 0
    found = notices(db, row, now)
    if found:
        for device in db.scalars(
            service.live_devices(now).where(PushDevice.user_id == user_id)
        ).all():
            for notice in found:
                service.put(db, device.id, notice, now)
    return len(found)


def read(sessions: sessionmaker[Session], now: datetime) -> int:
    """Every person with a device, each in a transaction of their own."""
    with sessions() as db:
        people = db.scalars(
            service.live_devices(now).with_only_columns(PushDevice.user_id).distinct()
        ).all()
    total = 0
    for user_id in people:
        try:
            with sessions() as db, db.begin():
                total += _read_one(db, user_id, now)
        except Exception as error:
            logger.warning(
                "notifications.read_failed",
                extra={"user_id": str(user_id), "error": type(error).__name__},
            )
    return total


def clean(db: Session, now: datetime) -> None:
    """Out of the outbox: what is too old to tell. Out of the memory: what is long past."""
    db.execute(sa.delete(PushMessage).where(PushMessage.expires_at <= now))
    db.execute(
        sa.delete(PushTold).where(
            PushTold.at <= now - TOLD_KEPT, ~PushTold.key.startswith(watch.WAIT, autoescape=True)
        )
    )


# --- sending ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Taken:
    id: uuid.UUID
    device_id: uuid.UUID
    endpoint: str
    p256dh: bytes
    auth: bytes
    message: dict[str, str]
    tag: str
    urgent: bool
    ttl_s: int
    tries: int


def take(db: Session, now: datetime) -> list[_Taken]:
    """The messages to send now, each given its next try before it is sent. The caller commits."""
    live = service.live_devices(now).with_only_columns(PushDevice.id)
    rows = db.execute(
        sa.select(PushMessage, PushDevice)
        .join(PushDevice, PushDevice.id == PushMessage.device_id)
        .where(
            PushMessage.next_at <= now,
            PushMessage.expires_at > now,
            PushMessage.device_id.in_(live),
        )
        .order_by(PushMessage.urgent.desc(), PushMessage.next_at, PushMessage.id)
        .limit(BATCH)
        .with_for_update(of=PushMessage, skip_locked=True)
    ).all()
    taken = []
    for message, device in rows:
        message.tries += 1
        message.next_at = now + min(LONGEST_WAIT, FIRST_WAIT * 2 ** (message.tries - 1))
        taken.append(
            _Taken(
                message.id,
                device.id,
                device.endpoint,
                device.p256dh,
                device.auth,
                {
                    "title": message.title,
                    "body": message.body,
                    "path": message.path,
                    "tag": message.tag,
                },
                message.tag,
                message.urgent,
                int((message.expires_at - now).total_seconds()),
                message.tries,
            )
        )
    return taken


def settle(db: Session, one: _Taken, answer: Answer, now: datetime) -> None:
    """What the push service said of one message. The caller commits."""
    if answer.outcome is Outcome.gone:
        # Only the address that was refused: the browser may have given a new one since.
        db.execute(
            sa.delete(PushDevice).where(
                PushDevice.id == one.device_id, PushDevice.endpoint == one.endpoint
            )
        )
        return
    if answer.outcome is Outcome.later and one.tries < TRIES_MAX:
        if answer.wait_s is not None:
            wait = min(LONGEST_WAIT, timedelta(seconds=max(TICK_SECONDS, answer.wait_s)))
            db.execute(
                sa.update(PushMessage).where(PushMessage.id == one.id).values(next_at=now + wait)
            )
        return
    db.execute(sa.delete(PushMessage).where(PushMessage.id == one.id))
    if answer.outcome is Outcome.sent:
        db.execute(sa.update(PushDevice).where(PushDevice.id == one.device_id).values(sent_at=now))


def _take(
    sessions: sessionmaker[Session], ring: Keyring, now: datetime
) -> tuple[ServerKey, list[_Taken]]:
    """The key that signs and the messages to send. The key comes first: one that cannot be read
    is replaced, and the devices that knew it go with their messages."""
    with sessions() as db, db.begin():
        key = keys.load(db, ring)
        clean(db, now)
        return key, take(db, now)


def _settle(sessions: sessionmaker[Session], one: _Taken, answer: Answer, now: datetime) -> None:
    with sessions() as db, db.begin():
        settle(db, one, answer, now)


async def _send_all(
    sessions: sessionmaker[Session],
    client: httpx.AsyncClient,
    key: ServerKey,
    taken: list[_Taken],
    clock: Callable[[], datetime],
) -> Counter[str]:
    gate = asyncio.Semaphore(AT_ONCE)
    said: Counter[str] = Counter()

    async def one_message(one: _Taken) -> None:
        async with gate:
            try:
                answer = await webpush.send(
                    client,
                    key,
                    one.endpoint,
                    one.p256dh,
                    one.auth,
                    one.message,
                    now=clock(),
                    ttl_s=one.ttl_s,
                    urgent=one.urgent,
                    topic=one.tag,
                )
                await asyncio.to_thread(_settle, sessions, one, answer, clock())
            except Exception as error:
                said["error"] += 1
                logger.warning(
                    "notifications.send_failed",
                    extra={"device_id": str(one.device_id), "error": type(error).__name__},
                )
                return
        said[answer.outcome.value] += 1
        if answer.outcome in (Outcome.refused, Outcome.later):
            logger.warning(
                "notifications.not_taken",
                extra={
                    "device_id": str(one.device_id),
                    "push_service": webpush.host_of(one.endpoint),
                    "status": answer.status,
                },
            )

    await asyncio.gather(*(one_message(one) for one in taken))
    return said


async def run(
    sessions: sessionmaker[Session],
    ring: Keyring | None,
    clock: Callable[[], datetime],
    client: httpx.AsyncClient | None = None,
) -> int:
    """One tick. Returns how many messages were sent."""
    if ring is None:
        return 0
    await asyncio.to_thread(read, sessions, clock())
    key, taken = await asyncio.to_thread(_take, sessions, ring, clock())
    if not taken:
        return 0
    if client is not None:
        said = await _send_all(sessions, client, key, taken, clock)
    else:
        async with httpx.AsyncClient() as own:
            said = await _send_all(sessions, own, key, taken, clock)
    logger.info("notifications.sent", extra={"outcomes": dict(said)})
    return said["sent"]
