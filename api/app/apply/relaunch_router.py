"""Relaunch past applications together (apply A40, owner 2026-12-07: "je veux pouvoir
sélectionner toutes les applications passées (surtout celles qui ont fail) pour les relancer").

- POST /api/applications/relaunch `{application_ids, mode: "direct" | "review"}` (1 to `LIMIT`,
  each once): the person's confirmation of exactly the applications the dialog listed, in the
  mode it chose (One click Apply or Review first, its default the person's review box). Each
  item in its own transaction, in the order given, with a result each (`started`, or refused
  with its code and sentence); one refused item does not stop the others.
  - `failed`, `blocked`, `cancelled` (nothing was sent): a NEW application on the same posting
    through the Apply button's own path (`likes.on_apply`: the documents it lacks asked,
    `service.start`'s refusals, the same company sentences of A28, `agent_review` as the button
    passes it), so every guard of a person's own Apply holds, and those the gate checks later
    (company caps, the safety ceiling of a `direct` item) hold the same way. The old row stays
    as history. Before the loop the postings' addresses are read side by side, as Apply to the
    selected postings does (`liveness_check.check_all`): a closed one refuses `posting_closed`.
  - `submit_unknown` (may have been sent): its own Try again, `gate.retry` (the assistant looks
    on the site for the earlier send first; a Full auto one becomes Review first), never a new
    application beside it; the chosen mode does not apply to it.
  - Anything else is refused: `in_flight` (the application, or another on its posting, is under
    way: so a second click on the same selection starts nothing again), `submitted`,
    `not_relaunchable` (closed, rehearsed or refused by the site), `not_found` (gone, or another
    person's: the same answer).
  Nothing is enqueued here: the new and the retried applications are `queued`, and the apply
  tick starts them one at a time, the documents they lack written first at the agents' pace.

The user always comes from the session (default deny, CSRF on every write). Every answer is
`Cache-Control: no-store`. Logs carry ids and codes only.
"""

import logging
import uuid
from typing import Annotated, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.apply import bulk_router, gate, guardrails, likes, service
from app.apply.models import Application, Mode, State
from app.apply.router import BUSY, NO_STORE
from app.db import get_session
from app.documents import store
from app.identity import deps
from app.identity.models import User
from app.jobs import liveness_check
from app.jobs import service as jobs_service

logger = logging.getLogger(__name__)

# The bound of Apply to the selected postings, for the same reasons (bulk_router's docstring).
LIMIT = bulk_router.LIMIT
NEW_FROM = frozenset({State.failed, State.blocked, State.cancelled})
SENTENCES = {
    "not_found": "This application is no longer in your list.",
    "in_flight": "An application to this posting is already under way.",
    "submitted": "This application was sent.",
    "not_relaunchable": "This application cannot be relaunched.",
    "busy": BUSY,
    "failed": "This one could not be relaunched. Try again from its page.",
}


def _no_store(response: Response) -> None:
    response.headers.update(NO_STORE)


router = APIRouter(tags=["apply"], dependencies=[Depends(_no_store)])

Db = Annotated[Session, Depends(get_session)]
CurrentUser = Annotated[User, Depends(deps.current_user)]


