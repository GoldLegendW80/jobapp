"""The Like and the review queue (apply A12; SPEC-apply, "API" and "Frontend", `/applications`).

- POST /api/postings/{posting_id}/like: `likes.on_like`, the Like of the jobs list until the swipe
  deck (#74) calls it. 201 with the application and the documents asked; 409 `{detail, code,
  application_id}` for a refusal (A2's codes and `same_role_live`; `posting_closed` with the
  page's own sentence when the posting's address, read first, says it is closed), 409 `busy`
  past a lock timeout; 404 for a posting that is not the person's.
- GET /api/apply/queue: the person's applications the queue shows, those waiting for the person
  first (`ready`, `needs_person`, `refused_by_site`, `submit_unknown`), then those under way
  (`queued`, `filling`, `approved`, `held`, `submitting`), oldest first within each; Apply myself
  is never in it. Each card holds the company and the title, the newest "before" screenshot,
  the count of fields left (and of those required), the documents filled with their check
  (`documents_review`: in Review first only, a page overflow or a correction asks a look), and
  the reason a `ready` item came back (`error_code`, else the code of its last refused
  decision), with its sentence. Full auto (A13b): a Full auto item `ready` for the app's
  decision is under way; a rehearsal waiting for its answer to "Does this look right?"
  (`rehearsed`, `mode` full_auto, no No recorded) waits for the person too (`rehearsal`
  true); a `held` item carries the end of its hold (`hold_until`); `now` is the server's
  time, so a countdown never reads the page's clock. A `queued` item says what it waits for in
  `needs`, which the tick keeps true for each one (apply A26, `run.refresh`): its documents
  (`documents:<reason>`), its turn of the browser (`browser_line`), or the person's own sessions
  there, which take every slot of theirs (`browser_yours`); in line, `place` is its place in
  the person's line (`run.in_line`, the one the tick ranks), oldest click first (1: the next),
  read with the items.
- GET /api/apply/queue/count: how many wait for the person, for the app shell, and how many of
  them need the person before the form can go on (`needs_you`: `needs_person`, apply A10a's dot).
- POST /api/apply/queue/{application_id}/reject `{skip_posting}`: Reject (A6's `gate.cancel`,
  `ready` or `needs_person` to `cancelled`, the posting kept); with `skip_posting` the posting
  also moves to `skipped` in the same transaction, from a status before `applied` only.

Approve and Edit are A6's routes (`/approval`, `/approve`, `/answers/{field}`): every decision of
the queue goes through the gate, its caps and its pace. The user always comes from the session;
another person's posting or application is a 404, as a missing one. `Cache-Control: no-store`.
"""

import uuid
from datetime import datetime
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.agents import limits
from app.apply import (
    assistant,
    failures,
    full_auto,
    gate,
    likes,
    same_company,
    send_doubt,
    service,
)
from app.apply.models import (
    AnswerSource,
    Application,
    ApplicationAnswer,
    ApplicationEvent,
    ApplicationScreenshot,
    Mode,
    ShotKind,
    State,
)
from app.apply.router import (
    BUSY,
    NO_APPLICATION,
    NO_STORE,
    NOT_FOUND,
    ApplicationOut,
    RefusalOut,
)
from app.db import get_session, read_snapshot
from app.documents import store as documents_store
from app.identity import deps
from app.identity.models import User
from app.identity.schemas import ErrorOut
from app.jobs import liveness_check
from app.jobs import service as jobs_service
from app.jobs.models import Job, JobStatus

S = State
WAITING_ON_YOU = (S.ready, S.needs_person, S.refused_by_site, S.submit_unknown)
UNDER_WAY = (S.queued, S.filling, S.approved, S.held, S.submitting)
QUEUE_MAX = 200
STEPPABLE = (S.filling, S.ready, S.held)  # where a traced step act can have sent the form
# The statuses "and skip the posting" moves from: before the posting was applied to.
SKIP_FROM = frozenset(
    {JobStatus.found, JobStatus.shortlisted, JobStatus.cv_ready, JobStatus.staged}
)


def _no_store(response: Response) -> None:
    response.headers.update(NO_STORE)


router = APIRouter(tags=["apply"], dependencies=[Depends(_no_store)])

Db = Annotated[Session, Depends(get_session)]
CurrentUser = Annotated[User, Depends(deps.current_user)]


class LikedOut(BaseModel):
    application: ApplicationOut
    documents: list[str]


class ReasonOut(BaseModel):
    code: str
    sentence: str | None


