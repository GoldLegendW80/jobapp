"""GET /api/activity: the caller's workflow runs, as Activity shows them (agents A10).

A workflow run groups the caller's agent runs of one thing (`workflows.group_of`). Each person
reads only their own runs: every query is bound to the caller's id. An agent step's log is the
agent run's own, read through /api/agents/runs/{id} and its stream.
"""

import uuid
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool

from app.agents import activity_steps, catalog, workflows
from app.agents.models import AgentRun, RunStatus
from app.agents.runs_router import CurrentUser, _no_store, sessions_of
from app.jobs.models import Job

router = APIRouter(prefix="/api/activity", tags=["activity"])

# The newest agent runs a list groups: enough for 50 workflow runs of many steps each.
SCAN_MAX = 1000
LIST_MAX = 100
NOT_FOUND = "Run not found."
READER = "posting_reader"
APPLY_AGENT = "apply_agent"
# The statuses of a run under way, which the page reads again.
ACTIVE = ("running", "queued", "waiting")
# A step that went wrong: it failed, or did its work with a problem (agents A14).
PROBLEMS = ("failure", "partial")
# The ends a run's page says why of: a failure, a run done with a problem, an end with nothing
# to do (an application whose posting closed).
EXPLAINED = ("failure", "partial", "skipped")
# The writers of a click's documents: a run with none of them written has no product.
WRITERS = ("documents_cv", "documents_letter", "documents_base")
# The runs that ended last, which the count names for the toast of a run's end (A12).
ENDED_MAX = 10
# The app's own rows under way of each kind read for runs with no agent run yet (A16).
STARTED_MAX = 20
REASON_MAX = 300

_STATUS = {
    RunStatus.queued: "queued",
    RunStatus.running: "running",
    RunStatus.done: "success",
    RunStatus.failed: "failure",
    RunStatus.cancelled: "cancelled",
}


class NodeOut(BaseModel):
    id: str
    kind: str
    label: str
    column: int
    row: int
    note: str
    group: str


class FlowOut(BaseModel):
    nodes: list[NodeOut]
    edges: list[dict[str, str]]


class WorkflowOut(BaseModel):
    key: str
    title: str
    sentence: str
    flow: FlowOut | None


class WorkflowList(BaseModel):
    items: list[WorkflowOut]


class TriggerOut(BaseModel):
    kind: str
    words: str
    node: str | None


class SubjectOut(BaseModel):
    words: str
    job_id: uuid.UUID | None


class WorkflowRunOut(BaseModel):
    id: str
    workflow: str
    workflow_title: str
    trigger: TriggerOut
    subject: SubjectOut | None
    status: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    duration_s: float | None
    agent_runs: int
    # What it does while it runs, in plain words (A16).
    doing: str


class WorkflowRunList(BaseModel):
    items: list[WorkflowRunOut]


class EndedOut(BaseModel):
    id: str
    finished_at: datetime


class UnderWay(BaseModel):
    under_way: int
    ended: list[EndedOut]
    # The runs under way themselves, newest first, at most LIST_MAX (A16, Running now).
    runs: list[WorkflowRunOut]


class StepOut(BaseModel):
    id: str
    kind: str
    node: str | None
    name: str
    agent: str | None
    status: str
    started_at: datetime | None
    finished_at: datetime | None
    duration_s: float | None
    private: bool
    note: str | None
    # Why a step that did not succeed ended so, in a sentence; only a run's page reads it.
    reason: str | None = None


class WorkflowRunDetail(WorkflowRunOut):
    flow: FlowOut | None
    steps: list[StepOut]
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    credential_kind: str | None
    # Why a run failed, ended with a problem or had nothing to do: the step that made it so.
    reason: str | None
    # A job search's count of the postings it added.
    new_postings: int | None


def _flow_out(workflow: workflows.Workflow) -> FlowOut | None:
    flow = workflows.flow_of(workflow)
    if flow is None:
        return None
    return FlowOut(
        nodes=[NodeOut(**node.__dict__) for node in flow.nodes],
        edges=[{"from": e.source, "to": e.target, "label": e.label} for e in flow.edges],
    )


