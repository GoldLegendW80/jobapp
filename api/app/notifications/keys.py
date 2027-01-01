"""This server's VAPID key pair: made once by the worker, kept in the database with its private
half encrypted by the keyring of the model credentials (app/agents/crypto.py), so the server needs
no new setting. Without CREDENTIALS_KEY there is no key, and notifications are not offered.

A pair whose private half can no longer be read (CREDENTIALS_KEY replaced without a rotation) is
replaced, and every device is forgotten with it: a browser takes messages from the pair it was
turned on with only. The app turns them on again by itself on the browser's next visit.
"""

from __future__ import annotations

import logging
import uuid

import sqlalchemy as sa
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.agents.crypto import DecryptError, Keyring
from app.notifications.models import PushDevice, PushKey
from app.notifications.webpush import CURVE, ServerKey

logger = logging.getLogger(__name__)

# What the ciphertext is bound to: no person, and this one use.
_OWNER = uuid.UUID(int=0)
_KIND = "push_key/v1"


def public_key(db: Session) -> bytes | None:
    return db.scalar(sa.select(PushKey.public_key))


def _seal(ring: Keyring, private: ec.EllipticCurvePrivateKey) -> tuple[bytes, int]:
    raw = private.private_numbers().private_value.to_bytes(32, "big")
    sealed = ring.encrypt_bytes(raw, _OWNER, _KIND)
    return sealed.ciphertext, sealed.key_version


def load(db: Session, ring: Keyring) -> ServerKey:
    """The pair, made when there is none. The caller commits."""
    row = db.scalar(sa.select(PushKey).with_for_update())
    if row is None:
        private = ec.generate_private_key(CURVE)
        ciphertext, version = _seal(ring, private)
        db.execute(
            insert(PushKey)
            .values(
                id=1,
                public_key=ServerKey(private).public,
                private_encrypted=ciphertext,
                key_version=version,
            )
            .on_conflict_do_nothing()
        )
        row = db.scalars(sa.select(PushKey).with_for_update()).one()
    try:
        opened = ring.decrypt_bytes(row.private_encrypted, row.key_version, _OWNER, _KIND)
    except DecryptError:
        logger.warning("push key unreadable, replaced: every device turns on again")
        private = ec.generate_private_key(CURVE)
        row.private_encrypted, row.key_version = _seal(ring, private)
        row.public_key = ServerKey(private).public
        db.execute(sa.delete(PushDevice))
        db.flush()
        return ServerKey(private)
    private = ec.derive_private_key(int.from_bytes(opened.plaintext, "big"), CURVE)
    if opened.stale:
        row.private_encrypted, row.key_version = _seal(ring, private)
        db.flush()
    return ServerKey(private)


def rotate(db: Session, ring: Keyring) -> int:
    """`python -m app.agents.cli rotate`: 1 when the pair was sealed again with the current key.
    Raises DecryptError when this server holds no key that reads it."""
    row = db.scalar(sa.select(PushKey).with_for_update())
    if row is None:
        return 0
    opened = ring.decrypt_bytes(row.private_encrypted, row.key_version, _OWNER, _KIND)
    if not opened.stale:
        return 0
    sealed = ring.encrypt_bytes(opened.plaintext, _OWNER, _KIND)
    row.private_encrypted, row.key_version = sealed.ciphertext, sealed.key_version
    return 1
