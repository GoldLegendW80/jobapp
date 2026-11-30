"""Full auto hands a form no adapter knows to the assistant (apply A32, issue #926).

The owner, 2026-11-30, about Full auto applications that waited on the Applications page with no
button: "on me demande de valider quelque chose mais il n'y a aucun bouton nulle part"; asked what
the app should do when a Full auto Like meets a form it does not know, he chose: the assistant
fills it, the app checks everything and sends; the Like stays the only approval
([decisions](../../../docs/decisions.md), "The short path to Full auto"). The same day he removed
Full auto's rehearsals and its hold ("Browser and apply").

- `take_over`: the adapters' fill (`run._unknown`) found no form it knows, in Full auto and not a
  rehearsal: the application goes back to `queued` with the event TAKEN (`confirm.FULL_AUTO_EVENT`),
  so the next fill job runs the apply agent (`applier.runs_agent`) on Review first's lease: it
  finds the form from the posting page, fills it and names the send (`apply_ready`), and never
  clicks it. The decision job then decides the `ready` item as any Full auto item
  (`full_auto.decide`: the check by model of what the agent typed, every check of the gate, the
  caps, the safety ceiling, then `held`), and the held session clicks once everything was
  checked again (`confirm.hold`, `confirm._arm_held`). No model clicks Submit.
- `wake`, a step of the apply tick (`resend.run` calls it), for the Likes given before this
  change, while each Like is valid (less than `full_auto.LIKE_VALID` old, Full auto on since
  before it, never decided but as a rehearsal): an application an unknown form parked (Full auto
  at its start, a rehearsal or not, `needs_person` with `no_adapter`, handed to Review first with
  that code) goes back to Full auto and `queued` with TAKEN, the same way; a rehearsal still
  waiting for its answer (`rehearsed` in Full auto, no No) goes to `ready` as a Full auto item
  that is not a rehearsal, with WOKEN, so the decision job decides it again and the submit lease
  sends it. Any other is marked KEPT with why, and stays as it is. Each event marks it read: a
  second tick moves nothing. A cancelled or ended one (a rehearsal aside) is never read.

Nothing of a value goes into a log or an event: ids and codes.
"""

import logging
import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased, sessionmaker

from app.apply import states
from app.apply.models import Application, ApplicationEvent, Mode, State
from app.jobs import service as jobs_service

logger = logging.getLogger(__name__)

TAKEN = "agent_full_auto"  # confirm.FULL_AUTO_EVENT
KEPT = "assistant_kept"
WOKEN = "rehearsal_woken"
PARKED = "no_adapter"


def take_over(db: Session, application: Application, now: datetime) -> str:
    """`filling` to `queued` for the apply agent's run, in the caller's transaction."""
    from app.apply import run

    states.move(application, State.queued, now)
    application.needs = application.error_code = None
    run._event(db, application, TAKEN, now)
    return State.queued.value


def _created(db: Session, application: Application) -> dict[str, object]:
    found = db.scalar(
        sa.select(ApplicationEvent.data)
        .where(
            ApplicationEvent.application_id == application.id,
            ApplicationEvent.user_id == application.user_id,
            ApplicationEvent.kind == "created",
        )
        .order_by(ApplicationEvent.id)
        .limit(1)
    )
    return found or {}


def _last_hand_over(db: Session, application: Application) -> str | None:
    return db.scalar(
        sa.select(ApplicationEvent.data["code"].astext)
        .where(
            ApplicationEvent.application_id == application.id,
            ApplicationEvent.user_id == application.user_id,
            ApplicationEvent.kind == "sent_to_review",
        )
        .order_by(ApplicationEvent.id.desc())
        .limit(1)
    )


