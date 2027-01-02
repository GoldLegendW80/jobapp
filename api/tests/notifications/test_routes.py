"""/api/me/notifications on a real Postgres, and the server's key pair."""

from __future__ import annotations

import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker

from app.agents.crypto import Keyring
from app.identity.models import Session as UserSession
from app.notifications import keys, service, webpush
from app.notifications.models import PushDevice, PushKey, PushMessage, PushSettings
from app.notifications.router import NO_DEVICE, NO_KEY, NOT_A_BROWSER, TESTS_MAX
from tests.agents.conftest import ALICE, BOB, new_key
from tests.identity.api_helpers import Api, Clock
from tests.notifications.support import Browser

Factory = sessionmaker[Session]
BASE = "/api/me/notifications"


def devices(factory: Factory) -> list[PushDevice]:
    with factory() as db:
        return list(db.scalars(sa.select(PushDevice).order_by(PushDevice.created_at)).all())


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", BASE),
        ("PUT", f"{BASE}/devices"),
        ("DELETE", f"{BASE}/devices/{uuid.UUID(int=1)}"),
        ("POST", f"{BASE}/devices/{uuid.UUID(int=1)}/test"),
        ("PUT", f"{BASE}/kinds/searches"),
    ],
)
def test_nobody_without_a_session(api: Api, method: str, path: str) -> None:
    assert api.request(method, path, json={}).status_code == 401


def test_a_browser_turns_on_says_so_again_and_turns_off(
    api: Api, factory: Factory, alice: str, run_tick: Any, turn_on: Any
) -> None:
    run_tick()
    browser = Browser("phone")
    device = turn_on(alice, browser)
    assert turn_on(alice, browser) == device
    said = api.get(BASE, token=alice)
    assert said.headers["cache-control"] == "no-store"
    # Whoever holds the address and the keys reaches that browser: no answer carries them.
    assert "canary" not in said.text
    assert browser.body()["auth"] not in said.text
    body = said.json()
    assert len(webpush.unb64(body["public_key"])) == 65
    assert [(one["id"], one["current"]) for one in body["devices"]] == [(device, True)]
    assert [kind["key"] for kind in body["kinds"]] == [kind.key for kind in service.KINDS]
    assert all(kind["on"] for kind in body["kinds"])
    for _ in range(2):
        gone = api.request("DELETE", f"{BASE}/devices/{device}", token=alice)
        assert gone.status_code == 204
    assert api.get(BASE, token=alice).json()["devices"] == []


@pytest.mark.parametrize(
    "change",
    [
        {"endpoint": "https://example.org/push"},
        {"endpoint": "http://127.0.0.1:8000/api"},
        {"p256dh": "AAAA"},
        {"p256dh": "not base64 !"},
        {"auth": "AAAA"},
    ],
)
def test_an_address_that_is_no_browsers_is_refused(
    api: Api, factory: Factory, alice: str, run_tick: Any, change: dict[str, str]
) -> None:
    run_tick()
    said = api.request(
        "PUT", f"{BASE}/devices", token=alice, json={**Browser("phone").body(), **change}
    )
    assert (said.status_code, said.json()["detail"]) == (422, NOT_A_BROWSER)
    assert devices(factory) == []


def test_a_server_without_a_key_says_so(
    app: FastAPI, api: Api, factory: Factory, alice: str, run_tick: Any
) -> None:
    with factory() as db, db.begin():
        db.execute(sa.delete(PushKey))
    for _ in range(2):
        assert api.get(BASE, token=alice).json()["public_key"] is None
        said = api.request("PUT", f"{BASE}/devices", token=alice, json=Browser("phone").body())
        assert (said.status_code, said.json()["detail"]) == (503, NO_KEY)
        # The same with a pair in the database that this server cannot open.
        run_tick()
        app.state.credentials_keyring = None


