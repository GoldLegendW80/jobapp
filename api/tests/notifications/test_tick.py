"""The worker's tick on a real Postgres: what a person is told of, once, on their devices only, and
what a push service's answer does to the outbox. The push services are in memory."""

from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app.agents import runs
from app.agents.models import AgentRun, RunStatus
from app.apply import caps
from app.apply.applier import ASK_KEY, WAITS
from app.apply.models import (
    AnswerSource,
    Application,
    ApplicationAnswer,
    Mode,
    SiteKind,
    SiteProfileRun,
    SiteRunState,
    State,
)
from app.identity.models import Session as UserSession
from app.identity.models import User
from app.jobs.models import Job, Sweep, SweepStatus, SweepTrigger
from app.notifications import router, service, tick, watch
from app.notifications.models import PushDevice, PushMessage
from tests.agents.conftest import ALICE, BOB
from tests.agents.run_helpers import add_job
from tests.apply.a11_support import application
from tests.identity.api_helpers import Clock
from tests.notifications.support import Browser

Factory = sessionmaker[Session]


@pytest.fixture
def phone(alice: str, run_tick: Any, turn_on: Any) -> Browser:
    """Alice's phone, turned on, its first tick done."""
    browser = Browser("phone")
    turn_on(alice, browser)
    assert run_tick() == 0
    return browser


def apply(
    factory: Factory,
    user_id: uuid.UUID,
    clock: Clock,
    state: State = State.needs_person,
    mode: Mode = Mode.review,
    title: str = "Platform engineer",
) -> uuid.UUID:
    posting = add_job(factory, user_id, "Example Robotics", title)
    with factory() as db:
        sent = clock() if state in (State.submitted, State.submit_unknown) else None
        made = application(db, user_id, posting, state=state, mode=mode, at=sent)
        made.updated_at = clock()
        db.commit()
        return made.id


def change(factory: Factory, application_id: uuid.UUID, clock: Clock, **values: Any) -> None:
    with factory() as db:
        db.execute(
            sa.update(Application)
            .where(Application.id == application_id)
            .values(updated_at=clock(), **values)
        )
        db.commit()


def ask(factory: Factory, user_id: uuid.UUID, application_id: uuid.UUID, number: int) -> None:
    with factory() as db:
        db.add(
            ApplicationAnswer(
                application_id=application_id,
                user_id=user_id,
                field_key=f"{ASK_KEY}{number:03d}",
                label="What is your canary?",
                kind="ask:question",
                value={},
                source=AnswerSource.agent,
            )
        )
        db.commit()


def titles(services: Any, browser: Browser) -> list[str]:
    return [seen["title"] for seen in services.seen_by(browser)]


def count(factory: Factory, model: type) -> int:
    with factory() as db:
        return db.scalar(sa.select(sa.func.count()).select_from(model)) or 0


# --- what needs the person ------------------------------------------------------------------------


def test_what_waited_before_is_not_told_and_what_comes_after_is_told_once_on_each_device(
    api: Any,
    factory: Factory,
    clock: Clock,
    services: Any,
    run_tick: Any,
    turn_on: Any,
    who: Any,
    alice: str,
    bob: str,
) -> None:
    me = who(ALICE)
    apply(factory, me, clock, title="An old one")
    phone, laptop, bobs = Browser("phone"), Browser("laptop"), Browser("bobs")
    for token, browser in ((alice, phone), (api.login_token(ALICE), laptop), (bob, bobs)):
        turn_on(token, browser)
    assert run_tick() == 0

    applied = apply(factory, me, clock, State.ready)
    assert run_tick() == 2
    with factory() as db:
        posting = db.get(Application, applied).posting_id  # type: ignore[union-attr]
    (told,) = services.seen_by(phone)
    assert told == {
        "title": "Ready for your approval",
        "body": "Platform engineer at Example Robotics: check the form, then approve it.",
        "path": f"/jobs/{posting}",
        "tag": f"wait:{applied}:ready",
    }
    assert services.seen_by(laptop) == [told]
    assert services.seen_by(bobs) == []
    assert {request.headers["urgency"] for request in services.requests} == {"high"}
    assert run_tick() == 0
    # Nothing of a message is kept once it is sent.
    assert count(factory, PushMessage) == 0


