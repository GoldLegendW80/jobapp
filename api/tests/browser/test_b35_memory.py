"""B35: the memory guard collects every tab's garbage before it closes one, and says at the sample
after a close whether that close brought the container back under its guard. Fakes for Playwright
and the cgroup; the real Chromium is test_b35_native.py."""

import asyncio
import logging
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[3]
pytestmark = pytest.mark.skipif(
    not (ROOT / "browser/browserd").is_dir(), reason="the repository root is not mounted here"
)
sys.path.insert(0, str(ROOT / "browser"))

from browserd import chromium  # noqa: E402

LIMIT = 2048 << 20
PAST = LIMIT * 95 // 100
UNDER = LIMIT * 80 // 100


class Memory:
    """The container's working set: each tab's collection frees `freed` bytes."""

    def __init__(self, used: int, freed: int = 0) -> None:
        self.used, self.freed, self.reads = used, freed, 0

    def __call__(self) -> tuple[int, int]:
        self.reads += 1
        return self.used, LIMIT


class Session:
    def __init__(self, memory: Memory, fail: bool = False, hang: bool = False) -> None:
        self.memory, self.fail, self.hang = memory, fail, hang
        self.sent: list[str] = []
        self.detached = False

    async def send(self, method: str) -> None:
        self.sent.append(method)
        if self.hang:
            await asyncio.Event().wait()
        if self.fail:
            raise RuntimeError("the renderer did not answer")
        self.memory.used -= self.memory.freed

    async def detach(self) -> None:
        self.detached = True


class Page:
    def __init__(self, context: "Context") -> None:
        self.context = context

    async def close(self) -> None:
        self.context.pages.remove(self)


class Context:
    def __init__(self, memory: Memory, tabs: int = 2, **session: bool) -> None:
        self.pages = [Page(self) for _ in range(tabs)]
        self.sessions: list[Session] = []
        self.memory, self.session = memory, session

    async def new_cdp_session(self, page: Page) -> Session:
        made = Session(self.memory, **self.session)
        self.sessions.append(made)
        return made

    async def new_page(self) -> Page:
        page = Page(self)
        self.pages.append(page)
        return page


def guarded(context: Context, **options) -> tuple[bool, list[dict]]:
    events: list[dict] = []
    closed = asyncio.run(
        chromium.guard_memory(
            SimpleNamespace(contexts=[context]),
            90,
            lambda **e: events.append(e),
            context.memory,
            **options,
        )
    )
    return closed, events


def test_a_collection_that_brings_the_container_under_its_guard_closes_no_tab(caplog) -> None:
    caplog.set_level(logging.WARNING, logger="browserd")
    context = Context(Memory(PAST, freed=(PAST - UNDER) // 2))
    tabs = list(context.pages)
    assert guarded(context) == (False, [])
    assert context.pages == tabs
    assert [s.sent for s in context.sessions] == [["HeapProfiler.collectGarbage"]] * 2
    assert all(s.detached for s in context.sessions)
    assert context.memory.reads == 2
    line = caplog.records[-1].getMessage()
    assert "rule=memory_relieved" in line
    assert f"used_mib={PAST >> 20} after_mib={UNDER >> 20} tabs=2 pct=90" in line


@pytest.mark.parametrize(
    ("memory", "session"),
    [
        (Memory(PAST, freed=1 << 20), {}),  # the garbage was not what holds the memory
        (Memory(PAST, freed=PAST), {"fail": True}),  # no renderer collected
    ],
    ids=["still-past", "no-collection"],
)
def test_the_newest_tab_closes_when_the_collection_leaves_the_container_past(
    memory: Memory, session: dict, caplog
) -> None:
    caplog.set_level(logging.WARNING, logger="browserd")
    context = Context(memory, **session)
    oldest, _ = context.pages
    closed, events = guarded(context)
    assert closed
    assert context.pages == [oldest]
    assert [e["event"] for e in events] == ["tab_closed"]
    assert events[0]["used_mib"] == PAST >> 20  # the deciding read, as before B35
    assert "rule=tab_closed_memory" in caplog.text
    assert "rule=memory_relieved" not in caplog.text
    assert memory.reads == (1 if session.get("fail") else 2)


def test_a_collection_that_does_not_answer_in_time_closes_as_before(monkeypatch) -> None:
    monkeypatch.setattr(chromium, "RELIEF_S", 0)
    context = Context(Memory(PAST, freed=PAST), hang=True)
    closed, events = guarded(context)
    assert closed
    assert len(context.pages) == 1
    assert context.memory.reads == 1
    assert [e["reason"] for e in events] == ["memory"]


def test_under_the_guard_nothing_is_collected() -> None:
    context = Context(Memory(UNDER))
    assert guarded(context) == (False, [])
    assert context.sessions == []


@pytest.mark.parametrize(
    ("used", "rule", "closed"),
    [(UNDER, "memory_freed_by_close", False), (PAST, "memory_held_after_close", True)],
)
def test_the_sample_after_a_close_says_whether_the_close_freed_the_memory(
    used: int, rule: str, closed: bool, caplog
) -> None:
    caplog.set_level(logging.WARNING, logger="browserd")
    context = Context(Memory(used))
    assert guarded(context, closed_before=True)[0] is closed
    said = [r.getMessage() for r in caplog.records if "after a close" in r.getMessage()]
    line = f"memory guard: the sample after a close rule={rule} used_mib={used >> 20} pct=90"
    assert said == [line]
    caplog.clear()
    guarded(Context(Memory(used)))
    assert "the sample after a close" not in caplog.text


def test_the_watcher_tells_the_guard_its_last_close(monkeypatch) -> None:
    """Chromium._watch hands each sample whether the one before closed a tab."""
    calls: list[bool] = []
    results = iter([True, False, True])

    class Cdp:
        async def send(self, method: str) -> dict:
            return {}

    async def guard(*args, closed_before: bool = False, **kwargs) -> bool:
        calls.append(closed_before)
        try:
            return next(results)
        except StopIteration:
            watched.stopping = True
            return False

    async def no_wait(_: float) -> None:
        return None

    monkeypatch.setattr(chromium, "guard_memory", guard)
    monkeypatch.setattr(chromium.asyncio, "sleep", no_wait)
    watched = SimpleNamespace(
        stopping=False,
        cdp=Cdp(),
        browser=None,
        cfg=SimpleNamespace(mem_guard_pct=90),
        _event=None,
        owner=None,
        on_crash=None,
        lease_id="b35",
    )
    asyncio.run(chromium.Chromium._watch(watched))
    assert calls == [False, True, False, True]