@router.get("/workflows", response_model=WorkflowList, dependencies=[Depends(_no_store)])
def list_workflows(user: CurrentUser) -> WorkflowList:
    """Every workflow, in the order of the side list, each with its graph."""
    return WorkflowList(
        items=[
            WorkflowOut(key=w.key, title=w.title, sentence=w.sentence, flow=_flow_out(w))
            for w in workflows.WORKFLOWS
        ]
    )


_COLUMNS = (
    AgentRun.id,
    AgentRun.agent,
    AgentRun.job_id,
    AgentRun.status,
    AgentRun.created_at,
    AgentRun.started_at,
    AgentRun.finished_at,
    AgentRun.input_tokens,
    AgentRun.output_tokens,
    AgentRun.cost_usd,
    AgentRun.credential_kind,
    AgentRun.workflow,
    AgentRun.workflow_run_id,
    AgentRun.workflow_trigger,
    # Only the ids an older run is grouped by and a reader's postings, never the rest of its input.
    AgentRun.input["job_ids"].label("job_ids"),
    AgentRun.input["ingestion_run_id"].astext.label("ingestion_run_id"),
    AgentRun.input["application_id"].astext.label("application_id"),
    AgentRun.input["generation_id"].astext.label("generation_id"),
)


class _Group:
    def __init__(
        self, key: str, workflow: str, trigger: workflows.Trigger, since: datetime | None = None
    ) -> None:
        self.key = key
        self.workflow = workflow
        self.trigger = trigger
        self.rows: list[sa.Row[Any]] = []
        # When it began: its first agent run's creation, else its own row's start.
        self.since = since


def _group(rows: Sequence[sa.Row[Any]]) -> list[_Group]:
    groups: dict[str, _Group] = {}
    triggers: dict[uuid.UUID, workflows.Trigger] = {}
    for row in rows:
        held = {
            name: getattr(row, name)
            for name in ("ingestion_run_id", "application_id", "generation_id")
            if getattr(row, name)
        }
        workflow, key, trigger = workflows.group_of(
            row.agent,
            str(row.id),
            row.workflow,
            str(row.workflow_run_id) if row.workflow_run_id else None,
            row.workflow_trigger,
            held,
        )
        group = groups.setdefault(key, _Group(key, workflow, trigger))
        group.rows.append(row)
        triggers[row.id] = trigger
    for group in groups.values():
        group.rows.sort(key=lambda row: (row.created_at, str(row.id)))
        # The run's trigger is its first step's: a later step (a rebuild) records none.
        said = [triggers[row.id] for row in group.rows]
        group.trigger = next((t for t in said if t is not workflows.NOT_RECORDED), said[0])
        group.since = group.rows[0].created_at
    return _newest_first(groups.values())


def _newest_first(groups: Iterable[_Group]) -> list[_Group]:
    return sorted(groups, key=lambda g: (g.since or datetime.min, g.key), reverse=True)


def _with_started(db: Session, user_id: uuid.UUID, groups: list[_Group]) -> list[_Group]:
    """The groups and the runs the app's own rows say are under way with no agent run among
    them yet (a sweep searching websites with no agent, a queued application), newest first."""
    known = {group.key for group in groups}
    more = [
        _Group(
            one.key,
            one.workflow,
            workflows.TRIGGERS.get(one.trigger or "", workflows.NOT_RECORDED),
            one.since,
        )
        for one in activity_steps.started(db, user_id, STARTED_MAX)
        if one.key not in known
    ]
    return _newest_first([*groups, *more]) if more else groups


def _first(steps: Sequence[StepOut], statuses: Sequence[str]) -> StepOut | None:
    return next((step for step in steps if step.status in statuses), None)


def _documents(steps: Sequence[StepOut]) -> tuple[str | None, StepOut | None] | None:
    """A click's documents: a failure while a writer has no version, else done with a problem
    when another step went wrong (the hiring panel: the version written stays); None when no
    writer succeeded (the general rule)."""
    writers = [step for step in steps if step.kind == "agent" and step.agent in WRITERS]
    written = {step.agent for step in writers if step.status == "success"}
    lost = next((s for s in writers if s.status == "failure" and s.agent not in written), None)
    if lost is not None:
        return "failure", lost
    if not written:
        return None
    panels = any(step.kind == "system" and step.node == "panel" for step in steps)
    # The panel's own row says how it ended; a reviewer it went on without is not a problem.
    others = [
        step
        for step in steps
        if not (step.kind == "agent" and step.agent in written)
        and not (panels and step.kind == "agent" and step.agent in workflows.PANEL)
    ]
    found = _first(others, PROBLEMS)
    return ("partial", found) if found else (None, None)


