"""Agents A15 in apply: while the person's credential waits for the reset of its Claude session or
spend limit, an application whose apply agent was refused waits until that reset, counting no
attempt and no try, however often; the tick takes no lease for the person's applications until
then, a friend's go on; the application says when it resumes (`resumes_at`). The agent is
scripted (`applier.Ran`), as in test_871_anthropic_busy.py."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app.agents.crypto import Keyring
from app.agents.models import ModelCredential
from app.apply import applier, failures, router
from app.apply.models import Mode, State
from tests.agents.conftest import new_key
from tests.agents.run_helpers import save_credential
from tests.apply.conftest import AT, Person
from tests.apply.test_871_anthropic_busy import ready_for_the_tick, retries
from tests.apply.test_a5_run import application, started
from tests.apply.test_a19_applier import Site, apply, svc

BUSY = failures.ANTHROPIC_BUSY
RESET = AT + timedelta(hours=5)


def refused() -> Any:
    async def go(session: applier.ApplySession, message: str) -> applier.Ran:
        return applier.Ran(stopped=BUSY)

    return go


def _limit(factory: sessionmaker[Session], user: uuid.UUID, until: datetime | None) -> None:
    with factory() as db:
        if db.get(ModelCredential, user) is None:
            db.close()
            save_credential(factory, Keyring.from_text(new_key()), user)
    with factory() as db:
        db.execute(
            sa.update(ModelCredential)
            .where(ModelCredential.user_id == user)
            .values(limited_until=until)
        )
        db.commit()


def test_a_refused_application_waits_for_the_reset_and_counts_no_attempt(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = started(db, person_a, Mode.direct)
    _limit(factory, person_a.user_id, RESET)
    before = application(db, app_id).attempt
    # Six refusals, past A13's four tries: each waits for the reset, none is an attempt.
    for _ in range(6):
        assert apply(svc(factory, Site(), refused()), app_id) == "queued"
        found = application(db, app_id)
        assert (found.state, found.needs, found.error_code) == (State.queued, "retry", BUSY)
        assert found.attempt == before
        last = retries(db, app_id)[-1]
        assert (last["due"], last["limit"], last["attempt"]) == (RESET.isoformat(), True, before)
    # Then the limit is over: a busy refusal follows the agents' plan from its first try.
    _limit(factory, person_a.user_id, None)
    assert apply(svc(factory, Site(), refused()), app_id) == "queued"
    last = retries(db, app_id)[-1]
    assert (last["delay_s"], last["limit"]) == (30, False)


def test_the_tick_takes_no_lease_for_a_held_person_until_the_reset_and_a_friend_s_go_on(
    db: Session, factory: sessionmaker[Session], person_a: Person, person_b: Person
) -> None:
    mine = started(db, person_a, Mode.direct)
    theirs = started(db, person_b, Mode.direct)
    _limit(factory, person_a.user_id, RESET)
    _limit(factory, person_b.user_id, None)
    assert not ready_for_the_tick(db, mine, RESET - timedelta(seconds=1))
    assert ready_for_the_tick(db, mine, RESET)
    assert ready_for_the_tick(db, theirs, AT)


def test_a_queued_application_says_when_it_resumes(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = started(db, person_a, Mode.direct)
    _limit(factory, person_a.user_id, RESET)
    found = application(db, app_id)
    assert router.resumes_at(db, found, AT) == RESET
    assert router.resumes_at(db, found, RESET) is None
    _limit(factory, person_a.user_id, None)
    assert router.resumes_at(db, found, AT) is None
