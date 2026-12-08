"""Relaunch past applications together (apply A40; owner, 2026-12-07: "je veux pouvoir
sélectionner toutes les applications passées (surtout celles qui ont fail) pour les relancer"),
on a real Postgres at head through `POST /api/applications/relaunch`:

- `failed`, `blocked` and `cancelled` start a NEW application on the same posting through the
  Apply button's own path (`likes.on_apply`), in the mode the confirmation chose; the old row
  stays as it was;
- `submit_unknown` goes through its own Try again (`gate.retry`), never a new row;
- every other state is refused with its code, and so is an item whose posting meets a refusal of
  its own Apply click; one refused item does not stop the others;
- another person's application reads as not found; a second call refuses `in_flight`.

Every account is `e2e-*@example.org`; the postings are invented ("Example Robotics" on the fake
Ashby). No browser, no model, no company.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.apply import confirm, gate, likes, relaunch_router, service
from app.apply.models import Application, ApplicationEvent, Mode, State
from app.documents.models import GenerationTrigger, Kind
from tests.apply.conftest import AT, Person
from tests.apply.test_a5_run import events
from tests.apply.test_a6_gate import _password
from tests.apply.test_a12_likes import (
    OWNER_RULE,
    api_app,
    applications,
    form,
    generations,
    never_apply,
    posting,
    stub,
)
from tests.identity.api_helpers import Api

__all__ = ["api_app", "stub"]

RELAUNCH = "/api/applications/relaunch"


def past(
    db: Session,
    person: Person,
    posting_id: uuid.UUID,
    state: State,
    *,
    mode: Mode = Mode.direct,
    **values: Any,
) -> uuid.UUID:
    """An application of `person` on `posting_id`, started as the Apply button starts one, then
    moved to `state` as its run would have left it."""
    stub_base = db.execute(
        sa.text("SELECT url FROM jobs WHERE id = :p"), {"p": posting_id}
    ).scalar_one()
    started = service.start(
        db, person.user_id, posting_id, mode, False, now=AT, stub_base=stub_base.split("/ashby")[0]
    )
    clicked = state in (State.submitting, State.submit_unknown, State.submitted)
    db.execute(
        sa.update(Application)
        .where(Application.id == started.application.id)
        .values(state=state, submitted_at=AT if clicked else None, **values)
    )
    db.commit()
    return started.application.id


def said_sent(db: Session, application_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """The apply agent's act on a submit element (A19's `agent_submit`)."""
    db.add(
        ApplicationEvent(
            application_id=application_id, user_id=user_id, at=AT, kind="agent_submit", data={}
        )
    )
    db.commit()


class Signed:
    def __init__(self, client: TestClient, person: Person) -> None:
        self.api = Api(client)
        self.token = self.api.login_token(person.email)

    def relaunch(self, *ids: uuid.UUID, mode: str = "direct") -> Any:
        return self.api.post(
            RELAUNCH,
            token=self.token,
            json={"application_ids": [str(one) for one in ids], "mode": mode},
        )

    def ok(self, *ids: uuid.UUID, mode: str = "direct") -> dict[str, Any]:
        response = self.relaunch(*ids, mode=mode)
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"
        return response.json()


def by_id(answer: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {one["application_id"]: one for one in answer["results"]}


def row(db: Session, application_id: uuid.UUID | str) -> Application:
    db.expire_all()
    found = db.get(Application, uuid.UUID(str(application_id)))
    assert found is not None
    return found


@pytest.fixture
def spied(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[Any]]:
    """What each item hands to the Apply button's start and to the Try again."""
    calls: dict[str, list[Any]] = {"on_apply": [], "retry": []}
    real_apply, real_retry = likes.on_apply, gate.retry

    def on_apply(db: Session, user_id: uuid.UUID, posting_id: uuid.UUID, mode: Mode, *a, **kw):
        calls["on_apply"].append((posting_id, mode, kw["agent_review"]))
        return real_apply(db, user_id, posting_id, mode, *a, **kw)

    def retry(db: Session, user_id: uuid.UUID, application_id: uuid.UUID, *a, **kw):
        calls["retry"].append(application_id)
        return real_retry(db, user_id, application_id, *a, **kw)

    monkeypatch.setattr(likes, "on_apply", on_apply)
    monkeypatch.setattr(gate, "retry", retry)
    return calls