def _judge(steps: Sequence[StepOut], workflow: str) -> tuple[str | None, StepOut | None]:
    """How an ended run ended, from the step whose row holds its product, and the step that made
    it so: a failure when nothing was made, done with a problem when it was made while a step
    went wrong, skipped when there was nothing to do; None when nothing went wrong."""
    if workflow == "job_search":
        sweep = next((step for step in steps if step.id.startswith("sweep:")), None)
        if sweep is not None:
            if sweep.status == "failure":
                return "failure", sweep
            # A website's problem says more than its postings' reading.
            sites = [step for step in steps if step.agent not in activity_steps.READINGS]
            found = _first(sites, PROBLEMS) or _first(steps, PROBLEMS)
            return ("partial", found) if found else (None, None)
    if workflow == "application":
        # The application's own state, whatever its attempts before (the app retries them).
        ended = next((step for step in steps if step.id.startswith("application:")), None)
        if ended is not None:
            return (None, None) if ended.status == "success" else (ended.status, ended)
    if workflow in ("posting_documents", "base_cv"):
        judged = _documents(steps)
        if judged is not None:
            return judged
    failed = _first(steps, ("failure",))
    if failed is not None:
        return "failure", failed
    found = _first(steps, ("partial",))
    return ("partial", found) if found else (None, None)


def _status(steps: Sequence[StepOut], workflow: str = "other") -> str:
    """The run's status from all its steps, the app's own included: active while any step is,
    else how it ended (`_judge`), cancelled when its last step to end was."""
    statuses = {step.status for step in steps}
    for status_ in ACTIVE:
        if status_ in statuses:
            return status_
    judged = _judge(steps, workflow)[0]
    if judged in ("failure", "cancelled"):
        return judged
    ended = [step for step in steps if step.finished_at]
    last = max(ended, key=lambda step: step.finished_at or datetime.min) if ended else None
    if "cancelled" in statuses and (
        not statuses & {"success", "partial", "skipped"}
        or last is None
        or last.status == "cancelled"
    ):
        return "cancelled"
    return judged or "success"


def _finished(steps: Sequence[StepOut], state: str) -> datetime | None:
    """When a run that ended ended: its last step's end."""
    if state in ACTIVE:
        return None
    return max((step.finished_at for step in steps if step.finished_at), default=None)


def _reader_job(row: sa.Row[Any]) -> uuid.UUID | None:
    """The one posting a reader run read, when it read one."""
    held = row.job_ids if row.agent == READER else None
    if not (isinstance(held, list) and len(held) == 1 and isinstance(held[0], str)):
        return None
    try:
        return uuid.UUID(held[0])
    except ValueError:
        return None


def _subjects(db: Session, user_id: uuid.UUID, groups: list[_Group]) -> dict[uuid.UUID, str]:
    ids = {
        job_id
        for group in groups
        for row in group.rows
        if (job_id := row.job_id or _reader_job(row))
    }
    if not ids:
        return {}
    found = db.execute(
        sa.select(Job.id, Job.company, Job.title).where(Job.user_id == user_id, Job.id.in_(ids))
    ).all()
    return {job_id: f"{title} at {company}" for job_id, company, title in found}


def _subject(
    group: _Group, found: activity_steps.Found, subjects: dict[uuid.UUID, str]
) -> SubjectOut | None:
    if found.subject:
        return SubjectOut(words=found.subject, job_id=found.job_id)
    job_id = next(
        (
            job_id
            for row in group.rows
            if (job_id := row.job_id or _reader_job(row)) and job_id in subjects
        ),
        None,
    )
    return SubjectOut(words=subjects[job_id], job_id=job_id) if job_id else None


def _agent_status(row: sa.Row[Any], reading: activity_steps.Reading | None) -> str:
    if reading is not None and reading.status is not None:
        return reading.status
    return _STATUS[row.status]


