"""Full auto (apply A13a; SPEC-apply, "Modes", "Guardrails" 7 and the flow's step 4).

The Like the person gives while Full auto is on is the person's approval (owner, 2026-10-10;
CLAUDE.md rule 4). `likes.on_like` creates the application with the mode `full_auto` at the Like,
in the Like's own transaction, so the Like's time is the application's `created_at`; its `liked`
event holds the settings in force. Since the owner's answers of 2026-11-30 a Full auto Like is
never a rehearsal and no hold comes before the click: it is sent as soon as it was filled and
every check passed.

The order, after the documents and the fill (A5), every step through the gate:

1. `decide`, which the decision job (`submit.decision`, on the agents queue) runs for a `ready` Full
   auto item (`submit.due` lists them): under the gate's locks, the Like never decided before (a
   `full_auto_like` row of this application already written sends it to the review queue with
   `authorisation_used`: one Like gives at most one click; the row a refusal by the old document
   rule left unspent is decided once more when `resend` moved the item back, A22), still valid
   (`LIKE_VALID` after it, and Full auto on since before it, else the review queue with
   `authorisation_expired` or `full_auto_off` and no authorisation row), then the `full_auto_like`
   authorisation written, bound to the hash of the filled answers and the documents, expiring 7 days
   after the Like, and `gate.decide` with it: the gate's checks, then `checks` (Full auto's own). A
   pass spends the row and moves the item to `held`, whose `decision` event writes its own time
   as `until` (no hold: `submit.due` asks the submit lease at once).
2. `held` waits only for the submit lease; Cancel (`gate.cancel`), the person's pause and the
   administrator's pause stop it until the click.
3. The submit lease: `submit.recheck` with Full auto's lines (`recheck`: Full auto still on, the
   Like valid, the documents, `checks` again) beside the kill switches, never apply, duplicates,
   the caps and the pace, then the read back, then the click. A dry run (any rehearsal left from
   before 2026-11-30) ends `rehearsed` before it.

Every refusal, and "Try again" after the click (`gate.retry`), sends the item to the review
queue (`to_review`, `hand_over`): `ready` with its code (a stop for the person keeps
`needs_person`), `mode` `review` and `dry_run` false in the same transaction, so the person's
Approve writes a `person_approval` the gate accepts and is clicked for real. Codes
that end an application in every mode (never apply on the company or the title, duplicates) still
end it `blocked`. A never apply term found only in the posting's text sends it to the queue
(`never_apply_text`).

Rehearsals left from before 2026-11-30 keep their question: the Yes (`confirm_rehearsal`) moves
one out of `rehearsed`, to `ready` with `mode` `review` and `dry_run` false, under the gate's
locks, 409 when another live application took the posting or the form address since. The No
records itself and changes nothing. One an unknown form parked goes on by itself
(`assistant.wake`).

Any free text the agent wrote (an answer of source `agent` and kind text or textarea) is judged
by the check by model (A13c, `model_check`) before the decision, beside the answer agent's own
fact check (`agent.judge` keeps only what passes it): `checks` lets it go on only on a stored
`passed` for the current answers hash, so submit services without a checker still send it to
the queue (`model_check_not_run`).

The generic agent may replace a changed known ATS form only with its code-owned strategy
binding. Unbound agent designations still go to the review queue.
- any field left, optional ones and widgets the app cannot fill included, goes to the queue.

A form no adapter knows goes to the apply agent (A32, owner 2026-11-30, `assistant.py`): the item
stays `full_auto`, the agent fills it on Review first's lease and names the send, and this
module decides it as any other, every check above but the supported source (the agent's list of
what it typed is what the check by model reads, `model_check.texts_for`); its held session
clicks once it is decided (`confirm.hold`). A hand over to the review queue makes it Review
first's agent item (`confirm.EVENT`), so the person's Confirm sends it from that session.
"""

import uuid
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.apply import caps, fallback, guardrails, model_check, service, states
from app.apply.caps_models import ApplySettings, LikeMode
from app.apply.models import (
    FULL_AUTO_KINDS,
    AnswerSource,
    Application,
    ApplicationAnswer,
    ApplicationEvent,
    Authorisation,
    AuthorisationKind,
    Mode,
    State,
)
from app.jobs.models import Job