class DocumentCheckOut(BaseModel):
    number: int | None
    fit: str | None
    corrections: int


class QueueItem(ApplicationOut):
    company: str
    title: str
    shot_id: uuid.UUID | None
    left: int
    required_left: int
    documents: dict[str, DocumentCheckOut]
    documents_review: bool
    reason: ReasonOut | None
    same_company: tuple[str, ...] = ()  # A28: the person's other applications to the company
    rehearsal: bool
    hold_until: datetime | None
    # A20: Review first's apply agent: the person confirms the list on the job page.
    review_agent: bool = False
    # A32: the agent's run traced a step act (a wizard's Next may have sent the form): a Reject or
    # a Cancel says the site may have it.
    stepped: bool = False
    place: int | None = None
    send_case: str | None = None  # A30: a `submit_unknown`'s case (send_doubt)
    send_case_arm: int | None = None  # the run it reads, which the one click sends back
    offers_assistant: bool = False  # A37: "Let the assistant apply" (assistant.offers_agent)


class QueueOut(BaseModel):
    items: list[QueueItem]
    waiting_on_you: int
    now: datetime


class CountOut(BaseModel):
    waiting_on_you: int
    needs_you: int = 0


class RejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skip_posting: bool = False


class RejectedOut(BaseModel):
    application: ApplicationOut
    posting_status: str


_404 = {404: {"model": ErrorOut, "description": "No such posting or application (or not yours)"}}
_409 = {409: {"model": RefusalOut, "description": "Refused, or busy"}}


def _uuid_or_404(value: str, detail: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail) from None


def _refused(db: Session, code: str, detail: str, application_id: uuid.UUID | None = None) -> Any:
    db.rollback()
    out = RefusalOut(detail=detail, code=code, application_id=application_id)
    return JSONResponse(status_code=409, content=out.model_dump(mode="json"), headers=NO_STORE)


@router.post(
    "/api/postings/{posting_id}/like",
    status_code=status.HTTP_201_CREATED,
    response_model=LikedOut,
    responses={**_404, **_409},
)
def like(posting_id: str, request: Request, user: CurrentUser, db: Db) -> LikedOut | JSONResponse:
    """The person's Like: the application itself, created at once, or why not."""
    closed = liveness_check.click_refusal(request, user.id, _uuid_or_404(posting_id, NOT_FOUND))
    if closed is not None:
        return _refused(db, "posting_closed", closed)
    try:
        liked = likes.on_like(
            db,
            user.id,
            _uuid_or_404(posting_id, NOT_FOUND),
            now=deps.clock(request),
            stub_base=request.app.state.settings.apply_stub_base_url,
        )
    except service.PostingNotFoundError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND) from None
    except service.RefusedError as exc:
        refusal = exc.refusal
        return _refused(db, refusal.code, likes.sentence(refusal.code), refusal.application_id)
    except (jobs_service.JobBusyError, documents_store.DocumentBusyError):
        return _refused(db, "busy", BUSY)
    except DBAPIError as exc:
        if not jobs_service.is_lock_timeout(exc):
            raise
        return _refused(db, "busy", BUSY)
    return LikedOut(
        application=ApplicationOut.model_validate(liked.application),
        documents=[kind.value for kind in liked.documents],
    )


def _rehearsal_waiting() -> sa.ColumnElement[bool]:
    """A Full auto rehearsal the person has not answered No to (a Yes moves it to `ready`)."""
    answered = (
        sa.select(ApplicationEvent.id)
        .where(
            ApplicationEvent.application_id == Application.id,
            ApplicationEvent.user_id == Application.user_id,
            ApplicationEvent.kind == "rehearsal_no",
        )
        .exists()
    )
    return sa.and_(Application.state == S.rehearsed, Application.mode == Mode.full_auto, ~answered)


def _deciding() -> sa.ColumnElement[bool]:
    """A Full auto or one click Apply (`direct`) item filled and `ready` for the app's decision:
    under way, not the person's."""
    return sa.and_(
        Application.state == S.ready, Application.mode.in_((Mode.full_auto, Mode.direct))
    )


def _waiting() -> sa.ColumnElement[bool]:
    return sa.or_(
        sa.and_(Application.state.in_(WAITING_ON_YOU), ~_deciding()),
        sa.and_(Application.state == S.submitting, Application.needs == "agent_waits"),  # A25
        _rehearsal_waiting(),
        _manual_ended(),
    )


def _manual_ended() -> sa.ColumnElement[bool]:
    return sa.and_(
        Application.mode == Mode.manual,
        Application.state.in_((S.queued, S.filling)),
        Application.needs == "session_ended",
    )