def test_another_person_cannot_see_test_or_remove_a_device(
    api: Api, factory: Factory, alice: str, bob: str, run_tick: Any, turn_on: Any
) -> None:
    run_tick()
    device = turn_on(alice, Browser("phone"))
    assert api.get(BASE, token=bob).json()["devices"] == []
    said = api.post(f"{BASE}/devices/{device}/test", token=bob)
    assert (said.status_code, said.json()["detail"]) == (404, NO_DEVICE)
    assert api.request("DELETE", f"{BASE}/devices/{device}", token=bob).status_code == 204
    assert [str(one.id) for one in devices(factory)] == [device]


def test_a_browser_that_changes_hands_leaves_the_first_person(
    api: Api, factory: Factory, alice: str, bob: str, run_tick: Any, turn_on: Any, services: Any
) -> None:
    run_tick()
    browser = Browser("shared")
    first = turn_on(alice, browser)
    # A message of the first person is on its way.
    assert api.post(f"{BASE}/devices/{first}/test", token=alice).status_code == 202
    second = turn_on(bob, browser)
    assert second != first
    assert api.get(BASE, token=alice).json()["devices"] == []
    assert run_tick() == 0
    assert services.requests == []


@pytest.mark.usefixtures("alice", "bob")
def test_two_people_who_turn_on_the_same_browser_at_once_are_both_answered(
    factory: Factory, clock: Clock, who: Any, run_tick: Any
) -> None:
    run_tick()
    people = [who(email) for email in (ALICE, BOB)]
    with factory() as db, db.begin():
        sessions = {
            user_id: db.scalars(
                sa.select(UserSession.id).where(UserSession.user_id == user_id)
            ).one()
            for user_id in people
        }
    browser = Browser("shared")
    for _ in range(5):
        gate = threading.Barrier(2)

        def one(user_id: uuid.UUID, gate: threading.Barrier = gate) -> None:
            with factory() as db, db.begin():
                gate.wait(10)
                service.turn_on(
                    db,
                    user_id,
                    sessions[user_id],
                    browser.endpoint,
                    browser.p256dh,
                    browser.auth,
                    clock(),
                )

        with ThreadPoolExecutor(2) as pool:
            for done in [pool.submit(one, user_id) for user_id in people]:
                done.result(20)
        assert len(devices(factory)) == 1
        with factory() as db, db.begin():
            db.execute(sa.delete(PushDevice))


def test_a_test_arrives_on_that_device_only_and_not_without_end(
    api: Api, alice: str, run_tick: Any, turn_on: Any, services: Any
) -> None:
    run_tick()
    phone, laptop = Browser("phone"), Browser("laptop")
    device = turn_on(alice, phone)
    turn_on(api.login_token(ALICE), laptop)
    for _ in range(TESTS_MAX):
        assert api.post(f"{BASE}/devices/{device}/test", token=alice).status_code == 202
        assert run_tick() == 1
    said = api.post(f"{BASE}/devices/{device}/test", token=alice)
    assert said.status_code == 429
    assert int(said.headers["retry-after"]) > 0
    assert {seen["title"] for seen in services.seen_by(phone)} == {"Notifications work"}
    assert services.seen_by(laptop) == []
    sent = {one["id"]: one["sent_at"] for one in api.get(BASE, token=alice).json()["devices"]}
    assert [one for one, at in sent.items() if at is not None] == [device]


def test_the_kinds_are_each_persons_own(api: Api, alice: str, bob: str) -> None:
    for on in (False, False, True, False):
        said = api.request("PUT", f"{BASE}/kinds/searches", token=alice, json={"on": on})
        assert said.status_code == 204
        kinds = {kind["key"]: kind["on"] for kind in api.get(BASE, token=alice).json()["kinds"]}
        assert kinds == {kind.key: on or kind.key != "searches" for kind in service.KINDS}
    assert all(kind["on"] for kind in api.get(BASE, token=bob).json()["kinds"])
    unknown = api.request("PUT", f"{BASE}/kinds/other", token=alice, json={"on": True})
    assert unknown.status_code == 404