FULL_AUTO_SOURCES = frozenset({"ashby", "greenhouse", "lever", "email", "linkedin"})
LIKE_VALID = timedelta(days=7)
DESIGNATED = "designated"
SCORE_EVENT = "score_started"  # written by `score_start.start_one`, never rewritten

SENTENCES = {
    "linkedin_daily": (
        "LinkedIn's limit of applications in 24 hours is reached. This one waits for you."
    ),
    "below_min_fit": (
        "This posting's fit is below your threshold for Full auto, so it waits for you."
    ),
    "outside_criteria": (
        "This posting is outside the criteria of your search, so it waits for you."
    ),
    "work_permit": (
        "This posting asks for a right to work your profile does not say you have, and offers no"
        " sponsorship, so it waits for you."
    ),
    "unsupported_source": "Full auto does not apply on this site yet, so it waits for you.",
    "company_site_unverified": (
        "The LinkedIn posting links to a site the app cannot match to its company, so it waits"
        " for you."
    ),
    "fields_left": "Some questions of this form were left, so it waits for you.",
    "captcha_seen": "A captcha showed up while filling this form, so it waits for you.",
    "agent_text": "The app wrote a free text answer on this form, so you check it first.",
    "agent_designated": (
        "The app chose the submit button of this form itself, so you check it first."
    ),
    "never_apply_text": (
        "The posting's text mentions a term your rules exclude, so it waits for you."
    ),
    "full_auto_off": "Full auto was turned off after this Like, so it waits for you.",
    "score_apply_off": (
        "Apply by itself from a combined score was turned off after this application started,"
        " so it waits for you."
    ),
    "score_below": (
        "This posting's combined score is now below your threshold to apply by itself, so it"
        " waits for you."
    ),
    "score_email": (
        "This application goes by e-mail, and an e-mail is sent only by you, so it waits for you."
    ),
    "not_rehearsal": "This application is not a rehearsal waiting for your answer.",
    "rehearsal_taken": (
        "Another application to this posting or this form started since the rehearsal."
    ),
    **model_check.SENTENCES,
}


def _setting(name: str) -> Any:
    return caps._setting(name)


# --- the Like ------------------------------------------------------------------------------------


def is_on(values: caps.Values, liked_at: datetime) -> bool:
    """Full auto is on and was already on at the Like."""
    return (
        values.mode_after_like is LikeMode.full_auto
        and values.full_auto_since is not None
        and values.full_auto_since <= liked_at
    )


def by_score(db: Session, application: Application) -> bool:
    """This application was started by "Apply by itself from a combined score" (A48), False for
    a Like's: read from its own `score_started` event, written in the start's transaction and
    never rewritten (a later tick's `apply_score_starts` upsert cannot change the kind)."""
    found = db.scalar(
        sa.select(ApplicationEvent.id)
        .where(
            ApplicationEvent.application_id == application.id,
            ApplicationEvent.user_id == application.user_id,
            ApplicationEvent.kind == SCORE_EVENT,
        )
        .limit(1)
    )
    return found is not None


def kind_of(db: Session, application: Application) -> AuthorisationKind:
    """The authorisation a Full auto item's decision writes: its score's or its Like's."""
    if by_score(db, application):
        return AuthorisationKind.full_auto_score
    return AuthorisationKind.full_auto_like


def score_on(values: caps.Values, started_at: datetime) -> bool:
    """ "Apply by itself from a combined score" is on and was already on at the start."""
    return values.score_apply_since is not None and values.score_apply_since <= started_at


def shown_score(posting: Job) -> int | None:
    """The combined score as the lists show it, None while the posting has no reading: a
    posting never qualifies on its keyword fit alone (A48)."""
    from app.jobs import service as jobs_service

    if jobs_service.reading_scores(posting.match) is None:
        return None
    return jobs_service.shown_score(posting.fit, posting.match)


