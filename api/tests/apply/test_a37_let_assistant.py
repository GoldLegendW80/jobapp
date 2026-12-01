"""A37 (issue #963), item 3: "Let the assistant apply" on a Review first application the adapters'
fill left `needs_person` with `submit_not_designated` and nothing filled. The person's click makes
it Review first's agent item (A20) and `queued`; it ends on the person's Confirm as every such
item. Nothing wakes it by itself."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.apply import applier, assistant, confirm, gate, run, service
from app.apply.models import AnswerSource, ApplicationAnswer, Mode, State
from app.main import create_app
from tests.apply.a6_support import FakeQueue
from tests.apply.conftest import AT, Person
from tests.apply.test_a5_run import application, located
from tests.apply.test_a6_gate import _password
from tests.apply.test_a12_likes import SECRET_KEY
from tests.apply.test_a32_full_auto_assistant import kinds
from tests.conftest import make_settings
from tests.identity.api_helpers import Api


def stuck(
    db: Session,
    factory: sessionmaker[Session],
    person: Person,
    rows=(),
    needs="submit_not_designated",
) -> uuid.UUID:
    located(db, person)
    app_id = service.start(
        db, person.user_id, person.posting_id, Mode.review, False, now=AT
    ).application.id
    db.commit()
    with factory() as one:
        assert run.begin(one, app_id, AT)
        one.commit()
    with factory() as one:
        result = run.Result(State.needs_person, needs=needs)
        assert run.finish(one, app_id, result, AT, AT) == "needs_person"
        for key, source, value in rows:
            one.add(
                ApplicationAnswer(
                    application_id=app_id,
                    user_id=person.user_id,
                    field_key=key,
                    label=key,
                    kind="text",
                    value=value,
                    source=source,
                )
            )
        one.commit()
    return app_id


# The production case: the site's search box left, which one person answered on the card.
LEFT = ("search", AnswerSource.left, None)
ANSWERED = ("search", AnswerSource.person, "robotics")


@pytest.mark.parametrize("rows", [(), (LEFT,), (ANSWERED,)])
def test_the_click_hands_it_to_review_firsts_agent(
    db: Session, factory: sessionmaker[Session], person_a: Person, rows
) -> None:
    app_id = stuck(db, factory, person_a, rows)
    found = application(db, app_id)
    assert assistant.offers_agent(db, found)
    assert not applier.runs_agent(db, found)
    assistant.let_apply(db, person_a.user_id, app_id, AT + timedelta(minutes=1))
    db.commit()
    found = application(db, app_id)
    assert (found.state, found.needs, found.mode) == (State.queued, None, Mode.review)
    assert applier.runs_agent(db, found)
    assert confirm.review_agent(db, found)
    assert kinds(db, app_id).count(confirm.EVENT) == 1


def test_a_fill_that_put_something_in_the_form_is_refused(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = stuck(db, factory, person_a, [("first_name", AnswerSource.identity, "Ada")])
    assert not assistant.offers_agent(db, application(db, app_id))
    with pytest.raises(gate.RefusedError) as refused:
        assistant.let_apply(db, person_a.user_id, app_id, AT)
    assert refused.value.code == "filled_already"
    db.rollback()
    assert application(db, app_id).state is State.needs_person


@pytest.mark.parametrize("needs", ["signin", "required_left", "form_changed", "no_adapter"])
def test_another_wait_is_refused(
    db: Session, factory: sessionmaker[Session], person_a: Person, needs: str
) -> None:
    app_id = stuck(db, factory, person_a, needs=needs)
    assert not assistant.offers_agent(db, application(db, app_id))
    with pytest.raises(gate.RefusedError) as refused:
        assistant.let_apply(db, person_a.user_id, app_id, AT)
    assert refused.value.code == "not_stuck"
    db.rollback()
    assert application(db, app_id).needs == needs


def test_a_second_click_and_another_persons_click_change_nothing(
    db: Session, factory: sessionmaker[Session], person_a: Person, person_b: Person
) -> None:
    app_id = stuck(db, factory, person_a)
    with pytest.raises(gate.NotFoundError):
        assistant.let_apply(db, person_b.user_id, app_id, AT)
    db.rollback()
    assistant.let_apply(db, person_a.user_id, app_id, AT)
    db.commit()
    with pytest.raises(gate.RefusedError) as refused:
        assistant.let_apply(db, person_a.user_id, app_id, AT)
    assert refused.value.code == "not_stuck"
    db.rollback()
    assert kinds(db, app_id).count(confirm.EVENT) == 1


def test_nothing_wakes_it_by_itself(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = stuck(db, factory, person_a)
    assistant.wake(factory, AT + timedelta(days=1))
    found = application(db, app_id)
    assert (found.state, found.needs) == (State.needs_person, "submit_not_designated")


@pytest.fixture
def api_app(migrated_url: str, forms_base_url: str) -> FastAPI:
    settings = make_settings(
        migrated_url, secret_key=SECRET_KEY, apply_stub_base_url=forms_base_url
    )
    app = create_app(settings, clock=lambda: AT)
    app.state.queue = FakeQueue()
    return app


def test_the_pages_offer_it_and_the_route_takes_it(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    api_app: FastAPI,
) -> None:
    """The detail and the queue say `offers_assistant` for the stuck item with nothing filled;
    the click answers the application as `queued`, and a second one is 409 `not_stuck`."""
    app_id = stuck(db, factory, person_a, (LEFT,))
    _password(factory, person_a)
    with TestClient(api_app, follow_redirects=False) as client:
        api = Api(client)
        token = api.login_token(person_a.email)
        assert api.get(f"/api/applications/{app_id}", token=token).json()["offers_assistant"]
        queue = api.get("/api/apply/queue", token=token).json()["items"]
        assert [i["offers_assistant"] for i in queue if i["id"] == str(app_id)] == [True]
        taken = api.post(f"/api/applications/{app_id}/assistant", token=token)
        assert (taken.status_code, taken.json()["state"]) == (200, "queued")
        # The run starts at once, not at the next tick; a second click enqueues nothing more.
        assert [e[:2] for e in api_app.state.queue.enqueued] == [("apply_fill", (str(app_id),))]
        assert not api.get(f"/api/applications/{app_id}", token=token).json()["offers_assistant"]
        again = api.post(f"/api/applications/{app_id}/assistant", token=token)
        assert (again.status_code, again.json()["code"]) == (409, "not_stuck")
        assert len(api_app.state.queue.enqueued) == 1
