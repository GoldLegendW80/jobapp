"""A41 (issue #973) on a real Postgres: the gate clicks the control Review first's apply agent
named, the page shows the form's next step, and the agent goes on filling it; a new decision
comes before any further click (the person's second Confirm, or Full auto's new check by model and
decision). A real send keeps today's ends, and after a hand back no end ever says nothing was
sent. The fake site answers as browserd's `apply_review` lease does (every Next of this wizard is
refused without the capability, so the agent names it). No browser, no model, no company."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import uuid
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.apply import applier, confirm, full_auto, gate, hand_back, run, submit
from app.apply.models import Application, Authorisation, AuthorisationKind, State
from app.browser.client import BrowserError
from tests.apply import test_a19_applier as a19
from tests.apply import test_a32_full_auto_assistant as a32
from tests.apply.conftest import AT, Person
from tests.apply.test_a5_run import application, events
from tests.apply.test_a6_gate import ON
from tests.apply.test_a13_full_auto import turn_on
from tests.apply.test_a20_review_first import confirm_now, ticked
from tests.apply.test_a41_hand_back_rule import browserd_credentials
from tests.apply.test_start import rules

POSTING = a19.POSTING
WIZARD = "https://jobs.example.org/apply/42/wizard"
THANKS = a19.THANKS
NEXT, SEND = "e6", "e9"


class Wizard:
    """An invented wizard with no step indicator: step 1 (Full name, Email), then `steps` more
    steps of their own questions; every Next and the last Submit application are refused
    without the capability. `again`: the first Next sends and shows step 1 again, emptied."""

    def __init__(self, steps: int = 1, *, again: bool = False, lose_after: int = 0) -> None:
        self.page, self.step, self.steps, self.again = "about:blank", 0, steps, again
        self.values: dict[str, str] = {}
        self.submissions: list[dict[str, str]] = []
        self.gate_clicks: list[str] = []
        self.lose_after, self.changed = lose_after, False
        self.user_id, self.lease_id, self._token = "", "lease-1", "t"
        self.client = self

    async def _held(self) -> None:
        return None

    async def erase_code(self) -> None:
        return None

    async def put_file(self, name: str, data: bytes) -> dict[str, Any]:
        return {"ok": True}

    async def gate_click(
        self, lease_id: str, token: str, ref: str, capability: str, element: str = ""
    ) -> dict[str, Any]:
        self.gate_clicks.append(ref)
        if self.again:
            self.submissions.append(dict(self.values))
            self.values.clear()
        elif self.step >= self.steps:
            self.submissions.append(dict(self.values))
            self.page = THANKS
        else:
            self.step += 1
        return {"ok": True, "url": self.page, "submit_clicked": True}

    async def _tool(self, lease_id: str, token: str, name: str, args: Any, cap: Any) -> Any:
        raise BrowserError("bad_capability")  # the agent's session never holds it here

    async def ask_state(self) -> str:
        return "back"  # the lease active, nobody holds its input (LeaseTools.ask_state)

    async def call(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        args = args or {}
        ref = args.get("ref")
        if name == "browser_wait_for" and args.get("time") == 0.1:
            if self.lose_after and len(self.gate_clicks) >= self.lose_after:
                raise BrowserError("ended")
            return {"ok": True}
        if name == "browser_snapshot":
            return {"ok": True, "url": self.page, "title": "Example", "snapshot": self.text(),
                    "cut": False, "credentials": browserd_credentials(self.text())}  # fmt: skip
        if name == "browser_navigate":
            self.page = POSTING
            return {"ok": True, "url": self.page}
        if name == "browser_click" and ref == "e1":
            self.page = WIZARD
            return {"ok": True, "url": self.page}
        if ref in (NEXT, SEND):
            return {"ok": False, "error": "submit_permit", "message": "Refused."}
        if name == "browser_type":
            self.values[f"{self.step}:{ref}"] = args["text"]
        return {"ok": True, "url": self.page}

    def text(self) -> str:
        if self.page == POSTING:
            return '- link "Apply" [ref=e1]'
        if self.page != WIZARD:
            return '- heading "Thank you, your application was received." [ref=e2]'
        if self.step == 0:
            fields = '- textbox "Full name" [ref=e2]\n- textbox "Email" [ref=e3]\n'
        else:
            fields = f'- textbox "Question {self.step}" [ref=e7]\n'
        if self.changed:
            fields += '- text "Your answer was changed"\n'
        last = self.step >= self.steps and not self.again
        button = (
            f'- button "Submit application" [ref={SEND}]'
            if last
            else f'- button "Next" [ref={NEXT}]'
        )
        return f'- heading "Step {self.step + 1}" [ref=e10]\n' + fields + button


def wizard_agent(*, crash_on_step: bool = False) -> Any:
    """The agent: fills step 1 and names its Next; after the gate's click reads the page and
    reports what it shows; on `gate_step` fills the new step and names its control."""

    async def go(session: applier.ApplySession, message: str) -> applier.Ran:
        brief = json.loads(message)
        go.briefs.append(brief)  # type: ignore[attr-defined]
        await session.snapshot()
        if brief.get("gate_clicked"):
            if "Thank you" in session.page:
                session.finish("submitted", "The site thanked the person.", session.url)
            else:
                session.finish("failed", "The page shows another step.", None, sent="yes")
            return applier.Ran(5, 1)
        if brief.get("gate_step"):
            if crash_on_step:
                raise RuntimeError("the model stream broke")
            await session.interact("browser_type", {"ref": "e7", "text": "One month"})
            control = SEND if f"[ref={SEND}]" in session.page else NEXT
            go.refused = await session.interact("browser_click", {"ref": control})  # type: ignore[attr-defined]
            session.ready_at(control, [])
            return applier.Ran(50, 10)
        await session.navigate(brief["posting"]["url"])
        await session.interact("browser_click", {"ref": "e1"})
        await session.interact("browser_type", {"ref": "e2", "text": "Alex Example"})
        await session.interact("browser_type", {"ref": "e3", "text": "e2e-alex@example.org"})
        control = SEND if f"[ref={SEND}]" in session.page else NEXT
        await session.interact("browser_click", {"ref": control})
        session.ready_at(control, [])
        return applier.Ran(100, 20)

    go.briefs = []  # type: ignore[attr-defined]
    return go


def review_services(
    factory: sessionmaker[Session], site: Wizard, agent: Any, person: Person, app_id: uuid.UUID,
    *, confirms: int = 99, stop: Any = None, then: Any = None,
) -> applier.Services:  # fmt: skip
    """A19's services on the wizard; the person confirms each list shown, `confirms` times,
    then does `then` once at the next list."""
    services_ = a19.svc(factory, site, agent, stop)  # type: ignore[arg-type]
    sleep = services_.fill.sleep
    given = [0]

    async def waiting(seconds: float) -> None:
        if seconds == confirm.POLL_S and given[0] < confirms:
            with factory() as db:
                found = db.get(Application, app_id)
                ready = found is not None and found.state is State.ready
            if (
                ready
                and confirm_now(factory, person, app_id, services_.fill.clock()) == "confirmed"
            ):
                given[0] += 1
        elif seconds == confirm.POLL_S and then is not None and given[0] == confirms:
            given[0] += 1
            then()
        await sleep(seconds)

    services_.fill.sleep = waiting
    return services_


def kinds(db: Session, app_id: uuid.UUID) -> list[str]:
    db.expire_all()
    return [e.kind for e in events(db, app_id)]


def go(services_: applier.Services, app_id: uuid.UUID) -> str:
    return asyncio.run(applier.apply(services_, app_id))


# --- Wanted 1 and 3: the wizard walks to its real send through the hand back -------------------


def test_review_first_walks_a_wizard_with_no_step_indicator_with_a_second_confirm(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = ticked(db, person_a)
    site, agent = Wizard(steps=1), wizard_agent()
    assert go(review_services(factory, site, agent, person_a, app_id), app_id) == "submitted"
    assert site.gate_clicks == [NEXT, SEND]
    assert len(site.submissions) == 1
    order = kinds(db, app_id)
    assert order.count("person_confirmed") == 2
    assert order.count("gate_submit") == 2
    assert order.count(hand_back.GATE_STEP) == 1
    first, second = (i for i, k in enumerate(order) if k == "person_confirmed")
    step = order.index(hand_back.GATE_STEP)
    assert first < order.index("gate_submit") < step < order.index("agent_ready", step) < second
    assert order[-1] == "submitted"
    # The agent went on from the new page: no second visit of the posting, no earlier send.
    assert agent.briefs[2]["gate_step"] is True
    assert "earlier_send" not in agent.briefs[2]
    # The second list shows both steps, and the agent's own click on the send was refused.
    listed = confirm.fields_of(db, application(db, app_id))
    assert [f["label"] for f in listed["fields"]] == ["Full name", "Email", "Question 1"]
    assert listed["submit"] == "Submit application"
    assert agent.refused[1] is True
    assert application(db, app_id).state is State.submitted


def test_full_auto_walks_the_wizard_with_a_new_check_and_decision(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    turn_on(db, person_a, done=0)
    app_id = a32.first_like(db, person_a)
    a32.taken(factory, app_id)
    site = Wizard(steps=1)
    services_, _, _ = a32.held_session(factory, site, app_id)  # type: ignore[arg-type]
    services_ = dataclasses.replace(services_, agent=wizard_agent())
    assert go(services_, app_id) == "submitted"
    assert site.gate_clicks == [NEXT, SEND]
    assert len(site.submissions) == 1
    order = kinds(db, app_id)
    assert "person_confirmed" not in order
    assert "sent_to_review" not in order
    decisions = [e for e in events(db, app_id) if e.kind == "decision"]
    assert [e.data["outcome"] for e in decisions] == ["held", "held"]
    assert order.index("decision") < order.index(hand_back.GATE_STEP)
    assert order.index(hand_back.GATE_STEP) < max(i for i, k in enumerate(order) if k == "decision")
    rows = db.query(Authorisation).filter(Authorisation.application_id == app_id).all()
    assert [r.kind for r in rows] == [AuthorisationKind.full_auto_like] * 2


def test_the_last_step_that_sends_still_ends_as_today(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = ticked(db, person_a)
    site = Wizard(steps=0)  # step 1's control is the send: the confirmation follows
    assert go(review_services(factory, site, wizard_agent(), person_a, app_id), app_id) == (
        "submitted"
    )
    assert hand_back.GATE_STEP not in kinds(db, app_id)
    assert len(site.submissions) == 1


def test_a_form_shown_again_after_its_send_stays_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = ticked(db, person_a)
    site = Wizard(again=True)
    services_ = review_services(factory, site, wizard_agent(), person_a, app_id)
    assert go(services_, app_id) == "submit_unknown"
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.submit_unknown, "no_confirmation")
    [no_step] = [e for e in events(db, app_id) if e.kind == hand_back.NO_STEP]
    assert no_step.data == {"why": "same_fields", "hand_backs": 0}
    assert site.gate_clicks == [NEXT]
    assert len(site.submissions) == 1


def test_a_wizard_that_never_ends_stops_at_the_bound(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = ticked(db, person_a)
    site = Wizard(steps=hand_back.HAND_BACKS_MAX + 3)
    services_ = review_services(factory, site, wizard_agent(), person_a, app_id)
    assert go(services_, app_id) == "submit_unknown"
    assert kinds(db, app_id).count(hand_back.GATE_STEP) == hand_back.HAND_BACKS_MAX
    assert len(site.gate_clicks) == hand_back.HAND_BACKS_MAX + 1
    no_step = [e for e in events(db, app_id) if e.kind == hand_back.NO_STEP][-1]
    assert no_step.data["why"] == "bound"
    assert application(db, app_id).error_code == "no_confirmation"


# --- every unhappy path after a hand back is maybe sent ----------------------------------------


def test_a_session_lost_while_the_second_list_waits_is_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = ticked(db, person_a)
    site = Wizard(steps=1, lose_after=1)
    services_ = review_services(factory, site, wizard_agent(), person_a, app_id, confirms=1)
    assert go(services_, app_id) == "submit_unknown"
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.submit_unknown, "sent_before_confirm")
    assert site.gate_clicks == [NEXT]


def test_a_crash_of_the_resumed_fill_is_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = ticked(db, person_a)
    agent = wizard_agent(crash_on_step=True)
    services_ = review_services(factory, Wizard(steps=1), agent, person_a, app_id)
    go(services_, app_id)
    assert application(db, app_id).state is State.submit_unknown


def test_a_cancel_after_the_hand_back_says_it_may_have_been_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = ticked(db, person_a)
    site = Wizard(steps=1)

    def cancel() -> None:
        with factory() as other:
            gate.cancel(other, person_a.user_id, app_id, AT, reject=False)
            other.commit()

    services_ = review_services(
        factory, site, wizard_agent(), person_a, app_id, confirms=1, then=cancel
    )
    assert go(services_, app_id) == "submit_unknown"
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.submit_unknown, gate.CANCELLED_BY_PERSON)
    assert site.gate_clicks == [NEXT]


def test_the_emergency_stop_after_the_hand_back_never_reads_as_unsent(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = ticked(db, person_a)
    site = Wizard(steps=1)

    async def stop() -> str | None:
        return "paused" if site.gate_clicks else None

    services_ = review_services(factory, site, wizard_agent(), person_a, app_id, stop=stop)
    assert go(services_, app_id) == "submit_unknown"
    assert site.gate_clicks == [NEXT]
    assert application(db, app_id).error_code == "sent_before_confirm"


def handed_back(db: Session, person: Person, state: State) -> Application:
    app_id = ticked(db, person)
    found = application(db, app_id)
    found.state = state
    run._event(db, found, "gate_submit", AT)
    run._event(db, found, hand_back.GATE_STEP, AT, n=1)
    db.commit()
    return application(db, app_id)


def test_an_end_that_says_unsent_after_a_hand_back_is_submit_unknown(
    db: Session, person_a: Person
) -> None:
    for state, to, code in (
        (State.approved, State.failed, "form_changed"),
        (State.approved, State.blocked, "paused"),
        (State.ready, State.posting_closed, "posting_closed"),
        (State.filling, State.failed, "agent_failed"),
    ):
        found = handed_back(db, person_a, state)
        assert run._end(db, found, to, code, AT) is State.submit_unknown
        db.commit()
        found = application(db, found.id)
        assert (found.state, found.error_code) == (State.submit_unknown, code)
        found.state = State.cancelled  # frees the posting for the next row
        db.commit()


def test_with_no_hand_back_an_end_stands(db: Session, person_a: Person) -> None:
    app_id = ticked(db, person_a)
    found = application(db, app_id)
    found.state = State.filling
    db.commit()
    assert run._end(db, application(db, app_id), State.failed, "agent_failed", AT) is State.failed


def test_a_try_again_after_the_hand_back_starts_a_new_count(db: Session, person_a: Person) -> None:
    found = handed_back(db, person_a, State.filling)
    assert hand_back.handed(db, found)
    assert applier.stepped(db, found)
    run._event(db, found, "retry", AT, previous="submit_unknown")
    db.commit()
    assert not hand_back.handed(db, found)
    assert not applier.stepped(db, found)


def test_a_wall_after_the_hand_back_never_clears_the_gate_s_click(
    db: Session, person_a: Person
) -> None:
    """A34's rule clears a run's own step acts before a sign in wall; never the gate's click."""
    found = handed_back(db, person_a, State.filling)
    session = applier.ApplySession(tools=None, capability=None, stop=None, arm=None, review=True)  # type: ignore[arg-type]
    session.step_sent, session.walled, session.step_named = True, True, False
    session.done, session.sent = ("failed", "A sign in wall.", ""), "no"
    assert applier.before_a_wall(session, "failed")
    written = applier.finish(db, found.id, session, applier.Ran(1, 1), AT)
    db.commit()
    assert written == State.submit_unknown.value
    assert application(db, found.id).error_code == "sent_before_confirm"


