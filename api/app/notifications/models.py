"""Tables of the notifications module (migration 0059; tasks/ui/todo.md, UI28).

- `push_keys`: this server's one VAPID key pair (RFC 8292), which names it to the browsers' push
  services. Made by the worker (keys.py), its private half encrypted as the model credentials are.
- `push_devices`: the browsers that receive a person's notifications. A device belongs to the
  session it was turned on in and goes with it: a browser signed out receives nothing more.
  `endpoint` lets whoever holds it reach the browser: never logged, never served.
- `push_settings`: one row per person who turned notifications on once: since when, and the kinds
  they turned off. The worker's tick holds its lock while it reads the person's events.
- `push_told`: what a person was told of already, or is not told of (it was there before they
  turned notifications on).
- `push_messages`: what is still to be sent, one row per device, deleted once sent or too old: the
  names of a company and a role are not kept here.
"""

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg
from sqlalchemy.orm import Mapped, mapped_column

from app.models_base import Base

ENDPOINT_MAX = 1024
PUBLIC_KEY_BYTES = 65
AUTH_BYTES = 16
TITLE_MAX = 120
BODY_MAX = 400


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(
        pg.UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=sa.text("gen_random_uuid()"),
    )


def _user(primary_key: bool = False) -> Mapped[uuid.UUID]:
    return mapped_column(
        pg.UUID(as_uuid=True),
        sa.ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=primary_key,
        nullable=False,
    )


def _now() -> Mapped[datetime]:
    return mapped_column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


class PushKey(Base):
    __tablename__ = "push_keys"
    __table_args__ = (
        sa.CheckConstraint("id = 1", name="one_row"),
        sa.CheckConstraint(
            f"octet_length(public_key) = {PUBLIC_KEY_BYTES}", name="public_key_length"
        ),
    )

    id: Mapped[int] = mapped_column(sa.SmallInteger, primary_key=True, autoincrement=False)
    public_key: Mapped[bytes] = mapped_column(pg.BYTEA, nullable=False)
    private_encrypted: Mapped[bytes] = mapped_column(pg.BYTEA, nullable=False)
    key_version: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    created_at: Mapped[datetime] = _now()


class PushDevice(Base):
    __tablename__ = "push_devices"
    __table_args__ = (
        sa.UniqueConstraint("endpoint", name="uq_push_devices_endpoint"),
        sa.CheckConstraint(
            f"char_length(endpoint) BETWEEN 1 AND {ENDPOINT_MAX}", name="endpoint_length"
        ),
        sa.CheckConstraint(f"octet_length(p256dh) = {PUBLIC_KEY_BYTES}", name="p256dh_length"),
        sa.CheckConstraint(f"octet_length(auth) = {AUTH_BYTES}", name="auth_length"),
        sa.Index("ix_push_devices_user_id", "user_id"),
        sa.Index("ix_push_devices_session_id", "session_id"),
    )

    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = _user()
    session_id: Mapped[uuid.UUID] = mapped_column(
        pg.UUID(as_uuid=True), sa.ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False
    )
    endpoint: Mapped[str] = mapped_column(sa.Text, nullable=False)
    p256dh: Mapped[bytes] = mapped_column(pg.BYTEA, nullable=False)
    auth: Mapped[bytes] = mapped_column(pg.BYTEA, nullable=False)
    created_at: Mapped[datetime] = _now()
    seen_at: Mapped[datetime] = _now()
    sent_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class PushSettings(Base):
    __tablename__ = "push_settings"

    user_id: Mapped[uuid.UUID] = _user(primary_key=True)
    # Nothing that ended before is told.
    since: Mapped[datetime] = _now()
    # Whether what already waited for the person at `since` was marked as told.
    seeded: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, default=False, server_default=sa.false()
    )
    kinds_off: Mapped[list[str]] = mapped_column(
        pg.ARRAY(sa.Text), nullable=False, default=list, server_default=sa.text("'{}'")
    )


class PushTold(Base):
    __tablename__ = "push_told"

    user_id: Mapped[uuid.UUID] = _user(primary_key=True)
    key: Mapped[str] = mapped_column(sa.Text, primary_key=True)
    at: Mapped[datetime] = _now()


class PushMessage(Base):
    __tablename__ = "push_messages"
    __table_args__ = (
        sa.CheckConstraint(f"char_length(title) BETWEEN 1 AND {TITLE_MAX}", name="title_length"),
        sa.CheckConstraint(f"char_length(body) <= {BODY_MAX}", name="body_length"),
        sa.CheckConstraint("path LIKE '/%' AND path NOT LIKE '//%'", name="path_in_the_app"),
        sa.Index("ix_push_messages_next_at", "next_at"),
        sa.Index("ix_push_messages_device_id", "device_id"),
    )

    id: Mapped[uuid.UUID] = _id()
    device_id: Mapped[uuid.UUID] = mapped_column(
        pg.UUID(as_uuid=True), sa.ForeignKey("push_devices.id", ondelete="CASCADE"), nullable=False
    )
    # The same one again replaces the first on the device, never adds to it.
    tag: Mapped[str] = mapped_column(sa.Text, nullable=False)
    title: Mapped[str] = mapped_column(sa.Text, nullable=False)
    body: Mapped[str] = mapped_column(sa.Text, nullable=False)
    path: Mapped[str] = mapped_column(sa.Text, nullable=False)
    urgent: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, default=False, server_default=sa.false()
    )
    tries: Mapped[int] = mapped_column(
        sa.SmallInteger, nullable=False, default=0, server_default=sa.text("0")
    )
    created_at: Mapped[datetime] = _now()
    next_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
