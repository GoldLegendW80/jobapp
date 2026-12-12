"""Agent runs and their events in the database: the state machine both the api and the worker
go through (SPEC-agents.md, Data model).

    queued --claim--> running --finish--> done | failed | cancelled
    queued --cancel or queue down--> cancelled | failed

Every transition is one conditional UPDATE on the status it leaves, so two actors racing (the
user cancelling while the worker claims, a reaper and a finishing run) never both win: the loser
changes nothing and learns it from the returned row count. Reads for a user always filter on
that user (another user's run is "not found").

Events: `seq` counts from 1 per run. The api writes the first one (`status: queued`) with the
run, and the cancel of a queued run; from the claim on, only the run's own runner appends
(app/agents/runner.py), so there is one writer and seq never collides (the unique constraint on
(run_id, seq) would refuse it). The runner starts from `next_seq` after its claim.
"""

import enum
import math
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session, aliased

from app.agents.models import (
    FINAL_STATUSES,
    AgentEvent,
    AgentOverride,
    AgentRun,
    CredentialKind,
    RunStatus,
)

# At most this many queued or running runs per user at once; a further start answers 429.
ACTIVE_PER_USER = 4
INTERRUPTED = "Interrupted: the worker restarted while this run was running."
STOPPED = "Interrupted: the worker stopped while this run was running."
LOST = "The run never started: its queue message was lost."
STALE = "The run stopped reporting and was marked failed."
QUEUE_DOWN = "The agent queue is unavailable. Try again in a minute."
# Agents A13: a waiting run whose time passed this long ago, and whose job is gone from the
# queue (the worker's reaper asks it), lost whoever was to start it.
WAIT_LOST_AFTER = timedelta(minutes=10)
WAIT_LOST = "The run was waiting to start and its queue message was lost."


class ActiveRunsError(Exception):
    """The user already has ACTIVE_PER_USER queued or running runs."""


def runs_of(user_id: uuid.UUID) -> sa.Select[tuple[AgentRun]]:
    return sa.select(AgentRun).where(AgentRun.user_id == user_id)


def get_run(db: Session, user_id: uuid.UUID, run_id: uuid.UUID) -> AgentRun | None:
    return db.execute(
        runs_of(user_id).where(AgentRun.id == run_id).execution_options(populate_existing=True)
    ).scalar_one_or_none()


def list_runs(
    db: Session,
    user_id: uuid.UUID,
    limit: int,
    before: datetime | None = None,
    *,
    job_id: uuid.UUID | None = None,
    agent: str | None = None,
) -> Sequence[AgentRun]:
    query = runs_of(user_id)
    if before is not None:
        query = query.where(AgentRun.created_at < before)
    if job_id is not None:
        query = query.where(AgentRun.job_id == job_id)
    if agent is not None:
        query = query.where(AgentRun.agent == agent)
    return db.scalars(
        query.order_by(AgentRun.created_at.desc(), AgentRun.id.desc()).limit(limit)
    ).all()


def count_active(db: Session, user_id: uuid.UUID) -> int:
    return (
        db.scalar(
            sa.select(sa.func.count())
            .select_from(AgentRun)
            .where(
                AgentRun.user_id == user_id,
                AgentRun.status.in_((RunStatus.queued, RunStatus.running)),
            )
        )
        or 0
    )


def events_after(
    db: Session, run_id: uuid.UUID, after_seq: int = 0, limit: int = 500
) -> Sequence[AgentEvent]:
    return db.scalars(
        sa.select(AgentEvent)
        .where(AgentEvent.run_id == run_id, AgentEvent.seq > after_seq)
        .order_by(AgentEvent.seq)
        .limit(limit)
    ).all()


def next_seq(db: Session, run_id: uuid.UUID) -> int:
    last = db.scalar(sa.select(sa.func.max(AgentEvent.seq)).where(AgentEvent.run_id == run_id))
    return (last or 0) + 1


def append_event(
    db: Session, run_id: uuid.UUID, seq: int, kind: str, data: dict[str, Any], now: datetime
) -> None:
    db.add(AgentEvent(run_id=run_id, seq=seq, kind=kind, data=data, at=now))
    db.flush()


@dataclass(frozen=True)
class WorkflowRef:
    """The workflow run an agent run belongs to (Activity, A10): the workflow's key
    (`workflows.WORKFLOWS`), the id of the thing it groups (a sweep, an ingestion run, an
    application, the first run of a click) and how it was triggered (`workflows.TRIGGERS`)."""

    workflow: str
    run_id: uuid.UUID | None = None
    trigger: str | None = None


