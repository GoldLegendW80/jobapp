"""Browser B36 in browserd: the apply agent's tab that crashed or was closed is opened again.

Production audit of 2026-11-30 to 2026-12-10: apply runs ended with "the browser is gone" right
after a click on a job website's one step apply answered a page error. On an apply agent's lease
(`apply_agent`, `apply_review`) a tab that crashed stayed the current page, so every later call
failed on it, and a tab closed by the page or the memory guard was swapped for another without a
word. Now the next call closes the crashed tab (never the browser's last window first), opens a
blank one in the lease's own context and answers `tab_closed` with the reason code knows; the
lease and Chromium stay up, and a navigation goes on. The memory guard closes a website search's
tab before an application's.

The Playwright boundary is test_b29_browserd's fake. Invented hosts only.
"""

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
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
    LIMIT,
    Browser,
    Context,
    Page,
    _offline,  # noqa: F401 - the autouse fixture: no Playwright in the api's environment
    no_sleep,
)

FORM = "https://careers.example-robotics.test/apply/42"


def agent_tab(purpose: str = "apply_agent", pages: int = 1) -> tuple[actions.Tab, Context, Any]:
    """An apply agent's lease on the person's own context, as one browser runs it."""
    request = Request.parse(
        {
            "user_id": "e2e-b36",
            "profile_id": "1b36c0de-0000-4000-8000-00000000b036",
            "uid": 20036,
            "purpose": purpose,
            "hosts": ["careers.example-robotics.test"],
        }
    )
    person = Context(pages=pages)
    browser = chromium.Chromium(request, "b36-lease", None, Config(secret=b"s"))
    browser.browser = Browser([person])
    tab = actions.Tab(
        request=request,
        state=actions.State(),
        browser=browser,
        pacer=pacing.Pacer(no_sleep),
        lease_tag="b36-test",
        person_holds=lambda: False,
    )
    return tab, person, browser


def call(tab: actions.Tab, name: str, args: dict[str, Any]) -> dict[str, Any]:
    """One tool call as routes.call_tool makes it: a Tab of its own on the lease's state."""
    fresh = actions.Tab(
        request=tab.request,
        state=tab.state,
        browser=tab.browser,
        pacer=tab.pacer,
        lease_tag=tab.lease_tag,
        person_holds=tab.person_holds,
    )
    return asyncio.run(actions.run(fresh, name, dict(args)))


def crash(page: Page) -> None:
    for listener in page.listeners["crash"]:
        listener(page)  # Playwright's "crash" event


@pytest.mark.parametrize("purpose", ["apply_agent", "apply_review"])
def test_the_agents_only_tab_crashed_after_a_click_opens_again_and_the_lease_goes_on(
    purpose: str,
) -> None:
    tab, person, browser = agent_tab(purpose)
    assert call(tab, "browser_navigate", {"url": FORM})["ok"]
    crashed = tab.state.page
    crash(crashed)  # the one step apply's page crashed under the click

    told = call(tab, "browser_snapshot", {})
    assert told["ok"] is False
    assert told["error"] == "tab_closed"
    assert told["tab_closed"]["reason"] == "crash"
    assert told["message"].startswith("The tab crashed")
    assert "browser_navigate" in told["message"]
    assert crashed.closed
    [blank] = person.pages
    assert blank.url == actions.ABOUT_BLANK
    assert tab.state.page is blank
    assert blank.listeners["crash"]  # a crash of the new tab is noted too
    assert not browser.browser.gone  # a blank tab opened before the last one closed
    assert person.routes == [("**/*", person.routes[0][1])]  # one guard: images kept

    moved = call(tab, "browser_navigate", {"url": FORM})
    assert moved["ok"] is True
    assert blank.url == FORM
    after = call(tab, "browser_snapshot", {})
    assert after["ok"] is True
    assert "tab_closed" not in after


