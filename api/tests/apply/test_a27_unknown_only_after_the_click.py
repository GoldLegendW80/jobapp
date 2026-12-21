"""One click Apply ends `submit_unknown` only once a submit control may have been clicked (A27,
issue #905), on a real Postgres. The point is the code's own, never the agent's sentence: the arm
(`applier.arm`), committed with `submitting` and its `agent_submit` event before browserd lets the
first act on an element it marks as a submit through with the lease's capability. Before it every
such act was refused, so a run that ends there is `failed` with its report (or `needs_person` with
`agent_asked` for a wait nobody answered) and is tried again as a failed fill is; after it the end
stays `submit_unknown`, never sent again by the app itself, whatever the agent says. The fakes are
an aggregator's page with no form and an employer's account wall, answering as browserd's
`apply_agent` lease does; every application counted is one the fake site received."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.apply import applier, gate, run, submit
from app.apply.models import ApplicationAnswer, Mode, State
from tests.apply.conftest import AT, Person
from tests.apply.test_a5_run import application, events, run_ashby, services, started
from tests.apply.test_a19_applier import Leases, Stop

OFFER = "https://board.example.net/offers/42"  # the aggregator's page of the posting
ELSEWHERE = "https://board.example.net/offers/42/partner"
POSTING = "https://careers.example.com/jobs/42"
WALL = "https://careers.example.com/jobs/42/account"
VERIFY = "https://careers.example.com/jobs/42/verify"
ALREADY = '- text "You applied to this posting already."'

LINK_TO_NOWHERE = {
    OFFER: '- heading "Applied AI Engineer, Example Robotics" [level=1]\n'
    '- link "See the offer on the partner site" [ref=e1]',
    ELSEWHERE: '- heading "Applied AI Engineer" [level=1]\n'
    '- paragraph: "This offer is shown here for information only."',
}
# A <button> with no type is a submit for browserd, inside a form or not (`detect._submits`).
BUTTON = {OFFER: '- heading "Applied AI Engineer, Example Robotics" [level=1]\n'
          '- button "Apply" [ref=e2]'}  # fmt: skip
ACCOUNT_WALL = {
    POSTING: '- heading "Applied AI Engineer" [level=1]\n- link "Apply" [ref=e1]',
    WALL: '- heading "Create an account to apply" [level=1]\n'
    '- textbox "Email" [ref=e3]\n- textbox "Password" [ref=e4]\n'
    '- button "Create account" [ref=e5]',
    VERIFY: '- heading "Check your e-mail" [level=1]\n- textbox "Code" [ref=e6]',
}
ASKED = "Create an account on careers.example.com, then give the browser back to me."


class Client:
    def __init__(self, site: Board) -> None:
        self.site = site

    async def _tool(
        self, lease_id: str, token: str, name: str, args: dict[str, Any], capability: Any
    ) -> dict[str, Any]:
        return self.site.act(name, args, capability)


class Board:
    """A site as browserd's `apply_agent` lease answers for it: each page a snapshot, `goes` where
    a click on a ref leads; a ref in `marked` is an element browserd marks as a submit (refused
    `submit_permit` without the capability, `submit_clicked` with it); a click on a ref in `sends`
    is an application the site receives (a one click apply with the person's session), after which
    the first page says so. Nobody answers an ask: the wait runs to its end."""

    def __init__(
        self,
        pages: dict[str, str],
        goes: dict[str, str] | None = None,
        marked: frozenset[str] = frozenset(),
        sends: frozenset[str] = frozenset(),
    ) -> None:
        self.pages, self.goes, self.marked, self.sends = pages, goes or {}, marked, sends
        self.start, self.page = next(iter(pages)), "about:blank"
        self.received: list[str] = []
        self.calls: list[tuple[str, bool]] = []
        self.asked: list[str] = []
        self.lease_id, self._token, self.client = "lease-1", "t", Client(self)

    async def _held(self) -> None:
        return None

    async def erase_code(self) -> None:
        return None

    async def put_file(self, name: str, data: bytes) -> dict[str, Any]:
        return {"ok": True}

    async def call(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.act(name, args or {}, None)

    async def ask_begin(
        self, left_s: int, ask: str = "", code: bool = False
    ) -> tuple[str, bool | None]:
        self.asked.append(ask)
        return "careers.example.com", False

    async def ask_state(self) -> str:
        return "waiting"

    async def ask_resume(self) -> None:
        return None

    def act(self, name: str, args: dict[str, Any], capability: Any) -> dict[str, Any]:
        self.calls.append((name, capability is not None))
        ref = args.get("ref")
        if name == "browser_snapshot":
            text = self.pages.get(self.page, "")
            if self.received and self.page == self.start:
                text = f"{text}\n{ALREADY}"
            return {"ok": True, "url": self.page, "title": "Example", "snapshot": text}
        if name == "browser_navigate":
            self.page = self.start
            return {"ok": True, "url": self.page}
        if ref in self.marked and capability is None:
            return {"ok": False, "error": "submit_permit", "message": "Refused.", "rule": "submit"}
        if name == "browser_click":
            if ref in self.sends:
                self.received.append(self.page)
            self.page = self.goes.get(ref, self.page)
        result: dict[str, Any] = {"ok": True, "url": self.page}
        return {**result, "submit_clicked": True} if ref in self.marked else result

    def sent_with_the_capability(self) -> int:
        return sum(1 for _, capability in self.calls if capability)


def svc(factory: sessionmaker[Session], site: Board, script: Any) -> applier.Services:
    fill = services(factory, run_ashby(), Leases())
    fill.tools_for = lambda user, lease, token: site
    clock = [0.0]

    async def sleep(seconds: float) -> None:
        clock[0] += seconds

    fill.sleep = sleep
    return applier.Services(fill=fill, agent=script, stop=Stop(), monotonic=lambda: clock[0],
                            wait_s=60)  # fmt: skip


def go(services_: applier.Services, app_id: uuid.UUID) -> str:
    return asyncio.run(applier.apply(services_, app_id))


def kinds(db: Session, app_id: uuid.UUID) -> list[str]:
    return [e.kind for e in events(db, app_id)]


def report(db: Session, app_id: uuid.UUID) -> dict[str, Any]:
    db.expire_all()
    row = db.get(ApplicationAnswer, (app_id, applier.REPORT_KEY))
    assert row is not None
    return row.value


def clicks(*refs: str, sent: str = "no", why: str = "", ask: str = "", crash: bool = False) -> Any:
    """The scripted agent: opens the posting, clicks `refs` in order (a ref `type:e3` types the
    person's address there), asks the person for an account when `ask`, then reports failed with
    `why` and `sent`; with an `earlier_send` in its brief it looks first and reports the page
    that says the site has it."""

    async def agent(session: applier.ApplySession, message: str) -> applier.Ran:
        agent.brief = json.loads(message)  # type: ignore[attr-defined]
        await session.navigate(agent.brief["posting"]["url"])  # type: ignore[attr-defined]
        await session.snapshot()
        if agent.brief.get("earlier_send") and ALREADY in session.page:  # type: ignore[attr-defined]
            session.finish("submitted", "The site says it has the application.", session.url)
            return applier.Ran(10, 2)
        for ref in refs:
            if ref.startswith("type:"):
                args = {"ref": ref[5:], "text": "e2e-alex@example.org"}
                await session.interact("browser_type", args)
            else:
                await session.interact("browser_click", {"ref": ref})
        if crash:
            raise RuntimeError("the model stream broke")
        if ask:
            await session.ask_person(ask, ASKED)
            if session.stopped:
                return applier.Ran(10, 2)
        await session.snapshot()
        session.finish("failed", why, "", sent=sent)
        return applier.Ran(10, 2)

    return agent


def test_an_aggregator_page_with_no_form_ends_failed_with_its_reason_and_applies_again_cleanly(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = started(db, person_a, Mode.direct)
    site = Board(LINK_TO_NOWHERE, goes={"e1": ELSEWHERE})
    why = "The posting leads to a partner page with no form to apply."
    assert go(svc(factory, site, clicks("e1", why=why)), app_id) == "failed"
    found = application(db, app_id)
    assert (found.state, found.error_code, found.submitted_at) == (
        State.failed, "agent_failed", None
    )  # fmt: skip
    assert report(db, app_id)["summary"] == why  # what the person reads under the failure
    assert "agent_submit" not in kinds(db, app_id)
    assert site.sent_with_the_capability() == 0
    assert site.received == []
    # Tried again as a failed fill is: the person's Apply is a new application and a new run,
    # which reads no earlier send since none of its acts reached a submit control.
    again_id = started(db, person_a, Mode.direct)
    assert again_id != app_id
    again = clicks("e1", why=why)
    go(svc(factory, Board(LINK_TO_NOWHERE, goes={"e1": ELSEWHERE}), again), again_id)
    assert "earlier_send" not in again.brief


def test_an_account_wall_nobody_answered_is_a_wait_that_timed_out_never_a_doubt_about_a_send(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = started(db, person_a, Mode.direct)
    site = Board(ACCOUNT_WALL, goes={"e1": WALL}, marked=frozenset({"e5"}))
    assert go(svc(factory, site, clicks("e1", ask="account")), app_id) == "needs_person"
    found = application(db, app_id)
    assert (found.state, found.needs, found.submitted_at) == (State.needs_person, applier.ASKED,
                                                                None)  # fmt: skip
    assert applier.open_ask(db, found).label == ASKED
    assert applier.chat(db, found)[0]["end"] == applier.PERSON_LATE
    assert "agent_submit" not in kinds(db, app_id)
    assert site.sent_with_the_capability() == 0
    with factory() as s:
        gate.retry(s, person_a.user_id, app_id, AT)
        s.commit()
    again = clicks("e1", ask="account")
    go(svc(factory, Board(ACCOUNT_WALL, goes={"e1": WALL}, marked=frozenset({"e5"})), again),
       app_id)  # fmt: skip
    assert "earlier_send" not in again.brief
    assert again.brief["your_earlier_asks"][0]["end"] == applier.PERSON_LATE


def test_an_account_wall_the_agent_gives_up_on_ends_failed(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = started(db, person_a, Mode.direct)
    site = Board(ACCOUNT_WALL, goes={"e1": WALL}, marked=frozenset({"e5"}))
    why = "The site asks for an account before its form."
    assert go(svc(factory, site, clicks("e1", why=why)), app_id) == "failed"
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.failed, "agent_failed")
    assert report(db, app_id)["summary"] == why
    assert site.sent_with_the_capability() == 0


@pytest.mark.parametrize("sends", [False, True], ids=["did_nothing", "one_click_apply"])
def test_after_the_click_was_allowed_the_end_stays_submit_unknown_whatever_the_agent_says(
    db: Session, factory: sessionmaker[Session], person_a: Person, sends: bool
) -> None:
    """The posting's own Apply is a button: browserd marks it, the app arms, the act goes with
    the capability. The agent says nothing was sent either way; on a site whose button sends the
    person's stored profile the site has the application all the same, which the app cannot
    tell from a button that did nothing."""
    app_id = started(db, person_a, Mode.direct)
    marked = frozenset({"e2"})
    site = Board(BUTTON, marked=marked, sends=marked if sends else frozenset())
    script = clicks("e2", why="The Apply button did nothing.", sent="no")
    assert go(svc(factory, site, script), app_id) == "submit_unknown"
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.submit_unknown, "no_confirmation")
    assert found.submitted_at is not None
    said = kinds(db, app_id)
    assert said.index("agent_submit") < said.index("agent_done")
    assert site.sent_with_the_capability() == 1
    assert len(site.received) == int(sends)


def test_try_again_after_the_click_never_sends_twice(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = started(db, person_a, Mode.direct)
    marked = frozenset({"e2"})
    site = Board(BUTTON, marked=marked, sends=marked)
    assert go(svc(factory, site, clicks("e2", why="Nothing happened.")), app_id) == (
        "submit_unknown"
    )
    assert site.received == [OFFER]
    # No run without the person: the same job again, or the tick's, finds nothing queued.
    assert go(svc(factory, site, clicks("e2")), app_id) == "not_queued"
    assert site.sent_with_the_capability() == 1
    with factory() as s:
        gate.retry(s, person_a.user_id, app_id, AT)
        s.commit()
    found = application(db, app_id)
    assert (found.state, found.mode) == (State.queued, Mode.direct)
    again = clicks("e2")
    assert go(svc(factory, site, again), app_id) == "submitted"
    assert again.brief["earlier_send"] is True
    assert site.received == [OFFER]
    assert site.sent_with_the_capability() == 1
    assert go(svc(factory, site, clicks("e2")), app_id) == "not_queued"


def test_an_account_started_with_a_submit_control_keeps_the_doubt_when_nobody_comes(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """The agent typed the address and clicked Create account (a submit for browserd) before it
    asked: the app cannot tell that control from the one that sends, so A19's end holds."""
    app_id = started(db, person_a, Mode.direct)
    site = Board(ACCOUNT_WALL, goes={"e1": WALL, "e5": VERIFY}, marked=frozenset({"e5"}))
    assert go(svc(factory, site, clicks("e1", "type:e3", "e5", ask="code")), app_id) == (
        "submit_unknown"
    )
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.submit_unknown, applier.PERSON_LATE)
    assert "agent_submit" in kinds(db, app_id)


def test_the_agent_s_own_word_of_a_send_before_the_arm_still_holds_the_posting(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """A control browserd does not mark may send too: the agent's yes keeps the doubt (A25), the
    one end before the arm that is not `failed`; its no never frees one after the arm (above)."""
    app_id = started(db, person_a, Mode.direct)
    site = Board(LINK_TO_NOWHERE, goes={"e1": ELSEWHERE})
    assert go(svc(factory, site, clicks("e1", sent="yes", why="I clicked Send.")), app_id) == (
        "submit_unknown"
    )
    assert application(db, app_id).error_code == "send_clicked"


@pytest.mark.parametrize("after_the_arm", [False, True])
def test_a_crash_under_the_run_ends_by_the_arm_alone(
    db: Session, factory: sessionmaker[Session], person_a: Person, after_the_arm: bool
) -> None:
    app_id = started(db, person_a, Mode.direct)
    marked = frozenset({"e2"})
    site = Board(BUTTON, marked=marked)
    script = clicks(*(["e2"] if after_the_arm else []), crash=True)
    end = go(svc(factory, site, script), app_id)
    found = application(db, app_id)
    if after_the_arm:
        assert (end, found.state, found.error_code) == (
            "submit_unknown", State.submit_unknown, "interrupted"
        )  # fmt: skip
    else:
        assert (end, found.state, found.error_code) == ("failed", State.failed, "interrupted")
        assert "agent_submit" not in kinds(db, app_id)


@pytest.mark.parametrize("after_the_arm", [False, True])
def test_a_worker_killed_under_a_run_ends_as_its_stored_state_says(
    db: Session, factory: sessionmaker[Session], person_a: Person, after_the_arm: bool
) -> None:
    """The arm writes `submitting` and `agent_submit` in one transaction: a run killed with the
    worker is `submit_unknown` after it and `failed` before it, at the worker's next start."""
    app_id = started(db, person_a, Mode.direct)
    with factory() as s:
        assert run.begin(s, app_id, AT, applier.PURPOSE)
        s.commit()
    if after_the_arm:
        with factory() as s:
            assert applier.arm(s, app_id, AT)
            s.commit()
    with factory() as s:
        for reset in (applier.reset_interrupted, run.reset_interrupted, submit.reset_interrupted):
            reset(s, AT)
            s.commit()
    found = application(db, app_id)
    sent = kinds(db, app_id).count("agent_submit")
    if after_the_arm:
        assert (found.state, found.error_code, sent) == (State.submit_unknown, "interrupted", 1)
    else:
        assert (found.state, found.error_code, sent) == (State.failed, "interrupted", 0)