def test_full_auto_decides_once_more_per_click_handed_back(db: Session, person_a: Person) -> None:
    turn_on(db, person_a, done=0)
    app_id = a32.first_like(db, person_a)
    found = application(db, app_id)

    def like() -> None:
        db.add(Authorisation(id=uuid.uuid4(), user_id=found.user_id, application_id=found.id,
                             kind=AuthorisationKind.full_auto_like, answers_hash=b"x" * 32,
                             created_at=AT, expires_at=AT + full_auto.LIKE_VALID))  # fmt: skip
        db.commit()

    assert full_auto.before_gate(db, found, AT) is None
    like()
    assert full_auto.before_gate(db, found, AT) == "authorisation_used"
    run._event(db, found, hand_back.GATE_STEP, AT, n=1)
    db.commit()
    assert full_auto.before_gate(db, found, AT) is None
    like()
    assert full_auto.before_gate(db, found, AT) == "authorisation_used"


def test_a_list_after_a_hand_back_never_hashes_as_the_one_before(
    db: Session, person_a: Person
) -> None:
    """The same list and the same control after a hand back: a Confirm of the first list never
    matches the second."""
    found = application(db, ticked(db, person_a))
    session = applier.ApplySession(tools=None, capability=None, stop=None, arm=None, review=True)  # type: ignore[arg-type]
    session.filled = [{"step": "About you", "label": "Email", "kind": "text", "value": "x"}]
    session.ready = {"label": "Next"}
    found.state = State.filling
    confirm.write_ready(db, found, session, AT)
    db.commit()
    first = bytes(found.answers_hash)
    found.state = State.filling
    run._event(db, found, hand_back.GATE_STEP, AT, n=1)
    db.commit()
    confirm.write_ready(db, found, session, AT)
    db.commit()
    found = application(db, found.id)
    assert bytes(found.answers_hash) != first
    assert confirm.list_hash(db, found) == bytes(found.answers_hash)