def test_a_wait_that_comes_back_and_each_question_of_the_assistant_are_told(
    factory: Factory, clock: Clock, services: Any, run_tick: Any, who: Any, phone: Browser
) -> None:
    me = who(ALICE)
    applied = apply(factory, me, clock, State.ready)
    run_tick()
    # The person's own edits of the form that waits are not news.
    change(factory, applied, clock)
    assert run_tick() == 0
    change(factory, applied, clock, state=State.filling)
    run_tick()
    change(factory, applied, clock, state=State.ready)
    assert run_tick() == 1

    ask(factory, me, applied, 1)
    change(factory, applied, clock, state=State.needs_person, needs=WAITS)
    assert run_tick() == 1
    assert run_tick() == 0
    ask(factory, me, applied, 2)
    assert run_tick() == 1
    assert (
        titles(services, phone) == ["Ready for your approval"] * 2 + ["The assistant needs you"] * 2
    )
    # The question itself is never in the message: it can quote the form or the person.
    assert all("canary" not in str(seen) for seen in services.seen_by(phone))


def test_many_waits_found_at_once_are_one_notification(
    factory: Factory, clock: Clock, services: Any, run_tick: Any, who: Any, phone: Browser
) -> None:
    for number in range(3):
        apply(factory, who(ALICE), clock, title=f"Role {number}")
    assert run_tick() == 1
    (told,) = services.seen_by(phone)
    assert (told["title"], told["path"]) == ("3 applications need you", "/applications")
    assert run_tick() == 0


def test_a_profile_on_a_website_that_waits_is_told(
    factory: Factory, clock: Clock, services: Any, run_tick: Any, who: Any, phone: Browser
) -> None:
    with factory() as db:
        run = SiteProfileRun(
            user_id=who(ALICE),
            host="careers.example.org",
            site_kind=SiteKind.workday,
            state=SiteRunState.needs_person,
            created_at=clock(),
        )
        db.add(run)
        db.commit()
        run_id = run.id
    assert run_tick() == 1
    (told,) = services.seen_by(phone)
    assert told["title"] == "Your profile on a website needs you"
    assert told["path"] == f"/site-profiles/{run_id}"


# --- what ended -----------------------------------------------------------------------------------


def test_the_end_of_an_application_is_told_but_not_one_the_person_ended_or_sent_themselves(
    factory: Factory, clock: Clock, services: Any, run_tick: Any, who: Any, phone: Browser
) -> None:
    me = who(ALICE)
    for number, (state, mode) in enumerate(
        (
            (State.submitted, Mode.direct),
            (State.failed, Mode.direct),
            (State.cancelled, Mode.direct),
            (State.submitted, Mode.manual),
        )
    ):
        apply(factory, me, clock, state, mode, title=f"Role {number}")
    assert run_tick() == 2
    assert sorted(titles(services, phone)) == ["An application failed", "Application sent"]
    assert run_tick() == 0


def sweep(
    factory: Factory, user_id: uuid.UUID, clock: Clock, trigger: SweepTrigger, **values: Any
) -> uuid.UUID:
    with factory() as db:
        row = Sweep(
            user_id=user_id,
            trigger=trigger,
            started_at=clock() - timedelta(minutes=5),
            finished_at=clock(),
            **{"status": SweepStatus.done, **values},
        )
        db.add(row)
        db.commit()
        return row.id


