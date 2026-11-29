"""A `submit_unknown` application says what its run recorded, and offers the one click that fits
(A30, issue #911), on a real Postgres. The case is read from the run's records (`send_doubt`):
the agent's own report of its send click after the arm, or its one wait at a sign in or an
account that nobody answered; anything else, a report missing included, keeps both actions. The
first case's one click, "It was not sent, try again", is the person's Try again under the gate's
locks once the duplicates a new Apply meets are read: the same state and events as Try again by
hand, and a next run that looks on the site first. The fakes are A27's sites."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.apply import applier, gate, run, send_doubt, submit
from app.apply.models import Application, Mode, State
from app.jobs.models import Job, JobStatus
from app.main import create_app
from tests.apply.a6_support import FakeQueue
from tests.apply.conftest import AT, Person
from tests.apply.test_a5_run import application, events, started
from tests.apply.test_a6_gate import _password
from tests.apply.test_a12_likes import SECRET_KEY
from tests.apply.test_a19_applier import Stop
from tests.apply.test_a27_unknown_only_after_the_click import (
    BUTTON,
    OFFER,
    WALL,
    Board,
    clicks,
    go,
    svc,
)
from tests.conftest import make_settings
from tests.identity.api_helpers import Api

SAID, WAITED, MAY = send_doubt.SAID_NOT_SENT, send_doubt.WAITED_AT_WALL, send_doubt.MAY_HAVE_SENT
APPLY_TO_WALL = {
    OFFER: '- heading "Robotics Engineer, Example Robotics" [level=1]\n- button "Apply" [ref=e2]',
    WALL: '- heading "Create an account to apply" [level=1]\n'
    '- textbox "Email" [ref=e3]\n- textbox "Password" [ref=e4]\n'
    '- button "Create account" [ref=e5]',
}
WHY = "The Apply button did nothing and no form opened."


@pytest.fixture
def api_app(migrated_url: str, forms_base_url: str) -> FastAPI:
    settings = make_settings(
        migrated_url, secret_key=SECRET_KEY, apply_stub_base_url=forms_base_url
    )
    app = create_app(settings, clock=lambda: AT)
    app.state.queue = FakeQueue()
    return app


def button(sends: bool = False) -> Board:
    """The posting's own Apply, a button browserd marks; `sends`: a one click apply."""
    marked = frozenset({"e2"})
    return Board(BUTTON, marked=marked, sends=marked if sends else frozenset())


def case(db: Session, app_id: uuid.UUID) -> str | None:
    return send_doubt.case_of(db, application(db, app_id))


def unknown(
    db: Session,
    factory: sessionmaker[Session],
    person: Person,
    script: Any,
    site: Board | None = None,
) -> uuid.UUID:
    app_id = started(db, person, Mode.direct)
    assert go(svc(factory, site or button(), script), app_id) == "submit_unknown"
    return app_id


def said(db: Session, app_id: uuid.UUID) -> list[tuple[str, dict[str, Any]]]:
    return [(e.kind, e.data) for e in events(db, app_id)]


# --- the case, from what the run recorded --------------------------------------------------------


@pytest.mark.parametrize(
    ("site", "script", "code", "expected"),
    [
        ("button", clicks("e2", sent="no", why=WHY), "no_confirmation", SAID),
        ("button", clicks("e2", sent="yes", why="I clicked Apply."), "no_confirmation", MAY),
        ("button", clicks("e2", sent="unsure", why=WHY), "no_confirmation", MAY),
        ("wall", clicks("e2", ask="account"), applier.PERSON_LATE, WAITED),
        ("wall", clicks("e2", ask="signin"), applier.PERSON_LATE, WAITED),
        ("wall", clicks("e2", ask="code"), applier.PERSON_LATE, MAY),
        ("wall", clicks("e2", ask="other"), applier.PERSON_LATE, MAY),
        ("button", clicks("e2", crash=True), "interrupted", MAY),
        ("button", clicks(sent="yes", why="I clicked Send."), "send_clicked", MAY),
        ("button", clicks(sent="unsure", why=WHY), "send_unsure", MAY),
    ],
    ids=[
        "said_no",
        "said_yes",
        "unsure",
        "account",
        "signin",
        "code",
        "other",
        "crash",
        "yes_before_the_arm",
        "unsure_before_the_arm",
    ],
)
def test_the_case_is_the_run_s_own_record(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    site: str,
    script: Any,
    code: str,
    expected: str,
) -> None:
    board = (
        button()
        if site == "button"
        else Board(APPLY_TO_WALL, goes={"e2": WALL}, marked=frozenset({"e2", "e5"}))
    )
    app_id = unknown(db, factory, person_a, script, board)
    assert application(db, app_id).error_code == code
    assert case(db, app_id) == expected