# --- a decision or a stop after a hand back -----------------------------------------------------


def full_auto_item(db: Session, person: Person, state: State, *, handed: bool) -> Application:
    """A Full auto Like in `state`; `handed`: decided once, its gate's click handed back."""
    turn_on(db, person, done=0)
    found = application(db, a32.first_like(db, person))
    found.state = state
    if handed:
        db.add(Authorisation(id=uuid.uuid4(), user_id=found.user_id, application_id=found.id,
                             kind=AuthorisationKind.full_auto_like, answers_hash=b"x" * 32,
                             created_at=AT, expires_at=AT + full_auto.LIKE_VALID))  # fmt: skip
        run._event(db, found, "gate_submit", AT)
        run._event(db, found, hand_back.GATE_STEP, AT, n=1)
    db.commit()
    return application(db, found.id)


def decided(db: Session, person: Person, found: Application) -> Application:
    """Full auto's decision once a never apply rule names the posting's title: refused with a
    code outside KEEP."""
    rules(db, person.user_id, "No AI roles: applied")
    assert full_auto.decide(db, found.id, AT, ON) == "never_apply_role"
    db.commit()
    [*_, decision] = [e for e in events(db, found.id) if e.kind == "decision"]
    assert decision.data["outcome"] == "refused"
    assert decision.data["code"] == "never_apply_role"
    return application(db, found.id)


