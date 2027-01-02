"""What the notification tests share: a browser that subscribes and reads what it is sent, and the
browsers' push services, answered in memory. No request leaves the process; every account is
`e2e-*@example.org`."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.notifications import webpush

FCM = "https://fcm.googleapis.com/fcm/send/"


@dataclass
class Browser:
    """One browser: its address at its push service, its keys, and what it decrypts."""

    name: str
    service: str = FCM
    private: ec.EllipticCurvePrivateKey = field(
        default_factory=lambda: ec.generate_private_key(webpush.CURVE)
    )
    auth: bytes = field(default_factory=lambda: os.urandom(16))

    @property
    def endpoint(self) -> str:
        return f"{self.service}canary-{self.name}"

    @property
    def p256dh(self) -> bytes:
        return webpush.public_bytes(self.private.public_key())

    def body(self) -> dict[str, str]:
        return {
            "endpoint": self.endpoint,
            "p256dh": webpush.b64(self.p256dh),
            "auth": webpush.b64(self.auth),
        }

    def open(self, record: bytes) -> bytes:
        """As the browser does it (RFC 8188 and 8291)."""
        salt, size, length = record[:16], record[16:20], record[20]
        assert int.from_bytes(size, "big") == 4096
        sender, sealed = record[21 : 21 + length], record[21 + length :]
        shared = self.private.exchange(
            ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(webpush.CURVE, sender)
        )
        secret = webpush._derive(shared, self.auth, b"WebPush: info\x00" + self.p256dh + sender, 32)
        key = webpush._derive(secret, salt, b"Content-Encoding: aes128gcm\x00", 16)
        nonce = webpush._derive(secret, salt, b"Content-Encoding: nonce\x00", 12)
        plain = AESGCM(key).decrypt(nonce, sealed, None)
        assert plain[-1:] == b"\x02"
        return plain[:-1]


@dataclass
class PushServices:
    """Every push service: takes messages with 201, or answers an address with `says`."""

    requests: list[httpx.Request] = field(default_factory=list)
    says: dict[str, httpx.Response | Exception] = field(default_factory=dict)

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        await request.aread()
        self.requests.append(request)
        answer = self.says.get(str(request.url), httpx.Response(201))
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer.status_code, headers=answer.headers)

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self))

    def seen_by(self, browser: Browser) -> list[dict[str, str]]:
        return [
            json.loads(browser.open(request.content))
            for request in self.requests
            if str(request.url) == browser.endpoint
        ]