def test_the_end_of_a_search_says_its_new_postings_and_a_scheduled_one_without_any_is_silent(
    factory: Factory, clock: Clock, services: Any, run_tick: Any, who: Any, phone: Browser
) -> None:
    me, by_hand, scheduled = who(ALICE), SweepTrigger.manual, SweepTrigger.schedule
    found = sweep(factory, me, clock, scheduled, stats={"new": 4})
    assert run_tick() == 1
    assert services.seen_by(phone)[0] == {
        "title": "4 new postings",
        "body": "Your scheduled search ended.",
        "path": f"/jobs?sweep={found}",
        "tag": f"search:{found}",
    }
    sweep(factory, me, clock, scheduled, stats={"new": 0})
    assert run_tick() == 0
    sweep(factory, me, clock, by_hand, stats={"new": 0})
    sweep(factory, me, clock, by_hand, stats={"new": 1})
    sweep(factory, me, clock, scheduled, status=SweepStatus.failed, error="canary")
    assert run_tick() == 3
    assert sorted(titles(services, phone)[1:]) == [
        "1 new posting",
        "A scheduled search failed",
        "No new posting",
    ]
    assert "canary" not in str(services.seen_by(phone))


def agent_run(
    factory: Factory, user_id: uuid.UUID, clock: Clock, agent: str, flow: runs.WorkflowRef
) -> None:
    with factory() as db:
        row = runs.create_run(db, user_id, agent, None, {}, "claude-opus-5-5", clock(), flow=flow)
        db.execute(
            sa.update(AgentRun)
            .where(AgentRun.id == row.id)
            .values(status=RunStatus.done, started_at=clock(), finished_at=clock())
        )
        db.commit()


def test_what_the_person_asked_for_is_told_once_ready_and_what_the_app_does_alone_is_not(
    factory: Factory, clock: Clock, services: Any, run_tick: Any, who: Any, phone: Browser
) -> None:
    me = who(ALICE)
    asked = uuid.uuid4()
    for agent, flow in (
        (
            "documents_interview_prep",
            runs.WorkflowRef("interview_prep", asked, "prepare"),
        ),
        ("profile_titles", runs.WorkflowRef("job_titles", uuid.uuid4(), "titles_tick")),
        ("job_chat", runs.WorkflowRef("job_chat", uuid.uuid4(), "message")),
        ("posting_reader", runs.WorkflowRef("posting_reading", uuid.uuid4(), "backlog")),
        # The documents of an application: the application tells its own end.
        ("documents_cv", runs.WorkflowRef("posting_documents", uuid.uuid4(), "apply")),
    ):
        agent_run(factory, me, clock, agent, flow)
    assert run_tick() == 1
    (told,) = services.seen_by(phone)
    assert told["title"] == "Your interview preparation: ready"
    assert told["path"] == f"/activity/runs/{asked}"
    assert run_tick() == 0


def test_a_run_whose_last_step_ended_just_now_waits_for_the_next_tick(
    factory: Factory, clock: Clock, run_tick: Any, who: Any, phone: Browser
) -> None:
    clock.advance(seconds=tick.TICK_SECONDS - 2)
    flow = runs.WorkflowRef("interview_prep", uuid.uuid4(), "prepare")
    agent_run(factory, who(ALICE), clock, "documents_interview_prep", flow)
    clock.advance(seconds=2 - tick.TICK_SECONDS)
    assert run_tick() == 0
    assert run_tick() == 1


def test_the_follow_ups_due_today_are_told_once_in_the_morning(
    factory: Factory, clock: Clock, services: Any, run_tick: Any, who: Any, phone: Browser
) -> None:
    me = who(ALICE)
    with factory() as db:
        here = ZoneInfo(caps.settings_of(db, me).timezone)
    tomorrow = clock.now.astimezone(here) + timedelta(days=1)
    clock.now = tomorrow.replace(hour=watch.MORNING - 1, minute=59, second=0).astimezone(UTC)
    posting = add_job(factory, me, "Example Robotics", "Platform engineer")
    with factory() as db:
        db.execute(
            sa.update(Job)
            .where(Job.id == posting)
            .values(status="applied", applied_on=tomorrow.date() - timedelta(days=7))
        )
        db.commit()
    assert run_tick() == 0
    clock.advance(minutes=1)
    assert run_tick() == 1
    assert titles(services, phone) == ["A follow up is due"]
    assert services.seen_by(phone)[0]["tag"] == f"follow_ups:{tomorrow.date()}"
    clock.advance(hours=5)
    assert run_tick() == 0
    # The next day it is late, not due: the app's pages say it, the phone does not insist.
    clock.advance(days=1)
    assert run_tick() == 0