def test_each_state_relaunches_as_the_owner_decided(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    api_app: FastAPI,
    spied: dict[str, list[Any]],
) -> None:
    _password(factory, person_a)
    user = person_a.user_id
    jobs = {
        state: posting(db, user, form(stub), title=f"{state.value} Engineer")
        for state in (
            State.failed,
            State.blocked,
            State.cancelled,
            State.submit_unknown,
            State.submitted,
            State.posting_closed,
            State.rehearsed,
            State.refused_by_site,
            State.queued,
            State.needs_person,
            State.ready,
            State.held,
            State.submitting,
        )
    }
    ids = {state: past(db, person_a, job, state) for state, job in jobs.items()}
    said_sent(db, ids[State.submit_unknown], user)
    with TestClient(api_app, follow_redirects=False) as client:
        answer = Signed(client, person_a).ok(*ids.values())

    results = by_id(answer)
    assert [one["application_id"] for one in answer["results"]] == [str(i) for i in ids.values()]
    assert (answer["started"], answer["refused"]) == (4, 9)
    for state in (State.failed, State.blocked, State.cancelled):
        result = results[str(ids[state])]
        assert (result["started"], result["how"]) == (True, "new"), result
        assert result["started_id"] != str(ids[state])
        new = row(db, result["started_id"])
        assert (new.posting_id, new.mode, new.state) == (jobs[state], Mode.direct, State.queued)
        # The old row stays as history.
        assert row(db, ids[state]).state is state
        assert [e.kind for e in events(db, new.id)] == ["created", "apply_click"]
    # The Apply button's own start, with what the button passes, for each new one alone.
    assert spied["on_apply"] == [
        (jobs[state], Mode.direct, True) for state in (State.failed, State.blocked, State.cancelled)
    ]

    unknown = results[str(ids[State.submit_unknown])]
    assert (unknown["started"], unknown["how"]) == (True, "retry"), unknown
    assert unknown["started_id"] == str(ids[State.submit_unknown])
    assert spied["retry"] == [ids[State.submit_unknown]]
    # The apply agent's own Try again: one more run that looks for the earlier send first.
    assert row(db, ids[State.submit_unknown]).state is State.queued
    assert events(db, ids[State.submit_unknown])[-1].kind == "retry"
    assert sum(1 for a in applications(db, user) if a.posting_id == jobs[State.submit_unknown]) == 1

    refused = {
        state: (results[str(ids[state])]["code"], results[str(ids[state])]["detail"])
        for state in ids
        if not results[str(ids[state])]["started"]
    }
    assert refused == {
        State.submitted: ("submitted", relaunch_router.SENTENCES["submitted"]),
        State.posting_closed: ("not_relaunchable", relaunch_router.SENTENCES["not_relaunchable"]),
        State.rehearsed: ("not_relaunchable", relaunch_router.SENTENCES["not_relaunchable"]),
        State.refused_by_site: ("not_relaunchable", relaunch_router.SENTENCES["not_relaunchable"]),
        State.queued: ("in_flight", relaunch_router.SENTENCES["in_flight"]),
        State.needs_person: ("in_flight", relaunch_router.SENTENCES["in_flight"]),
        State.ready: ("in_flight", relaunch_router.SENTENCES["in_flight"]),
        State.held: ("in_flight", relaunch_router.SENTENCES["in_flight"]),
        State.submitting: ("in_flight", relaunch_router.SENTENCES["in_flight"]),
    }
    for state in refused:
        assert row(db, ids[state]).state is state
    # 13 rows before, the three new ones after; no other row.
    assert len(applications(db, user)) == 16


def test_review_first_is_the_apply_agent_s_and_the_documents_are_asked_first(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    api_app: FastAPI,
) -> None:
    _password(factory, person_a)
    user = person_a.user_id
    bare = posting(db, user, form(stub), title="ML Engineer", kinds=())
    old = past(db, person_a, bare, State.blocked, error_code="documents_not_written")
    with TestClient(api_app, follow_redirects=False) as client:
        result = Signed(client, person_a).ok(old, mode="review")["results"][0]

    assert (result["started"], result["mode"]) == (True, "review"), result
    new = row(db, result["started_id"])
    assert new.mode is Mode.review
    kinds = [e.kind for e in events(db, new.id)]
    # As the Apply button with the review box ticked: Review first's apply agent (A20).
    assert kinds == ["created", "documents_asked", confirm.EVENT]
    # The CV and the letter it lacks are asked as the button's click asks them.
    asked = generations(db, bare)
    assert [kind for kind, _ in asked] == [Kind.cv]
    assert asked[0][1].trigger is GenerationTrigger.click


