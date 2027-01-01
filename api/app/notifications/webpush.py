"""One Web Push message, with no dependency besides `cryptography` and `httpx`: the encryption only
the browser can undo (RFC 8291, aes128gcm of RFC 8188), this server's signature (VAPID, RFC 8292),
and the request to the browser's push service.

The address of a device comes from the browser, so from outside: `endpoint_error` takes only the
push services of the browsers the app runs in, over https on its own port, and no redirect is
followed. So a device can never make this server call another host, its own network least of all.
Only the host of an address is ever logged, never the address.
"""

from __future__ import annotations

import asyncio
import base64
import enum
import hashlib
import json
import logging
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app.notifications.models import AUTH_BYTES, ENDPOINT_MAX, PUBLIC_KEY_BYTES

# httpx writes the whole address of each request at INFO: a device's must never be in a log.
logging.getLogger("httpx").setLevel(logging.WARNING)

# The push services of Chrome (and Opera, Brave, Samsung Internet), Firefox, Safari and Edge.
HOSTS = frozenset({"fcm.googleapis.com"})
HOST_SUFFIXES = (".push.services.mozilla.com", ".push.apple.com", ".notify.windows.com")
_ENDPOINT = re.compile(r"https://([a-z0-9.-]{1,253})/[A-Za-z0-9._~:/?&=%+,;@!$'()*-]+")

TIMEOUT_S = 10.0
TOKEN_LIFE = timedelta(hours=12)
# Who runs the server, for a push service that wants to write to them. An address that names
# nobody: this app's own is private, and a push service needs the form only.
CONTACT = "mailto:push@example.org"
RECORD_SIZE = 4096
# What one record holds besides its text: the delimiter and the tag.
PLAINTEXT_MAX = RECORD_SIZE - 86 - 17
CURVE = ec.SECP256R1()


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    """Base64url, padded or not. Raises ValueError on anything else."""
    if not re.fullmatch(r"[A-Za-z0-9_-]*={0,2}", text):
        raise ValueError("not base64url")
    bare = text.rstrip("=")
    return base64.urlsafe_b64decode(bare + "=" * (-len(bare) % 4))


def host_of(endpoint: str) -> str:
    found = _ENDPOINT.fullmatch(endpoint)
    return found.group(1) if found else ""


def endpoint_error(endpoint: str) -> str | None:
    """Why this address is not a browser's push service, or None."""
    if len(endpoint) > ENDPOINT_MAX:
        return "too long"
    host = host_of(endpoint)
    if host not in HOSTS and not host.endswith(HOST_SUFFIXES):
        return "not the push service of a browser this app knows"
    return None


def public_bytes(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def keys_error(p256dh: bytes, auth: bytes) -> str | None:
    """Why these are not a browser's keys, or None."""
    if len(auth) != AUTH_BYTES or len(p256dh) != PUBLIC_KEY_BYTES:
        return "of the wrong length"
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(CURVE, p256dh)
    except ValueError:
        return "not a point of P-256"
    return None


def _derive(secret: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(secret)


def encrypt(
    plaintext: bytes,
    p256dh: bytes,
    auth: bytes,
    *,
    private: ec.EllipticCurvePrivateKey | None = None,
    salt: bytes | None = None,
) -> bytes:
    """`plaintext` as one record only the browser of these keys reads. `private` and `salt` are
    made for each message; the tests give those of the RFC's example."""
    if len(plaintext) > PLAINTEXT_MAX:
        raise ValueError("the message is too long")
    private = private or ec.generate_private_key(CURVE)
    salt = salt or os.urandom(16)
    ours = public_bytes(private.public_key())
    theirs = ec.EllipticCurvePublicKey.from_encoded_point(CURVE, p256dh)
    shared = private.exchange(ec.ECDH(), theirs)
    secret = _derive(shared, auth, b"WebPush: info\x00" + p256dh + ours, 32)
    key = _derive(secret, salt, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _derive(secret, salt, b"Content-Encoding: nonce\x00", 12)
    body = AESGCM(key).encrypt(nonce, plaintext + b"\x02", None)
    return salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(ours)]) + ours + body


@dataclass(frozen=True)
class ServerKey:
    """This server's key pair."""

    private: ec.EllipticCurvePrivateKey = field(repr=False)

    @property
    def public(self) -> bytes:
        return public_bytes(self.private.public_key())

    def authorization(self, endpoint: str, now: datetime) -> str:
        """The VAPID header for the push service of `endpoint`, for no other."""
        claims = {
            "aud": f"https://{host_of(endpoint)}",
            "exp": int((now + TOKEN_LIFE).timestamp()),
            "sub": CONTACT,
        }
        head, body = (
            b64(json.dumps(part, separators=(",", ":")).encode())
            for part in ({"typ": "JWT", "alg": "ES256"}, claims)
        )
        signed = f"{head}.{body}"
        r, s = decode_dss_signature(self.private.sign(signed.encode(), ec.ECDSA(hashes.SHA256())))
        token = f"{signed}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"
        return f"vapid t={token}, k={b64(self.public)}"


class Outcome(enum.Enum):
    sent = "sent"
    # The browser no longer takes messages at this address: the device is forgotten.
    gone = "gone"
    later = "later"
    refused = "refused"


@dataclass(frozen=True)
class Answer:
    outcome: Outcome
    status: int | None = None
    # How long the push service asks to wait, in seconds.
    wait_s: int | None = None


def _wait(headers: Mapping[str, str]) -> int | None:
    said = headers.get("retry-after", "")
    return int(said) if re.fullmatch(r"[0-9]{1,6}", said) else None


async def send(
    client: httpx.AsyncClient,
    key: ServerKey,
    endpoint: str,
    p256dh: bytes,
    auth: bytes,
    message: Mapping[str, Any],
    *,
    now: datetime,
    ttl_s: int,
    urgent: bool,
    topic: str,
) -> Answer:
    """One message to one device. Never raises for what the network or the service does."""
    if endpoint_error(endpoint) is not None:
        return Answer(Outcome.gone)
    headers = {
        "Authorization": key.authorization(endpoint, now),
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
        "TTL": str(max(0, ttl_s)),
        "Urgency": "high" if urgent else "normal",
        # A message not delivered yet is replaced by the next of its topic.
        "Topic": b64(hashlib.sha256(topic.encode()).digest()[:24]),
    }
    body = encrypt(json.dumps(message, ensure_ascii=False).encode(), p256dh, auth)
    try:
        # Streamed and left unread: only the status matters. The limit is on the whole request:
        # the client's own starts again at each step of it.
        async with (
            asyncio.timeout(TIMEOUT_S),
            client.stream(
                "POST",
                endpoint,
                content=body,
                headers=headers,
                timeout=TIMEOUT_S,
                follow_redirects=False,
            ) as response,
        ):
            status = response.status_code
            wait_s = _wait(response.headers)
    except (httpx.HTTPError, TimeoutError):
        return Answer(Outcome.later)
    if 200 <= status < 300:
        return Answer(Outcome.sent, status)
    if status in (404, 410):
        return Answer(Outcome.gone, status)
    if status == 429 or status >= 500:
        return Answer(Outcome.later, status, wait_s)
    return Answer(Outcome.refused, status)