def test_a_kind_turned_off_is_not_sent_and_is_not_told_later_either(
    api: Any,
    factory: Factory,
    clock: Clock,
    services: Any,
    run_tick: Any,
    who: Any,
    alice: str,
    phone: Browser,
) -> None:
    def choose(on: bool) -> None:
        said = api.request(
            "PUT", "/api/me/notifications/kinds/applications", token=alice, json={"on": on}
        )
        assert said.status_code == 204

    choose(False)
    apply(factory, who(ALICE), clock, State.submitted, Mode.direct)
    assert run_tick() == 0
    choose(True)
    assert run_tick() == 0
    apply(factory, who(ALICE), clock, State.failed, Mode.direct, title="Another role")
    assert run_tick() == 1


def test_what_ended_long_before_the_worker_came_back_is_left_to_the_app(
    factory: Factory, clock: Clock, run_tick: Any, who: Any, phone: Browser
) -> None:
    apply(factory, who(ALICE), clock, State.submitted, Mode.direct)
    clock.advance(hours=2)
    assert run_tick() == 0


def test_what_ended_before_they_were_turned_on_is_not_told(
    factory: Factory, clock: Clock, run_tick: Any, turn_on: Any, who: Any, alice: str
) -> None:
    run_tick()
    apply(factory, who(ALICE), clock, State.submitted, Mode.direct)
    clock.advance(seconds=1)
    turn_on(alice, Browser("phone"))
    assert run_tick() == 0
    assert run_tick() == 0


# --- the devices ----------------------------------------------------------------------------------


@pytest.mark.parametrize("end", ["sign_out", "expired", "disabled"])
def test_a_browser_whose_session_ended_receives_nothing(
    end: str,
    api: Any,
    factory: Factory,
    clock: Clock,
    services: Any,
    run_tick: Any,
    who: Any,
    alice: str,
    phone: Browser,
) -> None:
    me = who(ALICE)
    if end == "sign_out":
        assert api.post("/api/auth/logout", token=alice).status_code == 204
        assert count(factory, PushDevice) == 0
    with factory() as db:
        if end == "expired":
            db.execute(sa.update(UserSession).values(expires_at=clock()))
        if end == "disabled":
            db.execute(sa.update(User).where(User.id == me).values(is_active=False))
        db.commit()
    apply(factory, me, clock)
    assert run_tick() == 0
    assert services.requests == []


@pytest.mark.parametrize("end", ["expired", "disabled"])
def test_a_message_on_its_way_stops_with_the_session(
    end: str,
    factory: Factory,
    clock: Clock,
    services: Any,
    run_tick: Any,
    who: Any,
    phone: Browser,
) -> None:
    me = who(ALICE)
    services.says[phone.endpoint] = httpx.Response(503)
    apply(factory, me, clock)
    run_tick()
    assert count(factory, PushMessage) == 1
    with factory() as db:
        if end == "expired":
            db.execute(sa.update(UserSession).values(expires_at=clock()))
        else:
            db.execute(sa.update(User).where(User.id == me).values(is_active=False))
        db.commit()
    clock.advance(minutes=2)
    run_tick()
    assert len(services.requests) == 1


def test_a_browser_back_after_its_session_expired_starts_afresh(
    api: Any, factory: Factory, clock: Clock, run_tick: Any, turn_on: Any, who: Any, phone: Browser
) -> None:
    with factory() as db:
        db.execute(sa.update(UserSession).values(expires_at=clock()))
        db.commit()
    apply(factory, who(ALICE), clock)
    clock.advance(days=31)
    turn_on(api.login_token(ALICE), phone)
    assert run_tick() == 0
    assert run_tick() == 0


