"""Starting an application, and reading them (A2; SPEC-apply, "The flow of one application", 1).

`start` runs the refusals before anything is spent, in one transaction under the posting's row
lock (`jobs.service.lock_job`) and then the person's apply lock (a transaction advisory lock), the
order of the gate (SPEC-apply, "Guardrails"), so two starts at once make one row:

1. the posting is the person's (else `PostingNotFoundError`, a 404 that says nothing more);
2. never apply (`guardrails.never_apply`): in Apply myself a warning the page shows, in Review
   first and Full auto a refusal; the same for rules that cannot be read;
3. the form address: none (`no_address`) refuses in every mode;
4. duplicates (`guardrails.duplicates`): every code refuses in every mode, except `same_role` and
   `same_address`, and a passed posting (`passed`), which Apply myself shows as warnings (the
   person decides; the app never clicks there);
5. the same job (`same_job.other`, apply A44): another posting of the person whose application
   to the same job is under way or sent refuses a Like (`same_job`), and is a warning for a click
   of the person (`warn_same_job`, One click Apply and Apply myself), which goes on.

Steps 2 to 5 are `plan`, which writes nothing: the confirmation of Apply to the selected postings
reads the same refusals before the click (apply/bulk_router.py).

Then the `applications` row (`queued`, attempt 0) and its `created` event, which holds the mode,
whether it is a rehearsal and the warning codes, with the application a `same_job` warning names:
ids and codes only. A click on Apply
(`likes.on_apply`) also says the person's other applications to the same company, never a
refusal: the code `same_company` with the ids of those it names (apply A28, `same_company.py`),
and their sentences in `Started.said`. Full auto's own checks (the
fit threshold, the supported ATS, the hold, the rehearsals, the caps) are the gate's (A6, A11, A13);
the lease of the fill is A5's.
"""

import logging
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.apply import guardrails, same_job
from app.apply.models import Application, ApplicationEvent, Mode, State
from app.jobs import service as jobs_service
from app.jobs import sweep
from app.jobs.models import Job

logger = logging.getLogger(__name__)

LIST_LIMIT_MAX = 200
# What turns into a warning instead of a refusal when the person applies himself.
MANUAL_WARNS = frozenset(
    {"never_apply_role", "rules_unreadable", "same_address", "same_role", "passed"}
)


class PostingNotFoundError(LookupError):
    """No such posting for this person."""


class RefusedError(Exception):
    """A refusal before anything is spent: its code, its sentence, and the application it
    names when there is one (the live one of the posting, the one on the same form)."""

    def __init__(self, refusal: guardrails.Refusal) -> None:
        super().__init__(refusal.code)
        self.refusal = refusal


@dataclass(frozen=True)
class Started:
    application: Application
    warnings: tuple[str, ...]
    # A click on Apply: the person's other applications to the same company (`same_company`).
    said: tuple[str, ...] = ()


def _lock_person(db: Session, user_id: uuid.UUID) -> None:
    """The person's apply lock, until the transaction ends. Taken after the posting's row lock
    (whose lock timeout this transaction now has), so a wait past it is a 409, not a hang."""
    key = f"apply:{user_id}"
    try:
        db.execute(sa.select(sa.func.pg_advisory_xact_lock(sa.func.hashtextextended(key, 0))))
    except DBAPIError as exc:
        if jobs_service.is_lock_timeout(exc):
            raise jobs_service.JobBusyError(jobs_service.BUSY) from exc
        raise


def _rules(db: Session, user_id: uuid.UUID) -> list[sweep.NeverApplyRule] | None:
    try:
        search = sweep.load_search(db, user_id)
    except sweep.InvalidSearchError:
        return None
    return sweep.never_apply_rules(search) if search is not None else []


def _event(db: Session, application: Application, kind: str, at: datetime, **data: object) -> None:
    db.add(
        ApplicationEvent(
            application_id=application.id,
            user_id=application.user_id,
            at=at,
            kind=kind,
            data=data,
        )
    )