def approval_code(db: Session, application: Application, posting: Job | None = None) -> str | None:
    """Why the approval of a Full auto item no longer holds, or None: for a Like, Full auto on
    since before it; for a score (A48), the setting on since before the start and the posting's
    combined score still at or above the person's threshold now."""
    values = caps.settings_of(db, application.user_id)
    if not by_score(db, application):
        return None if is_on(values, application.created_at) else "full_auto_off"
    if not score_on(values, application.created_at):
        return "score_apply_off"
    posting = posting or db.get(Job, application.posting_id)
    score = shown_score(posting) if posting is not None else None
    return None if score is not None and score >= values.score_apply_from else "score_below"


def threshold_code(
    db: Session, application: Application, posting: Job, values: caps.Values
) -> str | None:
    """The threshold of Full auto: the fit at `min_fit` for a Like, the combined score at the
    person's threshold for a score (A48, which replaces `min_fit` for it)."""
    if by_score(db, application):
        return approval_code(db, application, posting)
    if posting.fit is None or posting.fit < values.min_fit:
        return "below_min_fit"
    return None


def mode_of_like(
    db: Session, user_id: uuid.UUID, posting: Job, values: caps.Values, now: datetime
) -> tuple[Mode, str | None]:
    """The mode of the application a Like creates, and why it is not Full auto when Full auto is
    on: a never apply term in the posting's text alone (the company and the title refuse the
    Like itself, in every mode), or rules that cannot be read (`rules_unreadable`)."""
    if not is_on(values, now):
        return Mode.review, None
    rules = service._rules(db, user_id)
    found = guardrails.never_apply(posting, rules, swept=False, mode=Mode.full_auto)
    if found is None:
        return Mode.full_auto, None
    return Mode.review, "rules_unreadable" if rules is None else "never_apply_text"


def lacks_permit(db: Session, user_id: uuid.UUID, posting: Job) -> bool:
    """Jobs J47: the posting requires a right to work the profile does not say the person has,
    and offers no sponsorship (app/jobs/work_permit.py)."""
    from app.jobs import notices, work_permit

    return work_permit.of_job(posting, notices.person_of(db, user_id)) is not None


def settings_in_force(values: caps.Values) -> dict[str, Any]:
    """What the `liked` event of a Full auto Like records."""
    return {
        "min_fit": values.min_fit,
        "company_days": values.company_days,
        "safety_ceiling": values.safety_ceiling,
        "full_auto_since": values.full_auto_since.isoformat() if values.full_auto_since else None,
    }


def blocking_mode(mode: Mode) -> Mode:
    """The mode `guardrails.never_apply` refuses with: in Full auto the posting's text sends the
    item to the review queue (`checks`), it does not end it."""
    return Mode.review if mode is Mode.full_auto else mode


# --- the review queue ----------------------------------------------------------------------------


def hand_over(
    db: Session,
    application: Application,
    code: str | None,
    now: datetime,
    *,
    keep_direct: bool = False,
) -> None:
    """A Full auto item, or a one click Apply item (`direct`), becomes a review item (module
    docstring), in the caller's transaction. `keep_direct`: a stop the person clears in the live
    view (a sign in, a captcha, a missing answer) keeps a `direct` item direct, so it goes on and
    sends by itself once the person is done (owner, 2026-11-01). An item a score started never
    goes to the person (`by_itself.hand_over`, A49)."""
    if application.mode is Mode.direct and keep_direct:
        return
    if application.mode not in (Mode.full_auto, Mode.direct):
        return
    from app.apply import by_itself, confirm

    if (
        application.mode is Mode.full_auto
        and by_score(db, application)
        and by_itself.hand_over(db, application, code, now)
    ):
        return  # A49: nobody watches an item a score started

    if confirm.full_auto_agent(db, application):
        # A32: no adapter refills this form; its held session waits for the person's Confirm.
        service._event(db, application, confirm.EVENT, now)
    application.mode = Mode.review
    application.dry_run = False
    application.updated_at = now
    service._event(db, application, "sent_to_review", now, code=code)


def to_review(db: Session, application: Application, code: str, now: datetime) -> None:
    """`ready` with `code`, then `hand_over`. The caller holds the gate's locks."""
    if application.state is not State.ready:
        states.move(application, State.ready, now)
    application.error_code = code
    hand_over(db, application, code, now)


