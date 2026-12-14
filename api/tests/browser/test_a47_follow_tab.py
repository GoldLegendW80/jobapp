"""A47 in browserd: the apply agent's tools follow the tab a page opened during the agent's turn.

Production, 2026-12-14 (issue #1013): a posting's Apply opened the form in a new tab, and the
agent stayed on the posting. Before A47 the click's answer was the posting's tab, `_here` even
brought that tab back to the front, and the next snapshot read the posting again: nothing in an
answer said a tab had opened. Now a tab a page opened on an apply agent's lease (`apply_agent`,
`apply_review`) while the person did not hold its input becomes the tab the tools act on: after
an act the page answered, or before a read (`browser_snapshot`, `browser_wait_for`), never
before an act; the answer says so (`tab_opened`). A tab opened while the person took the input
over is not followed, nor one opened before a take over; the agent's own tab choice drops it.

Only the Playwright and CDP boundary is fake (test_b29_browserd's). Invented hosts only.
"""

import asyncio
import inspect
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
from browserd.config import Config  # noqa: E402
from browserd.leases import Request  # noqa: E402
from browserd.tools import actions, pacing  # noqa: E402

from tests.browser.test_b29_browserd import (  # noqa: E402
    Browser,
    Context,
    Page,
    _offline,  # noqa: F401 - the autouse fixture: no Playwright in the api's environment
    no_sleep,
)

POSTING = "https://jobs.a47-board.test/offres/a47-0042"
FORM = "https://careers.a47-robotics.test/apply?offer=a47-0042"


class Session:
    """A CDP session sends.Watch listens on."""

    def __init__(self) -> None:
        self.detached = False

    def on(self, event: str, listener: Any) -> None:
        return None

    async def send(self, method: str, params: Any = None) -> dict[str, Any]:
        return {}

    async def detach(self) -> None:
        self.detached = True


class Tabbed(Context):
    """The person's context, whose pages can open tabs as Chromium's do: the context's `page`
    listeners run for each (browserd's, sends.Watch's), and a request is seen by its own."""

    def __init__(self) -> None:
        super().__init__(pages=1)
        self.fronts: list[Page] = []

    async def new_cdp_session(self, page: Page) -> Session:
        return Session()

    async def open(self, url: str) -> Page:
        page = Page(self)
        self.pages.append(page)
        front = page.bring_to_front

        async def bring_to_front() -> None:
            await front()
            self.fronts.append(page)

        page.bring_to_front = bring_to_front  # type: ignore[method-assign]
        for listener in list(self.listeners.get("page", [])):
            done = listener(page)
            if inspect.isawaitable(done):
                await done
        page.url = url  # its first event comes at about:blank, as Chromium's
        return page

    def request(self, method: str) -> None:
        for listener in self.listeners.get("request", []):
            listener(type("Request", (), {"method": method, "redirected_from": None})())


class Lease:
    """An apply agent's lease on one browser, each call a Tab of its own as routes makes it; the
    person's take over is the input epoch and `holds`, as live.Live keeps them."""

    def __init__(self, purpose: str = "apply_agent") -> None:
        self.request = Request.parse(
            {
                "user_id": "e2e-a47",
                "profile_id": "1a47c0de-0000-4000-8000-00000000a047",
                "uid": 20047,
                "purpose": purpose,
                "hosts": ["jobs.a47-board.test"],
            }
        )
        self.context = Tabbed()
        self.browser = chromium.Chromium(self.request, "a47-lease", None, Config(secret=b"s"))
        self.browser.browser = Browser([self.context])
        self.state = actions.State()
        self.epoch, self.holds = 0, False
        self.pacer = pacing.Pacer(no_sleep)
        self.acts: dict[str, Any] = {}

    def tab(self, gate: bool = False) -> actions.Tab:
        epoch = self.epoch
        return actions.Tab(
            request=self.request,
            state=self.state,
            browser=self.browser,
            pacer=self.pacer,
            gate=gate,
            lease_tag="a47-test",
            input_allowed=lambda: not self.holds and self.epoch == epoch,
            person_holds=lambda: self.holds,
            epoch=lambda: self.epoch,
            agent_input=lambda: not self.holds,
        )

    def call(self, name: str, args: dict[str, Any] | None = None, gate: bool = False) -> Any:
        tools = {**actions.TOOLS, **self.acts}
        original, actions.TOOLS = actions.TOOLS, tools
        try:
            return asyncio.run(actions.run(self.tab(gate), name, dict(args or {})))
        finally:
            actions.TOOLS = original

    def click_opens(self, url: str | None, *, posts: bool = False) -> None:
        """The page's next click: the page under the click opens `url` in a new tab in the
        click (a link's target=_blank, a window.open: one event to browserd), or posts."""

        async def click(tab: actions.Tab, args: dict[str, Any]) -> dict[str, Any]:
            await tab.page()
            if url is not None:
                await self.context.open(url)
            if posts:
                self.context.request("POST")
            return await tab.settle(await actions._here(tab))

        self.acts["browser_click"] = click

    def opened_later(self, url: str) -> Page:
        """A tab the page opens between two calls (after its server answered)."""
        return asyncio.run(self.context.open(url))


