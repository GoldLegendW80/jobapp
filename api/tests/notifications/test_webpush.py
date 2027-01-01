"""One Web Push message: the RFC's own example, the signature, the addresses that are refused, and
what each answer of a push service means. No network."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from app.notifications import webpush
from app.notifications.webpush import Outcome, unb64
from tests.notifications.support import FCM, Browser, PushServices

NOW = datetime(2027, 1, 2, 9, 0, tzinfo=UTC)


def test_the_example_of_rfc_8291() -> None:
    private = ec.derive_private_key(
        int.from_bytes(unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), webpush.CURVE
    )
    record = webpush.encrypt(
        b"When I grow up, I want to be a watermelon",
        unb64(
            "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
        ),
        unb64("BTBZMqHH6r4Tts7J_aSIgg"),
        private=private,
        salt=unb64("DGv6ra1nlYgDCS1FRnbzlw"),
    )
    assert webpush.b64(record) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWA"
        "mS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxs"
        "j_Qulcy4a-fN"
    )


def test_a_message_is_read_by_its_browser_and_never_made_the_same_way_twice() -> None:
    browser = Browser("a")
    first, second = (webpush.encrypt(b"same", browser.p256dh, browser.auth) for _ in range(2))
    assert browser.open(first) == browser.open(second) == b"same"
    assert first != second
    longest = b"x" * webpush.PLAINTEXT_MAX
    record = webpush.encrypt(longest, browser.p256dh, browser.auth)
    assert len(record) == 4096
    assert browser.open(record) == longest
    with pytest.raises(ValueError, match="too long"):
        webpush.encrypt(longest + b"x", browser.p256dh, browser.auth)


def test_the_signature_names_the_push_service_and_no_one_else() -> None:
    key = webpush.ServerKey(ec.generate_private_key(webpush.CURVE))
    said = key.authorization("https://web.push.apple.com/QOabc", NOW)
    token, public = said.removeprefix("vapid t=").split(", k=")
    head, claims, signature = token.split(".")
    assert json.loads(unb64(head)) == {"typ": "JWT", "alg": "ES256"}
    found = json.loads(unb64(claims))
    assert found["aud"] == "https://web.push.apple.com"
    assert found["sub"] == webpush.CONTACT
    # A push service refuses a token that lasts more than a day.
    assert NOW.timestamp() < found["exp"] <= (NOW + timedelta(days=1)).timestamp()
    raw = unb64(signature)
    assert len(raw) == 64
    ec.EllipticCurvePublicKey.from_encoded_point(webpush.CURVE, unb64(public)).verify(
        encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
        f"{head}.{claims}".encode(),
        ec.ECDSA(hashes.SHA256()),
    )
    assert "private" not in repr(key)


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://fcm.googleapis.com/fcm/send/abc:APA91b-_x",
        "https://fcm.googleapis.com/wp/abc",
        "https://updates.push.services.mozilla.com/wpush/v2/gAAA",
        "https://web.push.apple.com/QOabc",
        "https://wns2-par02p.notify.windows.com/w/?token=BQYA%2b%3d",
    ],
)
def test_the_push_services_of_the_browsers_are_known(endpoint: str) -> None:
    assert webpush.endpoint_error(endpoint) is None


@pytest.mark.parametrize(
    "endpoint",
    [
        "",
        "http://fcm.googleapis.com/fcm/send/a",
        "https://example.org/a",
        "https://127.0.0.1/a",
        "https://[::1]/a",
        "https://redis/a",
        "https://fcm.googleapis.com.example.org/a",
        "https://evilfcm.googleapis.com/a",
        "https://push.apple.com.example.org/a",
        "https://evilpush.apple.com/a",
        "https://fcm.googleapis.com:8443/a",
        "https://fcm.googleapis.com@example.org/a",
        "https://user:pw@fcm.googleapis.com/a",
        "https://example.org\\@fcm.googleapis.com/a",
        "https://example.org\\.push.apple.com/a",
        "https://example.org/.push.apple.com/a",
        "https://example.org#.push.apple.com/a",
        "https://fcm.googleapis.com/a\r\nHost: example.org",
        "https://fcm.googleapis.com/a\n",
        "https://FCM.googleapis.com/a",
        "https://fcm.googleapis.com",
        "https://fcm.googleapis.com/a b",
        "https://fcm.googleapis.com/é",
        "file:///etc/passwd",
        FCM + "a" * 1024,
    ],
)
def test_any_other_address_is_refused(endpoint: str) -> None:
    assert webpush.endpoint_error(endpoint) is not None


def test_keys_that_are_not_a_browsers_are_refused() -> None:
    browser = Browser("a")
    assert webpush.keys_error(browser.p256dh, browser.auth) is None
    assert webpush.keys_error(browser.p256dh, b"short") is not None
    assert webpush.keys_error(browser.p256dh[:-1], browser.auth) is not None
    assert webpush.keys_error(b"\x04" + b"\x01" * 64, browser.auth) is not None
    for bad in ("a b", "a+b/", "é", "a"):
        with pytest.raises(ValueError):  # noqa: PT011, binascii.Error is one
            unb64(bad)


@pytest.mark.parametrize(
    ("answer", "outcome", "wait_s"),
    [
        (httpx.Response(201), Outcome.sent, None),
        (httpx.Response(404), Outcome.gone, None),
        (httpx.Response(410), Outcome.gone, None),
        (httpx.Response(429, headers={"Retry-After": "120"}), Outcome.later, 120),
        (httpx.Response(503, headers={"Retry-After": "Wed, 21 Oct"}), Outcome.later, None),
        (httpx.Response(403), Outcome.refused, None),
        (httpx.Response(302, headers={"Location": "http://redis/"}), Outcome.refused, None),
        (httpx.ConnectError("no network"), Outcome.later, None),
        (httpx.ReadTimeout("slow"), Outcome.later, None),
    ],
)
def test_what_a_push_service_says(
    answer: httpx.Response | Exception,
    outcome: Outcome,
    wait_s: int | None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    browser, services = Browser("a"), PushServices()
    services.says[browser.endpoint] = answer
    key = webpush.ServerKey(ec.generate_private_key(webpush.CURVE))

    async def one() -> webpush.Answer:
        async with services.client() as client:
            return await webpush.send(
                client,
                key,
                browser.endpoint,
                browser.p256dh,
                browser.auth,
                {"title": "Hé"},
                now=NOW,
                ttl_s=60,
                urgent=True,
                topic="wait:1",
            )

    with caplog.at_level(logging.INFO):
        said = asyncio.run(one())
    assert (said.outcome, said.wait_s) == (outcome, wait_s)
    # One request, so no redirect was followed; the address is in no log line.
    (request,) = services.requests
    assert request.headers["ttl"] == "60"
    assert request.headers["urgency"] == "high"
    assert len(request.headers["topic"]) == 32
    assert request.headers["content-encoding"] == "aes128gcm"
    assert services.seen_by(browser) == [{"title": "Hé"}]
    assert "canary" not in caplog.text


def test_a_push_service_that_never_answers_is_left_after_the_limit_of_the_whole_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(webpush, "TIMEOUT_S", 0.05)
    browser = Browser("a")

    async def silent(request: httpx.Request) -> httpx.Response:
        # A transport in memory knows none of the client's own limits.
        await asyncio.sleep(30)
        return httpx.Response(201)

    async def one() -> webpush.Answer:
        async with httpx.AsyncClient(transport=httpx.MockTransport(silent)) as client:
            return await webpush.send(
                client,
                webpush.ServerKey(ec.generate_private_key(webpush.CURVE)),
                browser.endpoint,
                browser.p256dh,
                browser.auth,
                {"title": "a"},
                now=NOW,
                ttl_s=60,
                urgent=False,
                topic="a",
            )

    assert asyncio.run(asyncio.wait_for(one(), 5)).outcome is Outcome.later
