"""Browser B38: the tab browserd opens in the persisted context to write a joined slot's local
storage back (`Chromium._write_storage`) is out of reach of the lease that holds that context.

The scenario of the review of PR 1015: slot 0 is an apply agent's lease, whose tabs live in the
persisted context; while the write tab is open, the agent reads and acts. Its tab stays the one
it acts on, nothing says a tab opened, the tab list shows its own tabs only, no tab of its is
closed past TABS_MAX, no send is seen, and after the write nothing says its tab closed. The A47
fakes (test_a47_follow_tab.py) stand in for Playwright; Chromium's `Target.createTarget` makes the
tab at the address asked and fires the context's `page` listeners, as measured on Chromium 155.
"""

import asyncio
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
pytestmark = pytest.mark.skipif(
    not (ROOT / "browser/browserd").is_dir(), reason="the repository root is not mounted here"
)
sys.path.insert(0, str(ROOT / "browser"))

from browserd import chromium  # noqa: E402
from browserd.tools import actions, discovery  # noqa: E402

from tests.browser.test_a47_follow_tab import FORM, POSTING, Lease, Session  # noqa: E402
from tests.browser.test_b29_browserd import (  # noqa: E402
    Page,
    _offline,  # noqa: F401 - the autouse fixture: no Playwright in the api's environment
)

ORIGIN = "https://portal.b38-example.test"


class WriteTab(Page):
    def __init__(self, context: Any, url: str) -> None:
        super().__init__(context, url)
        self.fronted, self.routed, self.visited = False, False, []
        self.wrote: list[Any] = []
        self.release = asyncio.Event()

    async def route(self, pattern: str, handler: Any) -> None:
        self.routed = True

    async def bring_to_front(self) -> None:
        self.fronted = True

    async def goto(self, url: str, **_: Any) -> Any:
        assert self.routed, "a request could leave the write tab"
        assert self.context.bypassed, "a service worker could answer first"
        self.visited.append(url)
        self.context.visited.set()
        return await super().goto(url)

    async def evaluate(self, script: str, arg: Any = None) -> Any:
        await self.release.wait()  # the write under way while the agent calls
        self.wrote.append(arg)


class BypassSession(Session):
    def __init__(self, context: Any) -> None:
        super().__init__()
        self.context = context

    async def send(self, method: str, params: Any = None) -> dict[str, Any]:
        if method == "Network.setBypassServiceWorker" and params == {"bypass": True}:
            self.context.bypassed = True
        return {}


class Targets:
    """The browser's CDP session: Target.createTarget and Target.closeTarget."""

    def __init__(self, context: Any) -> None:
        self.context, self.made = context, []
        self.visited = context.visited = asyncio.Event()

    async def send(self, method: str, params: Any = None) -> dict[str, Any]:
        if method == "Target.createTarget":
            assert params["background"] is True
            tab = WriteTab(self.context, params["url"])
            self.made.append(tab)
            self.context.pages.append(tab)
            for listener in list(self.context.listeners.get("page", [])):
                listener(tab)
            return {"targetId": f"T{len(self.made)}"}
        if method == "Target.closeTarget":
            await self.made[int(params["targetId"][1:]) - 1].close()
        return {}


def test_the_write_tab_never_reaches_the_agent_lease_that_holds_the_context() -> None:
    lease = Lease("apply_agent")
    lease.context.on("page", lease.browser._on_page)  # as Chromium.start registers it first
    lease.context.bypassed = False
    sessions: list[Any] = []

    async def session(page: Any) -> BypassSession:
        sessions.append(page)
        return BypassSession(lease.context)

    lease.context.new_cdp_session = session  # type: ignore[method-assign]
    lease.browser.cdp = targets = Targets(lease.context)
    assert lease.call("browser_navigate", {"url": POSTING})["ok"]
    posting = lease.state.page
    lease.click_opens(None)
    assert lease.call("browser_click", {"ref": "e7"}, gate=True)["sent"] is False  # watched
    lease.context.pages.extend(Page(lease.context) for _ in range(discovery.TABS_MAX - 2))
    back = {ORIGIN: [("auth", "e2e-b38-token")]}

    async def call(name: str, **args: Any) -> dict[str, Any]:
        tools = {**actions.TOOLS, **lease.acts}
        original, actions.TOOLS = actions.TOOLS, tools
        try:
            return await actions.run(lease.tab(gate=True), name, args)
        finally:
            actions.TOOLS = original

    async def go() -> None:
        write = asyncio.ensure_future(lease.browser._write_storage(lease.context, back))
        await targets.visited.wait()
        [tab] = targets.made
        assert chromium.own_tab(tab)
        read = await call("browser_snapshot")
        assert "tab_opened" not in read, read
        assert read["sent"] is False, read
        acted = await call("browser_click", ref="e7")
        assert "tab_opened" not in acted, acted
        assert acted["sent"] is False, acted
        listed = await call("browser_tabs", action="list")
        assert ORIGIN not in [t["url"] for t in listed["tabs"]]
        assert len(listed["tabs"]) == discovery.TABS_MAX - 1
        assert lease.state.page is posting
        # The page opens a tab meanwhile: its lease's TABS_MAX-th, so it stays.
        form = await lease.context.open(FORM)
        for _ in range(5):
            await asyncio.sleep(0)
        assert not form.closed
        tab.release.set()
        await write
        assert tab.wrote == [[("auth", "e2e-b38-token")]]
        assert tab.closed
        assert not tab.fronted
        assert sessions.count(tab) == 1  # the write's own: no watch attached to it
        after = await call("browser_snapshot")
        assert "error" not in after, after
        assert after["tab_opened"]["url"] == FORM, after

    asyncio.run(go())
    assert lease.context.fronts
    assert all(p is lease.state.page for p in lease.context.fronts)
    assert not any(page.closed for page in lease.context.pages)