def started(purpose: str = "apply_agent") -> tuple[Lease, Page]:
    lease = Lease(purpose)
    assert lease.call("browser_navigate", {"url": POSTING})["ok"]
    return lease, lease.state.page


@pytest.mark.parametrize("purpose", ["apply_agent", "apply_review"])
def test_a_click_that_opens_a_tab_selects_it_and_says_so(purpose: str) -> None:
    lease, posting = started(purpose)
    lease.click_opens(FORM)

    clicked = lease.call("browser_click", {"ref": "e7"})

    assert clicked["ok"] is True
    assert clicked["tab_opened"] == {"url": FORM, "title": "Robot jobs | Example Robotics"}
    form = lease.state.page
    assert form is not posting
    assert form.url == FORM
    assert lease.context.fronts[-1] is form  # the live view shows the form, not the posting
    shot = lease.call("browser_snapshot")
    assert shot["url"] == FORM
    assert FORM in shot["snapshot"]
    assert "tab_opened" not in shot  # said once
    assert lease.state.opened == []


def test_the_first_tab_is_one_select_away_and_stays_chosen() -> None:
    lease, posting = started()
    lease.click_opens(FORM)
    lease.call("browser_click", {"ref": "e7"})

    listed = lease.call("browser_tabs", {"action": "list"})
    assert [(t["url"], t["current"]) for t in listed["tabs"]] == [(POSTING, False), (FORM, True)]
    back = lease.call("browser_tabs", {"action": "select", "index": 0})
    assert back["ok"] is True
    assert lease.state.page is posting
    assert lease.call("browser_snapshot")["url"] == POSTING


def test_a_tab_opened_after_the_answer_is_followed_at_the_next_read_never_before_an_act() -> None:
    lease, posting = started()
    lease.click_opens(None)
    assert "tab_opened" not in lease.call("browser_click", {"ref": "e7"})
    later = lease.opened_later(FORM)  # the board's widget, once its server answered

    # An act's ref is one of the page the agent read: it goes to that page, then the tab follows.
    acted_on: list[Any] = []

    async def typed(tab: actions.Tab, args: dict[str, Any]) -> dict[str, Any]:
        acted_on.append(await tab.page())
        return {"ok": True}

    lease.acts["browser_type"] = typed
    answer = lease.call("browser_type", {"ref": "e8", "text": "Camille"})
    assert acted_on == [posting]
    assert answer["tab_opened"]["url"] == FORM
    assert lease.state.page is later

    lease.state.page = posting
    lease.opened_later(FORM)
    shot = lease.call("browser_snapshot")  # a read follows first, and reads the new tab
    assert shot["tab_opened"]["url"] == FORM
    assert shot["url"] == FORM


def test_a_wait_follows_the_tab_first() -> None:
    lease, _ = started()
    form = lease.opened_later(FORM)
    waited = lease.call("browser_wait_for", {"time": 0.1})
    assert waited["tab_opened"]["url"] == FORM
    assert lease.state.page is form