def _refuse(
    code: str, mode: Mode, warnings: list[str], application_id: uuid.UUID | None = None
) -> None:
    """Raise the refusal, or keep it as a warning in Apply myself when it is one of those."""
    if mode is Mode.manual and code in MANUAL_WARNS:
        warnings.append(code)
        return
    raise RefusedError(guardrails.Refusal(code, application_id))


@dataclass(frozen=True)
class Plan:
    """What `start` creates once every refusal passed: the mode (an e-mail application of the
    Apply button is Review first), the warnings of Apply myself, the form's key and address."""

    mode: Mode
    warnings: tuple[str, ...]
    key: str
    ats: str
    form_url: str
    sent_to_review: str | None
    # The application to the same job a warning names (`same_job`).
    same_job: uuid.UUID | None = None


def plan(
    db: Session,
    user_id: uuid.UUID,
    posting: Job,
    mode: Mode,
    *,
    now: datetime,
    stub_base: str | None = None,
    warn_same_job: bool = False,
) -> Plan:
    """Steps 2 to 5 of the module docstring on one of the person's postings: raises RefusedError,
    else answers what `start` creates. Writes nothing, so the confirmation of Apply to the
    selected postings reads the same refusals before the click (apply/bulk_router.py)."""
    warnings: list[str] = []

    code = guardrails.never_apply(
        posting,
        _rules(db, user_id),
        swept=guardrails.swept_never_apply(db, user_id, posting.id),
        mode=Mode.review if mode is Mode.direct else mode,
    )
    if code is not None:
        _refuse(code, mode, warnings)

    from app.apply.email import addresses, unsure

    form_url = (posting.url or "").strip()
    read_as = guardrails.unstub(form_url, stub_base)
    # An application by email only when the posting's address shows no form of its own
    # (email.addresses): an ATS page never becomes one. An address the text may say not to use
    # (email.unsure) is never one in Apply myself, which keeps its form; in Review first and
    # Full auto it is left for the person to choose or not, and Full auto hands it over.
    recipients = addresses(posting, read_as)
    if recipients and mode is Mode.manual:
        raise RefusedError(guardrails.Refusal("email_manual"))
    if not recipients and mode is not Mode.manual:
        recipients = unsure(posting, read_as)
    email_application = bool(recipients)
    sent_to_review = None
    if email_application and mode is Mode.direct:
        # The app never sends mail by itself (CLAUDE.md rule 3): an e-mail application from the
        # Apply button is Review first, and the job page says why.
        mode, sent_to_review = Mode.review, "email_review"
    key = f"email:{posting.id}" if email_application else guardrails.canonical_key(read_as)
    if key is None:
        raise RefusedError(guardrails.Refusal("no_address"))

    refusal = guardrails.duplicates(db, user_id, posting, key, now)
    if refusal is not None:
        _refuse(refusal.code, mode, warnings, refusal.application_id)
        for code in refusal.also:
            _refuse(code, mode, warnings)
    other = same_job.other(db, user_id, posting, now)
    # A2's `same_role` already said it of a sent role.
    if other is not None and "same_role" not in warnings:
        if not warn_same_job and mode not in (Mode.manual, Mode.direct):
            raise RefusedError(guardrails.Refusal(same_job.CODE, other))
        warnings.append(same_job.CODE)
    return Plan(
        mode=mode,
        warnings=tuple(warnings),
        key=key,
        ats="email" if email_application else guardrails.ats_of(read_as),
        form_url=form_url or f"mailto:{recipients[0]}",
        sent_to_review=sent_to_review,
        same_job=other if same_job.CODE in warnings else None,
    )