# --- the checks ----------------------------------------------------------------------------------


def _captcha_seen(db: Session, application: Application) -> bool:
    """A captcha the fill saw, or one the apply agent asked the person about (A32)."""
    found = db.scalar(
        sa.select(ApplicationEvent.id)
        .where(
            ApplicationEvent.application_id == application.id,
            ApplicationEvent.user_id == application.user_id,
            sa.or_(
                ApplicationEvent.data["needs"].astext == "captcha",
                sa.and_(
                    ApplicationEvent.kind == "agent_asked",
                    ApplicationEvent.data["kind"].astext == "captcha",
                ),
            ),
        )
        .limit(1)
    )
    return found is not None


def checks(
    db: Session, application: Application, posting: Job, now: datetime | None = None
) -> str | None:
    """Full auto's own checks (SPEC-apply, "Guardrails" 6 and 7), the code of the first that
    fails, or None. A document's fit or corrections stop nothing (owner, 2026-11-09)."""
    if application.ats == "email" and by_score(db, application):
        return "score_email"  # hard rule 3: a score is no click on Send
    if application.ats == "email":
        from app.apply.email import addresses, own_company

        selected = next(
            (
                r.value
                for r in db.scalars(
                    sa.select(ApplicationAnswer).where(
                        ApplicationAnswer.application_id == application.id,
                        ApplicationAnswer.field_key == "email_to",
                    )
                )
            ),
            None,
        )
        if selected not in addresses(posting) or not own_company(posting, selected):
            return "email_company_domain"
    from app.apply import confirm

    if application.ats not in FULL_AUTO_SOURCES and not confirm.full_auto_agent(db, application):
        return "unsupported_source"
    if caps.linkedin_daily(db, application, now or application.updated_at):
        return "linkedin_daily"
    values = caps.settings_of(db, application.user_id)
    if code := threshold_code(db, application, posting, values):
        return code
    if posting.outside_criteria:  # jobs J30: a posting kept with a badge
        return "outside_criteria"
    if lacks_permit(db, application.user_id, posting):
        return "work_permit"
    answers = list(
        db.scalars(
            sa.select(ApplicationAnswer).where(
                ApplicationAnswer.application_id == application.id,
                ApplicationAnswer.user_id == application.user_id,
            )
        )
    )
    rows = [(row.kind, row.source) for row in answers]
    if any(source is AnswerSource.left for _, source in rows):
        return "fields_left"
    if any(source is AnswerSource.agent and kind == DESIGNATED for kind, source in rows) and (
        fallback.binding(answers, application.form_url, application.ats) is None
    ):
        return "agent_designated"
    if _captcha_seen(db, application):
        return "captcha_seen"
    rules = service._rules(db, application.user_id)
    if guardrails.never_apply(posting, rules, swept=False, mode=Mode.full_auto) is not None:
        return "never_apply_text"
    return model_check.code(db, application, list(rows))


def recheck(db: Session, application: Application, posting: Job, now: datetime) -> str | None:
    """Before the click of a `held` item, beside the gate's own checks again: Full auto still on
    since before the Like, the documents still the ones filled, and `checks` again."""
    from app.apply import gate  # gate imports this module

    if code := approval_code(db, application, posting):
        return code
    return gate.documents_code(db, application) or checks(db, application, posting, now)


def expired(application: Application, spent: Authorisation, now: datetime) -> bool:
    """Whether the authorisation the gate spent no longer lets the submit lease click. A Review
    first approval that only the pace per host holds back (`needs` is `host_pace`) stays valid
    past its own expiry, at most `LIKE_VALID` after it was given (planner default, 2026-10-19);
    a Full auto Like's row already expires `LIKE_VALID` after the Like."""
    if spent.kind not in gate_kinds(application.mode):
        return True
    return now >= deadline(application, spent)


def deadline(application: Application, spent: Authorisation) -> datetime:
    """The exact spent approval's effective end, before its pace wait is cleared."""
    paced = spent.kind is AuthorisationKind.person_approval and application.needs == "host_pace"
    return spent.created_at + LIKE_VALID if paced else spent.expires_at


