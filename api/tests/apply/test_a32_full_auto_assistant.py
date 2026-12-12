"""Full auto hands a form no adapter knows to the assistant (apply A32, issue #926; owner,
2026-11-30: the assistant fills it, the app checks everything and sends, the Like the only
approval; the same day, no rehearsal and no hold in Full auto), on a real Postgres. The invented
posting page of A19's fake site leads by its Apply link to a two step invented form; the agent
fills it on a lease that answers as browserd's `apply_review` does, so its own click on the send
is refused, and only the gate's click after the decision sends it. No browser, no model, no
company."""

from __future__ import annotations

import asyncio
import dataclasses
import uuid
from collections.abc import Awaitable, Callable
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app.apply import (
    applier,
    assistant,
    caps,
    confirm,
    full_auto,
    gate,
    likes,
    model_check,
    run,
    service,
)
from app.apply import submit as apply_submit
from app.apply.caps_models import ApplySettings
from app.apply.models import Application, ApplicationEvent, Mode, State
from app.jobs.models import Job, JobStatus
from tests.apply import test_a13_full_auto as a13
from tests.apply import test_a19_applier as a19
from tests.apply.conftest import AT, Person, add_posting
from tests.apply.test_a5_run import application, events, located, run_ashby, services
from tests.apply.test_a6_gate import GateLeases, fake_click, stub
from tests.apply.test_a13_full_auto import turn_on
from tests.apply.test_a20_review_first import ReviewSite, confirm_now, review_agent
from tests.apply.test_a24_cancel import begun, cancel, put
from tests.apply.test_a25_waits import waits

__all__ = ["stub"]


def first_like(db: Session, person: Person) -> uuid.UUID:
    """The person's first Like since Full auto was turned on, at AT, through the Like itself."""
    located(db, person)
    return likes.on_like(db, person.user_id, person.posting_id, now=AT).application.id


def started(db: Session, person: Person, *, dry_run: bool = False) -> uuid.UUID:
    """A Like given while Full auto is on, at AT; `dry_run` as a Like made a rehearsal before
    2026-11-30."""
    located(db, person)
    return service.start(
        db, person.user_id, person.posting_id, Mode.full_auto, dry_run, now=AT
    ).application.id


def taken(factory: sessionmaker[Session], app_id: uuid.UUID) -> None:
    """The adapters' fill met a form none knows (`run._unknown`): `run.finish`'s hand over."""
    with factory() as db:
        assert run.begin(db, app_id, AT)
        db.commit()
    with factory() as db:
        written = run.finish(db, app_id, run.Result(State.queued, to_assistant=True), AT, AT)
        db.commit()
    assert written == "queued"


def parked(factory: sessionmaker[Session], app_id: uuid.UUID) -> None:
    """What the fill before A32 wrote for the same page: `needs_person`, `no_adapter`, Review."""
    with factory() as db:
        assert run.begin(db, app_id, AT)
        db.commit()
    with factory() as db:
        result = run.Result(State.needs_person, needs="no_adapter")
        assert run.finish(db, app_id, result, AT, AT) == "needs_person"
        db.commit()


def checker(passed: bool) -> Callable[[Any], Awaitable[model_check.Reply]]:
    async def check(request: Any) -> model_check.Reply:
        check.texts = [t.value for t in request.texts]  # type: ignore[attr-defined]
        claims = [] if passed else [model_check.ReportedClaim(answer="a4", code="not_in_profile")]
        return model_check.Reply(model_check.Reported(passed=passed, claims=claims))

    return check