def joining(db: Session, run_id: uuid.UUID | None) -> WorkflowRef | None:
    """The workflow run of another agent run, for a step that joins it (the hiring panel joins
    the writer run it reviews): its workflow and its workflow run, never its trigger. None when
    that run recorded no workflow (an older run)."""
    if run_id is None:
        return None
    found = db.execute(
        sa.select(AgentRun.workflow, AgentRun.workflow_run_id).where(AgentRun.id == run_id)
    ).one_or_none()
    if found is None or found.workflow is None:
        return None
    # A run recorded with no id of its own is its workflow run (`workflows.group_of`).
    return WorkflowRef(found.workflow, found.workflow_run_id or run_id)


def create_run(
    db: Session,
    user_id: uuid.UUID,
    agent: str,
    job_id: uuid.UUID | None,
    data: dict[str, Any],
    model: str,
    now: datetime,
    flow: WorkflowRef | None = None,
) -> AgentRun:
    """A queued run and its first event. Raises ActiveRunsError over ACTIVE_PER_USER. The caller
    commits, then enqueues."""
    # Serialises the count and the insert per user (two clicks at once cannot both pass).
    db.execute(sa.select(sa.func.pg_advisory_xact_lock(_lock_key(user_id))))
    if count_active(db, user_id) >= ACTIVE_PER_USER:
        raise ActiveRunsError
    run = AgentRun(
        user_id=user_id,
        agent=agent,
        job_id=job_id,
        status=RunStatus.queued,
        input=data,
        model=model,
        created_at=now,
        workflow=flow.workflow if flow else None,
        workflow_run_id=flow.run_id if flow else None,
        workflow_trigger=flow.trigger if flow else None,
    )
    db.add(run)
    db.flush()
    append_event(db, run.id, 1, "status", {"status": RunStatus.queued.value}, now)
    return run


def lock_user(db: Session, user_id: uuid.UUID) -> None:
    """The person's run lock, until the transaction ends (create_run's, and the claim's pace)."""
    db.execute(sa.select(sa.func.pg_advisory_xact_lock(_lock_key(user_id))))


def _lock_key(user_id: uuid.UUID) -> int:
    # A 63 bit key from the user id, in its own namespace (the high bits of the uuid).
    return (user_id.int >> 65) ^ 0x6A6F_6261_6770


class CancelOutcome(enum.StrEnum):
    cancelled = "cancelled"  # was queued: cancelled now, the worker will skip it
    requested = "requested"  # is running: the worker stops it within a second or so
    final = "final"  # already done, failed or cancelled: nothing to do
    missing = "missing"


def request_cancel(
    db: Session, user_id: uuid.UUID, run_id: uuid.UUID, now: datetime
) -> CancelOutcome:
    """Cancel the caller's run. The caller commits."""
    queued = db.execute(
        sa.update(AgentRun)
        .where(
            AgentRun.id == run_id,
            AgentRun.user_id == user_id,
            AgentRun.status == RunStatus.queued,
        )
        .values(status=RunStatus.cancelled, cancel_requested_at=now, finished_at=now)
        .execution_options(synchronize_session=False)
    )
    if queued.rowcount:
        append_event(
            db, run_id, next_seq(db, run_id), "status", {"status": RunStatus.cancelled.value}, now
        )
        return CancelOutcome.cancelled
    running = db.execute(
        sa.update(AgentRun)
        .where(
            AgentRun.id == run_id,
            AgentRun.user_id == user_id,
            AgentRun.status == RunStatus.running,
        )
        .values(cancel_requested_at=sa.func.coalesce(AgentRun.cancel_requested_at, now))
        .execution_options(synchronize_session=False)
    )
    if running.rowcount:
        return CancelOutcome.requested
    return CancelOutcome.missing if get_run(db, user_id, run_id) is None else CancelOutcome.final


def cancel_requested(db: Session, run_id: uuid.UUID) -> bool:
    return (
        db.scalar(sa.select(AgentRun.cancel_requested_at).where(AgentRun.id == run_id)) is not None
    )


# --- worker side ------------------------------------------------------------------------------


