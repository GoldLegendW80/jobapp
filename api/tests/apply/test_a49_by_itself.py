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
from tests.apply import test_a32_full_auto_assistant as a32
from tests.apply.conftest import AT, Person
from tests.apply.test_a5_run import application, located
from tests.apply.test_a6_gate import stub
from tests.apply.test_a20_review_first import ReviewSite, review_agent
from tests.apply.test_a48_score_start import (
    applications,
    bare_posting,
    marker,
    rate,
    tick,
    turn_on,
    wake,
)

__all__ = ["stub"]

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
    def __init__(self, paused: bool = False) -> None:
        self.paused = paused

    async def enqueue_job(self, *args: Any, **kwargs: Any) -> None:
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
    db: Session, factory: sessionmaker[Session], person_a: Person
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
        run.finish(other, found.id, run.Result(State.needs_person, needs="signin"), AT, AT)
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
        assert run.finish(other, found.id, result, AT, AT) == "ready"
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


def test_a_waiting_end_marks_the_person_due_and_the_next_item_meets_the_guard(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    located(db, person_a)
    rate(db, person_a.posting_id)
    assert score_start.start_one(db, person_a.user_id, person_a.posting_id, AT, stub) == "started"
    [found] = applications(db, person_a)
    with factory() as other:
        assert score_start._due(other) == []
    with factory() as other:
        item = other.get(Application, found.id)
        assert item is not None
        assert run.begin(other, found.id, AT)
        other.commit()
    with factory() as other:
        item = other.get(Application, found.id)
        assert item is not None
        assert by_itself.hand_over(other, item, "safety_ceiling", AT) is True
        other.commit()
    assert application(db, found.id).state is State.failed
    with factory() as other:
        assert [user for user, _ in score_start._due(other)] == [person_a.user_id]
    # The start again is a new item, decided again by the same guards (caps.check).
    later = AT + by_itself.WAIT
    assert score_start.tick(factory, later, stub_base=stub) == 1
    again = last_open(db, person_a)
    assert again.id != found.id
    assert again.mode is Mode.full_auto


def test_again_at_reads_every_application() -> None:
    def row(code: str, hours: int = 0, scored: bool = True) -> by_itself.Ended:
        return by_itself.Ended(State.failed, code, scored, AT + timedelta(hours=hours))

    assert by_itself.again_at([]) is None
    assert by_itself.again_at([row("company_cap")]) is None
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
