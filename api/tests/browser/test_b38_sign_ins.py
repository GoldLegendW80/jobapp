"""Browser B38, sign ins persist: what a joined slot gives back to the profile at its end.

A lease that joins a running Chromium gets a context of its own with a copy of the person's
cookies (`Chromium.home`); at its end (`Chromium.end_slot`) the cookies it set or changed go to
the persisted context, the profile's, and the ones it only kept do not: an old copy never writes
an older session over the one the other slot renewed meanwhile. The jar here replaces a cookie
by (name, domain, path), as Chromium's does. The real Chromium runs in test_b38_container.py.
"""

import asyncio
import logging
import secrets
from typing import Any

import pytest

from tests.browser.test_two_browsers import FakeContext, FakePlaywrightBrowser, chromium_of

DOMAIN = "portal.example.org"


def cookie(name: str, value: str, expires: float = -1) -> dict:
    return {
        "name": name,
        "value": value,
        "domain": DOMAIN,
        "path": "/",
        "expires": expires,
        "httpOnly": True,
        "secure": True,
        "sameSite": "Lax",
    }


class Jar(FakeContext):
    async def add_cookies(self, cookies: list[dict]) -> None:
        for given in cookies:
            key = (given["name"], given["domain"], given["path"])
            self.jar = [k for k in self.jar if (k["name"], k["domain"], k["path"]) != key]
            self.jar.append(dict(given))


class JarBrowser(FakePlaywrightBrowser):
    def __init__(self, cookies: list[dict]) -> None:
        super().__init__()
        self.contexts = [Jar("persisted", cookies)]

    async def new_context(self, **options: Any) -> Jar:
        state = options.get("storage_state") or {}
        context = Jar(f"made{len(self.made)}", state.get("cookies"))
        self.made.append((context, options))
        self.contexts.append(context)
        return context


def value(context: FakeContext, name: str) -> str | None:
    return next((k["value"] for k in context.jar if k["name"] == name), None)


def set_cookie(context: FakeContext, given: dict) -> None:
    """What a site of that context does: the cookie set again, by name."""
    context.jar = [k for k in context.jar if k["name"] != given["name"]] + [given]


def browser_with(*cookies: dict) -> tuple[Any, Jar]:
    browser = chromium_of()
    browser.browser = JarBrowser(list(cookies))
    return browser, browser.browser.contexts[0]


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def test_a_copy_the_joiner_only_kept_never_replaces_a_renewed_session() -> None:
    async def go() -> None:
        browser, persisted = browser_with(cookie("sid", "first"))
        own = await browser.home("second", 1)
        assert value(own, "sid") == "first"
        set_cookie(persisted, cookie("sid", "renewed"))  # the other slot's site renewed it
        await browser.end_slot("second")
        assert own.closed
        assert value(persisted, "sid") == "renewed"

    run(go())


def test_a_session_the_joiner_renewed_goes_back_to_the_profile() -> None:
    async def go() -> None:
        browser, persisted = browser_with(cookie("sid", "first"), cookie("lang", "fr"))
        own = await browser.home("second", 1)
        set_cookie(own, cookie("sid", "rotated"))
        await browser.end_slot("second")
        assert value(persisted, "sid") == "rotated"
        assert value(persisted, "lang") == "fr"

    run(go())


def test_a_new_sign_in_and_a_longer_expiry_of_the_joiner_go_back() -> None:
    async def go() -> None:
        browser, persisted = browser_with(cookie("remember", "kept", expires=1_900_000_000.25))
        own = await browser.home("second", 1)
        set_cookie(own, cookie("remember", "kept", expires=1_950_000_000.5))
        set_cookie(own, cookie("vie_session", "signed-in"))
        await browser.end_slot("second")
        assert value(persisted, "vie_session") == "signed-in"
        assert (
            next(k for k in persisted.jar if k["name"] == "remember")["expires"] == 1_950_000_000.5
        )

    run(go())


