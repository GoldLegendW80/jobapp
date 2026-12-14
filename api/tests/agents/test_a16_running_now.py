"""Activity shows what runs now (agents A16): the count answers the runs under way themselves,
a run the app's own row says is under way shows before any agent run of it exists, each named
in plain words, and each person, an admin included, reads only their own."""

import re
import uuid
from datetime import timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app.agents import activity_router, catalog, runs, workflows
from app.agents.models import AgentRun, RunStatus
from app.apply.models import Mode, State
from app.identity.models import Role, User
from app.ingestion.runs_models import IngestionRun
from app.ingestion.runs_models import RunStatus as IngestionStatus
from app.jobs import sweep
from app.jobs.models import Sweep, SweepStatus, SweepTrigger
from tests.agents.conftest import ALICE, BOB
from tests.agents.run_helpers import add_job
from tests.agents.test_activity import T0, _run, _user
from tests.apply.a11_support import application
from tests.identity.api_helpers import Api

ACTIVE = ("running", "queued", "waiting")


def _count(api: Api, token: str) -> dict[str, Any]:
    answer = api.get("/api/activity/count", token=token)
    assert answer.status_code == 200
    body: dict[str, Any] = answer.json()
    listed = api.get("/api/activity/runs", token=token, params={"limit": 100}).json()["items"]
    # The tab's count, its runs and the list's runs under way are the same runs.
    under_way = [item["id"] for item in listed if item["status"] in ACTIVE]
    assert body["under_way"] == len(body["runs"])
    assert [run["id"] for run in body["runs"]] == under_way
    return body


def test_every_workflow_says_what_it_does_in_plain_words() -> None:
    assert set(workflows.DOING) == set(workflows.BY_KEY)
    agents = set(catalog.NAMES)
    for words in workflows.DOING.values():
        assert words
        assert "_" not in words
        assert not set(re.findall(r"[a-z]+", words)) & agents
        assert not re.search(r"[–—]| - ", words)
    assert workflows.DOING["posting_reading"] == "Reading new postings"
    assert workflows.DOING["posting_rating"] == "Rating career and culture"


def test_a_sweep_with_no_agent_run_yet_runs_now_and_opens(
    factory: sessionmaker[Session], api: Api, alice: str, bob: str
) -> None:
    me = _user(factory, ALICE)
    assert _count(api, alice)["runs"] == []
    with factory() as db:
        sweep_id = sweep.start(db, me, SweepTrigger.schedule, T0).id
        db.commit()

    body = _count(api, alice)
    assert body["under_way"] == 1
    [run] = body["runs"]
    assert (run["id"], run["workflow"], run["status"]) == (str(sweep_id), "job_search", "running")
    assert run["doing"] == "Searching for jobs"
    assert run["trigger"]["words"] == "The schedule"
    assert run["agent_runs"] == 0
    detail = api.get(f"/api/activity/runs/{sweep_id}", token=alice).json()
    assert detail["status"] == "running"
    assert [step["id"] for step in detail["steps"]] == [f"sweep:{sweep_id}"]
    # Bob, an admin too, neither counts it nor opens it.
    assert _count(api, bob)["runs"] == []
    assert api.get(f"/api/activity/runs/{sweep_id}", token=bob).status_code == 404

    # Its first agent run joins the same run, not a second one.
    _run(
        factory,
        me,
        "posting_reader",
        1,
        flow=runs.WorkflowRef("job_search", sweep_id, "schedule"),
        status=RunStatus.running,
    )
    [joined] = _count(api, alice)["runs"]
    assert (joined["id"], joined["agent_runs"]) == (str(sweep_id), 1)

    # It leaves once it ends.
    _finish(factory, sweep_id)
    assert _count(api, alice)["under_way"] == 1
    with factory() as db:
        db.execute(sa.update(AgentRun).values(status=RunStatus.done, finished_at=T0))
        db.commit()
    assert _count(api, alice)["runs"] == []


def _finish(factory: sessionmaker[Session], sweep_id: uuid.UUID) -> None:
    with factory() as db:
        db.execute(
            sa.update(Sweep)
            .where(Sweep.id == sweep_id)
            .values(status=SweepStatus.done, finished_at=T0 + timedelta(minutes=5))
        )
        db.commit()


def test_a_queued_application_and_an_ingestion_run_run_now_before_their_agents(
    factory: sessionmaker[Session], api: Api, alice: str, bob: str
) -> None:
    me, bobs = _user(factory, ALICE), _user(factory, BOB)
    posting = add_job(factory, me, "Example Robotics", "Platform engineer")
    mine = add_job(factory, me, "Example Freight", "Data engineer")
    theirs = add_job(factory, bobs, "Example Labs", "Site engineer")
    run_id = uuid.uuid4()
    with factory() as db:
        queued = application(db, me, posting, state=State.queued, mode=Mode.direct).id
        # Apply myself waits on the person: not a run of the app.
        application(db, me, mine, state=State.queued, mode=Mode.manual)
        application(db, bobs, theirs, state=State.queued, mode=Mode.direct)
        db.add(
            IngestionRun(
                id=run_id,
                user_id=me,
                document_ids=[uuid.uuid4()],
                base_revision=0,
                status=IngestionStatus.running,
                deadline_at=T0 + timedelta(hours=1),
                estimate_low=1,
                estimate_high=2,
                token_ceiling=4,
            )
        )
        db.commit()
    body = _count(api, alice)
    found = {run["id"]: run for run in body["runs"]}
    assert set(found) == {str(queued), str(run_id)}
    assert found[str(queued)]["doing"] == "Applying"
    assert found[str(queued)]["subject"]["words"] == "Platform engineer at Example Robotics"
    assert found[str(run_id)]["doing"] == "Reading your documents for your profile"
    assert found[str(run_id)]["trigger"]["words"] == "Your click on Start reading"
    assert len(_count(api, bob)["runs"]) == 1


def test_a_reading_run_says_what_it_does_never_its_agents_name(
    factory: sessionmaker[Session], api: Api, alice: str
) -> None:
    me = _user(factory, ALICE)
    _run(
        factory,
        me,
        "posting_reader",
        1,
        flow=runs.WorkflowRef("posting_reading", trigger="backlog"),
        status=RunStatus.queued,
    )
    _run(
        factory,
        me,
        "jobs_match",
        2,
        flow=runs.WorkflowRef("posting_rating", trigger="backlog"),
        status=RunStatus.running,
    )
    said = [(run["doing"], run["trigger"]["words"]) for run in _count(api, alice)["runs"]]
    assert said == [
        ("Rating career and culture", "The reader's tick"),
        ("Reading new postings", "The reader's tick"),
    ]
    for run in _count(api, alice)["runs"]:
        assert "posting_reader" not in str(run)
        assert "jobs_match" not in str(run)


def test_the_started_rows_are_read_bounded_and_for_the_caller_only(
    factory: sessionmaker[Session], api: Api, alice: str
) -> None:
    me = _user(factory, ALICE)
    postings = [
        add_job(factory, me, "Example Robotics", f"Engineer {index}")
        for index in range(activity_router.STARTED_MAX + 3)
    ]
    with factory() as db:
        role = db.scalars(sa.select(User.role).where(User.id == me)).one()
        assert role is Role.admin
        for posting in postings:
            application(db, me, posting, state=State.ready, mode=Mode.review)
        db.commit()
    body = _count(api, alice)
    assert body["under_way"] == activity_router.STARTED_MAX
    assert {run["status"] for run in body["runs"]} == {"waiting"}