def parked() -> sa.Select[tuple[uuid.UUID, uuid.UUID]]:
    """(application, person) of every application `wake` has still to read."""
    marker, answer = aliased(ApplicationEvent), aliased(ApplicationEvent)
    read = sa.exists().where(
        marker.application_id == Application.id, marker.kind.in_((TAKEN, KEPT, WOKEN))
    )
    answered = sa.exists().where(
        answer.application_id == Application.id, answer.kind == "rehearsal_no"
    )
    unknown_form = sa.and_(
        Application.state == State.needs_person,
        Application.needs == PARKED,
        Application.mode == Mode.review,
        Application.ats != "email",
    )
    rehearsal = sa.and_(
        Application.state == State.rehearsed, Application.mode == Mode.full_auto, ~answered
    )
    return (
        sa.select(Application.id, Application.user_id)
        .where(sa.or_(unknown_form, rehearsal), ~read)
        .order_by(Application.updated_at, Application.id)
    )


def why_not(db: Session, application: Application, now: datetime) -> str | None:
    """Why the Like can no longer send this parked item by itself, or None. The caller holds the
    gate's locks."""
    from app.apply import caps, full_auto

    if application.state is State.rehearsed:
        if not application.dry_run:
            return "not_parked"
    elif _created(db, application).get("mode") != Mode.full_auto.value:
        return "not_full_auto"
    elif _last_hand_over(db, application) != PARKED:
        return "not_parked"
    if full_auto._decided(db, application):
        return "authorisation_used"
    if now >= application.created_at + full_auto.LIKE_VALID:
        return "authorisation_expired"
    if not full_auto.is_on(caps.settings_of(db, application.user_id), application.created_at):
        return "full_auto_off"
    return None


def wake_one(
    db: Session, user_id: uuid.UUID, application_id: uuid.UUID, now: datetime
) -> str | None:
    """One parked item under the gate's locks, read again: TAKEN, WOKEN, KEPT, or None when it no
    longer waits as the old fill left it."""
    from app.apply import gate

    try:
        application, _ = gate.lock(db, user_id, application_id)
    except gate.NotFoundError:
        return None
    if db.execute(parked().where(Application.id == application_id)).first() is None:
        return None
    if (code := why_not(db, application, now)) is not None:
        gate._event(db, application, KEPT, now, code=code)
        return KEPT
    if application.state is State.rehearsed:
        return _rehearsal_on(db, application, now)
    states.move(application, State.queued, now)
    application.mode = Mode.full_auto
    application.dry_run = False
    application.needs = application.error_code = None
    application.updated_at = now
    gate._event(db, application, TAKEN, now, woken=True)
    return TAKEN


def _rehearsal_on(db: Session, application: Application, now: datetime) -> str:
    """`rehearsed` to `ready`, a Full auto item that is not a rehearsal; KEPT with
    `rehearsal_taken` when another live application took the posting or its form since."""
    from app.apply import gate

    try:
        with db.begin_nested():
            states.move(application, State.ready, now)
            application.dry_run = False
            application.needs = application.error_code = None
            application.updated_at = now
            db.flush()
    except IntegrityError:
        db.refresh(application)
        gate._event(db, application, KEPT, now, code="rehearsal_taken")
        return KEPT
    gate._event(db, application, WOKEN, now)
    return WOKEN


def wake(sessions: sessionmaker[Session], now: datetime) -> int:
    """Every parked item, each in its own transaction; one whose posting is busy is left to the
    next tick, and one that raises is logged and skipped. Returns how many were read."""
    with sessions() as db:
        found = [tuple(row) for row in db.execute(parked())]
    done = 0
    for application_id, user_id in found:
        try:
            with sessions() as db:
                try:
                    written = wake_one(db, user_id, application_id, now)
                    db.commit()
                except jobs_service.JobBusyError:
                    db.rollback()
                    continue
        except Exception as error:
            logger.warning(
                "apply.assistant.wake_failed",
                extra={"application_id": str(application_id), "error": type(error).__name__},
            )
            continue
        done += written is not None
        if written is not None:
            logger.info(
                "apply.assistant.wake",
                extra={"application_id": str(application_id), "outcome": written},
            )
    return done