def test_no_recorded_report_is_the_second_case(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """A worker killed after the arm writes no report; an older row has no events at all."""
    app_id = started(db, person_a, Mode.direct)
    with factory() as s:
        assert run.begin(s, app_id, AT, applier.PURPOSE)
        s.commit()
    with factory() as s:
        assert applier.arm(s, app_id, AT)
        s.commit()
    with factory() as s:
        for reset in (applier.reset_interrupted, run.reset_interrupted, submit.reset_interrupted):
            reset(s, AT)
            s.commit()
    assert (application(db, app_id).state, case(db, app_id)) == (State.submit_unknown, MAY)
    db.execute(sa.update(Application).where(Application.id == app_id).values(state=State.failed))
    db.commit()
    older = started(db, person_a, Mode.direct)
    db.execute(
        sa.update(Application)
        .where(Application.id == older)
        .values(state=State.submit_unknown, error_code="no_confirmation", submitted_at=AT)
    )
    db.commit()
    assert case(db, older) == MAY


def test_an_earlier_run_s_report_never_speaks_for_a_later_run(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """The first run said no; after Try again a second run is killed after its own arm: no
    report of its own, so the second case."""
    app_id = unknown(db, factory, person_a, clicks("e2", sent="no", why=WHY))
    assert case(db, app_id) == SAID
    with factory() as s:
        gate.retry(s, person_a.user_id, app_id, AT)
        s.commit()
    with factory() as s:
        assert run.begin(s, app_id, AT, applier.PURPOSE)
        s.commit()
    with factory() as s:
        assert applier.arm(s, app_id, AT)
        s.commit()
    with factory() as s:
        for reset in (applier.reset_interrupted, run.reset_interrupted, submit.reset_interrupted):
            reset(s, AT)
            s.commit()
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.submit_unknown, "interrupted")
    assert case(db, app_id) == MAY


def ev(name: str, /, **data: Any) -> tuple[str, dict[str, Any]]:
    return name, data


ARM, RETRY = ev("agent_submit"), ev("retry", previous="submit_unknown")
NO = ev("agent_done", outcome="failed", code=None, sent="no")
LATE = [
    ev("agent_asked", kind="account"),
    ev("person_late"),
    ev("agent_done", outcome=None, code="person_late", sent=None),
]


@pytest.mark.parametrize(
    ("values", "read", "expected"),
    [
        ({}, [ARM, NO], SAID),
        ({"state": State.submitted}, [ARM, NO], None),
        ({"state": State.failed}, [ARM, NO], None),
        ({"mode": Mode.review}, [ARM, NO], MAY),
        ({"mode": Mode.full_auto}, [ARM, NO], MAY),
        ({"ats": "email"}, [ARM, NO], MAY),
        ({"dry_run": True}, [ARM, NO], MAY),
        ({}, [NO], MAY),  # no arm: no run that passed it
        ({}, [NO, ARM], MAY),  # the report came before this run's arm
        ({}, [ARM, NO, RETRY], MAY),
        ({}, [ARM, NO, RETRY, ARM], MAY),
        ({}, [ARM, ev("agent_done", outcome=None, code=None, sent="no")], MAY),
        ({}, [ARM, ev("agent_done", outcome="posting_closed", sent="no")], SAID),
        ({}, [ARM, ev("agent_done", outcome="failed", sent="No")], MAY),
        ({}, [ARM, ev("agent_done", outcome="failed", sent=None)], MAY),
        ({}, [ARM, ev("agent_done", outcome="failed")], MAY),
        ({}, [ARM, NO, ev("agent_done", outcome="failed", sent="yes")], MAY),
        ({"error_code": "interrupted"}, [ARM, NO], MAY),
        ({"error_code": "cancelled_by_person"}, [ARM, NO], MAY),
        ({"error_code": "paused"}, [ARM, NO], MAY),
        ({"error_code": "send_clicked"}, [ARM, NO], MAY),
        ({"error_code": None}, [ARM, NO], MAY),
        ({"error_code": "person_late"}, [ARM, *LATE], WAITED),
        (
            {"error_code": "person_late"},
            [ARM, ev("agent_asked", kind="signin"), ev("person_late")],
            WAITED,
        ),
        (
            {"error_code": "person_late"},
            [ARM, ev("agent_asked", kind="code"), ev("person_late")],
            MAY,
        ),
        (
            {"error_code": "person_late"},
            [ARM, ev("agent_asked", kind="captcha"), ev("person_late")],
            MAY,
        ),
        (
            {"error_code": "person_late"},
            [ARM, ev("agent_asked", kind="confirmation_link"), ev("person_late")],
            MAY,
        ),
        (
            {"error_code": "person_late"},
            [ARM, ev("agent_asked", kind="Account"), ev("person_late")],
            MAY,
        ),
        ({"error_code": "person_late"}, [ARM, ev("agent_asked"), ev("person_late")], MAY),
        # The wall came before the arm: the arm's own run never asked.
        (
            {"error_code": "person_late"},
            [ev("agent_asked", kind="account"), ev("person_late"), ARM],
            MAY,
        ),
        # Answered once, the run went on: the agent may have filled and sent since.
        (
            {"error_code": "person_late"},
            [
                ARM,
                ev("agent_asked", kind="account"),
                ev("agent_goes_on", how="answer"),
                ev("agent_asked", kind="account"),
                ev("person_late"),
            ],
            MAY,
        ),
        (
            {"error_code": "person_late"},
            [
                ARM,
                ev("agent_asked", kind="signin"),
                ev("agent_asked", kind="account"),
                ev("person_late"),
            ],
            MAY,
        ),
        ({"error_code": "person_late"}, [ARM, ev("agent_asked", kind="account")], MAY),
        ({"error_code": "person_late"}, [ARM, *LATE, RETRY], MAY),
        ({"error_code": "person_late"}, [ARM, NO], MAY),
        ({"error_code": "no_confirmation"}, [ARM, *LATE], MAY),
        ({}, [], MAY),
    ],
)
def test_the_rule_of_the_case(values: dict[str, Any], read: list[Any], expected: str) -> None:
    fields = {
        "state": State.submit_unknown,
        "mode": Mode.direct,
        "ats": "greenhouse",
        "dry_run": False,
        "error_code": "no_confirmation",
        **values,
    }
    assert send_doubt.decide(Application(**fields), read) == expected


# --- the one click: Try again's own path ---------------------------------------------------------


def test_the_one_click_ends_as_try_again_by_hand_and_the_next_run_looks_first(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    person_b: Person,
    api_app: FastAPI,
) -> None:
    """Two people, the same run on a site whose Apply button sends: A clicks "It was not sent,
    try again", B clicks Try again by hand. Same state, same events; A's next run reads
    `earlier_send`, finds the site's notice and sends nothing more."""
    _password(factory, person_a, person_b)
    sites = {person_a.user_id: button(sends=True), person_b.user_id: button(sends=True)}
    ids = {}
    for person in (person_a, person_b):
        ids[person.user_id] = unknown(
            db, factory, person, clicks("e2", sent="no", why=WHY), sites[person.user_id]
        )
        assert case(db, ids[person.user_id]) == SAID
    a, b = ids[person_a.user_id], ids[person_b.user_id]
    before = {app_id: len(events(db, app_id)) for app_id in (a, b)}
    with TestClient(api_app, follow_redirects=False) as client:
        api = Api(client)
        token_a, token_b = api.login_token(person_a.email), api.login_token(person_b.email)
        assert api.get(f"/api/applications/{a}", token=token_a).json()["send_case"] == SAID
        queue = api.get("/api/apply/queue", token=token_a).json()["items"]
        assert [(i["id"], i["send_case"]) for i in queue] == [(str(a), SAID)]
        one_click = api.post(f"/api/applications/{a}/not-sent-retry", token=token_a)
        by_hand = api.post(f"/api/applications/{b}/retry", token=token_b)
        assert (one_click.status_code, by_hand.status_code) == (200, 200)
        assert api.get(f"/api/applications/{a}", token=token_a).json()["send_case"] is None
    shown = ("state", "mode", "needs", "error_code", "attempt", "submitted_at")
    assert {k: v for k, v in one_click.json().items() if k in shown} == {
        k: v for k, v in by_hand.json().items() if k in shown
    }
    found = application(db, a)
    assert (found.state, found.mode) == (State.queued, Mode.direct)
    assert (
        said(db, a)[before[a] :]
        == said(db, b)[before[b] :]
        == [("retry", {"previous": "submit_unknown"})]
    )
    again = clicks("e2")
    assert go(svc(factory, sites[person_a.user_id], again), a) == "submitted"
    assert again.brief["earlier_send"] is True
    assert sites[person_a.user_id].received == [OFFER]
    assert sites[person_a.user_id].sent_with_the_capability() == 1


def test_the_one_click_on_a_wait_at_an_account_wall_tries_again(
    db: Session, factory: sessionmaker[Session], person_a: Person, api_app: FastAPI
) -> None:
    _password(factory, person_a)
    site = Board(APPLY_TO_WALL, goes={"e2": WALL}, marked=frozenset({"e2", "e5"}))
    app_id = unknown(db, factory, person_a, clicks("e2", ask="account"), site)
    with TestClient(api_app, follow_redirects=False) as client:
        api = Api(client)
        token = api.login_token(person_a.email)
        answer = api.post(f"/api/applications/{app_id}/not-sent-retry", token=token)
        assert (answer.status_code, answer.json()["state"]) == (200, "queued")
    again = clicks("e2", ask="account")
    go(
        svc(factory, Board(APPLY_TO_WALL, goes={"e2": WALL}, marked=frozenset({"e2"})), again),
        app_id,
    )
    assert again.brief["earlier_send"] is True
    assert again.brief["your_earlier_asks"][0]["end"] == applier.PERSON_LATE


def test_the_one_click_refuses_what_the_two_clicks_refuse(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    person_b: Person,
    api_app: FastAPI,
) -> None:
    _password(factory, person_a, person_b)
    maybe = unknown(db, factory, person_a, clicks("e2", sent="yes", why="I clicked Apply."))
    assert case(db, maybe) == MAY
    path = f"/api/applications/{maybe}/not-sent-retry"
    with TestClient(api_app, follow_redirects=False) as client:
        api = Api(client)
        token, token_b = api.login_token(person_a.email), api.login_token(person_b.email)
        assert api.post(path, token=token_b).status_code == 404
        assert api.post("/api/applications/not-an-id/not-sent-retry", token=token).status_code == (
            404
        )
        # The second case keeps both actions: the one click is refused, nothing moves.
        refused = api.post(path, token=token)
        assert (refused.status_code, refused.json()["code"]) == (409, "not_nothing_sent")
        assert refused.json()["detail"] == send_doubt.SENTENCES["not_nothing_sent"]
        assert application(db, maybe).state is State.submit_unknown
        assert api.post(f"/api/applications/{maybe}/not-sent", token=token).status_code == 200
        # Ended: as the not sent route, the one click finds nothing to clear.
        ended = api.post(path, token=token)
        assert (ended.status_code, ended.json()["code"]) == (409, "not_unknown")
        assert application(db, maybe).state is State.cancelled
        # Why the not sent route cannot come first: Try again refuses what it ended.
        after = api.post(f"/api/applications/{maybe}/retry", token=token)
        assert (after.status_code, after.json()["code"]) == (409, "not_retryable")

        app_id = unknown(db, factory, person_a, clicks("e2", sent="no", why=WHY))
        path = f"/api/applications/{app_id}/not-sent-retry"
        # A duplicate a new Apply would meet: the posting closed meanwhile.
        db.execute(
            sa.update(Job).where(Job.id == person_a.posting_id).values(status=JobStatus.closed)
        )
        db.commit()
        closed = api.post(path, token=token)
        assert (closed.status_code, closed.json()["code"]) == (409, "posting_closed")
        assert closed.json()["detail"] == gate.SENTENCES["posting_closed"]
        found = application(db, app_id)
        assert (found.state, found.error_code) == (State.submit_unknown, "no_confirmation")
        assert [k for k, _ in said(db, app_id)].count("retry") == 0
        db.execute(
            sa.update(Job).where(Job.id == person_a.posting_id).values(status=JobStatus.found)
        )
        db.commit()
        assert api.post(path, token=token).status_code == 200
        # Done once: a second click finds it queued, as Try again's second click does.
        twice = api.post(path, token=token)
        by_hand = api.post(f"/api/applications/{app_id}/retry", token=token)
        assert (twice.status_code, twice.json()["code"]) == (409, "not_unknown")
        assert (by_hand.status_code, by_hand.json()["code"]) == (409, "not_retryable")
    assert [k for k, _ in said(db, app_id)].count("retry") == 1


def test_the_run_after_the_one_click_meets_every_guard_of_a_run(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """The emergency stop on at the next run ends it before the lease, nothing sent, as after
    Try again by hand; a run already done after the click is never run again."""
    site = button(sends=True)
    app_id = unknown(db, factory, person_a, clicks("e2", sent="no", why=WHY), site)
    with factory() as s:
        send_doubt.not_sent_retry(s, person_a.user_id, app_id, AT)
        s.commit()
    stopped = svc(factory, site, clicks("e2"))
    stopped.stop = Stop("submit_disabled")
    assert go(stopped, app_id) == "blocked"
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.blocked, "submit_disabled")
    assert site.received == [OFFER]
    assert site.sent_with_the_capability() == 1
