"""Apply by itself never waits on the person (apply A49, issue #1027), on a real Postgres: a closed
posting spends nothing and the next pick starts; a score's item asks nobody and never goes to
review or `needs_person`; a missing designation is asked again in the same session; a flagged
check goes back to the agent, twice at most, then ends `failed`, never sent; passing causes are
started again, three times at most, refusals by a rule are not. A19's invented site and A20's
review lease, A4's modelled Ashby form, fake checks; no browser, no model, no company."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app import worker
from app.apply import (
    admin,
    answers,
    applier,
    assistant,
    by_itself,
    caps,
    confirm,
    model_check,
    run,
    score_start,
)
from app.apply.ats import base as ats_base
from app.apply.caps_models import ApplySettings, LikeMode
from app.apply.models import Application, Mode, State
from app.documents.models import DocumentGeneration
from app.jobs import liveness_check
from app.jobs.liveness import CLOSED, Finding
from app.jobs.models import Job, JobStatus
from tests.apply import a11_support as a11
from tests.apply import test_a32_full_auto_assistant as a32
from tests.apply.a5_support import FakeAgent
from tests.apply.conftest import AT, Person
from tests.apply.test_a5_run import WHY, application, fill, located, run_ashby, services
from tests.apply.test_a6_gate import stub
from tests.apply.test_a13_full_auto import WHY_TEXT, answered, api, job
from tests.apply.test_a20_review_first import ReviewSite, review_agent
from tests.apply.test_a48_score_start import (
    HOUR,
    applications,
    bare_posting,
    filled,
    marker,
    rate,
    tick,
    turn_on,
    wake,
)
from tests.identity.api_helpers import Api

__all__ = ["api", "stub"]

DASHES = ("—", "–", " - ")


def scored(db: Session, factory: sessionmaker[Session], person: Person, stub: str) -> uuid.UUID:
    """A posting at the threshold started by the score, its form handed to the apply agent."""
    turn_on(db, person, mode_after_like=LikeMode.review)
    located(db, person)
    rate(db, person.posting_id)
    assert score_start.start_one(db, person.user_id, person.posting_id, AT, stub) == "started"
    [found] = applications(db, person)
    a32.taken(factory, found.id)
    return found.id


def kinds(db: Session, app_id: uuid.UUID) -> list[str]:
    return a32.kinds(db, app_id)


def never_waited(db: Session, app_id: uuid.UUID) -> None:
    order = kinds(db, app_id)
    assert "sent_to_review" not in order
    assert "agent_asked" not in order
    assert "needs_person" not in order
    assert application(db, app_id).mode is Mode.full_auto


# --- 1: closed first, before anything is spent -----------------------------------------------


def closer(factory: sessionmaker[Session], closed: list[uuid.UUID]) -> score_start.Check:
    """The worker's liveness check, its page saying the first posting it reads is closed."""

    def check(user_id: uuid.UUID, posting_id: uuid.UUID, left_s: float) -> None:
        if closed:
            return
        closed.append(posting_id)
        with factory() as db:
            url = db.scalar(sa.select(Job.url).where(Job.id == posting_id))
            finding = Finding(CLOSED, "closed_text", "Applications are no longer accepted.")
            assert liveness_check.record(db, user_id, posting_id, finding, AT, url) is not None

    return check