def claim(db: Session, run_id: uuid.UUID, now: datetime) -> AgentRun | None:
    """queued -> running, or None when the run is not queued (cancelled meanwhile, unknown, or
    already claimed). The caller commits."""
    claimed = db.execute(
        sa.update(AgentRun)
        .where(AgentRun.id == run_id, AgentRun.status == RunStatus.queued)
        .values(status=RunStatus.running, started_at=now)
        .returning(AgentRun.id)
    ).scalar_one_or_none()
    if claimed is None:
        return None
    return db.get(AgentRun, run_id, populate_existing=True)


def record_credential_kind(
    db: Session, run_id: uuid.UUID, kind: CredentialKind, model: str | None = None
) -> None:
    """The kind of credential the run is about to use (never the secret): what says later
    whether its cost was billed (an API key) or is an estimate (a subscription). With `model`,
    also the model chosen for that kind (an agent that names a model per kind of credential,
    ingestion G6): the run was created before anyone knew which credential it would read. The
    caller commits."""
    values: dict[str, Any] = {"credential_kind": kind}
    if model is not None:
        values["model"] = model
    db.execute(
        sa.update(AgentRun)
        .where(AgentRun.id == run_id)
        .values(**values)
        .execution_options(synchronize_session=False)
    )


def record_tokens(db: Session, run_id: uuid.UUID, input_tokens: int, output_tokens: int) -> None:
    """What a running run has counted so far (a run with a token budget, ingestion G6), written
    with its events while it runs. `finish` replaces it with the final figures. A run that never
    gets to its end (the worker is killed, a reaper fails the run) keeps these: whoever adds up
    what a chain of runs spent does not lose the run that was cut. The caller commits."""
    db.execute(
        sa.update(AgentRun)
        .where(AgentRun.id == run_id, AgentRun.status == RunStatus.running)
        .values(input_tokens=input_tokens, output_tokens=output_tokens)
        .execution_options(synchronize_session=False)
    )


@dataclass(frozen=True)
class Outcome:
    status: RunStatus
    error: str | None = None
    output: dict[str, Any] | None = None
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: Decimal | None = None


