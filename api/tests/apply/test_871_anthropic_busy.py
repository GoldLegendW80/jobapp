"""Issue #871 in apply: the apply agent's run Anthropic refused as busy before any act waits the
agents' plan (30 s, 2 then 8 minutes, or Anthropic's own delay; 4 tries in 30 minutes) with its
own code `anthropic_busy`, never `error`; a refused Try again after a possible send stays
`submit_unknown`. The agent is scripted (`applier.Ran`), as the runtime applier's `ran_of` reads
a run the fake backend refused (tests/apply/test_a13_agent_busy.py)."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app.apply import applier, failures, run
from app.apply.models import Application, Mode, State
from tests.apply.conftest import AT, Person
from tests.apply.test_a5_run import application, events, started
from tests.apply.test_a19_applier import Site, agent, apply, svc

BUSY = failures.ANTHROPIC_BUSY


def refused(retry_at: datetime | None = None) -> Any:
    async def go(session: applier.ApplySession, message: str) -> applier.Ran:
        return applier.Ran(stopped=BUSY, retry_at=retry_at)

    return go


def retries(db: Session, app_id: uuid.UUID) -> list[dict[str, Any]]:
    return [dict(e.data) for e in events(db, app_id) if e.kind == "retry"]


def ready_for_the_tick(db: Session, app_id: uuid.UUID, at: datetime) -> bool:
    db.expire_all()
    found = db.scalar(
        sa.select(Application.id).where(Application.id == app_id, run.waiting_for_fill(at))
    )
    return found is not None


def test_refused_for_ever_waits_the_plan_then_fails_with_its_own_code(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = started(db, person_a, Mode.direct)
    for delay in (30, 120, 480):
        assert apply(svc(factory, Site(), refused()), app_id) == "queued"
        found = application(db, app_id)
        assert (found.state, found.needs, found.error_code) == (State.queued, "retry", BUSY)
        last = retries(db, app_id)[-1]
        assert (last["code"], last["delay_s"]) == (BUSY, delay)
        due = datetime.fromisoformat(last["due"])
        # The tick leaves it until its own due, never the fill's 10 minutes.
        assert not ready_for_the_tick(db, app_id, due - timedelta(seconds=1))
        assert ready_for_the_tick(db, app_id, due)
    # The fourth refusal: the tries are used up, it ends with its own code, never `error`.
    assert apply(svc(factory, Site(), refused()), app_id) == "failed"
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.failed, BUSY)
    ended = [e.data for e in events(db, app_id) if e.kind == "ended"]
    assert ended[-1]["code"] == BUSY
    assert len(retries(db, app_id)) == 3


def test_refused_three_times_then_sent_leaves_no_failure(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = started(db, person_a, Mode.direct)
    for _ in range(3):
        assert apply(svc(factory, Site(), refused()), app_id) == "queued"
    assert apply(svc(factory, Site(), agent()), app_id) == "submitted"
    found = application(db, app_id)
    assert (found.state, found.needs, found.error_code) == (State.submitted, None, None)
    assert "ended" not in [e.kind for e in events(db, app_id)]


def test_anthropic_s_own_delay_is_the_wait(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = started(db, person_a, Mode.direct)
    told = AT + timedelta(seconds=200)
    assert apply(svc(factory, Site(), refused(told)), app_id) == "queued"
    assert datetime.fromisoformat(retries(db, app_id)[-1]["due"]) == told
    # Past the agents' longest delay (10 minutes), the wait is that delay.
    far = AT + timedelta(hours=3)
    assert apply(svc(factory, Site(), refused(far)), app_id) == "queued"
    last = retries(db, app_id)[-1]
    assert last["delay_s"] == 600


def test_refused_after_an_act_is_never_queued_again(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    async def acted(session: applier.ApplySession, message: str) -> applier.Ran:
        await session.navigate("https://jobs.example.org/apply")
        return applier.Ran(stopped=BUSY)

    app_id = started(db, person_a, Mode.direct)
    assert apply(svc(factory, Site(), acted), app_id) == "failed"
    assert retries(db, app_id) == []
    assert application(db, app_id).error_code == BUSY


async def _broke(session: applier.ApplySession, message: str) -> applier.Ran:
    return applier.Ran(stopped="error")


@pytest.mark.parametrize(("script", "code"), [(refused(), BUSY), (_broke, "error")],
                         ids=["refused as busy", "any other failure"])  # fmt: skip
def test_a_failed_try_again_after_a_possible_send_stays_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person, script: Any, code: str
) -> None:
    """The measure of 2026-12-01: `submit_unknown`, the person's Try again refused in 2 s, then
    `failed` with `submitted_at` set. It stays `submit_unknown` with the run's code, and a
    refusal after a possible send is not queued again by itself."""
    app_id = started(db, person_a, Mode.direct)
    db.execute(sa.update(Application).where(Application.id == app_id).values(submitted_at=AT))
    db.commit()
    assert apply(svc(factory, Site(), script), app_id) == "submit_unknown"
    found = application(db, app_id)
    assert (found.state, found.error_code, found.submitted_at) == (State.submit_unknown, code, AT)
    assert retries(db, app_id) == []
    last = events(db, app_id)[-1]
    assert (last.kind, last.data["code"], last.data["still_unknown"]) == (
        "submit_unknown",
        code,
        True,
    )


def test_the_busy_wait_of_review_first_s_agent_is_the_same_plan(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    from tests.apply.test_a20_review_first import ReviewSite, ticked
    from tests.apply.test_a20_review_first import run as run_review

    app_id = ticked(db, person_a)
    assert run_review(svc(factory, ReviewSite(), refused()), app_id) == "queued"
    found = application(db, app_id)
    assert (found.state, found.needs, found.error_code) == (State.queued, "retry", BUSY)
    assert retries(db, app_id)[-1]["delay_s"] == 30


@pytest.mark.parametrize("state", [State.approved, State.held])
@pytest.mark.parametrize("how", ["lost", "changed"])
def test_a_gate_end_after_a_kept_possible_send_stays_maybe_sent(
    db: Session, person_a: Person, state: State, how: str
) -> None:
    """The person's Try again kept `submitted_at`, the gate approved (`approved`, or `held` in
    Full auto): a lost session or a changed form ends `submit_unknown`, never a refused move."""
    from app.apply import confirm

    app_id = started(db, person_a, Mode.review)
    db.execute(
        sa.update(Application)
        .where(Application.id == app_id)
        .values(state=state, submitted_at=AT, needs="retry")
    )
    db.commit()
    if how == "lost":
        assert confirm.lost(db, application(db, app_id), AT) == "submit_unknown"
        code = "session_lost"
    else:
        assert confirm._changed(db, app_id, AT) == "form_changed"
        code = "form_changed"
    db.commit()
    found = application(db, app_id)
    assert (found.state, found.error_code, found.needs) == (State.submit_unknown, code, None)
    assert found.submitted_at == AT


def test_documents_of_reports_the_state_it_ended(
    db: Session, person_a: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_id = started(db, person_a, Mode.direct)
    db.execute(sa.update(Application).where(Application.id == app_id).values(submitted_at=AT))
    db.commit()
    end = run.DocumentsEnd(State.failed, "no_documents")
    monkeypatch.setattr(run, "documents_step", lambda *a, **k: end)
    assert run.documents_of(db, application(db, app_id), AT) == "submit_unknown"