def gate_kinds(mode: Mode) -> frozenset[AuthorisationKind]:
    return caps.KINDS_OF_MODE.get(mode, frozenset())


# --- the decision and the hold -------------------------------------------------------------------


def undecided(db: Session, application_id: uuid.UUID) -> bool:
    """A `ready` Full auto item: its decision job (`submit.decision`) decides it, the submit job
    leaves it."""
    found = db.execute(
        sa.select(Application.state, Application.mode).where(Application.id == application_id)
    ).one_or_none()
    return found is not None and found[0] is State.ready and found[1] is Mode.full_auto


def _decided(db: Session, application: Application) -> bool:
    """Whether this Like was already decided once: it authorises one decision, ever."""
    found = db.scalar(
        sa.select(Authorisation.id)
        .where(
            Authorisation.application_id == application.id,
            Authorisation.user_id == application.user_id,
            Authorisation.kind.in_(FULL_AUTO_KINDS),
        )
        .limit(1)
    )
    return found is not None


def _moved_back(db: Session, application: Application) -> Authorisation | None:
    """The Like's own authorisation, when the old document rule stopped it and `resend` moved
    the item back: decided once more with it, never a new one."""
    from app.apply import resend

    return resend.reusable(db, application, kind_of(db, application))


def before_gate(db: Session, application: Application, now: datetime) -> str | None:
    """The refusals `decide` makes before the gate's own: the Like decided once already, too old,
    or Full auto off since before it. The check by model reads them too, to spare its call. A
    Like decided once more for each click of the gate handed back to the agent (A41,
    `hand_back.decides_again`): that click led to a further step, the form is not sent yet; a
    score once more for each corrections round (A49, `by_itself.decides_again`)."""
    from app.apply import by_itself, hand_back

    if (
        _decided(db, application)
        and _moved_back(db, application) is None
        and not hand_back.decides_again(db, application)
        and not by_itself.decides_again(db, application)
    ):
        return "authorisation_used"
    if now >= application.created_at + LIKE_VALID:
        return "authorisation_expired"
    return approval_code(db, application)


def decide(db: Session, application_id: uuid.UUID, now: datetime, switches: Any) -> str:
    """Step 1 of the module docstring. Returns what was written (a code, no value); the caller
    commits."""
    from app.apply import gate  # gate imports this module

    user_id = db.scalar(sa.select(Application.user_id).where(Application.id == application_id))
    if user_id is None:
        return "gone"
    try:
        application, _ = gate.lock(db, user_id, application_id)
    except gate.NotFoundError:
        return "gone"
    if application.state is not State.ready or application.mode is not Mode.full_auto:
        return "superseded"
    liked_at = application.created_at
    expires = liked_at + LIKE_VALID
    if (code := before_gate(db, application, now)) is not None:
        to_review(db, application, code, now)
        gate._event(db, application, "decision", now, outcome="refused", code=code)
        return code
    if (moved := _moved_back(db, application)) is not None:
        decision = gate.decide(db, user_id, moved.id, now, switches=switches)
        return decision.state.value if decision.passed else (decision.code or "refused")
    authorisation = Authorisation(
        id=uuid.uuid4(),
        user_id=user_id,
        application_id=application.id,
        kind=kind_of(db, application),
        answers_hash=gate.current_hash(db, application),
        created_at=now,
        expires_at=expires,
    )
    db.add(authorisation)
    db.flush()
    gate._event(
        db,
        application,
        "authorisation",
        now,
        authorisation_id=str(authorisation.id),
        kind=authorisation.kind.value,
        liked_at=liked_at.isoformat(),
    )
    decision = gate.decide(db, user_id, authorisation.id, now, switches=switches)
    return decision.state.value if decision.passed else (decision.code or "refused")


