"""A37: "Let the assistant apply" (`assistant.let_apply`, `POST /api/applications/{id}/assistant`)
on a real Postgres. A Review first application whose fill named no send and typed nothing on the
site (`submit_not_designated`, a signed out offer page before A37) goes to Review first's apply
agent (A20), which asks for a sign in when needed (A25); the person's Confirm still sends it.
Offered only so, once, never by itself."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.apply import applier, assistant, confirm, gate, run
from app.apply.models import AnswerSource, ApplicationAnswer, Mode, State
from tests.apply.conftest import Person
from tests.apply.test_a5_run import AT, application, events, started

LATER = AT + timedelta(minutes=5)


def parked(
    db: Session,
    person: Person,
    *,
    needs: str = "submit_not_designated",
    filled: int | None = 0,
    unverified: int = 0,
    mode: Mode = Mode.review,
    dry_run: bool = False,
) -> uuid.UUID:
    """An application as the three of production: Review first after a Like, the fill's one field
    the site's search box, left, and no send named."""
    app_id = started(db, person, mode, dry_run)
    found = application(db, app_id)
    found.state, found.needs = State.needs_person, needs
    found.error_code = "unsupported_source"
    if filled is not None:
        run._event(db, found, "filled", AT, filled=filled, unverified=unverified, left=1)
    db.add(
        ApplicationAnswer(
            application_id=app_id,
            user_id=person.user_id,
            field_key="text:search through site content#1",
            label="search through site content",
            kind="text",
            value=None,
            source=AnswerSource.left,
            left_reason="unknown",
            required=False,
        )
    )
    db.commit()
    return app_id


def test_the_parked_application_goes_to_review_firsts_apply_agent(
    db: Session, person_a: Person
) -> None:
    app_id = parked(db, person_a)
    assert assistant.offered(db, application(db, app_id))
    assistant.let_apply(db, person_a.user_id, app_id, LATER)
    db.commit()
    found = application(db, app_id)
    assert (found.state, found.needs, found.error_code) == (State.queued, None, None)
    assert found.mode is Mode.review
    assert confirm.review_agent(db, found)
    assert applier.runs_agent(db, found)
    last = events(db, app_id)[-1]
    assert (last.kind, last.data) == (
        confirm.EVENT,
        {"by": "person", "previous": "submit_not_designated"},
    )
    left = db.scalars(
        sa.select(ApplicationAnswer).where(ApplicationAnswer.application_id == app_id)
    ).all()
    assert left == []
    assert not assistant.offered(db, found)


def test_a_second_click_is_refused_and_moves_nothing(db: Session, person_a: Person) -> None:
    app_id = parked(db, person_a)
    assistant.let_apply(db, person_a.user_id, app_id, LATER)
    db.commit()
    before = len(events(db, app_id))
    with pytest.raises(gate.RefusedError) as refused:
        assistant.let_apply(db, person_a.user_id, app_id, LATER)
    db.rollback()
    assert refused.value.code == "not_for_assistant"
    assert len(events(db, app_id)) == before
    assert application(db, app_id).state is State.queued


@pytest.mark.parametrize(
    "case",
    [
        {"needs": "signin"},
        {"needs": "no_adapter"},
        {"needs": "required_left"},
        {"needs": "submit_not_highlighted"},
        {"filled": 1},
        {"unverified": 1},
        {"filled": None},  # no fill read on record
        {"dry_run": True},
        {"mode": Mode.direct},
        {"mode": Mode.full_auto},
    ],
)
def test_anything_else_is_not_offered_and_refused(
    db: Session, person_a: Person, case: dict
) -> None:
    app_id = parked(db, person_a, **case)
    found = application(db, app_id)
    state, needs = found.state, found.needs
    assert not assistant.offered(db, found)
    with pytest.raises(gate.RefusedError):
        assistant.let_apply(db, person_a.user_id, app_id, LATER)
    db.rollback()
    found = application(db, app_id)
    assert (found.state, found.needs) == (state, needs)
    assert confirm.EVENT not in [e.kind for e in events(db, app_id)]


def test_an_e_mail_application_and_the_agents_own_item_are_not_offered(
    db: Session, person_a: Person
) -> None:
    email = parked(db, person_a)
    found = application(db, email)
    found.ats = "email"
    db.commit()
    assert not assistant.offered(db, found)
    found.ats = "vie"
    run._event(db, found, confirm.EVENT, AT)
    db.commit()
    assert not assistant.offered(db, application(db, email))


@pytest.mark.parametrize(
    "state", [State.ready, State.queued, State.filling, State.failed, State.cancelled]
)
def test_only_a_waiting_application_is_offered(db: Session, person_a: Person, state: State) -> None:
    app_id = parked(db, person_a)
    found = application(db, app_id)
    found.state = state
    db.commit()
    assert not assistant.offered(db, application(db, app_id))


def test_another_persons_application_is_not_found(
    db: Session, person_a: Person, person_b: Person
) -> None:
    app_id = parked(db, person_a)
    with pytest.raises(gate.NotFoundError):
        assistant.let_apply(db, person_b.user_id, app_id, LATER)
    db.rollback()
    assert application(db, app_id).state is State.needs_person


def test_nothing_wakes_a_parked_application_by_itself(db: Session, person_a: Person) -> None:
    # The tick's only wake of parked items (A32, `assistant.wake`) reads `parked()`.
    app_id = parked(db, person_a)
    assert app_id not in {row[0] for row in db.execute(assistant.parked()).all()}