def test_the_refusals_of_the_apply_click_hold_and_one_does_not_stop_the_others(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    api_app: FastAPI,
) -> None:
    _password(factory, person_a)
    user = person_a.user_id
    cyber = posting(db, user, form(stub), title="Cybersecurity Engineer")
    applied = posting(db, user, form(stub), title="Platform Engineer")
    busy = posting(db, user, form(stub), title="Fleet Engineer")
    unknown = posting(db, user, form(stub), title="Robot Engineer")
    good = posting(db, user, form(stub), title="Robotics Engineer")
    ids = [
        past(db, person_a, cyber, State.failed),
        past(db, person_a, applied, State.cancelled),
        past(db, person_a, busy, State.failed),
        past(db, person_a, unknown, State.failed),
        past(db, person_a, good, State.failed),
    ]
    # Since: a never apply rule, marked applied, another attempt under way, another that may
    # have been sent.
    never_apply(db, user, OWNER_RULE)
    db.execute(sa.text("UPDATE jobs SET status = 'applied' WHERE id = :p"), {"p": applied})
    db.commit()
    live = past(db, person_a, busy, State.filling)
    maybe = past(db, person_a, unknown, State.submit_unknown)
    with TestClient(api_app, follow_redirects=False) as client:
        answer = Signed(client, person_a).ok(*ids)

    codes = [(one["started"], one["code"]) for one in answer["results"]]
    assert codes == [
        (False, "never_apply_role"),
        (False, "already_applied"),
        (False, "in_flight"),
        (False, "submit_unknown"),
        (True, None),
    ]
    assert answer["results"][0]["detail"] == likes.sentence("never_apply_role")
    assert answer["results"][3]["detail"] == likes.sentence("submit_unknown")
    assert row(db, live).state is State.filling
    assert row(db, maybe).state is State.submit_unknown
    started = [a for a in applications(db, user) if a.id not in (*ids, live, maybe)]
    assert [a.posting_id for a in started] == [good]


def test_a_second_call_refuses_in_flight_and_starts_nothing(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    api_app: FastAPI,
) -> None:
    _password(factory, person_a)
    user = person_a.user_id
    failed = past(db, person_a, posting(db, user, form(stub), title="ML Engineer"), State.failed)
    job = posting(db, user, form(stub), title="Data Engineer")
    unknown = past(db, person_a, job, State.submit_unknown)
    said_sent(db, unknown, user)
    with TestClient(api_app, follow_redirects=False) as client:
        signed = Signed(client, person_a)
        first = signed.ok(failed, unknown)
        count = len(applications(db, user))
        second = signed.ok(failed, unknown)

    assert first["started"] == 2
    assert [(one["started"], one["code"]) for one in second["results"]] == [
        (False, "in_flight"),
        (False, "in_flight"),
    ]
    assert len(applications(db, user)) == count == 3
    assert [e.kind for e in events(db, unknown)].count("retry") == 1


def test_two_applications_of_one_posting_start_once(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    api_app: FastAPI,
) -> None:
    _password(factory, person_a)
    job = posting(db, person_a.user_id, form(stub))
    older = past(db, person_a, job, State.failed)
    newer = past(db, person_a, job, State.cancelled)
    with TestClient(api_app, follow_redirects=False) as client:
        answer = Signed(client, person_a).ok(newer, older)

    assert [(one["started"], one["code"]) for one in answer["results"]] == [
        (True, None),
        (False, "in_flight"),
    ]


def test_another_person_s_application_reads_as_not_found(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    person_b: Person,
    stub: str,
    api_app: FastAPI,
) -> None:
    _password(factory, person_a, person_b)
    theirs = past(db, person_b, posting(db, person_b.user_id, form(stub)), State.failed)
    their_unknown = past(
        db, person_b, posting(db, person_b.user_id, form(stub)), State.submit_unknown
    )
    mine = past(db, person_a, posting(db, person_a.user_id, form(stub)), State.failed)
    with TestClient(api_app, follow_redirects=False) as client:
        answer = Signed(client, person_a).ok(theirs, their_unknown, mine, uuid.uuid4())

    assert [(one["started"], one["code"]) for one in answer["results"]] == [
        (False, "not_found"),
        (False, "not_found"),
        (True, None),
        (False, "not_found"),
    ]
    assert answer["results"][0]["detail"] == relaunch_router.SENTENCES["not_found"]
    assert row(db, theirs).state is State.failed
    assert row(db, their_unknown).state is State.submit_unknown
    assert len(applications(db, person_b.user_id)) == 2
    assert len(applications(db, person_a.user_id)) == 2


def test_the_request_is_bounded_and_needs_a_session(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    api_app: FastAPI,
) -> None:
    _password(factory, person_a)
    one = uuid.uuid4()
    with TestClient(api_app, follow_redirects=False) as client:
        signed = Signed(client, person_a)
        assert signed.relaunch(one, one).status_code == 422
        many = [uuid.uuid4() for _ in range(relaunch_router.LIMIT + 1)]
        assert signed.relaunch(*many).status_code == 422
        assert signed.relaunch(one, mode="full_auto").status_code == 422
        assert signed.relaunch(one, mode="manual").status_code == 422
        response = Api(client).post(
            RELAUNCH, json={"application_ids": [str(one)], "mode": "direct"}
        )
        assert response.status_code in (401, 403)
