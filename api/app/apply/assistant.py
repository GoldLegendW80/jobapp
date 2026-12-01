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
  before it, never decided): an application an unknown form parked (Full auto at its start, a
  rehearsal or not, `needs_person` with `no_adapter`, handed to Review first with that code, never
  an e-mail application) goes back to Full auto and `queued` with TAKEN, the same way, once the
  decision's checks that no fill changes passed (`refusal`), so a refused one costs no fill. Any
  other is marked KEPT with why, and stays as it is, unless the refusal can lift within the
  Like's 7 days (`TRANSIENT`: the person's pause, a company cap window, LinkedIn's pause, the
  day's ceiling): then it stays unmarked and a later tick reads it again.
  Each event marks it read: a second tick moves nothing. A cancelled or ended one is never read,
  nor a rehearsal still waiting for its answer (`rehearsed`):
  it keeps its Yes and No (the orchestrator, round 2 of the review of #930).

- `let_apply` (A37, issue #963), the person's "Let the assistant apply": an application of Review
  first that the adapters' fill left `needs_person` with `submit_not_designated` and nothing
  typed on the site (`offered`: a site's offer page that held no form of its own, such as a
  signed out VIE offer before A37) goes back to `queued` marked as Review first's agent's
  (`confirm.EVENT`, A20): the apply agent finds the form from the posting, asks the person when
  a sign in is needed (A25), names the send, and the person's Confirm sends it, as for any
  Review first item of the agent. Never by itself: the person chooses when to be there.

Nothing of a value goes into a log or an event: ids and codes.
"""

import logging
import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Session, aliased, sessionmaker

from app.apply import states
from app.apply.models import (
    AnswerSource,
    Application,
    ApplicationAnswer,
    ApplicationEvent,
    Mode,
    State,
)
from app.jobs import service as jobs_service
from app.jobs.models import Job

logger = logging.getLogger(__name__)

TAKEN = "agent_full_auto"  # confirm.FULL_AUTO_EVENT
KEPT = "assistant_kept"
# Refusals that can lift within the Like's 7 days: the item stays unmarked and is read again.
TRANSIENT = frozenset(
    {
        "paused_by_you",
        "company_cap",
        "company_cap_role",
        "safety_ceiling",
        "linkedin_off",
        "linkedin_paused",
    }
)
PARKED = "no_adapter"
NO_SUBMIT = "submit_not_designated"  # the adapters' fill named no send (`run._drive_generic`)
NOT_OFFERED = "not_for_assistant"  # gate.SENTENCES


def offered(db: Session, application: Application) -> bool:
    """The person may hand this application to Review first's apply agent (`let_apply`): Review
    first, `needs_person` with NO_SUBMIT, not the agent's already, never a rehearsal nor an
    e-mail application, and the last fill typed nothing on the site (its `filled` event)."""
    from app.apply import confirm

    if (
        application.state is not State.needs_person
        or application.needs != NO_SUBMIT
        or application.mode is not Mode.review
        or application.dry_run
        or application.ats == "email"
    ):
        return False
    counts = db.scalar(
        sa.select(ApplicationEvent.data)
        .where(
            ApplicationEvent.application_id == application.id,
            ApplicationEvent.user_id == application.user_id,
            ApplicationEvent.kind == "filled",
        )
        .order_by(ApplicationEvent.id.desc())
        .limit(1)
    )
    typed = (
        not isinstance(counts, dict)
        or counts.get("filled", 1) != 0
        or counts.get("unverified", 1) != 0
    )
    return not typed and not confirm.review_agent(db, application)


def let_apply(
    db: Session, user_id: uuid.UUID, application_id: uuid.UUID, now: datetime
) -> Application:
    """The person's "Let the assistant apply": under the gate's locks, an `offered` application
    goes back to `queued` for the apply agent's run on Review first's lease, marked with
    `confirm.EVENT`; the questions the fill left on a page with no form are dropped (the agent
    writes its own list). Raises the gate's RefusedError NOT_OFFERED otherwise. The caller
    commits."""
    from app.apply import confirm, gate, run

    application, _ = gate.lock(db, user_id, application_id)
    if not offered(db, application):
        raise gate.RefusedError(NOT_OFFERED)
    states.move(application, State.queued, now)
    application.needs = application.error_code = None
    db.execute(
        sa.delete(ApplicationAnswer).where(
            ApplicationAnswer.application_id == application.id,
            ApplicationAnswer.user_id == application.user_id,
            ApplicationAnswer.source == AnswerSource.left,
        )
    )
    run._event(db, application, confirm.EVENT, now, by="person", previous=NO_SUBMIT)
    return application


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
    """(application, person) of every application `wake` has still to read: an unknown form
    parked in Review first that a Full auto Like started, never an e-mail application (hard rule
    3). A Review first item from its start is never read, so its history gets no line."""
    marker, created = aliased(ApplicationEvent), aliased(ApplicationEvent)
    read = sa.exists().where(
        marker.application_id == Application.id, marker.kind.in_((TAKEN, KEPT))
    )
    full_auto = sa.exists().where(
        created.application_id == Application.id,
        created.kind == "created",
        created.data["mode"].astext == Mode.full_auto.value,
    )
    return (
        sa.select(Application.id, Application.user_id)
        .where(
            Application.state == State.needs_person,
            Application.needs == PARKED,
            Application.mode == Mode.review,
            Application.ats != "email",
            full_auto,
            ~read,
        )
        .order_by(Application.updated_at, Application.id)
    )


def why_not(db: Session, application: Application, now: datetime) -> str | None:
    """Why the Like can no longer send this parked item by itself, or None. The caller holds the
    gate's locks."""
    from app.apply import caps, full_auto

    if _created(db, application).get("mode") != Mode.full_auto.value:
        return "not_full_auto"
    if _last_hand_over(db, application) != PARKED:
        return "not_parked"
    if full_auto._decided(db, application):
        return "authorisation_used"
    if now >= application.created_at + full_auto.LIKE_VALID:
        return "authorisation_expired"
    if not full_auto.is_on(caps.settings_of(db, application.user_id), application.created_at):
        return "full_auto_off"
    return None


def refusal(db: Session, application: Application, posting: Job, now: datetime) -> str | None:
    """The decision's refusals that no fill changes, read for a Full auto item before its fill:
    the fit threshold, outside criteria, never apply, LinkedIn's guard, duplicates (a passed or
    closed posting among them), the caps, one per company and the safety ceiling. The decision
    runs every check again before the click. The caller holds the gate's locks."""
    from app.apply import caps, gate, guardrails

    values = caps.settings_of(db, application.user_id)
    if posting.fit is None or posting.fit < values.min_fit:
        return "below_min_fit"
    if posting.outside_criteria:
        return "outside_criteria"
    swept = guardrails.swept_never_apply(db, application.user_id, posting.id)
    rules = gate._rules(db, application.user_id)
    code = guardrails.never_apply(posting, rules, swept=swept, mode=Mode.full_auto)
    if code := code or caps.linkedin_refusal(db, application, now):
        return code
    duplicate = guardrails.duplicates(
        db, application.user_id, posting, application.canonical_key, now, exclude=application.id
    )
    if duplicate is not None:
        return duplicate.code
    return caps.check(db, application, now)


def wake_one(
    db: Session, user_id: uuid.UUID, application_id: uuid.UUID, now: datetime
) -> str | None:
    """One parked item under the gate's locks, read again: TAKEN, KEPT, or None when it no
    longer waits as the old fill left it."""
    from app.apply import gate

    try:
        application, posting = gate.lock(db, user_id, application_id)
    except gate.NotFoundError:
        return None
    if db.execute(parked().where(Application.id == application_id)).first() is None:
        return None
    if (code := why_not(db, application, now)) is not None:
        gate._event(db, application, KEPT, now, code=code)
        return KEPT
    # The caps read the mode the item would be decided in.
    application.mode = Mode.full_auto
    if (code := refusal(db, application, posting, now)) is not None:
        application.mode = Mode.review
        if code in TRANSIENT:
            return None  # read again at a later tick, until the Like's 7 days end
        gate._event(db, application, KEPT, now, code=code)
        return KEPT
    states.move(application, State.queued, now)
    application.dry_run = False
    application.needs = application.error_code = None
    application.updated_at = now
    gate._event(db, application, TAKEN, now, woken=True)
    return TAKEN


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