def _steps(
    group: _Group,
    workflow: workflows.Workflow,
    found: activity_steps.Found,
    definitions: dict[str, Any],
    readings: dict[uuid.UUID, activity_steps.Reading],
) -> list[StepOut]:
    agents = [
        (
            row.started_at or row.created_at,
            StepOut(
                id=str(row.id),
                kind="agent",
                node=row.agent if row.agent in workflow.nodes else None,
                name=catalog.NAMES.get(row.agent, row.agent),
                agent=row.agent,
                status=_agent_status(row, readings.get(row.id)),
                started_at=row.started_at,
                finished_at=row.finished_at,
                duration_s=(row.finished_at - row.started_at).total_seconds()
                if row.started_at and row.finished_at
                else None,
                private=bool(definitions.get(row.agent) and definitions[row.agent].private_io),
                note=readings[row.id].words if row.id in readings else None,
            ),
        )
        for row in group.rows
    ]
    system = [StepOut(**step) for step in found.steps]
    _agent_ended_it([step for _, step in agents], system)
    timed = agents + [(step.started_at, step) for step in system if step.started_at]
    timed.sort(key=lambda pair: pair[0])
    # The steps to come last, in the order their run will take them.
    later = [step for step in system if not step.started_at]
    return [step for _, step in timed] + later


def _agent_ended_it(agents: Sequence[StepOut], system: Sequence[StepOut]) -> None:
    """Apply A38: the apply agent's last run, whose end ended the application `failed`, is not
    shown Succeeded: its agent run went to its end, yet the application failed (a browser lost
    under it, a form it could not reach). It is done with a problem, for the application's
    reason (its step's, read on a run's page only)."""
    ended = next((step for step in system if step.id.startswith("application:")), None)
    if ended is None or ended.status != "failure":
        return
    last = next((step for step in reversed(agents) if step.agent == APPLY_AGENT), None)
    if last is not None and last.status == "success":
        last.status = "partial"
        last.reason = ended.reason


def _summary(
    group: _Group,
    steps: Sequence[StepOut],
    subject: SubjectOut | None,
    origin: str | None = None,
    words: str | None = None,
) -> dict[str, Any]:
    """The run's line; an application's trigger is its origin (`Found.trigger`, apply A38)."""
    workflow = workflows.BY_KEY[group.workflow]
    trigger = workflows.TRIGGERS.get(origin or "", group.trigger)
    started = [step.started_at for step in steps if step.started_at]
    state = _status(steps, group.workflow)
    finished = _finished(steps, state)
    return {
        "id": group.key,
        "workflow": workflow.key,
        "workflow_title": workflow.title,
        "trigger": TriggerOut(
            kind="recorded" if trigger.node else "unknown",
            words=words or trigger.words,
            node=trigger.node if trigger.node in workflow.nodes else None,
        ),
        "subject": subject,
        "status": state,
        "created_at": group.since,
        "started_at": min(started) if started else None,
        "finished_at": finished,
        "duration_s": (finished - min(started)).total_seconds() if finished and started else None,
        "agent_runs": len(group.rows),
        "doing": workflows.DOING.get(workflow.key, workflows.DOING["other"]),
    }


class _Read:
    """Each group's steps and subject, its app's own rows read once for all the groups. A count
    reads no subject, no reading's count (a reading under way is so whatever it saved) and no
    reason; a list reads no reason; only a run's page does."""

    def __init__(
        self,
        db: Session,
        user_id: uuid.UUID,
        groups: list[_Group],
        whole: bool = True,
        reasons: bool = False,
    ) -> None:
        self.found = activity_steps.read(
            db, user_id, [(g.workflow, g.key, [row.id for row in g.rows]) for g in groups], reasons
        )
        self.subjects = _subjects(db, user_id, groups) if whole else {}
        rows = [row for group in groups for row in group.rows] if whole else []
        self.readings = activity_steps.readings(db, user_id, rows)
        self.definitions = catalog.load()

    def _found_steps(self, group: _Group) -> tuple[activity_steps.Found, list[StepOut]]:
        found = self.found.get(group.key) or activity_steps.Found()
        workflow = workflows.BY_KEY[group.workflow]
        return found, _steps(group, workflow, found, self.definitions, self.readings)

    def of(self, group: _Group) -> tuple[list[StepOut], dict[str, Any]]:
        found, steps = self._found_steps(group)
        subject = _subject(group, found, self.subjects)
        return steps, _summary(group, steps, subject, found.trigger, found.trigger_words)

    def ending(self, group: _Group) -> tuple[str, datetime | None]:
        """The run's status, and when it ended once it has."""
        steps = self._found_steps(group)[1]
        state = _status(steps, group.workflow)
        return state, _finished(steps, state)