def test_a_device_its_browser_gave_up_is_forgotten_and_the_others_still_receive(
    api: Any,
    factory: Factory,
    clock: Clock,
    services: Any,
    run_tick: Any,
    turn_on: Any,
    who: Any,
    alice: str,
    phone: Browser,
) -> None:
    laptop = Browser("laptop", service="https://web.push.apple.com/")
    turn_on(api.login_token(ALICE), laptop)
    services.says[phone.endpoint] = httpx.Response(410)
    apply(factory, who(ALICE), clock)
    assert run_tick() == 1
    with factory() as db:
        assert db.scalars(sa.select(PushDevice.endpoint)).all() == [laptop.endpoint]
    assert count(factory, PushMessage) == 0


def test_a_push_service_that_is_down_is_tried_again_later_then_left(
    factory: Factory, clock: Clock, services: Any, run_tick: Any, who: Any, phone: Browser
) -> None:
    services.says[phone.endpoint] = httpx.Response(503)
    apply(factory, who(ALICE), clock)
    assert run_tick() == 0
    assert run_tick() == 0
    assert len(services.requests) == 1
    clock.advance(minutes=1)
    del services.says[phone.endpoint]
    assert run_tick() == 1
    assert len(services.requests) == 2

    services.says[phone.endpoint] = httpx.ConnectError("no network")
    apply(factory, who(ALICE), clock, State.submitted, Mode.direct, title="Another role")
    for _ in range(tick.TRIES_MAX + 2):
        run_tick()
        clock.advance(hours=1)
    assert len(services.requests) == 2 + tick.TRIES_MAX
    assert count(factory, PushMessage) == 0
    assert count(factory, PushDevice) == 1


def test_a_push_service_says_how_long_to_wait_and_an_old_message_is_dropped(
    factory: Factory, clock: Clock, services: Any, run_tick: Any, who: Any, phone: Browser
) -> None:
    services.says[phone.endpoint] = httpx.Response(429, headers={"Retry-After": "300"})
    apply(factory, who(ALICE), clock)
    run_tick()
    clock.advance(minutes=4)
    run_tick()
    assert len(services.requests) == 1
    # What needs the person is worth an hour: then it is not news any more.
    clock.advance(hours=1)
    run_tick()
    assert len(services.requests) == 1
    assert count(factory, PushMessage) == 0


def test_one_persons_error_does_not_stop_the_others(
    factory: Factory,
    clock: Clock,
    services: Any,
    run_tick: Any,
    turn_on: Any,
    who: Any,
    bob: str,
    phone: Browser,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    bobs = Browser("bobs")
    turn_on(bob, bobs)
    run_tick()
    me, real = who(ALICE), watch.waiting

    def waiting(db: Session, user_id: uuid.UUID) -> Any:
        if user_id == me:
            raise RuntimeError("canary")
        return real(db, user_id)

    monkeypatch.setattr(watch, "waiting", waiting)
    apply(factory, me, clock)
    apply(factory, who(BOB), clock)
    with caplog.at_level(logging.INFO):
        assert run_tick() == 1
    assert services.seen_by(phone) == []
    assert len(services.seen_by(bobs)) == 1
    assert "canary" not in caplog.text + str([vars(record) for record in caplog.records])
    # Not marked as told: once it can be read, it is.
    monkeypatch.setattr(watch, "waiting", real)
    assert run_tick() == 1


def test_a_person_another_tick_reads_is_left_to_it(
    factory: Factory, clock: Clock, run_tick: Any, who: Any, phone: Browser
) -> None:
    me = who(ALICE)
    apply(factory, me, clock)
    with factory() as other:
        other.execute(
            sa.text("SELECT 1 FROM push_settings WHERE user_id = :u FOR UPDATE"), {"u": me}
        )
        assert run_tick() == 0
    assert run_tick() == 1


def test_no_sentence_has_a_dash_as_a_separator() -> None:
    words = [text for kind in service.KINDS for text in (kind.title, kind.sentence)]
    words += [text for pair in (*watch._WAITS.values(), *watch._ENDS.values()) for text in pair]
    words += [*watch._ASKS, *watch._STUCK, *watch._READY.values(), *watch._ENDED_WELL.values()]
    words += [router.NO_KEY, router.NO_DEVICE, router.NO_KIND, router.NOT_A_BROWSER]
    assert not [text for text in words if re.search("[\u2013\u2014]| - ", text)]