def test_a_tab_opened_while_the_person_holds_the_input_is_not_followed() -> None:
    lease, posting = started()
    lease.epoch, lease.holds = 1, True  # Take over
    lease.opened_later(FORM)
    lease.holds = False  # Give back

    shot = lease.call("browser_snapshot")
    assert "tab_opened" not in shot
    assert lease.state.page is posting
    assert lease.state.opened == []


def test_a_tab_opened_before_a_take_over_is_not_followed_after_it() -> None:
    lease, posting = started()
    lease.opened_later(FORM)
    lease.epoch += 1  # the person took over and gave back before the agent's next call
    assert "tab_opened" not in lease.call("browser_snapshot")
    assert lease.state.page is posting


def test_a_tab_the_person_holds_now_is_not_followed() -> None:
    lease, posting = started()
    lease.opened_later(FORM)
    lease.holds = True  # the person took over after it opened; the read waits in routes
    tab = lease.tab()
    assert asyncio.run(actions.follow(tab)) is None
    assert lease.state.page is posting


@pytest.mark.parametrize("own", [True, False])
def test_the_agents_own_tab_choice_drops_a_tab_the_page_opened(own: bool) -> None:
    lease, posting = started()
    lease.opened_later(FORM)
    if own:
        assert lease.call("browser_tabs", {"action": "list"})["ok"]
    else:
        assert lease.call("browser_navigate", {"url": POSTING})["ok"]
    assert "tab_opened" not in lease.call("browser_snapshot")
    assert lease.state.page is posting


def test_a_tab_closed_before_the_next_call_is_not_followed() -> None:
    lease, posting = started()
    popup = lease.opened_later(FORM)
    asyncio.run(popup.close())
    assert "tab_opened" not in lease.call("browser_snapshot")
    assert lease.state.page is posting


def test_a_failed_act_leaves_the_tab_for_the_next_read() -> None:
    lease, posting = started()

    async def broken(tab: actions.Tab, args: dict[str, Any]) -> dict[str, Any]:
        await lease.context.open(FORM)
        return actions.failure("page_error", "The page did not let this action finish.")

    lease.acts["browser_click"] = broken
    assert "tab_opened" not in lease.call("browser_click", {"ref": "e7"})
    assert lease.state.page is posting
    assert lease.call("browser_snapshot")["tab_opened"]["url"] == FORM


def test_the_followed_tab_closed_by_its_page_is_told_as_any_closed_tab() -> None:
    lease, posting = started()
    lease.click_opens(FORM)
    lease.call("browser_click", {"ref": "e7"})
    asyncio.run(lease.state.page.close())  # the employer's window.close() after its send

    told = lease.call("browser_snapshot")
    assert told["error"] == "tab_closed"
    assert "browser_tabs" in told["message"]
    listed = lease.call("browser_tabs", {"action": "list"})
    assert posting in lease.context.pages
    assert POSTING in [t["url"] for t in listed["tabs"]]


def test_a_send_in_the_followed_tab_is_seen() -> None:
    lease, _ = started()
    lease.click_opens(FORM)
    opened = lease.call("browser_click", {"ref": "e7"}, gate=True)  # an Apply <button>
    assert (opened["tab_opened"]["url"], opened["sent"]) == (FORM, False)

    lease.click_opens(None, posts=True)  # the form's Send, in the new tab
    sent = lease.call("browser_click", {"ref": "e9"}, gate=True)
    assert sent["sent"] is True
    assert lease.call("browser_tabs", {"action": "list"})["sent"] is True


def test_a_switch_sends_nothing() -> None:
    lease, _ = started()
    lease.click_opens(FORM)
    assert lease.call("browser_click", {"ref": "e7"}, gate=True)["sent"] is False
    assert lease.call("browser_snapshot")["sent"] is False
    assert lease.call("browser_tabs", {"action": "select", "index": 0})["sent"] is False


@pytest.mark.parametrize("purpose", ["apply_fill", "profile_edit"])
def test_another_lease_keeps_its_tab(purpose: str) -> None:
    lease = Lease(purpose)
    lease.state.page = posting = lease.context.pages[0]
    posting.url = POSTING
    lease.opened_later(POSTING + "?tab=2")
    assert "tab_opened" not in lease.call("browser_snapshot")
    assert lease.state.page is posting
    assert lease.state.opened == []
