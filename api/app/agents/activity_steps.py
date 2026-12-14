"""The app's own steps of a workflow run (Activity, agents A10), read from their own rows: the
sweep and its sources, the ingestion run and the steps it has not started, the hiring panel and
the generations still waiting, the application's state, and what each reading run saved. Each
query is bound to the caller's id. A step to come is `waiting`, with no time; its agent run, once
made, is an agent step instead. A step that did its work with a problem is `partial` (agents A14),
and a step that did not succeed says why in `reason` (`activity_words`).
"""

import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.agents import activity_words
from app.agents.catalog import NAMES
from app.agents.models import RunStatus
from app.apply.models import Application, ApplicationAnswer, ApplicationEvent, Mode, State
from app.documents.models import (
    Document,
    DocumentGeneration,
    DocumentPanel,
    GenerationStatus,
    Kind,
)
from app.ingestion.runs_models import IngestionRun, IngestionRunStep, StepStatus
from app.ingestion.runs_models import RunStatus as IngestionStatus
from app.jobs.models import Job, Sweep, SweepStatus

_SWEEP = {
    SweepStatus.running: "running",
    SweepStatus.done: "success",
    SweepStatus.failed: "failure",
}
_SOURCE = {"complete": "success", "no_matches": "success", "partial": "partial"}
# Why a source that failed was not tried again (sweep.not_retried).
_NOT_RETRIED = {
    "linkedin_cooldown": "not tried again, LinkedIn asked the app to wait",
    "no_time": "not tried again, no time left",
    "not_started": "not tried again",
}
# LinkedIn's public job search standing in for the browser search (jobs J20, linkedin_guest
# fall_back), by the browser search's reason.
_FALLBACK_SIGNIN = "LinkedIn's public job search, as you are not signed in to LinkedIn"
_FALLBACK_FAILED = "LinkedIn's public job search, as the browser search failed"
# Its public page read in the browser when the public job search refused or failed (jobs J22,
# linkedin_page fall_back), by the public job search's reason.
_FALLBACK_PAGE_REFUSED = "LinkedIn's public job search page, as the public API refused"
_FALLBACK_PAGE_FAILED = "LinkedIn's public job search page, as the public API failed"
_INGESTION = {
    IngestionStatus.running: "running",
    IngestionStatus.paused: "waiting",
    IngestionStatus.done: "success",
    IngestionStatus.failed: "failure",
    IngestionStatus.cancelled: "cancelled",
}
_PANEL = {"running": "running", "done": "success", "failed": "failure"}
_APPLICATION_RUNNING = {State.queued, State.filling, State.submitting, State.approved, State.held}
_APPLICATION_WAITING = {State.needs_person, State.ready}
_APPLICATION_DONE = {State.submitted, State.rehearsed}
# The ends whose reason quotes the apply agent's report.
_REPORTED = {
    State.failed,
    State.blocked,
    State.refused_by_site,
    State.submit_unknown,
    State.posting_closed,
}
# Ends that are not a failure: one that may have been sent, one whose posting closed.
_APPLICATION_ENDED = {State.submit_unknown: "partial", State.posting_closed: "skipped"}
_APPLICATION_STATE = {
    State.queued: "Queued",
    State.filling: "Filling the form",
    State.needs_person: "Waiting for your answer",
    State.ready: "Waiting for your approval",
    State.approved: "Approved",
    State.held: "Held before it is sent",
    State.submitting: "Being sent",
    State.submitted: "Sent",
    State.submit_unknown: "Sent, the site's answer unknown",
    State.refused_by_site: "Refused by the site",
    State.failed: "Failed",
    State.rehearsed: "Rehearsed, not sent",
    State.cancelled: "Cancelled",
    State.blocked: "Blocked",
    State.posting_closed: "The posting closed",
}
# The agent each ingestion step and each waiting generation runs, by kind.
_INGESTION_AGENT = {"transcribe": "document_transcribe", "extract": "profile_extract"}
_WRITER = {Kind.cv: "documents_cv", Kind.letter: "documents_letter"}
# The titles and places a sweep's subject names before it says how many more.
_SEARCH_TERMS = 3


