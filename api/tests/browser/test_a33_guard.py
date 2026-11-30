"""A33: browserd's navigation guard reads a new tab's first request as a navigation of a tab's
main frame, and never raises. That request comes before its frame exists and Playwright raises on
`request.frame` (measured on real Chromium, test_a33_native.py); the guard raised with it, the
request never went on, and Playwright threw the kept error at its next call, the click's or the
next tool's (the apply agent's two freehire applications of 2026-11-30). Also the agent's failed
navigations, logged with Chromium's net error and the host only.

Only the Playwright boundary is fake; every privacy marker is a planted random token.
"""

import asyncio
import logging
import sys
import types
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "browser"))

from browserd import pages
from browserd.tools import actions

TOKEN = "q" + uuid.uuid4().hex[:12]
# Parameters, so fixed: xdist's workers must collect the same ids.
EMPLOYER = "https://careers.example-turbines.test/jobs/42/apply?utm_source=jobboard.example"
GO = "https://jobboard.example.test/api/v1/go/a33-robot-arm-engineer?src=web"


class NoFrameError(Exception):
    pass


class Request:
    """A request as Playwright gives it: `frame` raises for a new tab's first navigation."""

    def __init__(
        self,
        url: str,
        *,
        navigation: bool = True,
        frame: Any = "missing",
        redirected: bool = False,
    ) -> None:
        self.url = url
        self.navigation = navigation
        self._frame = frame
        self.redirected_from = object() if redirected else None

    def is_navigation_request(self) -> bool:
        return self.navigation

    @property
    def frame(self) -> Any:
        if self._frame == "missing":
            raise NoFrameError("Frame for this navigation request is not available")
        return self._frame


MAIN = SimpleNamespace(parent_frame=None)
CHILD = SimpleNamespace(parent_frame=MAIN)


class Route:
    def __init__(self) -> None:
        self.done: list[str] = []

    async def abort(self, code: str) -> None:
        self.done.append(f"abort:{code}")

    async def fallback(self) -> None:
        self.done.append("fallback")


def tab(purpose: str, hosts: tuple[str, ...] = ()) -> actions.Tab:
    return actions.Tab(
        request=SimpleNamespace(hosts=hosts, submit_selectors=(), purpose=purpose),
        state=actions.State(),
        browser=None,
        pacer=SimpleNamespace(),
        lease_tag="e2e-a33",
    )


def guarded(found: actions.Tab, request: Any) -> list[str]:
    route = Route()
    asyncio.run(found._guard(route, request))
    return route.done


@pytest.mark.parametrize(
    ("frame", "navigation", "main"),
    [
        ("missing", True, True),  # a new tab's first request
        (MAIN, True, True),
        (CHILD, True, False),
        ("missing", False, False),
        (MAIN, False, False),
    ],
)
def test_a_new_tabs_first_request_is_a_main_frame_navigation(frame, navigation, main) -> None:
    assert actions.main_navigation(Request(GO, navigation=navigation, frame=frame)) is main


@pytest.mark.parametrize("purpose", ["apply_agent", "apply_review"])
@pytest.mark.parametrize("url", [GO, EMPLOYER, "http://10.0.0.1:8080/", "http://api:8000/api/"])
def test_the_agents_new_tab_to_any_http_address_goes_on(purpose: str, url: str) -> None:
    # A private address or the app's own service goes on here: the egress proxy refuses it
    # (test_a33_native.py, test_what_the_guard_refuses_stays_refused).
    found = tab(purpose)
    assert guarded(found, Request(url)) == ["fallback"]
    assert found.state.blocked == []


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "chrome://settings",
        "data:text/html,<p>x</p>",
        "javascript:alert(1)",
        "view-source:https://jobboard.example.test/",
        "https://e2e-user:e2e-password@jobboard.example.test/",
        "https://jobboard.example.test\\@evil.example.test/",
        "",
    ],
)
@pytest.mark.parametrize("frame", ["missing", MAIN])
def test_the_agents_tab_to_another_scheme_or_a_bad_address_is_refused(url: str, frame) -> None:
    found = tab("apply_agent")
    assert guarded(found, Request(url, frame=frame)) == ["abort:blockedbyclient"]
    assert found.state.blocked == [url[:200]]