def _queued(user_id: uuid.UUID) -> sa.Select[Any]:
    return (
        sa.select(Application, Job.company, Job.title)
        .join(Job, sa.and_(Job.id == Application.posting_id, Job.user_id == Application.user_id))
        .where(
            Application.user_id == user_id,
            sa.or_(Application.mode != Mode.manual, _manual_ended()),
            sa.or_(Application.state.in_(UNDER_WAY), _deciding(), _waiting()),
        )
    )


def _waiting_count(db: Session, user_id: uuid.UUID) -> int:
    return int(
        db.execute(
            sa.select(sa.func.count()).where(
                Application.user_id == user_id,
                sa.or_(Application.mode != Mode.manual, _manual_ended()),
                _waiting(),
            )
        ).scalar_one()
    )


def waiting_on(user_id: uuid.UUID) -> sa.Select[tuple[Application, str, str]]:
    """The applications `waiting_on_you` counts, each with its company and its role: what the
    person is notified of (app/notifications/watch.py)."""
    return (
        sa.select(Application, Job.company, Job.title)
        .join(Job, sa.and_(Job.id == Application.posting_id, Job.user_id == Application.user_id))
        .where(
            Application.user_id == user_id,
            sa.or_(Application.mode != Mode.manual, _manual_ended()),
            _waiting(),
        )
        .order_by(Application.updated_at, Application.id)
    )


def _shots(db: Session, user_id: uuid.UUID, ids: list[uuid.UUID]) -> dict[uuid.UUID, uuid.UUID]:
    """The newest "before" screenshot of each application."""
    rows = db.execute(
        sa.select(ApplicationScreenshot.application_id, ApplicationScreenshot.id)
        .where(
            ApplicationScreenshot.user_id == user_id,
            ApplicationScreenshot.application_id.in_(ids),
            ApplicationScreenshot.kind == ShotKind.before,
        )
        .order_by(ApplicationScreenshot.created_at, ApplicationScreenshot.id)
    ).all()
    return {application_id: shot_id for application_id, shot_id in rows}


def _left(
    db: Session, user_id: uuid.UUID, ids: list[uuid.UUID]
) -> dict[uuid.UUID, tuple[int, int]]:
    rows = db.execute(
        sa.select(
            ApplicationAnswer.application_id,
            sa.func.count(),
            sa.func.count().filter(ApplicationAnswer.required),
        )
        .where(
            ApplicationAnswer.user_id == user_id,
            ApplicationAnswer.application_id.in_(ids),
            ApplicationAnswer.source == AnswerSource.left,
        )
        .group_by(ApplicationAnswer.application_id)
    ).all()
    return {application_id: (int(left), int(required)) for application_id, left, required in rows}


def _refused_decisions(
    db: Session, user_id: uuid.UUID, ids: list[uuid.UUID]
) -> dict[uuid.UUID, str]:
    """The code of the last decision of each application, when it was a refusal."""
    rows = db.execute(
        sa.select(ApplicationEvent.application_id, ApplicationEvent.data)
        .where(
            ApplicationEvent.user_id == user_id,
            ApplicationEvent.application_id.in_(ids),
            ApplicationEvent.kind == "decision",
        )
        .order_by(ApplicationEvent.at, ApplicationEvent.id)
    ).all()
    last: dict[uuid.UUID, dict[str, Any]] = {aid: data for aid, data in rows}
    return {
        aid: str(data["code"])
        for aid, data in last.items()
        if data.get("outcome") == "refused" and data.get("code")
    }


def _places(db: Session, user_id: uuid.UUID) -> dict[uuid.UUID, int]:
    """The place of each of the person's applications in their line for the browser
    (`run.in_line`, the line the tick ranks), oldest click first, 1 the next."""
    from app.apply import run

    place = sa.func.row_number().over(order_by=(Application.created_at, Application.id))
    rows = db.execute(
        sa.select(Application.id, place).where(Application.user_id == user_id, run.in_line(None))
    ).all()
    return {application_id: int(n) for application_id, n in rows}


def _documents(versions: dict[str, Any] | None) -> dict[str, DocumentCheckOut]:
    out: dict[str, DocumentCheckOut] = {}
    for kind, record in (versions or {}).items():
        if isinstance(record, dict):
            number = record.get("number")
            fit = record.get("fit")
            out[kind] = DocumentCheckOut(
                number=number if isinstance(number, int) else None,
                fit=fit if isinstance(fit, str) else None,
                corrections=len(record.get("corrections") or []),
            )
    return out