def start(
    db: Session,
    user_id: uuid.UUID,
    posting_id: uuid.UUID,
    mode: Mode,
    dry_run: bool,
    *,
    now: datetime,
    stub_base: str | None = None,
    documents: Sequence[str] = (),
    agent_review: bool = False,
    say_same_company: bool = False,
    warn_same_job: bool = False,
    before_commit: Callable[[Application], None] | None = None,
) -> Started:
    """Create the application, or raise RefusedError or PostingNotFoundError. Commits on success;
    the caller rolls back on an error. Raises ValueError for a rehearsal in Apply myself.
    `documents`: the kinds the Apply click asked the documents module for (likes.on_apply),
    kept in a `documents_asked` event so the fill waits for each of them. `say_same_company`:
    the click on Apply says the person's other applications to the same company (apply A28,
    `same_company.py`), never a refusal. `warn_same_job`: the start is a click of the person, so
    an application to the same job is a warning, never a refusal (apply A44, `same_job.py`)."""
    if dry_run and mode is Mode.manual:
        raise ValueError("Apply myself is never a rehearsal")
    posting = jobs_service.lock_job(db, user_id, posting_id)
    if posting is None:
        raise PostingNotFoundError(str(posting_id))
    _lock_person(db, user_id)
    planned = plan(
        db, user_id, posting, mode, now=now, stub_base=stub_base, warn_same_job=warn_same_job
    )
    mode, warnings = planned.mode, list(planned.warnings)
    from app.apply import same_company

    named = (
        same_company.at_start(db, user_id, posting, planned.ats, planned.form_url, now)
        if say_same_company
        else []
    )

    application = Application(
        id=uuid.uuid4(),
        user_id=user_id,
        posting_id=posting.id,
        mode=mode,
        dry_run=dry_run,
        state=State.queued,
        ats=planned.ats,
        form_url=planned.form_url,
        canonical_key=planned.key,
        created_at=now,
        updated_at=now,
        error_code=planned.sent_to_review,
    )
    db.add(application)
    try:
        db.flush()
    except IntegrityError:
        # Only a writer that skipped the locks can get here; the index still holds.
        db.rollback()
        raise RefusedError(guardrails.Refusal("in_progress")) from None
    said_ids = [str(one.application_id) for one in named]
    _event(
        db,
        application,
        "created",
        now,
        mode=mode.value,
        dry_run=dry_run,
        warnings=[*warnings, same_company.CODE] if named else warnings,
        **({same_company.CODE: said_ids} if named else {}),
        **({same_job.CODE: str(planned.same_job)} if planned.same_job else {}),
    )
    if documents:
        _event(db, application, "documents_asked", now, kinds=[str(kind) for kind in documents])
    if mode is Mode.direct:
        # The person's click on Apply is the approval (owner, 2026-11-01): `created_at` is its
        # time; `direct.decide` writes its `apply_click` authorisation once the fill is done.
        _event(db, application, "apply_click", now)
    elif planned.sent_to_review:
        _event(db, application, "sent_to_review", now, code=planned.sent_to_review)
    elif agent_review and mode is Mode.review and not dry_run and planned.ats != "email":
        # A20: the Apply button with the review box ticked: the apply agent fills any site and
        # the person confirms the list of what it filled (apply/confirm.py).
        from app.apply import confirm

        _event(db, application, confirm.EVENT, now)
    if before_commit is not None:
        before_commit(application)
    db.commit()
    logger.info(
        "apply.started",
        extra={"application_id": str(application.id), "mode": mode.value, "warnings": warnings},
    )
    return Started(application, tuple(warnings), tuple(same_company.sentences(named)))


def list_applications(
    db: Session, user_id: uuid.UUID, posting_id: uuid.UUID | None, limit: int
) -> list[Application]:
    """The person's applications, newest first."""
    query = sa.select(Application).where(Application.user_id == user_id)
    if posting_id is not None:
        query = query.where(Application.posting_id == posting_id)
    query = query.order_by(Application.created_at.desc(), Application.id).limit(limit)
    return list(db.execute(query).scalars())


def get_application(
    db: Session, user_id: uuid.UUID, application_id: uuid.UUID
) -> Application | None:
    return db.execute(
        sa.select(Application).where(
            Application.user_id == user_id, Application.id == application_id
        )
    ).scalar_one_or_none()


def events(db: Session, user_id: uuid.UUID, application_id: uuid.UUID) -> list[ApplicationEvent]:
    return list(
        db.execute(
            sa.select(ApplicationEvent)
            .where(
                ApplicationEvent.user_id == user_id,
                ApplicationEvent.application_id == application_id,
            )
            .order_by(ApplicationEvent.at, ApplicationEvent.id)
        ).scalars()
    )
