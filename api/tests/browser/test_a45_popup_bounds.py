"""A45: with no pop up blocker a page can open windows in a loop. Every window past three is
closed, and what that grows for the life of a lease stays bounded: the lease's events (the
last ones, those its snapshot serves), the log (the first few of a kind, then one line) and the
browser's close tasks (the finished ones dropped). Only the Playwright boundary is fake."""

import asyncio
import importlib
import logging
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
from browserd import config as c  # noqa: E402
from browserd.config import Config  # noqa: E402
from browserd.leases import EVENTS_KEPT, Lease, Request  # noqa: E402

STORM = 500


def _request() -> Request:
    return Request.parse(
        {
            "user_id": "e2e-a45",
            "profile_id": "1a45c0de-0000-4000-8000-00000000a045",
            "uid": 20045,
            "purpose": "apply_agent",
            "hosts": ["pages"],
        }
    )


class Context:
    def __init__(self) -> None:
        self.pages: list[Page] = []


class Page:
    """A window the page opened: the context lists it until it closes, as Playwright's does."""

    def __init__(self, context: Context) -> None:
        self.context = context
        context.pages.append(self)

    async def close(self) -> None:
        self.context.pages.remove(self)


def test_a_storm_of_windows_keeps_the_close_tasks_bounded() -> None:
    async def storm() -> tuple[int, int]:
        browser = chromium.Chromium(_request(), "a45-lease", None, Config(secret=b"s"))
        events: list[dict[str, Any]] = []
        browser.on_event = events.append
        context = Context()
        for _ in range(c.TABS_MAX):
            Page(context)
        most = 0
        for _ in range(STORM):
            browser._on_page(Page(context))
            most = max(most, len(browser._tasks))
            await asyncio.sleep(0)
        return most, len(events)

    most, closed = asyncio.run(storm())
    assert closed == STORM
    assert most <= 2


def test_the_lease_keeps_its_last_events_only() -> None:
    lease = Lease(_request(), max_s=3600, idle_s=600, started=0.0)
    for number in range(STORM):
        lease.events.append({"event": "tab_closed", "reason": "tabs_max", "n": number})
    assert len(lease.events) == EVENTS_KEPT
    served = lease.public(0.0)["events"]
    assert [item["n"] for item in served] == list(range(STORM - EVENTS_KEPT, STORM))


def test_the_log_says_the_first_few_of_a_kind_then_one_line(
    caplog: pytest.LogCaptureFixture,
) -> None:
    main = importlib.import_module("browserd.__main__")
    logged = main.EventLog()
    with caplog.at_level(logging.INFO, logger="browserd"):
        for _ in range(STORM):
            logged({"event": "tab_closed", "reason": "tabs_max"})
        logged({"event": "tab_closed", "reason": "memory", "used_mib": 1850})
    lines = [record.getMessage() for record in caplog.records]
    assert len(lines) == main.EventLog.FIRST + 2
    assert lines[main.EventLog.FIRST] == (
        "lease event tab_closed tabs_max: more of this kind on this browser go unlogged"
    )
    # Another kind (the memory guard's) is still logged after the storm.
    assert "'reason': 'memory'" in lines[-1]