def _scan(db: Session, user_id: uuid.UUID) -> Sequence[sa.Row[Any]]:
    return db.execute(
        sa.select(*_COLUMNS)
        .where(AgentRun.user_id == user_id)
        .order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
        .limit(SCAN_MAX)
    ).all()


def _list(
    sessions: sessionmaker[Session], user_id: uuid.UUID, workflow: str | None, limit: int
) -> WorkflowRunList:
    with sessions() as db:
        groups = _with_started(db, user_id, _group(_scan(db, user_id)))
        groups = [g for g in groups if workflow in (None, g.workflow)]
        groups = groups[:limit]
        read = _Read(db, user_id, groups)
        return WorkflowRunList(items=[WorkflowRunOut(**read.of(g)[1]) for g in groups])


@router.get("/runs", response_model=WorkflowRunList, dependencies=[Depends(_no_store)])
async def list_workflow_runs(
    user: CurrentUser,
    request: Request,
    workflow: Annotated[str | None, Query(max_length=64)] = None,
    limit: Annotated[int, Query(ge=1, le=LIST_MAX)] = 50,
) -> WorkflowRunList:
    """The caller's workflow runs, newest first: all of them, or one workflow's."""
    return await run_in_threadpool(_list, sessions_of(request), user.id, workflow, limit)


def ended_between(
    db: Session, user_id: uuid.UUID, among: frozenset[str], since: datetime, until: datetime
) -> list[WorkflowRunOut]:
    """The runs of the workflows `among` that ended after `since`, and not after `until`, oldest
    end first: what the person is notified of (app/notifications/watch.py)."""
    groups = [group for group in _group(_scan(db, user_id)) if group.workflow in among]
    read = _Read(db, user_id, groups, whole=False)
    over = []
    for group in groups:
        finished = read.ending(group)[1]
        if finished is not None and since < finished <= until:
            over.append(group)
    if not over:
        return []
    whole = _Read(db, user_id, over)
    runs = [WorkflowRunOut(**whole.of(group)[1]) for group in over]
    return sorted(runs, key=lambda run: (run.finished_at or since, run.id))


def _count(sessions: sessionmaker[Session], user_id: uuid.UUID) -> UnderWay:
    with sessions() as db:
        groups = _with_started(db, user_id, _group(_scan(db, user_id)))
        read = _Read(db, user_id, groups, whole=False)
        active: list[_Group] = []
        ended: list[EndedOut] = []
        for group in groups:
            state, finished = read.ending(group)
            if state in ACTIVE:
                active.append(group)
            elif finished is not None:
                ended.append(EndedOut(id=group.key, finished_at=finished))
        ended.sort(key=lambda one: (one.finished_at, one.id), reverse=True)
        shown = active[:LIST_MAX]
        whole = _Read(db, user_id, shown) if shown else None
        runs = [WorkflowRunOut(**whole.of(g)[1]) for g in shown] if whole else []
        return UnderWay(under_way=len(active), ended=ended[:ENDED_MAX], runs=runs)


@router.get("/count", response_model=UnderWay, dependencies=[Depends(_no_store)])
async def count_under_way(user: CurrentUser, request: Request) -> UnderWay:
    """How many of the caller's workflow runs the list shows under way, the Activity tab's
    count, those runs themselves (Activity's Running now), and the ids of those that ended last,
    newest end first, for the toast of a run's end: read on a short interval."""
    return await run_in_threadpool(_count, sessions_of(request), user.id)


def _bounded(said: str) -> str:
    return said if len(said) <= REASON_MAX else said[: REASON_MAX - 1].rstrip() + "\u2026"