@pytest.mark.parametrize(
    ("url", "done"),
    [
        ("http://pages:8080/a33/posting.html", ["fallback"]),
        ("http://elsewhere:8080/count/a33-tab", ["abort:blockedbyclient"]),
        (EMPLOYER, ["abort:blockedbyclient"]),
        ("file:///etc/passwd", ["abort:blockedbyclient"]),
    ],
)
def test_a_list_leases_new_tab_is_held_to_its_list(url: str, done: list[str]) -> None:
    found = tab("apply_fill", ("pages",))
    assert guarded(found, Request(url)) == done
    assert found.state.blocked == ([] if done == ["fallback"] else [url])


def test_a_frame_or_a_subresource_off_the_list_is_left_to_the_page() -> None:
    found = tab("apply_fill", ("pages",))
    assert guarded(found, Request(EMPLOYER, frame=CHILD)) == ["fallback"]
    assert guarded(found, Request(EMPLOYER, navigation=False)) == ["fallback"]
    assert found.state.blocked == []


def test_a_request_the_guard_cannot_read_is_refused_and_nothing_raises() -> None:
    class Unread:
        @property
        def url(self) -> str:
            raise NoFrameError("unread")

        def is_navigation_request(self) -> bool:
            raise NoFrameError("unread")

    found = tab("apply_agent")
    assert guarded(found, Unread()) == ["abort:blockedbyclient"]
    assert found.state.blocked == ["unreadable"]


def test_a_new_tabs_redirect_off_the_list_is_seen_with_no_frame() -> None:
    found = tab("apply_fill", ("pages",))
    found._hop(Request("http://pages:8080/a33/form.html", redirected=True))
    assert found.state.blocked == []
    found._hop(Request(EMPLOYER, redirected=True))
    assert found.state.blocked == [EMPLOYER]
    assert found.state.stopped_kind == "redirect"


def test_the_agents_new_tab_follows_a_redirect_to_the_employer() -> None:
    found = tab("apply_agent")
    found._hop(Request(EMPLOYER, redirected=True))
    found._hop(Request(EMPLOYER, redirected=True, frame=MAIN))
    assert found.state.blocked == []


class Page:
    url = GO

    def is_closed(self) -> bool:
        return False


def test_the_agents_failed_navigation_logs_why_and_its_host_only(monkeypatch, caplog) -> None:
    found = tab("apply_agent")
    found.pacer = SimpleNamespace(dwell=nothing, read=nothing)
    failed = {
        "ok": False,
        "error": "navigation_failed",
        "detail": f"net::ERR_TUNNEL_CONNECTION_FAILED at {GO}{TOKEN} {TOKEN}",
    }

    async def front(**_: Any) -> Page:
        return Page()

    async def settle(result: dict) -> dict:
        return result

    async def navigate(*_: Any, **__: Any) -> dict:
        return failed

    found.page, found.settle = front, settle
    monkeypatch.setattr(pages, "navigate", navigate)
    with caplog.at_level(logging.WARNING, logger="browserd"):
        assert asyncio.run(actions.navigate(found, {"url": GO})) == failed
    said = [r.getMessage() for r in caplog.records if r.name == "browserd"]
    assert said == [
        "lease e2e-a33: browser_navigate failed: navigation_failed "
        "net=net::ERR_TUNNEL_CONNECTION_FAILED host=jobboard.example.test"
    ]


async def nothing(*_: Any, **__: Any) -> None:
    return None


def test_an_error_thrown_around_the_agents_navigation_is_logged(monkeypatch, caplog) -> None:
    error = type("Error", (Exception,), {})
    playwright = types.ModuleType("playwright")
    playwright.async_api = types.ModuleType("playwright.async_api")
    playwright.async_api.Error = error
    monkeypatch.setitem(sys.modules, "playwright", playwright)
    monkeypatch.setitem(sys.modules, "playwright.async_api", playwright.async_api)

    async def thrown(*_: Any) -> dict:
        raise error(f"net::ERR_ABORTED at {GO}{TOKEN} {TOKEN}")

    monkeypatch.setitem(actions.TOOLS, "browser_navigate", thrown)
    with caplog.at_level(logging.WARNING, logger="browserd"):
        answer = asyncio.run(actions._run(tab("apply_agent"), "browser_navigate", {}, None, None))
    assert answer["error"] == "navigation_failed"
    said = [r.getMessage() for r in caplog.records if r.name == "browserd"]
    assert said == ["lease e2e-a33: browser_navigate failed: Error net=net::ERR_ABORTED"]
    assert TOKEN not in caplog.text