def held_session(
    factory: sessionmaker[Session],
    site: a19.Site,
    app_id: uuid.UUID,
    *,
    passed: bool = True,
    on_poll: Callable[[uuid.UUID, Any], None] | None = None,
    decided: Callable[[uuid.UUID, Any], None] | None = None,
) -> tuple[applier.Services, list[float], Any]:
    """The apply agent's services, the held session in this job, a clock that moves with every
    wait, and the tick's decision job run at the session's first wait while `ready`, then
    `decided`."""
    fill = services(factory, run_ashby(), a19.Leases())
    fill.tools_for = lambda user, lease, token: site
    clock = [0.0]
    check = checker(passed)

    def now() -> Any:
        return AT + timedelta(seconds=clock[0])

    decision = apply_submit.Services(
        sessions=factory,
        clock=now,
        leases=GateLeases(),
        tools_for=lambda user, lease, token: None,
        click=fake_click,
        paused=lambda: _false(),
        enabled=True,
        stub_base=None,
        check=check,
    )

    async def sleep(seconds: float) -> None:
        clock[0] += seconds
        if seconds != confirm.POLL_S:
            return
        with factory() as db:
            found = db.get(Application, app_id)
            state, mode = (found.state, found.mode) if found else (None, None)
        if state is State.ready and mode is Mode.full_auto:
            await apply_submit.decision(decision, app_id)
            if decided is not None:
                decided(app_id, now())
        elif on_poll is not None:
            on_poll(app_id, now())

    fill.sleep = sleep
    fill.clock = now
    return (
        applier.Services(
            fill=fill, agent=review_agent(), stop=a19.Stop(), monotonic=lambda: clock[0]
        ),
        clock,
        check,
    )


async def _false() -> bool:
    return False


def kinds(db: Session, app_id: uuid.UUID) -> list[str]:
    db.expire_all()
    return [e.kind for e in events(db, app_id)]


def go(services_: applier.Services, app_id: uuid.UUID) -> str:
    return asyncio.run(applier.apply(services_, app_id))


# --- acceptance 1: filled, checked, held, then sent by the gate ---------------------------------


