"""Browser B36 in the apply agent's session: a tab browserd closed (`tab_closed`) takes its page
with it. The agent reads browserd's sentence, apply_ready refuses every ref of the page that is
gone until a new snapshot is read, and Review first's list holds only what was filled on the
page opened again, never a value of the crashed form.

The fake site and agent are test_a20_review_first's, on a real Postgres. Invented hosts only.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.apply import applier, confirm
from app.apply.models import State
from tests.apply.conftest import Person
from tests.apply.test_a5_run import application
from tests.apply.test_a19_applier import STEP_2, Stop, svc
from tests.apply.test_a20_review_first import (
    ReviewSite,
    confirm_now,
    kinds,
    on_wait,
    run,
    ticked,
)

CLOSED = (
    "The tab crashed, and a blank tab opened in its place: list the other tabs with "
    "browser_tabs or open the page again with browser_navigate, and read it before any act, as "
    "a send may have gone."
)


class CrashSite(ReviewSite):
    """After `crash()`, the next call answers `tab_closed` as browserd does and the lease is on
    a blank tab: the form opened again holds nothing."""

    def __init__(self) -> None:
        super().__init__()
        self.crashing = False

    def crash(self) -> None:
        self.crashing = True

    def act(self, name: str, args: dict[str, Any], capability: Any) -> dict[str, Any]:
        if self.crashing:
            self.crashing = False
            self.calls.append((name, capability is not None))
            self.page, self.values, self.uploaded = "about:blank", {}, []
            return {
                "ok": False,
                "error": "tab_closed",
                "message": CLOSED,
                "tab_closed": {"reason": "crash"},
            }
        return super().act(name, args, capability)


async def fill_both_steps(session: applier.ApplySession, url: str) -> None:
    await session.navigate(url)
    await session.interact("browser_click", {"ref": "e1"})
    await session.interact("browser_type", {"ref": "e2", "text": "Alex Example"})
    await session.interact("browser_type", {"ref": "e8", "text": "One month"})
    await session.interact("browser_click", {"ref": "e6"})
    await session.interact("browser_type", {"ref": "e7", "text": "Your robots, my letter."})


def crash_agent(*, again: bool, crash_on: str = "snapshot") -> Any:
    """Fills both steps, the tab crashes (on a snapshot, or on an act), apply_ready with the
    crashed form's Submit; with `again`, opens the form again, fills its second step only and
    names Submit once more."""

    async def go(session: applier.ApplySession, message: str) -> applier.Ran:
        brief = json.loads(message)
        if brief.get("gate_clicked"):
            await session.snapshot()
            session.finish("submitted", "The site thanked the person.", session.url)
            return applier.Ran(5, 1)
        site = session.tools
        await fill_both_steps(session, brief["posting"]["url"])
        site.crash()
        if crash_on == "snapshot":
            go.closed = await session.snapshot()  # type: ignore[attr-defined]
        else:
            go.closed = await session.interact(  # type: ignore[attr-defined]
                "browser_type", {"ref": "e7", "text": "Your robots, my letter."}
            )
        go.refused = session.ready_at("e9", [])  # type: ignore[attr-defined]
        if again:
            await session.navigate(brief["posting"]["url"])
            await session.interact("browser_click", {"ref": "e1"})
            await session.interact("browser_type", {"ref": "e8", "text": "Two months"})
            await session.interact("browser_click", {"ref": "e6"})
            await session.interact("browser_type", {"ref": "e7", "text": "Again, my letter."})
            go.ready = session.ready_at("e9", [])  # type: ignore[attr-defined]
        return applier.Ran(100, 20)

    return go


def test_a_snapshot_answering_tab_closed_gives_the_agent_browserds_sentence() -> None:
    site = CrashSite()
    session = applier.ApplySession(
        tools=site,
        capability=None,
        stop=Stop(),
        arm=None,  # type: ignore[arg-type]
        review=True,
        draw=lambda low, high: 0.0,
    )
    asyncio.run(fill_both_steps(session, "https://jobs.example.org/jobs/42"))
    assert session.page
    assert session.filled
    site.crash()
    text, error = asyncio.run(session.snapshot())
    assert error is True
    told = json.loads(text)
    assert told["error"] == "tab_closed"
    assert told["message"].startswith(CLOSED)
    assert applier.TAB_REFILL in told["message"]
    assert "could not be read" not in text
    assert (session.page, session.url, session.title) == ("", "", "")
    assert session.filled == []
    assert session.must_read is False  # browser_navigate and browser_tabs stay open
    assert asyncio.run(session.navigate("https://jobs.example.org/jobs/42"))[1] is False


def test_a_tab_closed_after_the_gates_click_keeps_the_list_the_person_sent() -> None:
    site = CrashSite()
    session = applier.ApplySession(
        tools=site,
        capability=None,
        stop=Stop(),
        arm=None,  # type: ignore[arg-type]
        review=True,
        draw=lambda low, high: 0.0,
    )
    asyncio.run(fill_both_steps(session, "https://jobs.example.org/jobs/42"))
    sent = [dict(entry) for entry in session.filled]
    assert sent
    session.phase = "confirm"  # the gate clicked: the page is only read from here
    site.crash()
    text, error = asyncio.run(session.snapshot())
    assert error is True
    assert json.loads(text)["error"] == "tab_closed"
    assert (session.page, session.url, session.title) == ("", "", "")
    assert session.filled == sent
    assert session.must_read is False


@pytest.mark.parametrize("crash_on", ["snapshot", "act"])
def test_apply_ready_after_tab_closed_is_refused_and_nothing_waits(
    db: Session, factory: sessionmaker[Session], person_a: Person, crash_on: str
) -> None:
    app_id = ticked(db, person_a)
    site, script = CrashSite(), crash_agent(again=False, crash_on=crash_on)
    assert run(svc(factory, site, script), app_id) == "failed"
    assert json.loads(script.closed[0])["error"] == "tab_closed"
    text, error = script.refused
    assert error is True
    assert "in your last browser_snapshot" in text
    db.expire_all()
    assert application(db, app_id).state is State.failed
    assert "agent_ready" not in kinds(db, app_id)
    assert confirm.fields_of(db, application(db, app_id)) is None
    assert site.submissions == []
    assert site.gate_clicks == []


def test_apply_ready_works_again_after_the_form_is_opened_and_read_again(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = ticked(db, person_a)
    site, script = CrashSite(), crash_agent(again=True)
    services_ = svc(factory, site, script)
    seen: dict[str, Any] = {}

    def person() -> None:
        with factory() as other:
            from app.apply.router import _filled

            seen.update(_filled(other, application(other, app_id), services_.fill.clock()))
        seen["code"] = confirm_now(factory, person_a, app_id, services_.fill.clock())

    on_wait(services_, person)
    assert run(services_, app_id) == "submitted"
    assert script.refused[1] is True
    assert script.ready[1] is True
    assert "Stop now" in script.ready[0]
    assert seen["code"] == "confirmed"
    # Only what was filled on the form opened again: "Alex Example", typed on the crashed
    # form only, is not in the list the person confirmed, and the page sent does not hold it.
    assert [(f.step, f.label, f.value) for f in seen["filled"].fields] == [
        ("Your details", "Notice period *", "Two months"),
        ("Questions", "Why this company?", "Again, my letter."),
    ]
    assert site.page != STEP_2
    assert site.submissions == [{"values": {"e8": "Two months", "e7": "Again, my letter."},
                                 "files": []}]  # fmt: skip