def _reason(application: Application, refused: dict[uuid.UUID, str]) -> ReasonOut | None:
    if application.state is not S.ready:
        return None
    code = application.error_code or refused.get(application.id)
    return ReasonOut(code=code, sentence=gate.SENTENCES.get(code)) if code else None


@router.get("/api/apply/queue", response_model=QueueOut)
def read_queue(request: Request, user: CurrentUser, db: Db) -> QueueOut:
    """The review queue: what waits for the person, then what is under way."""
    read_snapshot(db)  # the items, their details and the count are one moment of the tables
    group = sa.case((_waiting(), 0), else_=1)
    rows = db.execute(
        _queued(user.id).order_by(group, Application.created_at, Application.id).limit(QUEUE_MAX)
    ).all()
    ids = [application.id for application, _, _ in rows]
    shots = _shots(db, user.id, ids)
    said = same_company.of_queue(db, user.id, rows, deps.clock(request))
    left = _left(db, user.id, ids)
    refused = _refused_decisions(db, user.id, ids)
    places = _places(db, user.id)
    doubts = send_doubt.doubts(db, (application for application, _, _ in rows))
    limited = limits.held_until(db, user.id, deps.clock(request))  # agents A15
    from app.apply import applier, confirm, run
    from app.apply.models import ApplicationEvent

    agents = set(
        db.scalars(
            sa.select(ApplicationEvent.application_id).where(
                ApplicationEvent.user_id == user.id,
                ApplicationEvent.application_id.in_(ids),
                ApplicationEvent.kind == confirm.EVENT,
            )
        )
    )
    items = []
    for application, company, title in rows:
        versions = application.document_versions or {}
        open_left, required_left = left.get(application.id, (0, 0))
        items.append(
            QueueItem(
                **{
                    **ApplicationOut.model_validate(application).model_dump(),
                    "resumes_at": limited if application.state is State.queued else None,
                },
                company=company,
                title=title,
                shot_id=shots.get(application.id),
                left=open_left,
                required_left=required_left,
                documents=_documents(versions),
                documents_review=application.mode is Mode.review
                and bool(versions)
                and gate.documents_need_review(versions),
                reason=_reason(application, refused),
                same_company=tuple(said.get(application.id, ())),
                rehearsal=application.state is S.rehearsed,
                hold_until=(
                    full_auto.hold_until(db, application) if application.state is S.held else None
                ),
                review_agent=application.id in agents,
                stepped=application.state in STEPPABLE
                and applier.on_review_lease(db, application)
                and applier.stepped(db, application),
                place=places.get(application.id) if application.needs in run.LINE_NEEDS else None,
                send_case=doubts[application.id].case,
                send_case_arm=doubts[application.id].arm,
                offers_assistant=assistant.offers_agent(db, application),
            )
        )
    return QueueOut(
        items=items, waiting_on_you=_waiting_count(db, user.id), now=deps.clock(request)
    )


@router.get("/api/apply/queue/count", response_model=CountOut)
def read_count(user: CurrentUser, db: Db) -> CountOut:
    """How many applications wait for the person, and how many of them need the person."""
    return CountOut(
        waiting_on_you=_waiting_count(db, user.id), needs_you=failures.needs_count(db, user.id)
    )


@router.post(
    "/api/apply/queue/{application_id}/reject",
    response_model=RejectedOut,
    responses={**_404, **_409},
)
def reject(
    application_id: str, body: RejectIn, request: Request, user: CurrentUser, db: Db
) -> RejectedOut | JSONResponse:
    """Reject the form as filled, and with `skip_posting` set the posting aside."""
    wanted = _uuid_or_404(application_id, NO_APPLICATION)
    now: datetime = deps.clock(request)
    try:
        _, posting = gate.lock(db, user.id, wanted)
        application = gate.cancel(db, user.id, wanted, now, reject=True)
        if body.skip_posting and JobStatus(posting.status) in SKIP_FROM:
            jobs_service.set_status(
                db,
                posting,
                JobStatus.skipped,
                now,
                via="apply",
                extra={"application_id": str(application.id)},
            )
        db.commit()
    except gate.NotFoundError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_APPLICATION) from None
    except gate.RefusedError as exc:
        return _refused(db, exc.code, gate.SENTENCES.get(exc.code, exc.code))
    except jobs_service.JobBusyError:
        return _refused(db, "busy", BUSY)
    return RejectedOut(
        application=ApplicationOut.model_validate(application),
        posting_status=JobStatus(posting.status).value,
    )