def _explain(db: Session, user_id: uuid.UUID, steps: list[StepOut]) -> None:
    """Each step that did not succeed says why: the words its row stores (an agent run's error,
    after a reading's count), at most `REASON_MAX` characters."""
    failed = [
        uuid.UUID(step.id) for step in steps if step.kind == "agent" and step.status in PROBLEMS
    ]
    errors = (
        dict(
            db.execute(
                sa.select(AgentRun.id, AgentRun.error).where(
                    AgentRun.user_id == user_id, AgentRun.id.in_(failed)
                )
            ).all()
        )
        if failed
        else {}
    )
    for step in steps:
        if step.status not in EXPLAINED:
            continue
        error = errors.get(uuid.UUID(step.id)) if step.kind == "agent" else None
        parts = (step.note if step.kind == "agent" else None, error, step.reason)
        said = " ".join(part.strip() for part in parts if part and part.strip())
        step.reason = _bounded(said) if said else None


def _reason(steps: Sequence[StepOut], workflow: str) -> str | None:
    """Why a run failed, ended with a problem or had nothing to do: the step that made it so,
    in the words of `_explain`, else that it failed or ended with a problem."""
    judged, step = _judge(steps, workflow)
    if judged not in EXPLAINED or step is None:
        return None
    if step.reason:
        return _bounded(f"{step.name}: {step.reason}")
    return f"{step.name} failed." if step.status == "failure" else f"{step.name} had a problem."


def _detail(
    sessions: sessionmaker[Session], user_id: uuid.UUID, wanted: uuid.UUID
) -> WorkflowRunDetail | None:
    text = str(wanted)
    with sessions() as db:
        rows = db.execute(
            sa.select(*_COLUMNS).where(
                AgentRun.user_id == user_id,
                sa.or_(
                    AgentRun.id == wanted,
                    AgentRun.workflow_run_id == wanted,
                    AgentRun.input["ingestion_run_id"].astext == text,
                    AgentRun.input["application_id"].astext == text,
                    AgentRun.input["generation_id"].astext == text,
                ),
            )
        ).all()
        groups = _group(rows)
        if not groups:
            # A run under way with no agent run yet: its own row's.
            groups = [g for g in _with_started(db, user_id, []) if g.key == text]
        # An agent run's own id finds its workflow run (an old /runs/:id link).
        group = next((g for g in groups if g.key == text), None) or next(
            (g for g in groups if any(row.id == wanted for row in g.rows)), None
        )
        if group is None:
            return None
        if group.key != text:
            try:
                return _detail(sessions, user_id, uuid.UUID(group.key))
            except ValueError:
                return None
        read = _Read(db, user_id, [group], reasons=True)
        steps, summary = read.of(group)
        found = read.found.get(group.key) or activity_steps.Found()
        _explain(db, user_id, steps)
        workflow = workflows.BY_KEY[group.workflow]
        tokens_in = [row.input_tokens for row in group.rows if row.input_tokens is not None]
        tokens_out = [row.output_tokens for row in group.rows if row.output_tokens is not None]
        costs = [float(row.cost_usd) for row in group.rows if row.cost_usd is not None]
        kinds = {row.credential_kind.value for row in group.rows if row.credential_kind}
        return WorkflowRunDetail(
            **summary,
            flow=_flow_out(workflow),
            steps=steps,
            input_tokens=sum(tokens_in) if tokens_in else None,
            output_tokens=sum(tokens_out) if tokens_out else None,
            cost_usd=round(sum(costs), 6) if costs else None,
            credential_kind=kinds.pop() if len(kinds) == 1 else None,
            reason=_reason(steps, group.workflow) if summary["status"] in EXPLAINED else None,
            new_postings=found.added if group.workflow == "job_search" else None,
        )


@router.get("/runs/{run_id}", response_model=WorkflowRunDetail, dependencies=[Depends(_no_store)])
async def read_workflow_run(run_id: str, user: CurrentUser, request: Request) -> WorkflowRunDetail:
    """One workflow run of the caller, by its id or the id of one of its agent runs."""
    try:
        wanted = uuid.UUID(run_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND) from None
    found = await run_in_threadpool(_detail, sessions_of(request), user.id, wanted)
    if found is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return found