@dataclass
class Found:
    """What the app's own rows say of one workflow run."""

    steps: list[dict[str, Any]] = field(default_factory=list)
    subject: str | None = None
    job_id: uuid.UUID | None = None
    # A sweep's count of the postings it added.
    added: int | None = None
    # An application's origin, a key of `workflows.TRIGGERS` (apply A38, `applier.origin`):
    # it says the run's trigger whatever its agent runs recorded.
    trigger: str | None = None
    # The trigger's words with their figures (apply A48: the score and the threshold).
    trigger_words: str | None = None


def _step(
    key: str,
    node: str | None,
    name: str,
    status: str,
    started: datetime | None = None,
    finished: datetime | None = None,
    note: str | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    return {
        "id": key,
        "kind": "system",
        "node": node,
        "name": name,
        "agent": None,
        "status": status,
        "started_at": started,
        "finished_at": finished,
        "duration_s": (finished - started).total_seconds() if started and finished else None,
        "private": False,
        "note": note,
        "reason": reason,
    }


def _uuid(text: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(text)
    except ValueError:
        return None


def _terms(search: Mapping[str, Any], name: str) -> list[str]:
    section = search.get(name)
    terms = section.get("terms") if isinstance(section, dict) else None
    return [t for t in terms if isinstance(t, str) and t] if isinstance(terms, list) else []


def _listed(terms: list[str]) -> str:
    shown = ", ".join(terms[:_SEARCH_TERMS])
    more = len(terms) - _SEARCH_TERMS
    return f"{shown} and {more} more" if more > 0 else shown


def search_words(stats: Mapping[str, Any]) -> str | None:
    """A sweep's search in a few words: the titles and places of its frozen scope."""
    scope = stats.get("search_scope")
    search = scope.get("search") if isinstance(scope, dict) else None
    if not isinstance(search, dict):
        return None
    titles, places = _terms(search, "title_include"), _terms(search, "location")
    if titles and places:
        return f"{_listed(titles)} in {_listed(places)}"
    if titles or places:
        return _listed(titles or places)
    return None


def _sweep_steps(key: uuid.UUID, row: Any) -> list[dict[str, Any]]:
    stats = row.stats or {}
    reading = stats.get("reading") or {}
    note = (
        f"{reading.get('read', 0)} postings read, {reading.get('left', 0)} left"
        if reading
        else None
    )
    steps = [
        _step(
            f"sweep:{key}",
            "sweep",
            "Sweep",
            _SWEEP[row.status],
            row.started_at,
            row.finished_at,
            note,
            row.error if row.status is SweepStatus.failed else None,
        )
    ]
    for index, source in enumerate(stats.get("sources") or []):
        if not isinstance(source, dict):
            continue
        name = str(source.get("host") or source.get("kind") or "A source")
        if source.get("phase") == "pending":
            status = "waiting" if row.status is SweepStatus.running else "cancelled"
        elif source.get("phase") == "running":
            status = "running"
        else:
            status = _SOURCE.get(str(source.get("outcome")), "failure")
            if source.get("outcome") == "not_attempted":
                status = "cancelled"
        # A website searched in the browser shows as its agent's step once that run exists.
        node = AGENT_OF_MODE.get(str(source.get("mode")), "sweep")
        if node != "sweep" and status != "waiting":
            continue
        why = activity_words.source(source.get("reason"), source.get("outcome"))
        key_ = f"source:{key}:{index}"
        steps.append(_step(key_, node, name, status, note=_source_note(source), reason=why))
    return steps


# The source modes an agent runs (its step once that run exists): a website in the browser,
# and "Anywhere on the web" (jobs J21).
AGENT_OF_MODE = {"llm_browser": "browser_discovery", "web": "web_discovery"}


def _source_note(source: Mapping[str, Any]) -> str | None:
    """What a source found, and its one retry (browser B24, sweep.RETRIED): a website's retry is
    its second agent step. LinkedIn's public job search says when it stood in for the browser
    search (jobs J20), and when its public page in the browser stood in for it (jobs J22)."""
    found = source.get("found")
    parts = [f"{found} found"] if isinstance(found, int) else []
    if source.get("attempt") == 2:
        parts.append("tried twice")
    if source.get("fallback") == "guest" and source.get("mode") == "api":
        signin = source.get("fallback_after") == "linkedin_signin"
        parts.append(_FALLBACK_SIGNIN if signin else _FALLBACK_FAILED)
    if source.get("fallback") == "page" and source.get("mode") == "api":
        refused = source.get("fallback_after") == "linkedin_rate_limited"
        parts.append(_FALLBACK_PAGE_REFUSED if refused else _FALLBACK_PAGE_FAILED)
    why = _NOT_RETRIED.get(str(source.get("not_retried")))
    if why is not None:
        parts.append(why)
    return ", ".join(parts) or None


def _sweeps(db: Session, user_id: uuid.UUID, keys: Sequence[uuid.UUID]) -> dict[uuid.UUID, Found]:
    rows = db.execute(
        sa.select(
            Sweep.id, Sweep.status, Sweep.started_at, Sweep.finished_at, Sweep.stats, Sweep.error
        ).where(Sweep.id.in_(keys), Sweep.user_id == user_id)
    ).all()
    found: dict[uuid.UUID, Found] = {}
    for row in rows:
        stats = row.stats or {}
        added = stats.get("new")
        found[row.id] = Found(
            _sweep_steps(row.id, row),
            search_words(stats),
            added=added if isinstance(added, int) and not isinstance(added, bool) else None,
        )
    return found


def _ingestions(
    db: Session, user_id: uuid.UUID, keys: Sequence[uuid.UUID]
) -> dict[uuid.UUID, Found]:
    found: dict[uuid.UUID, Found] = {}
    waiting: dict[uuid.UUID, str] = {}
    for run in db.execute(
        sa.select(
            IngestionRun.id, IngestionRun.status, IngestionRun.created_at, IngestionRun.finished_at
        ).where(IngestionRun.id.in_(keys), IngestionRun.user_id == user_id)
    ).all():
        found[run.id] = Found(
            [
                _step(
                    f"ingestion:{run.id}",
                    "run",
                    "Ingestion run",
                    _INGESTION[run.status],
                    run.created_at,
                    run.finished_at,
                )
            ]
        )
        going = run.status in (IngestionStatus.running, IngestionStatus.paused)
        waiting[run.id] = "waiting" if going else "cancelled"
    if not found:
        return found
    planned = db.execute(
        sa.select(IngestionRunStep.id, IngestionRunStep.ingestion_run_id, IngestionRunStep.kind)
        .where(
            IngestionRunStep.ingestion_run_id.in_(list(found)),
            IngestionRunStep.status == StepStatus.planned,
            IngestionRunStep.agent_run_id.is_(None),
        )
        .order_by(IngestionRunStep.position)
    ).all()
    for step in planned:
        agent = _INGESTION_AGENT[str(getattr(step.kind, "value", step.kind))]
        found[step.ingestion_run_id].steps.append(
            _step(f"ingestion-step:{step.id}", agent, NAMES[agent], waiting[step.ingestion_run_id])
        )
    return found


def _documents(
    db: Session, user_id: uuid.UUID, runs: Mapping[uuid.UUID, Sequence[uuid.UUID]]
) -> dict[uuid.UUID, Found]:
    found = {key: Found() for key in runs}
    owner = {run_id: key for key, run_ids in runs.items() for run_id in run_ids}
    panels = db.execute(
        sa.select(
            DocumentPanel.id,
            DocumentPanel.source_run_id,
            DocumentPanel.kind,
            DocumentPanel.status,
            DocumentPanel.failed,
            DocumentPanel.started_at,
            DocumentPanel.finished_at,
        )
        .where(DocumentPanel.user_id == user_id, DocumentPanel.source_run_id.in_(list(owner)))
        .order_by(DocumentPanel.created_at)
    ).all()
    for panel in panels:
        status = _PANEL.get(panel.status, "failure")
        if status == "running" and panel.started_at is None:
            status = "waiting"
        # A panel that ended whole but for one step (the screen after) did its work.
        if status == "success" and panel.failed:
            status = "partial"
        found[owner[panel.source_run_id]].steps.append(
            _step(
                f"panel:{panel.id}",
                "panel",
                f"Hiring panel of the {panel.kind}",
                status,
                panel.started_at,
                panel.finished_at,
                reason=activity_words.panel(panel.failed)
                if status in ("failure", "partial")
                else None,
            )
        )
    # The generations of the same click (`documents.flows.posting_flow`) no run started yet.
    clicks = {
        (first.created_at, first.posting_id): first.id
        for first in db.execute(
            sa.select(DocumentGeneration.id, DocumentGeneration.created_at, Document.posting_id)
            .join(Document, Document.id == DocumentGeneration.document_id)
            .where(DocumentGeneration.id.in_(list(runs)), DocumentGeneration.user_id == user_id)
        ).all()
        if first.posting_id is not None
    }
    if not clicks:
        return found
    waiting = db.execute(
        sa.select(
            DocumentGeneration.id,
            DocumentGeneration.created_at,
            Document.posting_id,
            Document.kind,
        )
        .join(Document, Document.id == DocumentGeneration.document_id)
        .where(
            DocumentGeneration.user_id == user_id,
            sa.tuple_(DocumentGeneration.created_at, Document.posting_id).in_(list(clicks)),
            DocumentGeneration.run_id.is_(None),
            DocumentGeneration.status.in_((GenerationStatus.queued, GenerationStatus.waiting)),
        )
        .order_by(DocumentGeneration.id)
    ).all()
    for generation in waiting:
        agent = _WRITER.get(generation.kind)
        if agent is not None:
            found[clicks[(generation.created_at, generation.posting_id)]].steps.append(
                _step(f"generation:{generation.id}", agent, NAMES[agent], "waiting")
            )
    return found


@dataclass(frozen=True)
class Started:
    """A workflow run the app's own row says is under way, which may have no agent run yet."""

    workflow: str
    key: str
    since: datetime
    # A key of `workflows.TRIGGERS`, None when the row does not say.
    trigger: str | None


def started(db: Session, user_id: uuid.UUID, most: int) -> list[Started]:
    """The caller's sweeps, ingestion runs and applications under way, at most `most` of each,
    newest first (agents A16): a sweep searching websites with no agent, an application queued
    before its apply agent starts (Apply myself left out), an ingestion run before its first
    step's run."""
    out: list[Started] = []
    for row in db.execute(
        sa.select(Sweep.id, Sweep.started_at, Sweep.trigger, Sweep.stats)
        .where(Sweep.user_id == user_id, Sweep.status == SweepStatus.running)
        .order_by(Sweep.started_at.desc())
        .limit(most)
    ).all():
        scope = (row.stats or {}).get("search_scope")
        by = scope.get("started_by") if isinstance(scope, dict) else None
        said = (
            "schedule"
            if row.trigger == "schedule"
            else "onboarding"
            if by == "onboarding"
            else "search"
        )
        out.append(Started("job_search", str(row.id), row.started_at, said))
    for row in db.execute(
        sa.select(IngestionRun.id, IngestionRun.created_at, IngestionRun.started_from)
        .where(
            IngestionRun.user_id == user_id,
            IngestionRun.status.in_((IngestionStatus.running, IngestionStatus.paused)),
        )
        .order_by(IngestionRun.created_at.desc())
        .limit(most)
    ).all():
        said = "onboarding_read" if row.started_from == "onboarding" else "read"
        out.append(Started("fill_profile", str(row.id), row.created_at, said))
    for row in db.execute(
        sa.select(Application.id, Application.created_at)
        .where(
            Application.user_id == user_id,
            Application.state.in_(_APPLICATION_RUNNING | _APPLICATION_WAITING),
            # Apply myself waits on the person, never on the app.
            Application.mode != Mode.manual,
        )
        .order_by(Application.created_at.desc())
        .limit(most)
    ).all():
        out.append(Started("application", str(row.id), row.created_at, None))
    return out


def _application_status(state: State) -> str:
    if state in _APPLICATION_RUNNING:
        return "running"
    if state in _APPLICATION_WAITING:
        return "waiting"
    if state in _APPLICATION_DONE:
        return "success"
    if state in _APPLICATION_ENDED:
        return _APPLICATION_ENDED[state]
    return "cancelled" if state is State.cancelled else "failure"


def _reports(db: Session, user_id: uuid.UUID, keys: Sequence[uuid.UUID]) -> dict[uuid.UUID, str]:
    """The apply agent's own account of each application, as its job page reads it (apply A20):
    the person's own text, which may hold an address or a number, so it is served to them only."""
    from app.apply.applier import REPORT_KEY

    found: dict[uuid.UUID, str] = {}
    for application_id, value in db.execute(
        sa.select(ApplicationAnswer.application_id, ApplicationAnswer.value).where(
            ApplicationAnswer.application_id.in_(keys),
            ApplicationAnswer.user_id == user_id,
            ApplicationAnswer.field_key == REPORT_KEY,
        )
    ).all():
        said = value.get("summary") if isinstance(value, dict) else None
        if isinstance(said, str) and said.strip():
            found[application_id] = said
    return found


def _applications(
    db: Session, user_id: uuid.UUID, keys: Sequence[uuid.UUID], reasons: bool = True
) -> dict[uuid.UUID, Found]:
    rows = db.execute(
        sa.select(
            Application.id,
            Application.state,
            Application.mode,
            Application.error_code,
            Application.created_at,
            Application.updated_at,
            Job.id.label("job_id"),
            Job.title,
            Job.company,
        )
        .outerjoin(Job, sa.and_(Job.id == Application.posting_id, Job.user_id == user_id))
        .where(Application.id.in_(keys), Application.user_id == user_id)
    ).all()
    ended = [row.id for row in rows if row.state in _REPORTED]
    origins = _origins(db, user_id, rows) if rows else {}
    reports = _reports(db, user_id, ended) if reasons and ended else {}
    found: dict[uuid.UUID, Found] = {}
    for row in rows:
        status = _application_status(row.state)
        finished = None if status in ("running", "waiting") else row.updated_at
        why = (
            activity_words.application(row.state.value, row.error_code, reports.get(row.id))
            if reasons
            else None
        )
        step = _step(
            f"application:{row.id}",
            "fill",
            "Application",
            status,
            row.created_at,
            finished,
            _APPLICATION_STATE[row.state],
            why,
        )
        subject = f"{row.title} at {row.company}" if row.job_id else None
        origin = origins.get(row.id)
        found[row.id] = Found(
            [step],
            subject,
            row.job_id,
            trigger=origin if origin is None else origin.split(":", 1)[0],
            trigger_words=origin.split(":", 1)[1] if origin and ":" in origin else None,
        )
    return found


def _origins(db: Session, user_id: uuid.UUID, rows: Sequence[Any]) -> dict[uuid.UUID, str]:
    """Each application's origin (apply A38, `applier.origin`, read for many at once): a start
    by a combined score (A48) is `score:` and its sentence (`score_start.reason`); a Like with
    Full auto on, or a Full auto item the agent filled (`agent_full_auto`), is `like`; another
    Like `like_review`; else the click on Apply."""
    from app.apply import score_start
    from app.apply.confirm import FULL_AUTO_EVENT

    keys = [row.id for row in rows]
    events = db.execute(
        sa.select(
            ApplicationEvent.application_id,
            ApplicationEvent.kind,
            ApplicationEvent.data["mode_after_like"].astext,
            ApplicationEvent.data,
        ).where(
            ApplicationEvent.application_id.in_(keys),
            ApplicationEvent.user_id == user_id,
            ApplicationEvent.kind.in_(("liked", FULL_AUTO_EVENT, score_start.EVENT)),
        )
    ).all()
    liked = {key: mode for key, kind, mode, _ in events if kind == "liked"}
    taken = {key for key, kind, _, _ in events if kind == FULL_AUTO_EVENT}
    scored = {key: data for key, kind, _, data in events if kind == score_start.EVENT}
    found: dict[uuid.UUID, str] = {}
    for row in rows:
        if row.id in scored:
            found[row.id] = f"score:{score_start.reason(scored[row.id])}"
        elif row.mode is Mode.full_auto or row.id in taken or liked.get(row.id) == "full_auto":
            found[row.id] = "like"
        else:
            found[row.id] = "like_review" if row.id in liked else "apply"
    return found


_READERS = {
    "job_search": _sweeps,
    "fill_profile": _ingestions,
}


def read(
    db: Session,
    user_id: uuid.UUID,
    runs: Iterable[tuple[str, str, Sequence[uuid.UUID]]],
    reasons: bool = True,
) -> dict[str, Found]:
    """The app's own steps and subject of the caller's workflow runs, each given as its
    workflow, its id and its agent runs' ids, by its id; a run no row speaks of is left out.
    `reasons` False (a list, the count) reads no application's report."""
    asked: dict[str, dict[uuid.UUID, Sequence[uuid.UUID]]] = {}
    named: dict[uuid.UUID, str] = {}
    for workflow, key, run_ids in runs:
        found = _uuid(key)
        if found is not None:
            asked.setdefault(workflow, {})[found] = run_ids
            named[found] = key
    out: dict[uuid.UUID, Found] = {}
    for workflow, reader in _READERS.items():
        if asked.get(workflow):
            out.update(reader(db, user_id, list(asked[workflow])))
    if asked.get("application"):
        out.update(_applications(db, user_id, list(asked["application"]), reasons))
    documents = {**asked.get("posting_documents", {}), **asked.get("base_cv", {})}
    if documents:
        out.update(_documents(db, user_id, documents))
    return {named[key]: found for key, found in out.items()}


# The agents that read postings they are given (`job_ids`), and the word for what they did.
READINGS = {"posting_reader": False, "jobs_match": True}


@dataclass(frozen=True)
class Reading:
    """What one reading run did: its status from its count (None while it goes on or once
    cancelled: its agent run's own), and the count in words."""

    status: str | None
    words: str


def _done_by(at: datetime | None, row: Any) -> bool:
    start = row.started_at or row.created_at
    return at is not None and at >= start and (row.finished_at is None or at <= row.finished_at)


def _rated_at(match: Any) -> datetime | None:
    held = match.get("rated_at") if isinstance(match, Mapping) else None
    try:
        return datetime.fromisoformat(held) if isinstance(held, str) else None
    except ValueError:
        return None


def readings(db: Session, user_id: uuid.UUID, rows: Iterable[Any]) -> dict[uuid.UUID, Reading]:
    """Each reading run's postings saved (`read_at`) or rated (`match.rated_at`) while it ran,
    of those it was given, by its id: a run that ended with none is a failure, with some a run
    done with a problem, whatever its agent run's status; a cancelled run stays cancelled."""
    given: dict[uuid.UUID, tuple[Any, list[uuid.UUID]]] = {}
    for row in rows:
        held = row.job_ids if row.agent in READINGS else None
        ids = {one for text in held if (one := _uuid(text))} if isinstance(held, list) else set()
        if ids and all(isinstance(text, str) for text in held or ()):
            given[row.id] = (row, sorted(ids))
    if not given:
        return {}
    wanted = {job_id for _, ids in given.values() for job_id in ids}
    stored = {
        job.id: (job.read_at, _rated_at(job.match))
        for job in db.execute(
            sa.select(Job.id, Job.read_at, Job.match).where(
                Job.user_id == user_id, Job.id.in_(wanted)
            )
        ).all()
    }
    out: dict[uuid.UUID, Reading] = {}
    for run_id, (row, ids) in given.items():
        rated = READINGS[row.agent]
        done = sum(1 for one in ids if _done_by(stored.get(one, (None, None))[int(rated)], row))
        words = activity_words.reading(done, len(ids), rated)
        status: str | None
        if row.status in (RunStatus.queued, RunStatus.running, RunStatus.cancelled):
            status = None
        elif done == 0:
            status = "failure"
        elif done < len(ids) or row.status is RunStatus.failed:
            status = "partial"
        else:
            status = "success"
        out[run_id] = Reading(status, words)
    return out