class RelaunchIn(BaseModel):
    """The applications the confirmation listed, and the mode it chose."""

    model_config = ConfigDict(extra="forbid")

    application_ids: list[uuid.UUID] = Field(min_length=1, max_length=LIMIT)
    mode: Literal["direct", "review"]

    @field_validator("application_ids")
    @classmethod
    def _distinct(cls, ids: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(set(ids)) != len(ids):
            raise ValueError("Name each application once.")
        return ids


class RelaunchResultOut(BaseModel):
    application_id: uuid.UUID  # the one the person selected
    started: bool
    how: Literal["new", "retry"] | None = None
    started_id: uuid.UUID | None = None  # the new application, or the same one for a retry
    mode: str | None = None
    state: str | None = None
    same_company: list[str] = []  # apply A28, as the Apply button says them
    code: str | None = None
    detail: str | None = None


class RelaunchOut(BaseModel):
    results: list[RelaunchResultOut]
    started: int
    refused: int


class _RefusedError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _sentence(code: str) -> str:
    """The sentence of the refusal its own Apply click or Try again meets."""
    for sentences in (SENTENCES, likes.SENTENCES, guardrails.SENTENCES, gate.SENTENCES):
        if code in sentences:
            return sentences[code]
    return SENTENCES["failed"]


def _code_of(state: State) -> str:
    """Why an application in `state` is not relaunched (the owner's list of 2026-12-07)."""
    if state is State.submitted:
        return "submitted"
    if state in (State.posting_closed, State.rehearsed, State.refused_by_site):
        return "not_relaunchable"
    return "in_flight"


def _row(db: Session, user_id: uuid.UUID, application_id: uuid.UUID) -> Application | None:
    return db.execute(
        sa.select(Application)
        .where(Application.id == application_id, Application.user_id == user_id)
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()


def _retry(db: Session, user: User, application_id: uuid.UUID, request: Request) -> Application:
    """The Try again of a `submit_unknown` application, under its own locks; the state read
    again under them, so a second click finds it under way."""
    try:
        application = gate.retry(
            db, user.id, application_id, deps.clock(request), unknown_only=True
        )
    except gate.NotFoundError:
        raise _RefusedError("not_found") from None
    except gate.RefusedError as exc:
        db.rollback()
        found = _row(db, user.id, application_id) if exc.code == "not_retryable" else None
        raise _RefusedError(_code_of(found.state) if found else exc.code) from None
    db.commit()
    return application


def _relaunch_one(
    db: Session, user: User, application_id: uuid.UUID, mode: Mode, request: Request
) -> RelaunchResultOut:
    found = _row(db, user.id, application_id)
    if found is None:
        raise _RefusedError("not_found")
    if found.state is State.submit_unknown:
        retried = _retry(db, user, application_id, request)
        return RelaunchResultOut(
            application_id=application_id,
            started=True,
            how="retry",
            started_id=retried.id,
            mode=retried.mode.value,
            state=retried.state.value,
        )
    if found.state not in NEW_FROM:
        raise _RefusedError(_code_of(found.state))
    started = likes.on_apply(
        db,
        user.id,
        found.posting_id,
        mode,
        False,
        now=deps.clock(request),
        stub_base=request.app.state.settings.apply_stub_base_url,
        # As the Apply button passes it: Review first is the apply agent's (A20).
        agent_review=True,
    )
    application = started.application
    return RelaunchResultOut(
        application_id=application_id,
        started=True,
        how="new",
        started_id=application.id,
        mode=application.mode.value,
        state=application.state.value,
        same_company=list(started.said),
    )


def _postings_to_check(db: Session, user_id: uuid.UUID, ids: list[uuid.UUID]) -> list[uuid.UUID]:
    """The postings of the items that start a new application, the person's own only."""
    return list(
        db.execute(
            sa.select(Application.posting_id).where(
                Application.user_id == user_id,
                Application.id.in_(ids),
                Application.state.in_(NEW_FROM),
            )
        ).scalars()
    )


@router.post("/api/applications/relaunch", response_model=RelaunchOut)
def relaunch(body: RelaunchIn, request: Request, user: CurrentUser, db: Db) -> RelaunchOut:
    """Relaunch the applications the confirmation listed (module docstring)."""
    postings = _postings_to_check(db, user.id, body.application_ids)
    db.rollback()
    if postings:
        liveness_check.check_all(request, user.id, postings)
    mode = Mode(body.mode)
    results: list[RelaunchResultOut] = []
    for application_id in body.application_ids:
        try:
            results.append(_relaunch_one(db, user, application_id, mode, request))
            continue
        except _RefusedError as exc:
            code = exc.code
        except service.RefusedError as exc:
            code = "in_flight" if exc.refusal.code == "in_progress" else exc.refusal.code
        except service.PostingNotFoundError:
            code = "not_found"
        except (jobs_service.JobBusyError, store.DocumentBusyError):
            code = "busy"
        except DBAPIError as exc:
            # One item that fails alone: the others still go.
            code = "busy" if jobs_service.is_lock_timeout(exc) else "failed"
            if code == "failed":
                logger.exception(
                    "apply.relaunch_failed", extra={"application_id": str(application_id)}
                )
        db.rollback()
        results.append(
            RelaunchResultOut(
                application_id=application_id, started=False, code=code, detail=_sentence(code)
            )
        )
    started = sum(one.started for one in results)
    logger.info(
        "apply.relaunch",
        extra={
            "mode": mode.value,
            "started": started,
            "refused": [one.code for one in results if not one.started],
        },
    )
    return RelaunchOut(results=results, started=started, refused=len(results) - started)
