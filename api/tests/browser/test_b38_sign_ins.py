"""Browser B38, sign ins persist: what a joined slot gives back to the profile at its end.

A lease that joins a running Chromium gets a context of its own with a copy of the person's
cookies and local storage (`Chromium.home`); at its end (`Chromium.end_slot`) the cookies and
local storage items it set or changed go to the persisted context, the profile's, and the ones it
only kept do not: an old copy never writes an older session over the one the other slot renewed
meanwhile. The jar here replaces a cookie by (name, domain, path), as Chromium's does, and keeps
local storage per origin, written only by a tab of the context at that origin. The real Chromium
runs in test_b38_container.py.
"""

import asyncio
import copy
import logging
import secrets
from typing import Any

import pytest

from tests.browser.test_two_browsers import (
    FakeContext,
    FakePlaywrightBrowser,
    chromium,
    chromium_of,
)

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


ORIGIN = "https://portal.example.org"


class StoragePage:
    """A tab of a Jar: it writes the local storage of the origin it is at, every request of it
    answered by its own route, as Playwright answers a fulfilled one (no network), and none
    answered by a service worker once its CDP session bypasses them."""

    def __init__(self, context: "Jar", url: str = "about:blank") -> None:
        self.context, self.url, self.at, self.closed = context, url, "", False
        self.routed = self.bypassed = False
        self.visited: list[str] = []

    async def route(self, pattern: str, handler: Any) -> None:
        assert pattern == "**/*"
        self.routed = True

    async def goto(self, address: str) -> None:
        assert self.routed, "a request left before the route answered it"
        assert self.bypassed, "a service worker could answer before the route"
        self.at = self.url = address
        self.visited.append(address)

    async def evaluate(self, script: str, items: list[tuple[str, str]]) -> None:
        assert "localStorage.setItem" in script
        if self.context.refuse:
            raise RuntimeError(f"refused {items}")
        for name, given in items:
            self.context.set_item(self.at, name, given)

    def is_closed(self) -> bool:
        return self.closed

    async def close(self) -> None:
        self.closed = True
        self.context.pages.remove(self)


class StorageSession:
    def __init__(self, page: StoragePage) -> None:
        self.page = page

    async def send(self, method: str, params: Any = None) -> dict:
        if method == "Network.setBypassServiceWorker":
            self.page.bypassed = params == {"bypass": True}
        return {}


class Targets:
    """The browser's CDP session: Target.createTarget makes the tab at the address asked, in the
    background, and fires the context's `page` listeners after it answered, as Chromium 155 does."""

    def __init__(self, context: "Jar") -> None:
        self.context = context
        self.made: dict[str, StoragePage] = {}

    async def send(self, method: str, params: Any = None) -> dict:
        if method == "Target.createTarget":
            assert params["background"] is True
            page = StoragePage(self.context, params["url"])
            target = f"T{len(self.made)}"
            self.made[target] = page
            self.context.pages.append(page)
            self.context.tabs_made = (*self.context.tabs_made, page)
            loop = asyncio.get_running_loop()
            for event, handler in self.context.handlers:
                if event == "page":
                    loop.call_soon(handler, page)
            return {"targetId": target}
        if method == "Target.closeTarget":
            page = self.made[params["targetId"]]
            if not page.closed:
                await page.close()
        return {}


class Jar(FakeContext):
    async def add_cookies(self, cookies: list[dict]) -> None:
        for given in cookies:
            key = (given["name"], given["domain"], given["path"])
            self.jar = [k for k in self.jar if (k["name"], k["domain"], k["path"]) != key]
            self.jar.append(dict(given))

    async def storage_state(self) -> dict:
        return copy.deepcopy(await super().storage_state())

    refuse = False
    tabs_made: tuple[StoragePage, ...] = ()

    async def new_cdp_session(self, page: StoragePage) -> StorageSession:
        return StorageSession(page)

    def set_item(self, origin: str, name: str, given: str) -> None:
        """What a page of that origin does: localStorage.setItem."""
        entry = next((o for o in self.origins if o["origin"] == origin), None)
        if entry is None:
            entry = {"origin": origin, "localStorage": []}
            self.origins.append(entry)
        items = [i for i in entry["localStorage"] if i["name"] != name]
        entry["localStorage"] = [*items, {"name": name, "value": given}]

    def item(self, origin: str, name: str) -> str | None:
        entry = next((o for o in self.origins if o["origin"] == origin), {"localStorage": []})
        return next((i["value"] for i in entry["localStorage"] if i["name"] == name), None)


class JarBrowser(FakePlaywrightBrowser):
    def __init__(self, cookies: list[dict], origins: list[dict] | None = None) -> None:
        super().__init__()
        self.contexts = [Jar("persisted", cookies, copy.deepcopy(origins))]

    async def new_context(self, **options: Any) -> Jar:
        state = copy.deepcopy(options.get("storage_state") or {})
        context = Jar(f"made{len(self.made)}", state.get("cookies"), state.get("origins"))
        self.made.append((context, options))
        self.contexts.append(context)
        return context


def value(context: FakeContext, name: str) -> str | None:
    return next((k["value"] for k in context.jar if k["name"] == name), None)


def set_cookie(context: FakeContext, given: dict) -> None:
    """What a site of that context does: the cookie set again, by name."""
    context.jar = [k for k in context.jar if k["name"] != given["name"]] + [given]