def finish(db: Session, run_id: uuid.UUID, outcome: Outcome, now: datetime) -> bool:
    """running -> a final status with its results; False when the run was not running (a
    reaper got there first). The caller commits."""
    if outcome.status not in FINAL_STATUSES:
        raise ValueError(f"not a final status: {outcome.status}")
    values: dict[str, Any] = {
        "status": outcome.status,
        "error": outcome.error,
        "output": outcome.output,
        "input_tokens": outcome.input_tokens,
        "output_tokens": outcome.output_tokens,
        "cost_usd": outcome.cost_usd,
        "finished_at": now,
    }
    if outcome.model is not None:
        values["model"] = outcome.model
    result = db.execute(
        sa.update(AgentRun)
        .where(AgentRun.id == run_id, AgentRun.status == RunStatus.running)
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    return bool(result.rowcount)


def requeue(
    db: Session, run_id: uuid.UUID, seq: int, waiting: dict[str, Any], now: datetime
) -> bool:
    """running -> queued, for a run Anthropic refused before it did anything (agents A13,
    busy.py): its `status` step and its `waiting` step from `seq`. False when it was no longer
    running. The caller (the run's own runner, its only writer while it runs) commits."""
    result = db.execute(
        sa.update(AgentRun)
        .where(AgentRun.id == run_id, AgentRun.status == RunStatus.running)
        .values(status=RunStatus.queued)
        .execution_options(synchronize_session=False)
    )
    if not result.rowcount:
        return False
    append_event(db, run_id, seq, "status", {"status": RunStatus.queued.value}, now)
    append_event(db, run_id, seq + 1, "waiting", waiting, now)
    return True


def hold_queued(db: Session, run_id: uuid.UUID, waiting: dict[str, Any], now: datetime) -> bool:
    """A `waiting` step on a queued run, under its row lock, so that a Cancel (which writes the
    run's next step too) comes before or after it, never beside it. False when it is no longer
    queued. The caller commits."""
    status = db.scalar(sa.select(AgentRun.status).where(AgentRun.id == run_id).with_for_update())
    if status is not RunStatus.queued:
        return False
    append_event(db, run_id, next_seq(db, run_id), "waiting", waiting, now)
    return True


def fail_queued(db: Session, run_id: uuid.UUID, error: str, now: datetime) -> bool:
    """queued -> failed (the queue refused the job). The caller commits."""
    result = db.execute(
        sa.update(AgentRun)
        .where(AgentRun.id == run_id, AgentRun.status == RunStatus.queued)
        .values(status=RunStatus.failed, error=error, finished_at=now)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount:
        append_event(
            db,
            run_id,
            next_seq(db, run_id),
            "status",
            {"status": RunStatus.failed.value, "error": error},
            now,
        )
    return bool(result.rowcount)


def _fail_where(db: Session, condition: sa.ColumnElement[bool], error: str, now: datetime) -> int:
    # The reapers break the one-writer rule on purpose: they write a run's last event with
    # next_seq. reap_orphans runs before any runner of this process; reap_stale only touches runs
    # past every limit, whose runner, if one still lived, would collide on (run_id, seq). The
    # unique constraint then fails that write instead of mixing up the log, and finish() leaves a
    # run that is no longer running alone.
    ids = db.scalars(
        sa.update(AgentRun)
        .where(condition)
        .values(status=RunStatus.failed, error=error, finished_at=now)
        .returning(AgentRun.id)
        .execution_options(synchronize_session=False)
    ).all()
    for run_id in ids:
        append_event(
            db,
            run_id,
            next_seq(db, run_id),
            "status",
            {"status": RunStatus.failed.value, "error": error},
            now,
        )
    return len(ids)


def reap_orphans(db: Session, now: datetime) -> int:
    """At worker start: every run still `running` was running in the process that died (one
    worker process runs agents). The caller commits."""
    return _fail_where(db, AgentRun.status == RunStatus.running, INTERRUPTED, now)


def reap_stale(
    db: Session,
    now: datetime,
    running_after: timedelta,
    queued_after: timedelta,
    own_after: Callable[[float], timedelta] | None = None,
) -> int:
    """Periodically: runs running longer than any limit allows (the runner could not write its
    end), and runs queued so long that their queue message must be lost. The caller commits.

    A run whose recorded version raised its wall time (agents A7) is stale only once it is past
    `own_after` of that wall time too: the value saved, read without the ceiling, so never
    before the runner's own clock has stopped it."""
    stale_running = sa.and_(
        AgentRun.status == RunStatus.running, AgentRun.started_at < now - running_after
    )
    if own_after is not None:
        raised = db.execute(
            sa.select(
                AgentRun.id, AgentRun.started_at, AgentOverride.changes["wall_time_s"].label("wall")
            )
            .join(
                AgentOverride,
                sa.and_(
                    AgentOverride.agent == AgentRun.agent,
                    AgentOverride.version == AgentRun.agent_version,
                ),
            )
            .where(stale_running)
        ).all()
        kept = [
            row.id
            for row in raised
            if isinstance(row.wall, int | float)
            and not isinstance(row.wall, bool)
            and math.isfinite(row.wall)
            and row.started_at >= now - max(running_after, own_after(float(row.wall)))
        ]
        if kept:
            stale_running = sa.and_(stale_running, AgentRun.id.not_in(kept))
    count = _fail_where(db, stale_running, STALE, now)
    later = aliased(AgentEvent)
    stale_queued = sa.and_(
        AgentRun.status == RunStatus.queued,
        AgentRun.created_at < now - queued_after,
        # Agents A15: a run waiting for a usage limit's reset (days, for a weekly one) is not
        # lost; the reaper of lost waits fails it once its job is gone.
        ~sa.exists().where(
            AgentEvent.run_id == AgentRun.id,
            AgentEvent.kind == "waiting",
            AgentEvent.data["reason"].astext == "limit",
            ~sa.exists().where(later.run_id == AgentRun.id, later.seq > AgentEvent.seq),
        ),
    )
    return count + _fail_where(db, stale_queued, LOST, now)


def fail_lost_waits(db: Session, lost: Sequence[tuple[uuid.UUID, int]], now: datetime) -> int:
    """Agents A13: each run of `lost` still `queued` whose last step is still the `waiting` step
    of that seq (the one whose job the reaper found gone) fails with WAIT_LOST, under the run's
    row lock: a job that claims or holds it meanwhile comes before or after, never beside. The
    caller commits."""
    count = 0
    for run_id, seq in lost:
        status = db.scalar(
            sa.select(AgentRun.status).where(AgentRun.id == run_id).with_for_update()
        )
        if status is not RunStatus.queued or next_seq(db, run_id) != seq + 1:
            continue
        still = sa.and_(AgentRun.id == run_id, AgentRun.status == RunStatus.queued)
        count += _fail_where(db, still, WAIT_LOST, now)
    return count
