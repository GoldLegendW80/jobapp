"""The Like (apply A12; SPEC-apply, "The flow of one application", 1).

`on_like(db, user_id, posting_id, *, now, stub_base=None)` is the one entry point of a Like: the
contract with the swipe deck (product #74), whose signature and answers change only with both
plans. A Like is the application itself:

1. Under the posting's row lock, a posting the person passed (status `skipped`, the deck's Pass)
   is refused `passed` at once, in Full auto too: the undo of the Pass puts it back first. Then,
   under that lock and the person's apply lock (the order of `service.start` and
   of the gate): never apply (`guardrails.never_apply`, A2's fold) refuses at once; then the one
   refusal of a Like's own, `same_role_live`: another posting of the person of the same job
   (`same_job.keys`, apply A44: the employer and the title, spaces aside, or J25's key) has an
   application under way, not clicked yet (a clicked one is A2's `same_role`, over 180 days, or
   A44's `same_job` at the start).
2. The documents the posting lacks are asked of the documents module, as its "Write now" click
   asks them (trigger `click`: never held by the fit threshold or the daily ceiling, held by a
   credential; the documents tick starts it): the CV and its letter, or the letter
   alone once a CV is there. An automatic write not started gives way, whatever it waits for
   (`generate.give_way`, as to the click), so the asked one is never held by the daily ceiling,
   even once a credential or a base CV it waited for comes. A document already there, being
   rendered, or written by a running generation or a click, is not asked again: all of it is
   read under the locks of the posting's documents, so no run settles between the read and
   the ask.
3. `service.start` with the mode in force (`full_auto.mode_of_like`: Full auto when it is on, unless
   a never apply term is in the posting's text alone, which makes a Review first item with that
   reason; never a rehearsal since the owner's answers of 2026-11-30): its refusals (no address,
   duplicates) roll the ask back with them; else the application is created `queued` and committed
   with the ask in one transaction, so the fill (A5's tick) never reads the application before its
   documents were asked. The fill waits for them with their reason (`needs` = `documents:<reason>`)
   and ends `blocked` with `no_documents` when none come.
4. A `liked` event (the mode in force, the kinds asked, and for a Full auto Like the settings in
   force, `full_auto.settings_in_force`), in a second transaction: the timeline's only, so a
   failure there leaves the Like as it is. The Like's time that Full auto reads is the
   application's `created_at`, written with it.

Raises `service.PostingNotFoundError` (404), `service.RefusedError` (409, the code and
`sentence(code)`), `jobs_service.JobBusyError` and `store.DocumentBusyError` (409 busy). The
caller rolls back on an error. Logs carry ids and codes only.

`on_apply` is the Apply button's start (owner, 2026-11-05: "Apply with no documents writes them
and then sends"): under the same locks it asks the documents the posting lacks exactly as step
2 does (the same writers, fact check and credential wait; a click is never held by the
threshold or the daily ceiling), then `service.start` with the mode of the click and the kinds
asked, which the application keeps (`documents_asked`), in the same transaction. The fill waits
for them as for a Like; an asked document that ends without a version (its writer failed, or the
person stopped it) ends the application `blocked` with `documents_not_written` before anything is
filled (apply/run.py, `prepare`). The click stays the approval of a `direct` item (CLAUDE.md rule
4), and a Review first item still waits for the person's Approve once filled. The click says the
person's other applications to the same company and is never refused for it (apply A28,
`same_company.py`); an application to the same job on another posting is a warning of the
click, never a refusal (apply A44, `same_job.py`).
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.apply import caps, full_auto, guardrails, same_job, service, states
from app.apply.models import ENDED, Application, Mode
from app.documents import estimate, generate, store, writer_base
from app.documents import freeze as documents
from app.documents.models import (
    GenerationMode,
    GenerationStatus,
    GenerationTrigger,
    Kind,
)
from app.jobs import service as jobs_service
from app.jobs.models import Job, JobStatus

logger = logging.getLogger(__name__)

SENTENCES = {
    "same_role_live": "An application to the same role at this company is already under way.",
    "passed": "You passed this posting. Undo the Pass first if you want to apply.",
}


def sentence(code: str) -> str:
    return SENTENCES.get(code) or guardrails.SENTENCES[code]


@dataclass(frozen=True)
class Liked:
    application: Application
    documents: tuple[Kind, ...]  # what the documents module was asked to write, in order


def _same_role_live(db: Session, user_id: uuid.UUID, posting: Job) -> uuid.UUID | None:
    role = same_job.role_keys(posting.company, posting.title, posting.location)
    rows = db.execute(
        sa.select(Application.id, Job.company, Job.title, Job.location)
        .join(Job, sa.and_(Job.id == Application.posting_id, Job.user_id == Application.user_id))
        .where(
            Application.user_id == user_id,
            Application.posting_id != posting.id,
            Application.state.not_in((*ENDED, *states.CLICKED)),
        )
        .order_by(Application.created_at, Application.id)
    ).all()
    for application_id, company, title, location in rows:
        if same_job.role_keys(company, title, location) & role:
            return application_id
    return None


def _missing(slot: documents.Slot) -> bool:
    """No version and none being rendered: `generate.give_way` decides on its open generation."""
    return slot.version is None and slot.coming != documents.RENDERING


def _cv_base(db: Session, user_id: uuid.UUID, posting_id: uuid.UUID) -> uuid.UUID | None:
    for found in store.posting_documents(db, user_id, posting_id):
        if found.kind == Kind.cv:
            return found.base_document_id
    return None


def lock_documents(db: Session, user_id: uuid.UUID, posting_id: uuid.UUID) -> None:
    """Lock 2 then lock 3 on each of the posting's documents, CV then letter (store.py, as
    `freeze.on_status`): no run settles or starts under them until the transaction ends."""
    store.lock_posting(db, user_id, posting_id)
    for found in store.posting_documents(db, user_id, posting_id):
        store.lock_document(db, user_id, found.id)


def kinds_to_ask(current: documents.Current) -> tuple[Kind, ...]:
    """What a click asks of the documents module for the documents `current` shows: the CV and
    its letter, the letter alone once a CV is there, or nothing (a document there, or being
    rendered). A running generation keeps its document (`generate.give_way`), so what is asked
    in the end is this or less."""
    if _missing(current.cv):
        return (Kind.cv, Kind.letter) if _missing(current.letter) else (Kind.cv,)
    if current.cv.version is not None and _missing(current.letter):
        return (Kind.letter,)
    return ()


def writing_estimate(
    db: Session, user_id: uuid.UUID, posting_id: uuid.UUID, kinds: tuple[Kind, ...]
) -> estimate.RunEstimate:
    """The estimate `ask_documents` stores on the generation it starts for `kinds`."""
    base_id = _cv_base(db, user_id, posting_id) if kinds[0] is Kind.letter else None
    return estimate.for_posting(db, user_id, posting_id, base_id)


def ask_documents(
    db: Session, user_id: uuid.UUID, posting_id: uuid.UUID, at: datetime
) -> tuple[Kind, ...]:
    """Step 2 of the module docstring, in the caller's transaction, under the posting's row lock
    (so no posting document appears meanwhile). Every choice below reads the documents under
    lock 3 (`lock_documents`)."""
    lock_documents(db, user_id, posting_id)
    kinds = kinds_to_ask(documents.current(db, user_id, posting_id))
    if not kinds:
        return ()
    first = store.get_or_create(db, user_id, posting_id, kinds[0], at=at)
    if not generate.give_way(db, first, at):
        return ()
    if kinds == (Kind.cv, Kind.letter):
        # The letter follows the new CV (generate.start_letter); an automatic one gives way.
        generate.give_way(db, store.get_or_create(db, user_id, posting_id, Kind.letter, at=at), at)
    base_id = _cv_base(db, user_id, posting_id) if kinds[0] is Kind.letter else None
    figures = writing_estimate(db, user_id, posting_id, kinds)
    stored: dict[str, object] = dict(estimate.as_json(figures))
    if len(kinds) == 2:
        stored[generate.LETTER_FOLLOWS] = True
    # No base CV yet: one is built from the profile first, and the CV waits for it (D29).
    reason = writer_base.click_wait(db, user_id, at)
    generate.create(
        db,
        first,
        GenerationMode.posting,
        GenerationTrigger.click,
        base_id,
        stored,
        figures.ceiling,
        at=at,
        status=GenerationStatus.waiting if reason else GenerationStatus.queued,
        wait_reason=reason,
    )
    return kinds


def on_like(
    db: Session,
    user_id: uuid.UUID,
    posting_id: uuid.UUID,
    *,
    now: datetime,
    stub_base: str | None = None,
) -> Liked:
    """The person's Like on one of their postings (module docstring)."""
    # The documents' lock 1 first: the click may build a base CV (writer_base.click_wait).
    store.lock_person(db, user_id)
    posting = jobs_service.lock_job(db, user_id, posting_id)
    if posting is None:
        raise service.PostingNotFoundError(str(posting_id))
    if posting.status is JobStatus.skipped:
        # The Pass (opportunities) took the same lock: a Pass whose answer was lost is seen here.
        raise service.RefusedError(guardrails.Refusal("passed"))
    service._lock_person(db, user_id)
    values = caps.settings_of(db, user_id)
    in_force = values.mode_after_like
    mode, why = full_auto.mode_of_like(db, user_id, posting, values, now)
    code = guardrails.never_apply(
        posting,
        service._rules(db, user_id),
        swept=guardrails.swept_never_apply(db, user_id, posting.id),
        mode=full_auto.blocking_mode(mode),
    )
    if code is not None:
        raise service.RefusedError(guardrails.Refusal(code))
    other = _same_role_live(db, user_id, posting)
    if other is not None:
        raise service.RefusedError(guardrails.Refusal("same_role_live", other))
    asked = ask_documents(db, user_id, posting.id, now)
    started = service.start(db, user_id, posting.id, mode, False, now=now, stub_base=stub_base)
    application = started.application
    extra = {"full_auto": full_auto.settings_in_force(values)} if mode is Mode.full_auto else {}
    try:
        service._event(
            db,
            application,
            "liked",
            now,
            mode_after_like=in_force.value,
            documents=[kind.value for kind in asked],
            **({"not_full_auto": why} if why else {}),
            **extra,
        )
        db.commit()
    except DBAPIError:
        db.rollback()
        logger.warning("apply.liked_event_failed", extra={"application_id": str(application.id)})
    logger.info(
        "apply.liked",
        extra={"application_id": str(application.id), "documents": [k.value for k in asked]},
    )
    return Liked(application, asked)


def on_apply(
    db: Session,
    user_id: uuid.UUID,
    posting_id: uuid.UUID,
    mode: Mode,
    dry_run: bool,
    *,
    now: datetime,
    stub_base: str | None = None,
    agent_review: bool = False,
) -> service.Started:
    """The Apply button on one of the person's postings (module docstring). Commits on success
    (`service.start`); the caller rolls back on an error. `agent_review`: the button's Review
    first (the review box ticked) is the apply agent's (A20, apply/confirm.py)."""
    # The documents' lock 1 first: the click may build a base CV (writer_base.click_wait).
    store.lock_person(db, user_id)
    posting = jobs_service.lock_job(db, user_id, posting_id)
    if posting is None:
        raise service.PostingNotFoundError(str(posting_id))
    service._lock_person(db, user_id)
    asked = ask_documents(db, user_id, posting.id, now)
    return service.start(
        db, user_id, posting.id, mode, dry_run, now=now, stub_base=stub_base, documents=asked,
        agent_review=agent_review, say_same_company=True, warn_same_job=True,
    )  # fmt: skip