def test_a_cookie_both_slots_changed_keeps_the_profile_s() -> None:
    async def go() -> None:
        browser, persisted = browser_with(cookie("sid", "first"))
        own = await browser.home("second", 1)
        set_cookie(own, cookie("sid", "joiner"))
        set_cookie(persisted, cookie("sid", "profile"))
        await browser.end_slot("second")
        assert value(persisted, "sid") == "profile"

    run(go())


def test_a_storage_state_that_fails_still_compares_with_the_cookies_given() -> None:
    async def go() -> None:
        browser, persisted = browser_with(cookie("sid", "first"))
        persisted.state_fails = True
        own = await browser.home("second", 1)
        assert value(own, "sid") == "first"
        set_cookie(persisted, cookie("sid", "renewed"))
        await browser.end_slot("second")
        assert value(persisted, "sid") == "renewed"

    run(go())


def test_the_stop_of_the_last_slot_gives_back_the_same_way() -> None:
    async def go() -> None:
        browser, persisted = browser_with(cookie("sid", "first"))
        own = await browser.home("second", 1)
        await browser.end_slot("first")  # the lease that started Chromium ended first
        set_cookie(own, cookie("token", "set-in-slot-1"))
        await browser.end_slot("second")
        assert value(persisted, "token") == "set-in-slot-1"
        assert value(persisted, "sid") == "first"
        assert browser._copied == {}

    run(go())


def test_no_cookie_value_reaches_a_log_line(caplog: pytest.LogCaptureFixture) -> None:
    planted = secrets.token_hex(12)

    async def go() -> None:
        browser, persisted = browser_with(cookie("sid", planted))
        persisted.state_fails = True  # the warning of a copy that fell back
        own = await browser.home("second", 1)
        set_cookie(own, cookie("sid", f"{planted}-rotated"))

        async def refused(cookies: list[dict]) -> None:
            raise RuntimeError(f"refused {cookies}")

        persisted.add_cookies = refused  # a give back that fails is dropped without a word
        await browser.end_slot("second")
        assert value(persisted, "sid") == planted

    with caplog.at_level(logging.DEBUG, logger="browserd"):
        run(go())
    assert caplog.records
    assert planted not in caplog.text


def test_marks_hold_no_value_and_differ_from_one_chromium_to_the_next() -> None:
    from browserd import chromium

    given = [cookie("sid", "e2e-value-9d2f")]
    first = chromium.cookie_marks(given, secrets.token_bytes(16))
    second = chromium.cookie_marks(given, secrets.token_bytes(16))
    assert list(first) == [("sid", DOMAIN, "/")]
    assert first != second
    assert b"e2e-value-9d2f" not in first[("sid", DOMAIN, "/")]


class Shuffled(JarBrowser):
    """Playwright 1.55's `Browser.contexts` is `list(set)`: the newest context may come first."""

    @property
    def contexts(self) -> list[Jar]:
        return list(reversed(self._all))

    @contexts.setter
    def contexts(self, value: list[Jar]) -> None:
        self._all = value

    async def new_context(self, **options: Any) -> Jar:
        state = options.get("storage_state") or {}
        context = Jar(f"made{len(self.made)}", state.get("cookies"))
        self.made.append((context, options))
        self._all.append(context)
        return context


def test_the_persisted_context_is_the_one_start_found_whatever_the_set_order() -> None:
    async def go() -> None:
        browser = chromium_of()
        browser.browser = Shuffled([cookie("sid", "first")])
        persisted = browser.browser.contexts[0]
        browser._persisted = persisted  # what `start` keeps, when it is the only context
        own = await browser.home("second", 1)
        assert browser.browser.contexts[0] is own
        assert await browser.home("first", 0) is persisted
        assert browser.pages_of("first") == []
        set_cookie(own, cookie("token", "set-in-slot-1"))
        await browser.end_slot("second")
        assert value(persisted, "token") == "set-in-slot-1"

    run(go())