def hold_until(db: Session, application: Application) -> datetime | None:
    """The end of the hold the gate's decision wrote, None when there is none."""
    found = db.scalar(
        sa.select(ApplicationEvent.data["until"].astext)
        .where(
            ApplicationEvent.application_id == application.id,
            ApplicationEvent.user_id == application.user_id,
            ApplicationEvent.kind == "decision",
            ApplicationEvent.data["outcome"].astext == State.held.value,
        )
        .order_by(ApplicationEvent.id.desc())
        .limit(1)
    )
    return datetime.fromisoformat(found) if found else None


def held_over(now: datetime | None) -> sa.Select[Any]:
    """The ids of the `held` items whose hold ended at `now` (the database's clock when None)."""
    until = sa.cast(ApplicationEvent.data["until"].astext, sa.DateTime(timezone=True))
    return (
        sa.select(Application.id)
        .join(
            ApplicationEvent,
            sa.and_(
                ApplicationEvent.application_id == Application.id,
                ApplicationEvent.user_id == Application.user_id,
            ),
        )
        .where(
            Application.state == State.held,
            ApplicationEvent.kind == "decision",
            ApplicationEvent.data["outcome"].astext == State.held.value,
            until <= (now if now is not None else sa.func.now()),
        )
    )


# --- the person's switch and the rehearsals left from before 2026-11-30 -------------------------


def turn(db: Session, user_id: uuid.UUID, on: bool, now: datetime) -> list[uuid.UUID]:
    """Full auto on or off, in the caller's transaction; `full_auto_since` is set when it turns
    on, so a Like given before it never counts. Returns the person's `held` items when it turns
    off (`release` sends each to the review queue)."""
    row = db.get(ApplySettings, user_id, with_for_update=True)
    was_on = row is not None and row.mode_after_like is LikeMode.full_auto
    values: dict[str, Any] = {
        "updated_at": now,
        "mode_after_like": LikeMode.full_auto if on else LikeMode.review,
    }
    if on and not was_on:
        values["full_auto_since"] = now
    stmt = insert(ApplySettings).values(user_id=user_id, **values)
    db.execute(stmt.on_conflict_do_update(index_elements=["user_id"], set_=values))
    db.expire_all()
    if on:
        return []
    return list(
        db.execute(
            sa.select(Application.id)
            .where(
                Application.user_id == user_id,
                Application.state == State.held,
                Application.mode == Mode.full_auto,
            )
            .order_by(Application.created_at, Application.id)
        ).scalars()
    )


def release(db: Session, user_id: uuid.UUID, application_id: uuid.UUID, now: datetime) -> bool:
    """A `held` item of a Full auto turned off, to the review queue under the gate's locks."""
    from app.apply import gate  # gate imports this module

    application, _ = gate.lock(db, user_id, application_id)
    if application.state is not State.held or application.mode is not Mode.full_auto:
        return False
    to_review(db, application, "full_auto_off", now)
    return True


def confirm_rehearsal(
    db: Session, user_id: uuid.UUID, application_id: uuid.UUID, now: datetime
) -> Application:
    """The Yes to "Does this look right?" (module docstring). Raises gate.NotFoundError and
    gate.RefusedError (`not_rehearsal`, `rehearsal_taken`). The caller commits."""
    from app.apply import gate  # gate imports this module

    application, _ = gate.lock(db, user_id, application_id)
    if application.state is not State.rehearsed or application.mode is not Mode.full_auto:
        raise gate.RefusedError("not_rehearsal")
    try:
        with db.begin_nested():
            states.move(application, State.ready, now)
            application.mode = Mode.review
            application.dry_run = False
            application.error_code = None
            db.flush()
    except IntegrityError:
        raise gate.RefusedError("rehearsal_taken") from None
    gate._event(db, application, "rehearsal_yes", now)
    return application


def decline_rehearsal(
    db: Session, user_id: uuid.UUID, application_id: uuid.UUID, now: datetime
) -> Application:
    """The No: recorded, the rehearsal stays `rehearsed` and nothing is counted."""
    from app.apply import gate  # gate imports this module

    application, _ = gate.lock(db, user_id, application_id)
    if application.state is not State.rehearsed or application.mode is not Mode.full_auto:
        raise gate.RefusedError("not_rehearsal")
    gate._event(db, application, "rehearsal_no", now)
    return application