def test_a_closed_posting_spends_nothing_and_the_next_pick_starts(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    bare = bare_posting(db, person_a, "Agent Engineer")
    rate(db, bare, fit=99)  # picked first, and it has no documents yet
    wake(db, person_a)
    closed: list[uuid.UUID] = []
    started = score_start.tick(factory, AT, 1, stub_base=stub, check=closer(factory, closed))
    assert started == 1
    assert closed == [bare]
    db.expire_all()
    assert db.get(Job, bare).status is JobStatus.closed
    assert marker(db, person_a, bare).outcome == "posting_closed"
    [found] = applications(db, person_a)
    assert found.posting_id == person_a.posting_id
    asked = db.scalars(
        sa.select(DocumentGeneration.id).where(DocumentGeneration.user_id == person_a.user_id)
    ).all()
    assert asked == []
    # Looked at once: the next wake picks nothing again.
    wake(db, person_a)
    assert tick(factory, stub) == 0


def test_a_check_that_cannot_tell_lets_the_start_go_on(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)

    def broken(user_id: uuid.UUID, posting_id: uuid.UUID, left_s: float) -> None:
        raise TimeoutError

    wake(db, person_a)
    assert score_start.tick(factory, AT, stub_base=stub, check=broken) == 1


class ClosedPage:
    """The worker's liveness checker, its page saying the posting is closed."""

    async def check(self, url: str | None) -> Finding:
        return Finding(CLOSED, "closed_text", "Applications are no longer accepted.")


class Pool:
    def __init__(self, paused: bool = False, order: list[str] | None = None) -> None:
        self.paused, self.order = paused, order if order is not None else []

    async def enqueue_job(self, *args: Any, **kwargs: Any) -> None:
        self.order.append(str(args[0]))
        return None

    async def get(self, name: str) -> bytes | None:
        return b"1" if self.paused and name == admin.PAUSE_KEY else None

    async def delete(self, *args: Any) -> None:
        return None


def test_the_worker_s_apply_tick_checks_the_posting_before_it_starts(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    wake(db, person_a)
    ctx = {"sessions": factory, "redis": Pool(), "clock": lambda: AT, "liveness": ClosedPage()}
    asyncio.run(worker.apply_tick(ctx))
    db.expire_all()
    assert db.get(Job, person_a.posting_id).status is JobStatus.closed
    assert marker(db, person_a, person_a.posting_id).outcome == "posting_closed"
    assert applications(db, person_a) == []


def test_the_checks_of_a_tick_stop_at_its_budget_and_the_person_stays_due(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id, fit=99)
    for n in range(5):
        rate(db, bare_posting(db, person_a, f"Agent Engineer {n}"), fit=98 - n)
    wake(db, person_a)
    clock = [0.0]
    seen: list[tuple[uuid.UUID, float]] = []

    def slow(user_id: uuid.UUID, posting_id: uuid.UUID, left_s: float) -> None:
        seen.append((posting_id, left_s))
        clock[0] += 8.0  # a slow host: the check's own bound

    def go() -> int:
        return score_start.tick(
            factory, AT, 10, stub_base=stub, check=slow, budget_s=30.0, clock=lambda: clock[0]
        )

    assert go() == 3
    assert [left for _, left in seen] == [30.0, 22.0, 14.0, 6.0]
    assert len(applications(db, person_a)) == 3
    with factory() as other:
        assert score_start._due(other) != []  # due still: the next tick goes on
    cut = seen[-1][0]
    seen.clear()
    clock[0] = 100.0
    assert go() == 3
    assert seen[0][0] == cut  # the check the budget cut runs again first
    assert len(applications(db, person_a)) == 6
    with factory() as other:
        assert score_start._due(other) == []


def test_the_worker_runs_the_score_starts_last_and_not_while_submissions_are_paused(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    wake(db, person_a)
    ctx = {"sessions": factory, "redis": Pool(paused=True), "clock": lambda: AT}
    asyncio.run(worker.apply_tick(ctx))
    assert applications(db, person_a) == []
    with factory() as other:
        assert score_start._due(other) != []
    ctx["redis"] = Pool()
    ctx["settings"] = type("Off", (), {"apply_submit_enabled": False})()
    asyncio.run(worker.apply_tick(ctx))
    assert applications(db, person_a) == []
    del ctx["settings"]
    asyncio.run(worker.apply_tick(ctx))
    assert len(applications(db, person_a)) == 1
    # The next tick queues the started item's fill before the score starts run.
    order: list[str] = []
    real = score_start.tick

    def starts(*args: Any, **kwargs: Any) -> int:
        order.append("score_start")
        return real(*args, **kwargs)

    monkeypatch.setattr(score_start, "tick", starts)
    ctx["redis"] = Pool(order=order)
    asyncio.run(worker.apply_tick(ctx))
    assert len(order) > 1
    assert order.index("score_start") == len(order) - 1


# --- 2: nobody is asked, nothing waits for the person ---------------------------------------


def asking_agent() -> Any:
    inner = review_agent()

    async def go(session: applier.ApplySession, message: str) -> applier.Ran:
        if not json.loads(message).get("gate_clicked"):
            go.asked.append(await session.ask_person("signin", "Please sign in."))  # type: ignore[attr-defined]
        return await inner(session, message)

    go.asked = []  # type: ignore[attr-defined]
    go.briefs = inner.briefs  # type: ignore[attr-defined]
    return go


def test_a_score_started_run_asks_nobody_and_is_sent_by_the_gate(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    app_id = scored(db, factory, person_a, stub)
    site = ReviewSite()
    services_, _, _ = a32.held_session(factory, site, app_id)
    services_.agent = asking_agent()
    assert a32.go(services_, app_id) == "submitted"
    assert services_.agent.asked == [(applier.NOBODY_ASKED, True)]  # type: ignore[attr-defined]
    assert services_.agent.briefs[0]["apply_by_itself"] is True  # type: ignore[attr-defined]
    assert len(site.submissions) == 1
    never_waited(db, app_id)


def test_a_like_s_run_still_asks_the_person(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    a32.turn_on(db, person_a)
    app_id = a32.started(db, person_a)
    a32.taken(factory, app_id)
    with factory() as other:
        brief = applier.prepare(other, app_id, AT)
        other.rollback()
    assert isinstance(brief, applier.Brief)
    assert brief.by_itself is False
    assert "apply_by_itself" not in json.loads(brief.first_message)


def test_what_needs_the_person_ends_a_score_item_failed(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    assert score_start.start_one(db, person_a.user_id, person_a.posting_id, AT, stub) == "started"
    [found] = applications(db, person_a)
    with factory() as other:
        assert run.begin(other, found.id, AT)
        other.commit()
    with factory() as other:
        result = run.Result(State.needs_person, needs="signin")
        assert run.finish(other, found.id, result, AT, AT) == "failed"
        other.commit()
    ended = application(db, found.id)
    assert (ended.state, ended.error_code, ended.needs) == (State.failed, "signin", None)
    order = kinds(db, found.id)
    assert "sent_to_review" not in order


def test_a_form_the_adapters_named_no_send_for_goes_to_the_apply_agent_once(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    assert score_start.start_one(db, person_a.user_id, person_a.posting_id, AT, stub) == "started"
    [found] = applications(db, person_a)
    with factory() as other:
        assert run.begin(other, found.id, AT)
        other.commit()
    result = run.Result(State.needs_person, needs="submit_not_designated")
    with factory() as other:
        run.finish(other, found.id, result, AT, AT)
        other.commit()
    moved = application(db, found.id)
    assert (moved.state, moved.mode, moved.needs) == (State.queued, Mode.full_auto, None)
    assert confirm.full_auto_agent(db, moved)
    assert kinds(db, found.id)[-2:] == [by_itself.TO_AGENT_EVENT, assistant.TAKEN]


def test_a_review_reason_handed_to_the_agent_leaves_no_code_and_no_stage(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    assert score_start.start_one(db, person_a.user_id, person_a.posting_id, AT, stub) == "started"
    [found] = applications(db, person_a)
    with factory() as other:
        assert run.begin(other, found.id, AT)
        other.commit()
    typed = ats_base.Outcome(
        ats_base.Field(key="city", label="City", kind="text"),
        answers.Answer("Lyon", "profile.city"),
        ats_base.Filled("filled"),
    )
    result = run.Result(
        State.ready,
        review_reason="submit_not_designated",
        report=ats_base.Report(outcomes=[typed]),
    )
    with factory() as other:
        assert run.finish(other, found.id, result, AT, AT) == "queued"
        other.commit()
    moved = application(db, found.id)
    assert (moved.state, moved.error_code) == (State.queued, None)
    assert db.get(Job, person_a.posting_id).status is not JobStatus.staged


def test_prepare_says_failed_when_the_agent_s_item_meets_a_review_only_site(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str, monkeypatch: Any
) -> None:
    app_id = scored(db, factory, person_a, stub)
    review_only = type("ReviewOnly", (), {"review_only": True})()
    monkeypatch.setattr(run, "adapter_for", lambda *args, **kwargs: review_only)
    with factory() as other:
        assert run.prepare(other, app_id, AT) == "failed"
        other.commit()
    ended = application(db, app_id)
    assert (ended.state, ended.error_code) == (State.failed, "unsupported_source")


def test_an_e_mail_application_of_a_score_still_goes_to_the_person(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    assert score_start.start_one(db, person_a.user_id, person_a.posting_id, AT, stub) == "started"
    [found] = applications(db, person_a)
    found.ats = "email"
    assert by_itself.hand_over(db, found, "score_email", AT) is False


# --- 3: the send not named is asked once more ------------------------------------------------


def naming_agent(*, names: bool = True) -> Any:
    """Fills without naming the send; asked again, names it (or not, `names` False)."""
    inner = review_agent(ready=False)

    async def go(session: applier.ApplySession, message: str) -> applier.Ran:
        brief = json.loads(message)
        if not brief.get("name_the_send"):
            return await inner(session, message)
        inner.briefs.append(brief)
        await session.snapshot()
        if names:
            session.ready_at("e9", [])
        return applier.Ran(10, 2)

    go.briefs = inner.briefs  # type: ignore[attr-defined]
    return go


def test_a_missing_designation_is_asked_again_in_the_same_session(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    app_id = scored(db, factory, person_a, stub)
    site = ReviewSite()
    services_, _, _ = a32.held_session(factory, site, app_id)
    services_.agent = naming_agent()
    assert a32.go(services_, app_id) == "submitted"
    briefs = services_.agent.briefs  # type: ignore[attr-defined]
    assert [b.get("name_the_send", False) for b in briefs[:2]] == [False, True]
    assert services_.fill.leases.acquired == [{"purpose": "apply_review", "hosts": []}]
    assert len(site.submissions) == 1
    assert applier.NAMED_AGAIN in kinds(db, app_id)
    never_waited(db, app_id)


def test_asked_once_only_then_failed_never_review(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    app_id = scored(db, factory, person_a, stub)
    site = ReviewSite()
    services_, _, _ = a32.held_session(factory, site, app_id)
    services_.agent = naming_agent(names=False)
    assert a32.go(services_, app_id) == "failed"
    assert len(services_.agent.briefs) == 2  # type: ignore[attr-defined]
    assert site.submissions == []
    assert application(db, app_id).error_code == "agent_failed"
    never_waited(db, app_id)


# --- 4: a flagged check goes back to the agent --------------------------------------------------


def flags(times: int) -> Any:
    """The check by model: a claim on the free text (`a4`) the first `times` runs, then a pass."""

    async def check(request: Any) -> model_check.Reply:
        check.texts.append([t.value for t in request.texts])  # type: ignore[attr-defined]
        flagged = len(check.texts) <= times  # type: ignore[attr-defined]
        claims = [model_check.ReportedClaim(answer="a4", code="not_in_profile")] if flagged else []
        return model_check.Reply(model_check.Reported(passed=not flagged, claims=claims))

    check.texts = []  # type: ignore[attr-defined]
    return check


def correcting_agent() -> Any:
    inner = review_agent()

    async def go(session: applier.ApplySession, message: str) -> applier.Ran:
        brief = json.loads(message)
        if "correct_answers" not in brief:
            return await inner(session, message)
        inner.briefs.append(brief)
        await session.snapshot()
        text = f"Robots I built, round {len(inner.briefs)}."
        await session.interact("browser_type", {"ref": "e7", "text": text})
        session.ready_at("e9", [])
        return applier.Ran(10, 2)

    go.briefs = inner.briefs  # type: ignore[attr-defined]
    return go


def test_a_flagged_answer_is_corrected_in_the_same_session_then_sent(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_id = scored(db, factory, person_a, stub)
    site = ReviewSite()
    check = flags(1)
    monkeypatch.setattr(a32, "checker", lambda passed: check)
    services_, _, _ = a32.held_session(factory, site, app_id)
    services_.agent = correcting_agent()
    assert a32.go(services_, app_id) == "submitted"
    briefs = services_.agent.briefs  # type: ignore[attr-defined]
    [asked] = [b["correct_answers"] for b in briefs if "correct_answers" in b]
    assert asked == [
        {
            "label": asked[0]["label"],
            "you_typed": "Your robots, my letter.",
            "codes": ["not_in_profile"],
        }
    ]
    assert "Your robots, my letter." in check.texts[0]  # type: ignore[attr-defined]
    assert "Your robots, my letter." not in check.texts[1]  # type: ignore[attr-defined]
    assert len(site.submissions) == 1
    assert kinds(db, app_id).count(by_itself.CORRECT) == 1
    never_waited(db, app_id)


def test_still_flagged_after_two_rounds_ends_failed_and_nothing_is_sent(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_id = scored(db, factory, person_a, stub)
    site = ReviewSite()
    check = flags(10)
    monkeypatch.setattr(a32, "checker", lambda passed: check)
    services_, _, _ = a32.held_session(factory, site, app_id)
    services_.agent = correcting_agent()
    assert a32.go(services_, app_id) == "failed"
    assert len(check.texts) == 1 + by_itself.CORRECTIONS_MAX  # type: ignore[attr-defined]
    assert site.submissions == []
    assert site.gate_clicks == []
    ended = application(db, app_id)
    assert (ended.state, ended.error_code) == (State.failed, "model_check_flagged")
    assert kinds(db, app_id).count(by_itself.CORRECT) == by_itself.CORRECTIONS_MAX
    never_waited(db, app_id)


# --- 5: passing causes start again, rules do not ---------------------------------------------


def end(db: Session, app_id: uuid.UUID, code: str) -> None:
    db.execute(
        sa.update(Application)
        .where(Application.id == app_id)
        .values(state=State.failed, error_code=code)
    )
    db.commit()


def test_a_passing_cause_starts_again_three_times_at_most(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    wake(db, person_a)
    assert tick(factory, stub) == 1
    for code in ("session_lost", "anthropic_busy", "interrupted"):
        [last] = [a for a in applications(db, person_a) if a.state is not State.failed]
        end(db, last.id, code)
        wake(db, person_a)
        assert tick(factory, stub) == 1
        assert marker(db, person_a, person_a.posting_id).application_id != last.id
    [last] = [a for a in applications(db, person_a) if a.state is not State.failed]
    end(db, last.id, "busy")
    wake(db, person_a)
    assert tick(factory, stub) == 0
    assert len(applications(db, person_a)) == 1 + by_itself.RETRIES_MAX


def test_a_refusal_by_a_rule_stays_settled(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    wake(db, person_a)
    assert tick(factory, stub) == 1
    [first] = applications(db, person_a)
    for code in ("company_cap", "full_auto_company", "work_permit", "never_apply_company"):
        end(db, first.id, code)
        wake(db, person_a)
        assert tick(factory, stub) == 0
    assert len(applications(db, person_a)) == 1


def test_the_prompt_part_says_the_rules_with_no_dash() -> None:
    for name in ("apply_by_itself", "name_the_send", "correct_answers"):
        assert f"When your first message has {name}" in applier.BY_ITSELF_PROMPT
    for text in (applier.BY_ITSELF_PROMPT, applier.NOBODY_ASKED):
        assert not any(dash in text for dash in DASHES)
    assert applier.APPLY_AGENT.system_prompt.endswith(applier.BY_ITSELF_PROMPT)


# --- 6: refusals that clear with time start again (orchestrator, 2026-12-20) ------------------


def ended_at(db: Session, app_id: uuid.UUID, code: str, at: Any) -> None:
    db.execute(
        sa.update(Application)
        .where(Application.id == app_id)
        .values(state=State.failed, error_code=code, updated_at=at)
    )
    db.commit()


def pause(db: Session, person: Person, on: bool) -> None:
    db.execute(
        sa.update(ApplySettings).where(ApplySettings.user_id == person.user_id).values(paused=on)
    )
    db.commit()


def last_open(db: Session, person: Person) -> Application:
    [last] = [a for a in applications(db, person) if a.state is not State.failed]
    return last


@pytest.mark.parametrize("code", sorted(by_itself.DAILY))
def test_a_cap_of_the_day_starts_again_a_day_after_and_the_person_stays_due(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str, code: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    wake(db, person_a)
    assert tick(factory, stub) == 1
    ended_at(db, last_open(db, person_a).id, code, AT)
    wake(db, person_a)
    assert tick(factory, stub) == 0
    with factory() as other:
        assert score_start._due(other) != []  # it waits for its day, no new search needed
    early = AT + by_itself.WAIT - timedelta(seconds=1)
    assert score_start.tick(factory, early, stub_base=stub) == 0
    assert score_start.tick(factory, AT + by_itself.WAIT, stub_base=stub) == 1
    assert len(applications(db, person_a)) == 2


@pytest.mark.parametrize("code", ["paused_by_you", "paused", "submit_disabled"])
def test_a_pause_s_end_starts_again_at_once_and_eats_no_retry(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str, code: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    wake(db, person_a)
    assert tick(factory, stub) == 1
    for _ in range(by_itself.WAITS_MAX):
        ended_at(db, last_open(db, person_a).id, code, AT)
        wake(db, person_a)
        assert tick(factory, stub) == 1
    # The passing causes keep their own RETRIES_MAX.
    for _ in range(by_itself.RETRIES_MAX):
        ended_at(db, last_open(db, person_a).id, "session_lost", AT)
        wake(db, person_a)
        assert tick(factory, stub) == 1
    ended_at(db, last_open(db, person_a).id, code, AT)
    wake(db, person_a)
    assert tick(factory, stub) == 0
    assert len(applications(db, person_a)) == 1 + by_itself.WAITS_MAX + by_itself.RETRIES_MAX


def test_the_person_s_pause_holds_the_start_again(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    wake(db, person_a)
    assert tick(factory, stub) == 1
    ended_at(db, last_open(db, person_a).id, "paused_by_you", AT)
    pause(db, person_a, True)
    wake(db, person_a)
    assert tick(factory, stub) == 0
    pause(db, person_a, False)
    assert tick(factory, stub) == 1


def ready_at(
    db: Session, factory: sessionmaker[Session], app_id: uuid.UUID, stub: str, at: Any
) -> None:
    """The item filled `ready` at `at` on A4's modelled form, as A48's `filled` does at AT."""
    agent = FakeAgent(lambda q: (WHY_TEXT, "motivation") if q.label == WHY else ("leave", ""))
    svc = services(factory, run_ashby(), None, agent, stub_base=stub)
    svc.clock.now = at  # type: ignore[attr-defined]
    assert fill(svc, app_id) == "ready"
    answered(db, app_id)


def test_a_waiting_end_marks_the_person_due_and_the_next_item_meets_the_guard(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a, safety_ceiling=1)
    first = filled(db, factory, person_a, stub)
    a11.clicked(db, person_a.user_id, AT, company="Northwind Labs")
    db.commit()
    with factory() as other:
        assert score_start._due(other) == []
    assert job(factory, stub, first, AT + HOUR)[0] == "safety_ceiling"
    assert application(db, first).state is State.failed
    with factory() as other:
        assert [user for user, _ in score_start._due(other)] == [person_a.user_id]
    # The next day's start is a new item; the ceiling holds again that day, so its own
    # decision refuses it the same way, and nothing is sent.
    later = AT + by_itself.WAIT + HOUR
    a11.clicked(db, person_a.user_id, later, company="Contoso Systems")
    db.commit()
    # Its fill staged the posting: the start again finds it there.
    assert db.get(Job, person_a.posting_id).status is JobStatus.staged
    assert score_start.tick(factory, later, stub_base=stub) == 1
    [again] = [
        a
        for a in applications(db, person_a)
        if a.posting_id == person_a.posting_id and a.id != first
    ]
    assert again.mode is Mode.full_auto
    ready_at(db, factory, again.id, stub, later)
    written, form = job(factory, stub, again.id, later + HOUR)
    assert written == "safety_ceiling"
    assert form.gate_clicks == []
    ended = application(db, again.id)
    assert (ended.state, ended.error_code) == (State.failed, "safety_ceiling")
    with factory() as other:
        assert [user for user, _ in score_start._due(other)] == [person_a.user_id]


@pytest.mark.parametrize("code", sorted(by_itself.WAITING))
def test_an_end_of_the_apply_agent_s_run_marks_the_person_due_too(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str, code: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    assert score_start.start_one(db, person_a.user_id, person_a.posting_id, AT, stub) == "started"
    [found] = applications(db, person_a)
    with factory() as other:
        item = other.get(Application, found.id)
        assert item is not None
        # The apply agent's stop (`applier.py`, `run._end`), not `by_itself.hand_over`.
        assert run._end(other, item, State.failed, code, AT) is State.failed
        other.commit()
    with factory() as other:
        assert [user for user, _ in score_start._due(other)] == [person_a.user_id]


def test_a_like_s_end_for_a_pause_marks_nobody_due(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    a32.turn_on(db, person_a)
    db.execute(
        sa.update(ApplySettings)
        .where(ApplySettings.user_id == person_a.user_id)
        .values(score_apply_since=AT - HOUR)
    )
    db.commit()
    app_id = a32.started(db, person_a)
    with factory() as other:
        item = other.get(Application, app_id)
        assert item is not None
        assert item.mode is Mode.full_auto
        run._end(other, item, State.failed, "paused", AT)
        other.commit()
    with factory() as other:
        assert score_start._due(other) == []
    # Nothing starts a Like's item again, so the page promises nothing.
    assert score_start.starts_again_at(db, application(db, app_id), AT) is None


# --- 7: the person's cool down on a role waits for its own end --------------------------------

COOLED = AT - timedelta(days=200)  # past the 180 days of the duplicates rule
COOL_DAYS = 365
FREE = COOLED + timedelta(days=COOL_DAYS)  # `caps.check` still refuses at this very moment


def cool_down(db: Session, person: Person) -> None:
    """The person's cap on Example Robotics: a year before the same role again, which they
    applied to 200 days before AT."""
    a11.cap(db, person.user_id, max_count=5, window_days=30, same_role_days=COOL_DAYS)
    a11.clicked(db, person.user_id, COOLED, title="Applied AI Engineer")
    db.commit()


def generations(db: Session, person: Person) -> int:
    return (
        db.scalar(
            sa.select(sa.func.count(DocumentGeneration.id)).where(
                DocumentGeneration.user_id == person.user_id
            )
        )
        or 0
    )


def test_a_cool_down_refuses_the_start_before_anything_is_spent_and_waits_for_its_end(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    cool_down(db, person_a)
    asked = generations(db, person_a)
    wake(db, person_a)
    assert tick(factory, stub) == 0
    assert marker(db, person_a, person_a.posting_id).outcome == by_itself.COOL_DOWN
    assert [a for a in applications(db, person_a) if a.posting_id == person_a.posting_id] == []
    assert generations(db, person_a) == asked  # no documents asked
    with factory() as other:
        assert score_start._due(other) != []  # due still: it waits for the end, no new search
    for at in (AT + by_itself.WAIT, FREE - timedelta(seconds=1), FREE):
        assert score_start.tick(factory, at, stub_base=stub) == 0
    assert score_start.tick(factory, FREE + timedelta(seconds=1), stub_base=stub) == 1
    started = [a for a in applications(db, person_a) if a.posting_id == person_a.posting_id]
    assert len(started) == 1


def test_a_cool_down_met_at_the_decision_starts_again_at_its_end_never_a_day_after(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    wake(db, person_a)
    assert tick(factory, stub) == 1
    first = last_open(db, person_a)
    # Counted only after the start: the decision is the first to meet it.
    cool_down(db, person_a)
    with factory() as other:
        item = other.get(Application, first.id)
        assert item is not None
        assert by_itself.hand_over(other, item, by_itself.COOL_DOWN, AT) is True
        other.commit()
    for at in (AT + by_itself.WAIT, AT + 7 * by_itself.WAIT, FREE):
        assert score_start.tick(factory, at, stub_base=stub) == 0
    assert len(applications(db, person_a)) == 2  # the first one and the earlier click
    assert score_start.tick(factory, FREE + timedelta(seconds=1), stub_base=stub) == 1


def test_a_cool_down_s_ends_are_not_counted_in_the_waits(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    wake(db, person_a)
    assert tick(factory, stub) == 1
    # The cap was removed since each end: nothing holds, so it starts again at once.
    for _ in range(by_itself.WAITS_MAX + 1):
        ended_at(db, last_open(db, person_a).id, by_itself.COOL_DOWN, AT)
        wake(db, person_a)
        assert tick(factory, stub) == 1
    assert len(applications(db, person_a)) == by_itself.WAITS_MAX + 2


def test_role_free_at_reads_the_caps_as_the_decision_does(db: Session, person_a: Person) -> None:
    def free(at: Any) -> Any:
        return caps.role_free_at(
            db, person_a.user_id, "Example Robotics", "Applied AI Engineer", [("", "")], at
        )

    assert free(AT) is None
    cool_down(db, person_a)
    end = FREE + timedelta(microseconds=1)
    assert free(AT) == end
    assert free(FREE) == end
    assert free(end) is None
    assert (
        caps.role_free_at(
            db, person_a.user_id, "Northwind Labs", "Applied AI Engineer", [("", "")], AT
        )
        is None
    )
    assert (
        caps.role_free_at(
            db, person_a.user_id, "Example Robotics", "Robotics Engineer", [("", "")], AT
        )
        is None
    )


# --- 8: the page's promise, and the fail closed read of the capability ------------------------


def test_starts_again_at_only_for_a_score_item_that_will_start_again(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    wake(db, person_a)
    assert tick(factory, stub) == 1
    first = last_open(db, person_a)
    ended_at(db, first.id, "safety_ceiling", AT)
    found = application(db, first.id)
    assert score_start.starts_again_at(db, found, AT) == AT + by_itself.WAIT
    ended_at(db, first.id, "paused", AT)
    assert score_start.starts_again_at(db, application(db, first.id), AT) == AT
    for code in ("company_cap", "no_capability", "session_lost"):
        ended_at(db, first.id, code, AT)
        assert score_start.starts_again_at(db, application(db, first.id), AT) is None
    ended_at(db, first.id, "safety_ceiling", AT)
    turn_on(db, person_a, threshold=100)  # its score fell below the threshold
    assert score_start.starts_again_at(db, application(db, first.id), AT) is None


def test_starts_again_at_is_none_once_the_waits_are_spent_or_for_an_earlier_item(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    wake(db, person_a)
    assert tick(factory, stub) == 1
    for _ in range(by_itself.WAITS_MAX):
        ended_at(db, last_open(db, person_a).id, "paused", AT)
        wake(db, person_a)
        assert tick(factory, stub) == 1
    last = last_open(db, person_a)
    ended_at(db, last.id, "paused", AT)
    assert score_start.starts_again_at(db, application(db, last.id), AT) is None
    earlier = [a for a in applications(db, person_a) if a.id != last.id]
    assert all(score_start.starts_again_at(db, a, AT) is None for a in earlier)


def test_the_routes_send_starts_again_at(
    api: Api, db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    wake(db, person_a)
    assert tick(factory, stub) == 1
    first = last_open(db, person_a)
    ended_at(db, first.id, "linkedin_daily", AT)
    token = api.login_token(person_a.email)
    listed = api.request("GET", "/api/applications", token=token)
    [item] = [i for i in listed.json()["items"] if i["id"] == str(first.id)]
    assert item["starts_again_at"] is not None
    detail = api.request("GET", f"/api/applications/{first.id}", token=token)
    assert detail.json()["starts_again_at"] == item["starts_again_at"]
    ended_at(db, first.id, "full_auto_company", AT)
    detail = api.request("GET", f"/api/applications/{first.id}", token=token)
    assert detail.json()["starts_again_at"] is None


class Stopping:
    def __init__(self, *codes: str | None) -> None:
        self.codes = list(codes)

    async def __call__(self) -> str | None:
        return self.codes.pop(0) if self.codes else None


def test_a_fail_closed_read_of_the_capability_is_not_a_pause() -> None:
    def session(capability: str | None, *codes: str | None) -> applier.ApplySession:
        return applier.ApplySession(
            tools=None,  # type: ignore[arg-type]
            capability=capability,
            stop=Stopping(*codes),
            arm=None,  # type: ignore[arg-type]
        )

    assert asyncio.run(session(None)._permit()) == applier.NO_CAPABILITY
    odd = session("cap", "maintenance")
    assert asyncio.run(odd._halt()) == applier.NO_CAPABILITY
    assert odd.capability is None
    assert asyncio.run(session("cap", "maintenance")._permit()) == applier.NO_CAPABILITY
    assert asyncio.run(session("cap", "paused")._halt()) == "paused"
    assert asyncio.run(session("cap", "submit_disabled")._permit()) == "submit_disabled"
    assert applier.NO_CAPABILITY not in by_itself.WAITING | by_itself.PASSING
    assert applier.NO_CAPABILITY in applier.ENDS


def test_again_at_reads_every_application() -> None:
    def row(code: str, hours: int = 0, scored: bool = True) -> by_itself.Ended:
        return by_itself.Ended(State.failed, code, scored, AT + timedelta(hours=hours))

    assert by_itself.again_at([]) is None
    assert by_itself.again_at([row("company_cap")]) is None
    assert by_itself.again_at([row("no_capability")]) is None
    assert by_itself.again_at([row("paused", scored=False)]) is None
    assert (
        by_itself.again_at([row("session_lost"), row("safety_ceiling", 2)])
        == AT + timedelta(hours=2) + by_itself.WAIT
    )
    assert by_itself.again_at([row("safety_ceiling", 2), row("paused", 3)]) == AT + timedelta(
        hours=3
    )
    submitted = by_itself.Ended(State.submitted, None, True, AT)
    assert by_itself.again_at([row("paused"), submitted]) is None
    # The cool down: its own end, read from the caps; none holds, at once; never counted.
    cooled = [row(by_itself.COOL_DOWN, 1)]
    assert by_itself.again_at(cooled, AT + timedelta(days=30)) == AT + timedelta(days=30)
    assert by_itself.again_at(cooled) == AT + timedelta(hours=1)
    many = [row(by_itself.COOL_DOWN, n) for n in range(by_itself.WAITS_MAX + 5)]
    assert by_itself.again_at(many) is not None
