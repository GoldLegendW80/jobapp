"""Apply A38 (issue #965) in Activity: an application's run says its real origin as its trigger
(a Like with Full auto on, a Like in Review first, the click on Apply), whatever its agent runs
recorded, and the apply agent's step whose run ended the application `failed` is done with a
problem with the application's reason, never Succeeded."""

import uuid

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.agents import runs
from app.apply.models import ApplicationEvent, Mode, State
from tests.agents.conftest import ALICE
from tests.agents.run_helpers import add_job
from tests.agents.test_activity import T0, _run, _user
from tests.apply.a11_support import application
from tests.identity.api_helpers import Api


def _applied(
    factory: sessionmaker[Session],
    me: uuid.UUID,
    minute: int,
    *,
    mode: Mode = Mode.direct,
    liked: str | None = None,
    taken: bool = False,
    state: State = State.submitted,
    code: str | None = None,
    recorded: str = "apply",
) -> uuid.UUID:
    """An application with one run of the apply agent that recorded `recorded` as its trigger
    (the applier recorded "apply" for every run before A38); `liked`: the mode of the Like it
    came from; `taken`: a Full auto item the agent filled (A32)."""
    posting = add_job(factory, me, "Example Robotics", f"Data engineer {minute}")
    with factory() as db:
        clicked = T0 if state in (State.submitted, State.submit_unknown) else None
        found = application(db, me, posting, state=state, mode=mode, at=clicked)
        found.error_code = code
        kinds = {"liked": liked is not None, "agent_full_auto": taken}
        for kind in (kind for kind, held in kinds.items() if held):
            data = {"mode_after_like": liked} if kind == "liked" else {}
            db.add(
                ApplicationEvent(application_id=found.id, user_id=me, at=T0, kind=kind, data=data)
            )
        db.commit()
        key = found.id
    _run(factory, me, "apply_agent", minute, flow=runs.WorkflowRef("application", key, recorded))
    return key


def _page(api: Api, token: str, key: uuid.UUID) -> dict:
    return api.get(f"/api/activity/runs/{key}", token=token).json()


@pytest.mark.parametrize(
    ("mode", "liked", "taken", "words"),
    [
        (Mode.full_auto, "full_auto", False, "A Like, with Full auto on"),
        # A32: the Full auto item the agent filled went to Review first; still the Like's.
        (Mode.review, "full_auto", True, "A Like, with Full auto on"),
        (Mode.review, "review", False, "A Like, with Review first"),
        (Mode.direct, None, False, "Your click on Apply"),
        (Mode.review, None, False, "Your click on Apply"),
    ],
)
def test_the_trigger_is_the_application_s_origin(
    factory: sessionmaker[Session],
    api: Api,
    alice: str,
    mode: Mode,
    liked: str | None,
    taken: bool,
    words: str,
) -> None:
    me = _user(factory, ALICE)
    key = _applied(factory, me, 0, mode=mode, liked=liked, taken=taken)
    trigger = _page(api, alice, key)["trigger"]
    assert (trigger["kind"], trigger["words"]) == ("recorded", words)
    assert trigger["node"] in ("like", "apply")
    listed = api.get("/api/activity/runs", token=alice).json()["items"]
    assert [item["trigger"]["words"] for item in listed] == [words]


def test_the_production_run_a_full_auto_like_is_not_your_click_on_apply(
    factory: sessionmaker[Session], api: Api, alice: str
) -> None:
    """2026-12-01: the run recorded "apply"; its application came from a Full auto Like."""
    me = _user(factory, ALICE)
    key = _applied(
        factory,
        me,
        0,
        mode=Mode.full_auto,
        liked="full_auto",
        taken=True,
        state=State.failed,
        code="lease_ended",
    )
    page = _page(api, alice, key)
    assert page["trigger"]["words"] == "A Like, with Full auto on"
    assert page["status"] == "failure"
    (agent,) = [step for step in page["steps"] if step["kind"] == "agent"]
    (ended,) = [step for step in page["steps"] if step["id"].startswith("application:")]
    said = "The last attempt failed: the browser stopped working during it. Nothing was sent."
    assert (ended["status"], ended["reason"]) == ("failure", said)
    assert (agent["status"], agent["reason"]) == ("partial", said)


@pytest.mark.parametrize(
    ("state", "status"),
    [
        (State.submitted, "success"),
        (State.queued, "success"),  # retried: the application goes on
        (State.submit_unknown, "success"),  # its own step says maybe sent
    ],
)
def test_the_agent_step_is_succeeded_unless_its_run_ended_the_application_failed(
    factory: sessionmaker[Session], api: Api, alice: str, state: State, status: str
) -> None:
    me = _user(factory, ALICE)
    key = _applied(factory, me, 0, state=state)
    (agent,) = [step for step in _page(api, alice, key)["steps"] if step["kind"] == "agent"]
    assert agent["status"] == status


def test_only_the_last_agent_run_ended_it(
    factory: sessionmaker[Session], api: Api, alice: str
) -> None:
    """A retried application: the earlier run's step keeps its own status."""
    me = _user(factory, ALICE)
    key = _applied(factory, me, 0, state=State.failed, code="lease_ended")
    flow = runs.WorkflowRef("application", key, "apply")
    _run(factory, me, "apply_agent", 70, flow=flow)
    agents = [step for step in _page(api, alice, key)["steps"] if step["kind"] == "agent"]
    assert [step["status"] for step in agents] == ["success", "partial"]