def test_a_browser_given_a_new_address_is_one_device_and_hears_what_came_since(
    factory: Factory, alice: str, run_tick: Any, turn_on: Any, who: Any
) -> None:
    run_tick()
    turn_on(alice, Browser("before"))
    run_tick()
    with factory() as db:
        before = db.get_one(PushSettings, who(ALICE)).since
    turn_on(alice, Browser("after"))
    assert [one.endpoint for one in devices(factory)] == [Browser("after").endpoint]
    with factory() as db:
        row = db.get_one(PushSettings, who(ALICE))
        assert (row.since, row.seeded) == (before, True)


@pytest.mark.usefixtures("alice")
def test_one_device_too_many_forgets_the_one_not_seen_for_longest(
    api: Api, factory: Factory, clock: Clock, run_tick: Any, turn_on: Any
) -> None:
    run_tick()
    browsers = [Browser(str(number)) for number in range(service.DEVICES_MAX + 1)]
    for browser in browsers:
        clock.advance(seconds=1)
        turn_on(api.login_token(ALICE), browser)
    left = {one.endpoint for one in devices(factory)}
    assert left == {browser.endpoint for browser in browsers[1:]}


def test_no_address_and_no_key_in_the_logs(
    api: Api,
    alice: str,
    run_tick: Any,
    turn_on: Any,
    services: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    run_tick()
    browser = Browser("phone")
    with caplog.at_level(logging.DEBUG):
        device = turn_on(alice, browser)
        api.post(f"{BASE}/devices/{device}/test", token=alice)
        assert run_tick() == 1
    logged = str([vars(record) for record in caplog.records])
    assert "notifications.sent" in logged
    assert "canary" not in logged
    assert browser.body()["auth"] not in logged


# --- the key pair ---------------------------------------------------------------------------------


def private_of(factory: Factory, ring: Keyring) -> bytes:
    with factory() as db, db.begin():
        return keys.load(db, ring).public


def test_the_pair_is_made_once_and_survives_a_rotation(factory: Factory) -> None:
    old, new = new_key(), new_key()
    with factory() as db, db.begin():
        db.execute(sa.delete(PushKey))
    first = private_of(factory, Keyring.from_text(old))
    assert private_of(factory, Keyring.from_text(old)) == first
    both = Keyring.from_text(new, old)
    with factory() as db, db.begin():
        assert keys.rotate(db, both) == 1
        assert keys.rotate(db, both) == 0
    assert private_of(factory, Keyring.from_text(new)) == first


def test_a_pair_that_cannot_be_read_is_replaced_and_what_waits_goes_with_its_devices(
    app: FastAPI,
    api: Api,
    factory: Factory,
    clock: Clock,
    alice: str,
    run_tick: Any,
    turn_on: Any,
    services: Any,
) -> None:
    run_tick()
    before = api.get(BASE, token=alice).json()["public_key"]
    device = turn_on(alice, Browser("phone"))
    assert api.post(f"{BASE}/devices/{device}/test", token=alice).status_code == 202
    app.state.credentials_keyring = Keyring.from_text(new_key())
    assert run_tick() == 0
    assert services.requests == []
    assert devices(factory) == []
    assert api.get(BASE, token=alice).json()["public_key"] != before
    # The browser turns on again by itself, and receives.
    device = turn_on(alice, Browser("phone"))
    api.post(f"{BASE}/devices/{device}/test", token=alice)
    assert run_tick() == 1


def test_a_long_title_is_cut_to_what_a_phone_shows(
    factory: Factory, clock: Clock, alice: str, run_tick: Any, turn_on: Any
) -> None:
    run_tick()
    device = turn_on(alice, Browser("phone"))
    notice = service.Notice(service.SEARCHES, "search:1", "a " * 200, "b\n" * 900, "/jobs")
    with factory() as db, db.begin():
        service.put(db, uuid.UUID(device), notice, clock())
    with factory() as db:
        kept = db.scalars(sa.select(PushMessage)).one()
    assert len(kept.title) <= 120
    assert len(kept.body) <= 400
    assert "\n" not in kept.body
    assert kept.expires_at - kept.created_at == timedelta(days=1)