def test_a_decision_refused_after_a_hand_back_is_maybe_sent(db: Session, person_a: Person) -> None:
    assert "never_apply_role" not in gate.KEEP
    found = decided(db, person_a, full_auto_item(db, person_a, State.ready, handed=True))
    assert (found.state, found.error_code) == (State.submit_unknown, "never_apply_role")
    assert "sent_to_review" not in kinds(db, found.id)


def test_a_decision_refused_with_no_hand_back_is_blocked(db: Session, person_a: Person) -> None:
    found = decided(db, person_a, full_auto_item(db, person_a, State.ready, handed=False))
    assert (found.state, found.error_code) == (State.blocked, "never_apply_role")


def test_a_stop_before_the_click_after_a_hand_back_is_maybe_sent(
    db: Session, person_a: Person
) -> None:
    found = full_auto_item(db, person_a, State.held, handed=True)
    submit._stop(db, found, submit.Stop(State.blocked, "never_apply"), AT)
    db.commit()
    found = application(db, found.id)
    assert (found.state, found.error_code) == (State.submit_unknown, "never_apply")
    assert "submit_stopped" not in kinds(db, found.id)


def test_a_stop_before_the_click_with_no_hand_back_is_blocked(
    db: Session, person_a: Person
) -> None:
    found = full_auto_item(db, person_a, State.held, handed=False)
    submit._stop(db, found, submit.Stop(State.blocked, "never_apply"), AT)
    db.commit()
    found = application(db, found.id)
    assert (found.state, found.error_code) == (State.blocked, "never_apply")
    [stopped] = [e for e in events(db, found.id) if e.kind == "submit_stopped"]
    assert stopped.data == {"state": "blocked", "code": "never_apply"}