def browser_with(*cookies: dict, stored: dict[str, str] | None = None) -> tuple[Any, Jar]:
    browser = chromium_of()
    items = [{"name": name, "value": given} for name, given in (stored or {}).items()]
    origins = [{"origin": ORIGIN, "localStorage": items}] if items else []
    browser.browser = JarBrowser(list(cookies), origins)
    persisted = browser.browser.contexts[0]
    persisted.pages.append(StoragePage(persisted))  # the first slot's tab
    persisted.on("page", browser._on_page)  # as Chromium.start registers it
    browser.cdp = Targets(persisted)
    return browser, persisted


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


# Local storage: a site that keeps its sign in there (an SPA's token) ----------------------------


def test_a_stored_token_the_joiner_only_kept_never_replaces_a_renewed_one() -> None:
    async def go() -> None:
        browser, persisted = browser_with(stored={"token": "first"})
        own = await browser.home("second", 1)
        assert own.item(ORIGIN, "token") == "first"
        persisted.set_item(ORIGIN, "token", "renewed")  # the other slot's site renewed it
        await browser.end_slot("second")
        assert persisted.item(ORIGIN, "token") == "renewed"
        assert persisted.tabs_made == ()  # nothing to give back, no tab opened

    run(go())


def test_a_new_or_changed_stored_token_of_the_joiner_goes_back_to_the_profile() -> None:
    async def go() -> None:
        browser, persisted = browser_with(stored={"token": "first", "lang": "fr"})
        own = await browser.home("second", 1)
        own.set_item(ORIGIN, "token", "rotated")
        own.set_item("https://vie.example.org", "auth", "signed-in")
        await browser.end_slot("second")
        assert persisted.item(ORIGIN, "token") == "rotated"
        assert persisted.item(ORIGIN, "lang") == "fr"
        assert persisted.item("https://vie.example.org", "auth") == "signed-in"
        [tab] = persisted.tabs_made
        assert sorted(tab.visited) == [ORIGIN, "https://vie.example.org"]
        assert tab.closed
        assert chromium.own_tab(tab)
        assert tab not in persisted.pages
        assert own.closed

    run(go())


def test_a_stored_token_both_slots_changed_keeps_the_profile_s() -> None:
    async def go() -> None:
        browser, persisted = browser_with(stored={"token": "first"})
        own = await browser.home("second", 1)
        own.set_item(ORIGIN, "token", "joiner")
        persisted.set_item(ORIGIN, "token", "profile")
        await browser.end_slot("second")
        assert persisted.item(ORIGIN, "token") == "profile"

    run(go())


def test_a_token_the_profile_removed_meanwhile_is_not_written_back() -> None:
    async def go() -> None:
        browser, persisted = browser_with(stored={"token": "first"})
        own = await browser.home("second", 1)
        own.set_item(ORIGIN, "token", "joiner")
        persisted.origins = []  # a sign out in the other slot
        await browser.end_slot("second")
        assert persisted.item(ORIGIN, "token") is None

    run(go())


def test_a_copy_that_failed_gives_back_only_what_the_profile_lacks() -> None:
    async def go() -> None:
        browser, persisted = browser_with(stored={"token": "first"})
        persisted.state_fails = True
        own = await browser.home("second", 1)
        persisted.state_fails = False
        own.set_item(ORIGIN, "token", "joiner")
        own.set_item("https://vie.example.org", "auth", "signed-in")
        await browser.end_slot("second")
        assert persisted.item(ORIGIN, "token") == "first"
        assert persisted.item("https://vie.example.org", "auth") == "signed-in"

    run(go())


def test_a_profile_with_every_tab_open_gets_it_and_keeps_its_tabs() -> None:
    from browserd import config as c

    async def go() -> None:
        browser, persisted = browser_with(stored={"token": "first"})
        own = await browser.home("second", 1)
        own.set_item(ORIGIN, "token", "joiner")
        persisted.pages.extend(StoragePage(persisted) for _ in range(c.TABS_MAX - 1))
        slot_tabs = list(persisted.pages)
        events: list[dict] = []
        browser.on_event = events.append
        await browser.end_slot("second")
        await asyncio.sleep(0)
        assert persisted.item(ORIGIN, "token") == "joiner"
        assert persisted.pages == slot_tabs  # the write tab took none of their TABS_MAX
        assert not any(tab.closed for tab in slot_tabs)
        assert events == []

    run(go())


def test_no_stored_value_reaches_a_log_line(caplog: pytest.LogCaptureFixture) -> None:
    planted = secrets.token_hex(12)

    async def go() -> None:
        browser, persisted = browser_with(stored={"token": planted})
        own = await browser.home("second", 1)
        own.set_item(ORIGIN, "token", f"{planted}-rotated")

        persisted.refuse = True
        await browser.end_slot("second")
        assert persisted.item(ORIGIN, "token") == planted
        assert len(persisted.pages) == 1  # the tab closed all the same

    with caplog.at_level(logging.DEBUG, logger="browserd"):
        run(go())
    assert "local storage not given back: RuntimeError" in caplog.text
    assert planted not in caplog.text


def test_storage_marks_hold_no_value_and_differ_from_one_chromium_to_the_next() -> None:
    from browserd import chromium

    given = [{"origin": ORIGIN, "localStorage": [{"name": "token", "value": "e2e-value-4b7a"}]}]
    first = chromium.storage_marks(given, secrets.token_bytes(16))
    second = chromium.storage_marks(given, secrets.token_bytes(16))
    assert list(first) == [(ORIGIN, "token")]
    assert first != second
    assert b"e2e-value-4b7a" not in first[(ORIGIN, "token")]