def test_a_tab_the_page_closed_itself_is_told_and_the_other_tabs_are_listed() -> None:
    tab, person, _ = agent_tab(pages=2)
    first, popup = person.pages
    first.url = "https://careers.example-robotics.test/jobs/42"  # the posting, under its popup
    tab.state.page = popup
    assert call(tab, "browser_navigate", {"url": FORM})["ok"]
    asyncio.run(popup.close())  # the site's window.close() after its one step apply

    told = call(tab, "browser_wait_for", {"time": 0.1})
    assert told["error"] == "tab_closed"
    assert told["tab_closed"]["reason"] == "other"
    assert "browser_tabs" in told["message"]
    listed = call(tab, "browser_tabs", {"action": "list"})
    assert listed["ok"] is True
    assert first in person.pages
    assert len(listed["tabs"]) == 2


def test_the_agents_tab_the_memory_guard_closed_is_told_with_the_working_set() -> None:
    tab, person, browser = agent_tab()
    assert call(tab, "browser_navigate", {"url": FORM})["ok"]
    events: list[dict[str, Any]] = []
    closed = asyncio.run(
        chromium.guard_memory(
            browser.browser, 90, lambda **e: events.append(e), lambda: (1850 << 20, LIMIT)
        )
    )
    assert closed
    told = call(tab, "browser_click", {"ref": "e3"})
    assert told["error"] == "tab_closed"
    assert (told["tab_closed"]["reason"], told["tab_closed"]["used_mib"]) == ("memory", 1850)
    assert told["message"].startswith("The tab was closed because the browser ran short")
    assert told["tab_closed"]["media_blocked"] is False
    assert len(person.routes) == 1  # an application's page loads whole


def test_the_memory_guard_closes_a_search_tab_before_an_applications() -> None:
    """An application's tab (slot 0) and a website search's older tab (slot 1): the search's
    goes, it opens again (B29); the application's stays though it is the newest."""
    search, apply = Context(), Context()
    search_page, apply_page = search.pages[0], apply.pages[0]
    owners = {id(search): ("sweep", 1), id(apply): ("apply_agent", 0)}
    events: list[dict[str, Any]] = []
    closed = asyncio.run(
        chromium.guard_memory(
            SimpleNamespace(contexts=[search, apply]),
            90,
            lambda **e: events.append(e),
            lambda: (1850 << 20, LIMIT),
            owner=lambda context: owners[id(context)],
        )
    )
    assert closed
    assert search_page.closed
    assert not apply_page.closed
    assert events[0]["purpose"] == "sweep"

    alone = Context()
    asyncio.run(
        chromium.guard_memory(
            SimpleNamespace(contexts=[alone]),
            90,
            lambda **e: None,
            lambda: (1850 << 20, LIMIT),
            owner=lambda _: ("apply_agent", 0),
        )
    )
    [kept] = alone.pages  # its only tab: a blank one stays open
    assert kept.url == actions.ABOUT_BLANK


def test_the_memory_guard_skips_a_blank_search_tab_while_another_tab_frees_memory() -> None:
    """B29's reopened blank tab of a search frees nothing: the application's loaded tab goes,
    and among a search's tabs the loaded one goes before a newer blank one."""
    search, apply = Context(), Context()
    blank_search, apply_page = search.pages[0], apply.pages[0]
    apply_page.url = FORM
    owners = {id(search): ("sweep", 1), id(apply): ("apply_agent", 0)}
    events: list[dict[str, Any]] = []
    asyncio.run(
        chromium.guard_memory(
            SimpleNamespace(contexts=[apply, search]),
            90,
            lambda **e: events.append(e),
            lambda: (1850 << 20, LIMIT),
            owner=lambda context: owners[id(context)],
        )
    )
    assert apply_page.closed
    assert not blank_search.closed
    assert events[0]["purpose"] == "apply_agent"

    both = Context(pages=2)
    loaded, newer_blank = both.pages
    loaded.url = "https://jobs.example-robotics.test/search?q=robotics"
    asyncio.run(
        chromium.guard_memory(
            SimpleNamespace(contexts=[both]),
            90,
            lambda **e: None,
            lambda: (1850 << 20, LIMIT),
            owner=lambda _: ("sweep", 1),
        )
    )
    assert loaded.closed
    assert not newer_blank.closed