def test_a_first_like_on_an_unknown_form_is_filled_checked_and_sent_by_the_gate_at_once(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    turn_on(db, person_a, done=0)
    app_id = first_like(db, person_a)
    assert application(db, app_id).dry_run is False  # no rehearsal (owner, 2026-11-30)
    taken(factory, app_id)
    found = application(db, app_id)
    assert (found.state, found.mode) == (State.queued, Mode.full_auto)
    assert applier.runs_agent(db, found)
    assert confirm.full_auto_agent(db, found)
    site = ReviewSite()
    services_, _, check = held_session(factory, site, app_id)
    assert go(services_, app_id) == "submitted"
    # The agent named the send and its own click on it was refused: only the gate clicked.
    assert services_.agent.briefs[0]["review_first"] is True  # type: ignore[attr-defined]
    assert services_.agent.refused[1]  # type: ignore[attr-defined]
    assert site.gate_clicks == [("e9", "Submit application")]
    assert len(site.submissions) == 1
    assert services_.fill.leases.acquired == [{"purpose": "apply_review", "hosts": []}]
    # Checked: the check by model read every value the agent typed.
    assert "Your robots, my letter." in check.texts  # type: ignore[attr-defined]
    order = kinds(db, app_id)
    assert "person_confirmed" not in order
    assert "sent_to_review" not in order
    for earlier, later in (
        ("agent_full_auto", "agent_ready"),
        ("agent_ready", "model_check"),
        ("model_check", "decision"),
        ("decision", "gate_submit"),
        ("gate_submit", "submitted"),
    ):
        assert order.index(earlier) < order.index(later)
    # No hold: the decision's `until` is its own time, and the gate clicked with no further wait.
    decided = [e for e in events(db, app_id) if e.kind == "decision"][-1]
    clicked = [e for e in events(db, app_id) if e.kind == "gate_submit"][-1]
    assert decided.data["outcome"] == "held"
    assert decided.data["until"] == decided.at.isoformat()
    assert clicked.at == decided.at
    assert application(db, app_id).state is State.submitted


def test_the_check_refusing_hands_it_to_review_first_where_the_persons_confirm_sends_it(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    turn_on(db, person_a)
    app_id = started(db, person_a)
    taken(factory, app_id)
    site = ReviewSite()
    seen: dict[str, Any] = {}

    def person(app_id: uuid.UUID, at: Any) -> None:
        if "code" in seen:
            return
        with factory() as other:
            found = application(other, app_id)
            seen["before"] = (found.state, found.mode, found.error_code, len(site.gate_clicks))
            seen["review_agent"] = confirm.review_agent(other, found)
        seen["code"] = confirm_now(factory, person_a, app_id, at)

    services_, _, _ = held_session(factory, site, app_id, passed=False, on_poll=person)
    assert go(services_, app_id) == "submitted"
    assert seen["before"] == (State.ready, Mode.review, "model_check_flagged", 0)
    assert seen["review_agent"] is True
    assert seen["code"] == "confirmed"
    assert len(site.submissions) == 1
    order = kinds(db, app_id)
    assert order.index("sent_to_review") < order.index("person_confirmed")


def test_cancel_after_the_decision_and_before_the_click_sends_nothing(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    turn_on(db, person_a)
    app_id = started(db, person_a)
    taken(factory, app_id)
    site = ReviewSite()

    def cancel(app_id: uuid.UUID, at: Any) -> None:
        with factory() as other:
            if application(other, app_id).state is State.held:
                gate.cancel(other, person_a.user_id, app_id, at, reject=False)
                other.commit()

    services_, _, _ = held_session(factory, site, app_id, decided=cancel)
    assert go(services_, app_id) == "cancelled"
    assert site.submissions == []
    assert site.gate_clicks == []


def test_full_auto_turned_off_after_the_decision_waits_for_the_person(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    turn_on(db, person_a)
    app_id = started(db, person_a)
    taken(factory, app_id)
    site = ReviewSite()

    def off(app_id: uuid.UUID, at: Any) -> None:
        with factory() as other:
            if application(other, app_id).state is State.held:
                for held_id in full_auto.turn(other, person_a.user_id, False, at):
                    full_auto.release(other, person_a.user_id, held_id, at)
                other.commit()

    services_, _, _ = held_session(factory, site, app_id, decided=off)
    assert go(services_, app_id) == "failed"  # nobody confirmed within the wait: nothing sent
    found = application(db, app_id)
    assert (found.mode, found.error_code) == (Mode.review, "session_lost")
    assert site.submissions == []
    assert site.gate_clicks == []


# --- acceptance 4: every guard of Full auto still refuses ----------------------------------------


def _fit(db: Session, person: Person) -> None:
    db.execute(sa.update(Job).where(Job.id == person.posting_id).values(fit=10))


def _outside(db: Session, person: Person) -> None:
    where = Job.id == person.posting_id
    db.execute(sa.update(Job).where(where).values(outside_criteria=["location"]))


def _permit(db: Session, person: Person, *_: Any) -> None:
    # Jobs J47: the posting requires the right to work in the US, offers no sponsorship, and the
    # profile does not say the person may work there.
    said = [
        {
            "code": "work_permit",
            "quote": "Must be authorized to work in the US.",
            "value": "United States",
        },
        {"code": "no_sponsorship", "quote": "No visa sponsorship.", "value": None},
    ]
    db.execute(sa.update(Job).where(Job.id == person.posting_id).values(signals=said))


def _paused(db: Session, person: Person) -> None:
    db.execute(
        sa.update(ApplySettings).where(ApplySettings.user_id == person.user_id).values(paused=True)
    )


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (_fit, "below_min_fit"),
        (_outside, "outside_criteria"),
        (_permit, "work_permit"),
        (_paused, "paused_by_you"),
    ],
)
def test_the_guards_of_full_auto_still_refuse_an_item_of_the_agent(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    change: Callable[[Session, Person], None],
    code: str,
) -> None:
    turn_on(db, person_a)
    app_id = started(db, person_a)
    taken(factory, app_id)
    change(db, person_a)
    db.commit()
    site = ReviewSite()
    services_, _, _ = held_session(factory, site, app_id)
    assert go(services_, app_id) == "failed"  # to Review first, then nobody confirmed
    decided = [e for e in events(db, app_id) if e.kind == "decision"]
    assert [e.data["code"] for e in decided] == [code]
    assert site.submissions == []
    assert site.gate_clicks == []


def test_the_unsupported_source_rule_is_lifted_for_the_agent_only(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    turn_on(db, person_a)
    app_id = started(db, person_a)
    posting = db.get(Job, person_a.posting_id)
    found = application(db, app_id)
    assert found.ats not in full_auto.FULL_AUTO_SOURCES
    assert full_auto.checks(db, found, posting) == "unsupported_source"
    taken(factory, app_id)
    db.expire_all()
    assert full_auto.checks(db, application(db, app_id), posting) != "unsupported_source"


def test_a_captcha_the_agent_asked_about_sends_it_to_review(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    turn_on(db, person_a)
    app_id = started(db, person_a)
    taken(factory, app_id)
    found = application(db, app_id)
    run._event(db, found, "agent_asked", AT, kind="captcha", filled=0)
    db.commit()
    assert full_auto._captcha_seen(db, found)


# --- the fill's hand over ----------------------------------------------------------------------


class NoShot:
    async def screenshot(self, **_: Any) -> dict[str, Any]:
        return {"ok": False}


@pytest.mark.parametrize(
    ("mode", "dry_run", "to_assistant"),
    [(Mode.full_auto, False, True), (Mode.full_auto, True, False), (Mode.review, False, False)],
)
def test_only_full_auto_outside_a_rehearsal_goes_to_the_assistant(
    mode: Mode, dry_run: bool, to_assistant: bool
) -> None:
    plan = SimpleNamespace(mode=mode, dry_run=dry_run)
    result = asyncio.run(run._unknown(plan, NoShot()))  # type: ignore[arg-type]
    assert result.to_assistant is to_assistant
    assert result.needs == (None if to_assistant else "no_adapter")


# --- acceptance 2: the items parked before the change ---------------------------------------------


def wake(factory: sessionmaker[Session], at: Any) -> None:
    assistant.wake(factory, at)


def test_a_parked_item_goes_on_by_itself_and_once(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    turn_on(db, person_a)
    app_id = started(db, person_a)
    parked(factory, app_id)
    found = application(db, app_id)
    assert (found.state, found.needs, found.mode) == (State.needs_person, "no_adapter", Mode.review)
    wake(factory, AT + timedelta(days=6))
    found = application(db, app_id)
    assert (found.state, found.mode, found.needs) == (State.queued, Mode.full_auto, None)
    assert applier.runs_agent(db, found)
    wake(factory, AT + timedelta(days=6))
    assert kinds(db, app_id).count(assistant.TAKEN) == 1


def _cancelled(
    db: Session, factory: sessionmaker[Session], person: Person, app_id: uuid.UUID
) -> None:
    with factory() as other:
        gate.cancel(other, person.user_id, app_id, AT, reject=False)
        other.commit()


def _off(db: Session, factory: sessionmaker[Session], person: Person, app_id: uuid.UUID) -> None:
    with factory() as other:
        full_auto.turn(other, person.user_id, False, AT)
        other.commit()


def _off_and_on(
    db: Session, factory: sessionmaker[Session], person: Person, app_id: uuid.UUID
) -> None:
    _off(db, factory, person, app_id)
    with factory() as other:
        full_auto.turn(other, person.user_id, True, AT + timedelta(hours=1))
        other.commit()


def _nothing(
    db: Session, factory: sessionmaker[Session], person: Person, app_id: uuid.UUID
) -> None:
    return None


@pytest.mark.parametrize(
    ("change", "later", "state", "kept"),
    [
        (_cancelled, timedelta(days=1), State.cancelled, None),
        (_nothing, timedelta(days=7), State.needs_person, "authorisation_expired"),
        (_off, timedelta(days=1), State.needs_person, "full_auto_off"),
        (_off_and_on, timedelta(days=1), State.needs_person, "full_auto_off"),
    ],
)
def test_a_cancelled_or_expired_parked_item_stays(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    change: Callable[..., None],
    later: timedelta,
    state: State,
    kept: str | None,
) -> None:
    turn_on(db, person_a)
    app_id = started(db, person_a)
    parked(factory, app_id)
    change(db, factory, person_a, app_id)
    wake(factory, AT + later)
    found = application(db, app_id)
    assert found.state is state
    assert found.mode is Mode.review
    marks = [e.data.get("code") for e in events(db, app_id) if e.kind == assistant.KEPT]
    assert marks == ([kept] if kept else [])
    assert assistant.TAKEN not in kinds(db, app_id)


def test_a_parked_rehearsal_wakes_and_is_sent_once_with_no_person_step(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    turn_on(db, person_a, done=0)
    rehearsal = started(db, person_a, dry_run=True)
    parked(factory, rehearsal)
    found = application(db, rehearsal)
    assert (found.state, found.needs, found.mode) == (State.needs_person, "no_adapter", Mode.review)
    wake(factory, AT + timedelta(days=1))
    found = application(db, rehearsal)
    assert (found.state, found.mode, found.dry_run) == (State.queued, Mode.full_auto, False)
    assert applier.runs_agent(db, found)
    site = ReviewSite()
    services_, _, _ = held_session(factory, site, rehearsal)
    assert go(services_, rehearsal) == "submitted"
    assert len(site.submissions) == 1
    assert site.gate_clicks == [("e9", "Submit application")]
    wake(factory, AT + timedelta(days=2))
    order = kinds(db, rehearsal)
    assert order.count(assistant.TAKEN) == 1
    assert "person_confirmed" not in order


def test_another_persons_parked_item_is_not_woken_by_the_wrong_settings(
    db: Session, factory: sessionmaker[Session], person_a: Person, person_b: Person
) -> None:
    turn_on(db, person_a)
    # B's Full auto is off: B's own parked item stays, A's settings never count for it.
    other = started(db, person_b)
    parked(factory, other)
    wake(factory, AT + timedelta(days=1))
    assert application(db, other).state is State.needs_person
    marks = [e.data.get("code") for e in events(db, other) if e.kind == assistant.KEPT]
    assert marks == ["full_auto_off"]
    assert (
        db.scalar(
            sa.select(sa.func.count(ApplicationEvent.id)).where(
                ApplicationEvent.application_id == other, ApplicationEvent.kind == assistant.TAKEN
            )
        )
        == 0
    )


# --- an e-mail application is never woken (hard rule 3) -------------------------------------------


@pytest.mark.parametrize("state", [State.needs_person, State.rehearsed])
def test_an_email_application_is_never_woken_and_sends_nothing(
    db: Session, factory: sessionmaker[Session], person_a: Person, state: State
) -> None:
    turn_on(db, person_a)
    app_id = started(db, person_a, dry_run=state is State.rehearsed)
    parked(factory, app_id)
    if state is State.rehearsed:
        put(db, app_id, State.rehearsed, mode=Mode.full_auto, needs=None, ats="email")
    else:
        put(db, app_id, State.needs_person, ats="email")
    before = application(db, app_id)
    shown = (before.state, before.mode, before.needs, before.mail_send_id)
    wake(factory, AT + timedelta(days=1))
    found = application(db, app_id)
    assert (found.state, found.mode, found.needs, found.mail_send_id) == shown
    assert not {assistant.TAKEN, assistant.KEPT} & set(kinds(db, app_id))


# --- the wake spares a fill the decision would refuse ---------------------------------------------


def _passed(db: Session, person: Person) -> None:
    db.execute(sa.update(Job).where(Job.id == person.posting_id).values(status=JobStatus.skipped))


def _never(db: Session, person: Person) -> None:
    db.commit()
    a13.rules(db, person.user_id, "No warehouse roles: warehouse")


def _ceiling(db: Session, person: Person) -> None:
    where = ApplySettings.user_id == person.user_id
    db.execute(sa.update(ApplySettings).where(where).values(safety_ceiling=1))
    a13.a11.clicked(db, person.user_id, AT + timedelta(hours=23), company="Northwind Labs")


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (_fit, "below_min_fit"),
        (_outside, "outside_criteria"),
        (_permit, "work_permit"),
        (_passed, "passed"),
        (_never, "never_apply_role"),
    ],
)
def test_a_parked_item_the_decision_would_refuse_is_kept_and_costs_no_fill(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    change: Callable[[Session, Person], None],
    code: str,
) -> None:
    turn_on(db, person_a)
    app_id = started(db, person_a)
    parked(factory, app_id)
    change(db, person_a)
    db.commit()
    wake(factory, AT + timedelta(days=1))
    found = application(db, app_id)
    assert (found.state, found.mode, found.needs) == (State.needs_person, Mode.review, "no_adapter")
    marks = [e.data.get("code") for e in events(db, app_id) if e.kind == assistant.KEPT]
    assert marks == [code]
    assert assistant.TAKEN not in kinds(db, app_id)


def test_a_parked_item_refused_by_a_ceiling_that_lifts_is_left_unmarked_then_taken(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    turn_on(db, person_a)
    app_id = started(db, person_a)
    parked(factory, app_id)
    _ceiling(db, person_a)
    db.commit()
    wake(factory, AT + timedelta(days=1))
    assert not {assistant.TAKEN, assistant.KEPT} & set(kinds(db, app_id))
    assert application(db, app_id).state is State.needs_person
    # The day's ceiling is over within the Like's 7 days: a later tick reads it again.
    wake(factory, AT + timedelta(days=3))
    assert assistant.TAKEN in kinds(db, app_id)
    assert assistant.KEPT not in kinds(db, app_id)


def test_a_parked_item_of_a_paused_person_waits_for_the_resume(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    turn_on(db, person_a)
    app_id = started(db, person_a)
    parked(factory, app_id)
    _paused(db, person_a)
    db.commit()
    wake(factory, AT + timedelta(days=1))
    assert not {assistant.TAKEN, assistant.KEPT} & set(kinds(db, app_id))
    db.execute(
        sa.update(ApplySettings)
        .where(ApplySettings.user_id == person_a.user_id)
        .values(paused=False)
    )
    db.commit()
    wake(factory, AT + timedelta(days=2))
    assert application(db, app_id).state is State.queued
    assert kinds(db, app_id).count(assistant.TAKEN) == 1


# --- a traced step act may have sent the form (A20's rule, on Full auto's item) ------------------


def assistant_item(db: Session, factory: sessionmaker[Session], person: Person) -> uuid.UUID:
    turn_on(db, person)
    app_id = started(db, person)
    taken(factory, app_id)
    return app_id


def traced(db: Session, app_id: uuid.UUID) -> None:
    run._event(db, application(db, app_id), applier.STEP_SENT, AT)
    db.commit()


@pytest.mark.parametrize("state", [State.filling, State.ready, State.held])
def test_a_cancel_after_a_traced_step_act_says_it_may_have_been_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person, state: State
) -> None:
    app_id = assistant_item(db, factory, person_a)
    put(db, app_id, State.filling)
    traced(db, app_id)
    put(db, app_id, state)
    cancel(factory, person_a, app_id)
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.submit_unknown, gate.CANCELLED_BY_PERSON)


def reject(factory: sessionmaker[Session], person: Person, app_id: uuid.UUID) -> Application:
    with factory() as s:
        found = gate.cancel(s, person.user_id, app_id, AT, reject=True)
        s.commit()
        return found


@pytest.mark.parametrize("mode", [Mode.review, Mode.full_auto])
def test_a_reject_after_a_traced_step_act_says_it_may_have_been_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person, mode: Mode
) -> None:
    if mode is Mode.full_auto:
        app_id = assistant_item(db, factory, person_a)
        put(db, app_id, State.filling)
    else:
        app_id = begun(db, person_a, Mode.review, State.filling)
    traced(db, app_id)
    put(db, app_id, State.ready)
    reject(factory, person_a, app_id)
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.submit_unknown, gate.CANCELLED_BY_PERSON)


def test_a_reject_with_no_step_act_sends_nothing(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = assistant_item(db, factory, person_a)
    put(db, app_id, State.ready)
    reject(factory, person_a, app_id)
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.cancelled, "rejected")


def test_a_cancel_with_no_step_act_sends_nothing(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = assistant_item(db, factory, person_a)
    put(db, app_id, State.held)
    cancel(factory, person_a, app_id)
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.cancelled, gate.CANCELLED_BY_PERSON)


@pytest.mark.parametrize("end", ["crash", "worker_start"])
def test_a_crash_or_the_workers_start_after_a_traced_step_act_is_submit_unknown(
    db: Session, factory: sessionmaker[Session], person_a: Person, end: str
) -> None:
    app_id = assistant_item(db, factory, person_a)
    put(db, app_id, State.filling)
    traced(db, app_id)
    with factory() as s:
        if end == "worker_start":
            assert applier.reset_interrupted(s, AT) == 1
        else:
            assert applier.interrupted(s, app_id, AT) == State.submit_unknown.value
        s.commit()
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.submit_unknown, "sent_before_confirm")


def test_an_ask_after_a_traced_step_act_reads_as_after_a_send(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = assistant_item(db, factory, person_a)
    put(db, app_id, State.filling)
    traced(db, app_id)
    waits(db, factory, app_id, "signin")
    assert applier.ask_after_send(db, application(db, app_id))
    with factory() as s:
        assert applier.interrupted(s, app_id, AT) == State.submit_unknown.value
        s.commit()
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.submit_unknown, "sent_before_confirm")


# --- the held session and the browser -------------------------------------------------------------


class Waiting(a19.Leases):
    """browserd's queue as the held session reads it: (user id, purpose) of each waiter."""

    def __init__(self, waiters: Callable[[], list[tuple[str, str]]]) -> None:
        super().__init__()
        self.read = waiters

    async def waiters(self) -> list[tuple[str, str]]:
        return self.read()


def test_the_persons_own_full_auto_fills_and_submits_wait_behind_the_decision(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = assistant_item(db, factory, person_a)
    site = ReviewSite()
    services_, _, _ = held_session(factory, site, app_id)
    own = str(person_a.user_id)
    services_.fill.leases = Waiting(lambda: [(own, "full_auto"), (own, "apply_submit")])
    assert go(services_, app_id) == "submitted"
    assert len(site.submissions) == 1
    assert site.gate_clicks == [("e9", "Submit application")]


def another(db: Session, person: Person, stub: str, org: str, title: str) -> Person:
    """The same person's Like on another company's known Ashby form."""
    posting, _ = add_posting(db, person.user_id, f"{stub}/ashby/{org}/{title.lower()}/application")
    company = org.replace("-", " ").title()
    db.execute(sa.update(Job).where(Job.id == posting).values(company=company, title=title, fit=90))
    db.commit()
    return dataclasses.replace(person, posting_id=posting)


def filled_known(db: Session, factory: sessionmaker[Session], stub: str, app_id: uuid.UUID) -> None:
    def answer(question: Any) -> tuple[str, str]:
        return (a13.WHY_TEXT, "motivation") if question.label == a13.WHY else ("leave", "")

    fill = a13.services(factory, a13.run_ashby(), None, a13.FakeAgent(answer), stub_base=stub)
    assert a13.fill(fill, app_id) == "ready"
    a13.answered(db, app_id)


def test_three_likes_in_a_row_with_one_unknown_form_are_each_sent_once(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    unknown = first_like(db, person_a)
    taken(factory, unknown)
    second = a13.liked(db, another(db, person_a, stub, "example-drones", "Controls"), stub)
    third = a13.liked(db, another(db, person_a, stub, "example-boats", "Hulls"), stub)
    filled_known(db, factory, stub, third)
    assert a13.job(factory, stub, third, AT)[0] == "held"
    own = str(person_a.user_id)
    purposes = {State.queued: "full_auto", State.filling: "full_auto", State.held: "apply_submit"}

    def waiting() -> list[tuple[str, str]]:
        with factory() as s:
            found = [application(s, i).state for i in (second, third)]
        return [(own, purposes[state]) for state in found if state in purposes]

    site = ReviewSite()
    services_, _, _ = held_session(factory, site, unknown)
    services_.fill.leases = Waiting(waiting)
    assert waiting() == [(own, "full_auto"), (own, "apply_submit")]
    assert go(services_, unknown) == "submitted"
    assert len(site.submissions) == 1
    written, form = a13.job(factory, stub, third, AT + a13.HOUR)
    assert (written, len(form.gate_clicks)) == ("submitted", 1)
    filled_known(db, factory, stub, second)
    assert a13.job(factory, stub, second, AT + 2 * a13.HOUR)[0] == "held"
    written, form = a13.job(factory, stub, second, AT + 2 * a13.HOUR)
    assert (written, len(form.gate_clicks)) == ("submitted", 1)
    db.expire_all()
    assert [application(db, i).state for i in (unknown, second, third)] == [State.submitted] * 3


def paced_for(monkeypatch: pytest.MonkeyPatch, times: int | None) -> list[Any]:
    """The host's slot is taken for the first `times` arms (None: always); each arm's time."""
    asked: list[Any] = []

    def reserve(db: Session, application: Application, now: Any, **_: Any) -> Any:
        asked.append(now)
        if times is None or len(asked) <= times:
            return now + timedelta(seconds=180)
        return None

    monkeypatch.setattr(caps, "reserve", reserve)
    return asked


def test_a_paced_item_gives_the_browser_up_to_another_person_at_the_next_poll(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    person_b: Person,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_id = assistant_item(db, factory, person_a)
    asked = paced_for(monkeypatch, None)
    site = ReviewSite()
    services_, clock, _ = held_session(factory, site, app_id)
    other = str(person_b.user_id)
    services_.fill.leases = Waiting(lambda: [(other, "apply_fill")] if asked else [])
    assert go(services_, app_id) == "failed"
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.failed, "session_lost")
    assert site.gate_clicks == []
    assert site.submissions == []
    # Within one poll of the waiter's arrival, the first paced arm.
    assert AT + timedelta(seconds=clock[0]) - asked[0] <= timedelta(seconds=confirm.POLL_S)


def test_a_paced_item_ends_at_the_bound_after_the_decision_with_nothing_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_id = assistant_item(db, factory, person_a)
    asked = paced_for(monkeypatch, None)
    site = ReviewSite()
    services_, clock, _ = held_session(factory, site, app_id)
    own = str(person_a.user_id)
    services_.fill.leases = Waiting(lambda: [(own, "full_auto")])
    assert go(services_, app_id) == "failed"
    assert application(db, app_id).error_code == "session_lost"
    assert site.gate_clicks == []
    decided = [e for e in events(db, app_id) if e.kind == "decision"][-1].at
    ended = AT + timedelta(seconds=clock[0])
    bound = timedelta(seconds=confirm.READY_WAIT_S)
    assert bound <= ended - decided <= bound + timedelta(seconds=confirm.POLL_S)
    assert len(asked) > 1  # it asked the host again while it waited


def test_a_paced_item_is_sent_once_when_the_hosts_slot_frees(
    db: Session, factory: sessionmaker[Session], person_a: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_id = assistant_item(db, factory, person_a)
    asked = paced_for(monkeypatch, 2)
    site = ReviewSite()
    services_, _, _ = held_session(factory, site, app_id)
    own = str(person_a.user_id)
    services_.fill.leases = Waiting(lambda: [(own, "full_auto"), (own, "apply_submit")])
    assert go(services_, app_id) == "submitted"
    assert len(asked) == 3
    assert asked[1] - asked[0] >= timedelta(seconds=confirm.PACE_POLL_S)
    assert site.gate_clicks == [("e9", "Submit application")]
    assert len(site.submissions) == 1


def test_a_review_first_item_parked_on_an_unknown_form_gets_no_line_from_the_wake(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    started_ = service.start(db, person_a.user_id, person_a.posting_id, Mode.review, False, now=AT)
    app_id = started_.application.id
    parked(factory, app_id)
    wake(factory, AT + timedelta(days=1))
    found = application(db, app_id)
    assert (found.state, found.needs, found.mode) == (State.needs_person, "no_adapter", Mode.review)
    assert not {assistant.TAKEN, assistant.KEPT} & set(kinds(db, app_id))


@pytest.mark.parametrize(
    ("waiter", "purpose", "gives_up"),
    [
        ("other", "apply_fill", True),
        ("other", "full_auto", True),
        ("other", "apply_submit", True),
        ("other", "sweep", False),
        ("own", "takeover", True),
        ("own", "signin", True),
        ("own", "apply_manual", True),
        ("own", "profile_edit", True),
        ("own", "full_auto", False),
        ("own", "apply_submit", False),
        ("own", "apply_fill", False),
        ("own", "apply_agent", False),
    ],
)
def test_who_the_assistants_full_auto_item_gives_the_browser_up_to(
    waiter: str, purpose: str, gives_up: bool
) -> None:
    user = "u1" if waiter == "own" else "u2"
    assert confirm.yields(user, "u1", purpose, confirm.OWN_SESSIONS) is gives_up
