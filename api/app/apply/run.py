"""The apply run (SPEC-apply, "The flow of one application", steps 2 and 3): the job
`apply_fill(application_id)` of the `jobapp:apply` queue fills one application's form and stops
before any decision. One job per slot of the person's browser (the queue's concurrency is
BROWSER_SLOTS, two browsers at once, owner 2026-11-06), each on a lease naming its application.

`fill` goes in this order, and each step that refuses ends the job before anything later is spent:

1. Under the posting's row lock, then the application's: the application is still `queued` and
   not Apply myself (A9's); never apply is read again (`guardrails.never_apply`): a match ends it
   `blocked` before the lease (test_a_never_apply_posting_is_refused_before_the_lease). A form
   on LinkedIn passes LinkedIn's guard first (`caps.linkedin_refusal`, browser B10): the switch
   off, the sentence not accepted or a checkpoint's pause ends it `blocked` with `linkedin_off`
   or `linkedin_paused`, before the lease too.
2. The documents through `documents.current` (D14): no CV and none coming is `blocked` with
   `no_documents` (`documents_not_written` when the Apply click asked for it, likes.on_apply);
   a letter the click asked for that ends without a version is `documents_not_written` too, so
   nothing is sent without it (owner, 2026-11-05: Apply writes them and then sends);
   then a document sends its latest rendered version, no version being approved (documents
   D33), once nothing newer is coming for it (`Slot.coming`): while a writing (the hiring panel
   included), a writing waiting on the person or a render of a CV or a letter is under way, over
   a rendered version or before the first, the application stays `queued` with `needs` =
   `documents:<what is coming>`, and the tick asks its fill again once nothing is coming
   (test_one_rule_for_one_document; until then the tick writes the wait itself, A26). So
   does a letter that follows its CV's writing until it is created (`_letter_follows`). Each
   wait lasts as long as what it waits for: a writing until its run ends, a writing waiting on
   the person until the person acts; a render RENDER_WAIT_S from the first ask or tick that saw
   THIS render (`_render_wait_start`), then the application ends `failed` with
   `documents_rendering`, before any lease. When what was coming ends without a newer version
   (a failed writing or render, a writing the person stopped), the latest rendered version is
   sent. `documents_step` decides this without writing; `documents_of` writes it, and the tick
   for an application it does not ask (`refresh`, through `_documents_wait`). Nothing is
   refused on content: the versions
   sent, their fit and their corrections are stored on the application (`document_versions`)
   for the run report.
3. The lease (purpose `apply_fill`, the adapter's hosts and the form's host only). Behind another
   person's lease the application stays `queued` with `needs` = `browser_queue` and an event with
   its place (written when the place changes); the tick asks again within the ticket's 60 s. A
   lease of this person and purpose left by a dead job (no token to drive it) is released, and
   the next tick starts a fresh one.
4. `queued` to `filling` (the attempt counted), the PDFs placed on the lease, the form opened, the
   adapter's fill from the resolver (A3, A4), then the answer agent for what the resolver left
   and `agent.eligible` allows (`agent.judge` keeps what is sourced and passes the fact check),
   its accepted values typed by the adapter. Then the full page "before" screenshot (an "error"
   one when the fill stopped).
5. Under the locks again: the fields with their sources (`application_answers`), the screenshot,
   the cost and the duration, and the state: `ready`; `needs_person` with what is needed (a
   captcha, a sign in or an e-mail code seen at any point of the fill, the agent's fields
   included, a required field left, `form_changed`, `no_adapter`); `posting_closed`; or `failed`
   with the tool's code, or `queued` again for a retry (A10a, `failures.py`). The posting moves
   to `staged` through `set_status` (`via: "apply"`) only from `found`, `shortlisted` or
   `cv_ready`, so a status the person set during the fill (skipped, closed, applied by a mail)
   is never moved back (test_a_status_the_person_set_during_the_fill_is_kept). An application
   the person cancelled during the fill keeps its state, and nothing of the fill is stored over
   it.

The lease is released whatever happens, and no application stays `filling`: a fill cancelled (a
stop, the job's timeout) or whose step 5 raised ends `failed` with `interrupted`, or is queued for
its retry (`interrupt`, shielded from the cancellation), and the queue's start does the same with
those a killed worker left (`reset_interrupted`). A Full auto fill holds a `full_auto` lease, which
never waits for a person (browser B12a); in Review first a step on the page (a captcha, an e-mail
code) keeps the lease while the run waits for the person (`_wait_for_person`, A10a). A dry run
ends `ready` like any other: SPEC-apply has every rehearsal go through the whole gate, and the
gate (A6) is the one that stops it as `rehearsed` before the click; this run never moves an
application past `ready`, so never to `submitting`.

Tool calls go through `Services.before_tool` when set: browser B4's `Live.agent_turn`, awaited
before each call so the person's input in the live view comes first. B4 is not merged yet, so
the worker sets none; B4's merge sets it in `services_of` (one line).

Nothing of an answer, a typed value, a screenshot or a token goes into a log, an event or the
job's result: events and logs carry ids, codes and counts.
"""

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from functools import partial
from typing import Any, Protocol
from urllib.parse import urlsplit

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app.apply import (
    agent,
    caps,
    failures,
    fallback,
    full_auto,
    guardrails,
    model_check,
    shots,
    signin,
    states,
)
from app.apply import form_agent as forms
from app.apply.answers import Answer, Context, Documents, Left, Posting
from app.apply.ats import adapter_for, generic
from app.apply.ats import base as ats_base
from app.apply.bank import AnswerBank, question_key
from app.apply.models import (
    AnswerBankEntry,
    AnswerSource,
    Application,
    ApplicationAnswer,
    ApplicationEvent,
    Mode,
    ShotKind,
    State,
)
from app.browser.client import BrowserError
from app.browser.leases import StoreUnavailableError
from app.documents import freeze as documents
from app.documents import generate
from app.documents.models import (
    Document,
    DocumentGeneration,
    DocumentPanel,
    DocumentVersion,
    GenerationMode,
    GenerationStatus,
    GenerationTrigger,
    Kind,
    PanelStatus,
    Scope,
)
from app.identity.models import User
from app.jobs import service as jobs_service
from app.jobs import sweep
from app.jobs.models import Job, JobStatus
from app.profile import service as profile_service

logger = logging.getLogger(__name__)

PURPOSE = "apply_fill"
FULL_AUTO_PURPOSE = "full_auto"
CV_NAME, LETTER_NAME = "cv.pdf", "letter.pdf"
# Extra marks for browserd's submit detector, beside its own (B5): the generic submit controls.
SUBMIT_SELECTORS = ('button[type="submit"]', 'input[type="submit"]')
# The statuses a fill moves to `staged`: earlier in the pipeline only, never back.
STAGE_FROM = frozenset({JobStatus.found, JobStatus.shortlisted, JobStatus.cv_ready})
FILLED = frozenset({"filled", "unverified"})
INTERRUPTED = "interrupted"
DUE_LIMIT = 200
# A step the person takes on the page: what the page shows wins over its HTTP status.
_ON_PAGE = frozenset({*ats_base.PENDING_STEPS, failures.PAYMENT, "linkedin_paused"})


class RunTools(ats_base.Tools, Protocol):
    async def put_file(self, name: str, data: bytes) -> dict[str, Any]: ...
    async def screenshot(self, *, full_page: bool = False, kind: str = "png") -> dict[str, Any]: ...


class LeaseStore(Protocol):
    async def acquire(
        self,
        user_id: str,
        purpose: str,
        automation: bool,
        *,
        hosts: Sequence[str] = (),
        submit_selectors: Sequence[str] = (),
        application_id: str | None = None,
    ) -> Any: ...

    async def release(
        self, user_id: str, lease_id: str | None = None, reason: str = "released"
    ) -> bool: ...


@dataclass
class Services:
    sessions: sessionmaker[Session]
    clock: Callable[[], datetime]
    leases: LeaseStore
    tools_for: Callable[[str, str, str], RunTools]  # user id, lease id, token
    answer_agent: agent.AnswerAgent | None = None
    stub_base: str | None = None
    before_tool: Callable[[], Awaitable[None]] | None = None  # B4's Live.agent_turn
    form_agent: forms.FormAgent | None = None  # the generic strategy's (A8)
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    retry_delays_s: tuple[int, ...] | None = None  # None: APPLY_RETRY_DELAYS_S
    needs_person_wait_s: int | None = None  # None: APPLY_NEEDS_PERSON_WAIT_S
    check: model_check.Checker | None = None  # the check by model before a Full auto decision

    def delays(self) -> tuple[int, ...]:
        return self.retry_delays_s if self.retry_delays_s is not None else failures.retry_delays()


@dataclass
class Plan:
    """What step 1 read, as plain data (no ORM object crosses into the browser steps)."""

    user_id: uuid.UUID
    application_id: uuid.UUID
    form_url: str
    context: Context
    sections: dict[str, Any]
    posting_title: str
    posting_company: str
    posting_text: str
    letter_text: str
    pdfs: dict[str, bytes] = field(repr=False, default_factory=dict)
    mode: Mode = Mode.review
    dry_run: bool = False
    person_answers: dict[str, ats_base.PersonAnswer] = field(default_factory=dict, repr=False)
    person_shapes: dict[str, str] = field(default_factory=dict, repr=False)
    person_target: str = field(default="", repr=False)
    fallback_used: bool = False
    form_deadline: float | None = None


@dataclass
class Result:
    state: State
    needs: str | None = None
    error: str | None = None
    report: ats_base.Report = field(default_factory=ats_base.Report)
    shot: bytes | None = field(default=None, repr=False)
    cost: dict[str, Any] = field(default_factory=dict)
    company_url: str | None = None
    strategy: dict[str, Any] | None = None
    review_reason: str | None = None
    to_assistant: bool = False  # A32: Full auto hands a form no adapter knows to the apply agent


class _Watched:
    """The lease's tools with the HTTP status of the last page opened kept (a 404 or 5xx page,
    which an adapter reads only as a page without its form)."""

    def __init__(self, tools: RunTools) -> None:
        self._tools = tools
        self.status: int | None = None

    def __getattr__(self, name: str) -> Any:
        return getattr(self._tools, name)

    async def navigate(self, url: str) -> dict[str, Any]:
        answer = await self._tools.navigate(url)
        status = answer.get("status") if isinstance(answer, dict) else None
        self.status = status if isinstance(status, int) else None
        return answer


class _Turned:
    """The lease's tools with the live view's turn awaited before each call (B4)."""

    def __init__(self, tools: RunTools, before: Callable[[], Awaitable[None]]) -> None:
        self._tools, self._before = tools, before

    def __getattr__(self, name: str) -> Any:
        found = getattr(self._tools, name)
        if not callable(found):
            return found

        async def call(*args: Any, **kwargs: Any) -> Any:
            await self._before()
            return await found(*args, **kwargs)

        return call


# --- the database steps (run in a thread) ------------------------------------------------------


def _event(db: Session, application: Application, kind: str, at: datetime, /, **data: Any) -> None:
    db.add(
        ApplicationEvent(
            application_id=application.id,
            user_id=application.user_id,
            at=at,
            kind=kind,
            data=data,
        )
    )


def _locked(db: Session, application_id: uuid.UUID) -> tuple[Application, Job] | None:
    """The application and its posting, the posting's row locked first (the order of the gate
    and of `service.start`), then the application's."""
    head = db.execute(
        sa.select(Application.user_id, Application.posting_id).where(
            Application.id == application_id
        )
    ).one_or_none()
    if head is None:
        return None
    posting = jobs_service.lock_job(db, head.user_id, head.posting_id)
    application = db.execute(
        sa.select(Application)
        .where(Application.id == application_id, Application.user_id == head.user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if posting is None or application is None:
        return None
    return application, posting


def _rules(db: Session, user_id: uuid.UUID) -> list[sweep.NeverApplyRule] | None:
    try:
        search = sweep.load_search(db, user_id)
    except sweep.InvalidSearchError:
        return None
    return sweep.never_apply_rules(search) if search is not None else []


def _version_record(version: documents.SentVersion) -> dict[str, Any]:
    return {
        "version_id": str(version.version_id),
        "document_id": str(version.document_id),
        "number": version.number,
        "fit": version.fit.value if version.fit is not None else None,
        "fit_step": version.fit_step,
        "pages": version.pages,
        "corrections": [dict(c) for c in version.corrections],
    }


def _letter_text(db: Session, user_id: uuid.UUID, version_id: uuid.UUID) -> str:
    content = db.execute(
        sa.select(DocumentVersion.content).where(
            DocumentVersion.id == version_id, DocumentVersion.user_id == user_id
        )
    ).scalar_one_or_none()
    paragraphs = (content or {}).get("paragraphs") or []
    return "\n\n".join(str(p) for p in paragraphs if isinstance(p, str) and p.strip())


def _applied_before(db: Session, user_id: uuid.UUID, company: str, now: datetime) -> bool:
    """Confirmed submissions at this company, across roles and without another person's history.
    A rehearsal or an uncertain click cannot establish that the person applied."""
    key = guardrails.company_key(company)
    if not key:
        return False
    companies = db.scalars(
        sa.select(Job.company)
        .join(Application, Application.posting_id == Job.id)
        .where(
            Application.user_id == user_id,
            Job.user_id == user_id,
            Application.state == State.submitted,
            Application.dry_run.is_(False),
            Application.submitted_at <= now,
        )
        .distinct()
    )
    return any(guardrails.company_key(prior) == key for prior in companies)


def _bank(db: Session, user_id: uuid.UUID) -> AnswerBank:
    rows = db.execute(
        sa.select(AnswerBankEntry.question_key, AnswerBankEntry.answer).where(
            AnswerBankEntry.user_id == user_id
        )
    ).all()
    return AnswerBank(user_id, {key: value for key, value in rows if isinstance(value, str)})


# Over twice render_job.JOB_TIMEOUT_S: a render still queued or running by then is lost.
RENDER_WAIT_S = 3600
RENDERING = f"documents:{documents.RENDERING}"
RENDERING_CODE = "documents_rendering"


def _render_revision(db: Session, application: Application, kind: str) -> int | None:
    """The draft revision the posting's `kind` document is being rendered from."""
    return db.scalar(
        sa.select(Document.render_revision).where(
            Document.user_id == application.user_id,
            Document.posting_id == application.posting_id,
            Document.scope == Scope.posting,
            Document.kind == Kind(kind),
        )
    )


def _render_wait_start(
    db: Session, application: Application, kind: str, revision: int | None
) -> datetime | None:
    """When the fill began to wait on THIS render of its `kind` document, the one of `revision`:
    the time of that wait's `waiting` event, None before it began. It is the same render while
    the fill attempt and the revision are, and step 2 has not gone on since (no `waiting` event
    after it whose `needs` is not a document's). So polling, another documents reason, or a lost
    render that `resend_queued` sends again keeps its hour, and a render asked for later (a save,
    a Render click, a new attempt) has its own. Reads only (`documents_of` writes the event)."""
    rows = db.execute(
        sa.select(ApplicationEvent.at, ApplicationEvent.data)
        .where(
            ApplicationEvent.application_id == application.id,
            ApplicationEvent.user_id == application.user_id,
            ApplicationEvent.kind == "waiting",
        )
        .order_by(ApplicationEvent.id.desc())
    ).all()
    for at, data in rows:
        needs = str((data or {}).get("needs"))
        if needs == RENDERING and data.get("document") == kind:
            # A wait written before the attempt or the revision was recorded keeps its hour.
            same_attempt = data.get("attempt", application.attempt) == application.attempt
            return at if same_attempt and data.get("revision", revision) == revision else None
        if not needs.startswith("documents:"):
            return None
    return None


def _wait(db: Session, application: Application, needs: str, now: datetime, **data: Any) -> None:
    """Stays `queued`; the event only when what it waits for changed."""
    if application.needs != needs or data:
        last = db.execute(
            sa.select(ApplicationEvent.data)
            .where(
                ApplicationEvent.application_id == application.id,
                ApplicationEvent.user_id == application.user_id,
                ApplicationEvent.kind == "waiting",
            )
            .order_by(ApplicationEvent.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        wanted = {"needs": needs, **data}
        if last != wanted:
            _event(db, application, "waiting", now, **wanted)
    application.needs = needs
    application.updated_at = now


# What the Apply click asked for and could not get (likes.on_apply): its writer failed, or the
# person stopped it. A letter that follows its CV is created right after the CV's run ends
# (documents.generate.start_letter): one with no writing since the click is waited for this long.
NOT_WRITTEN = "documents_not_written"
LETTER_START_GRACE = timedelta(minutes=10)


def _asked(db: Session, application: Application) -> frozenset[str]:
    """The kinds of document the Apply click asked for (its `documents_asked` event)."""
    rows = db.scalars(
        sa.select(ApplicationEvent.data).where(
            ApplicationEvent.application_id == application.id,
            ApplicationEvent.user_id == application.user_id,
            ApplicationEvent.kind == "documents_asked",
        )
    )
    return frozenset(
        kind for data in rows for kind in (data or {}).get("kinds") or [] if isinstance(kind, str)
    )


def _letter_gone(db: Session, application: Application, now: datetime) -> bool:
    """An asked letter with no version and nothing coming: True once a writing of it begun
    since the click ended without one, or once none began LETTER_START_GRACE after it could
    start. The letter follows the CV's hiring panel (documents D29), and in a bulk Apply the
    panels run one after the other (one per person at a time): while a CV panel is still running
    or waiting its turn, even one a Write click opened before the Apply click, the letter is
    still coming; once a panel since the click has ended, the grace counts from its end. A panel
    whose job is lost is closed by the documents tick (`panel.recover`), which starts the letter,
    so this wait always ends."""
    rows = db.execute(
        sa.select(Document.kind, DocumentGeneration.finished_at)
        .join(Document, Document.id == DocumentGeneration.document_id)
        .where(
            DocumentGeneration.user_id == application.user_id,
            Document.user_id == application.user_id,
            Document.posting_id == application.posting_id,
            Document.scope == Scope.posting,
            DocumentGeneration.mode == GenerationMode.posting,
            DocumentGeneration.created_at >= application.created_at,
        )
    ).all()
    if any(row.kind is Kind.letter for row in rows):
        return True
    ended = [row.finished_at for row in rows if row.kind is Kind.cv and row.finished_at]
    panels = db.execute(
        sa.select(DocumentPanel.status, DocumentPanel.finished_at)
        .join(Document, Document.id == DocumentPanel.document_id)
        .where(
            DocumentPanel.user_id == application.user_id,
            Document.user_id == application.user_id,
            Document.posting_id == application.posting_id,
            Document.scope == Scope.posting,
            Document.kind == Kind.cv,
            sa.or_(
                DocumentPanel.created_at >= application.created_at,
                DocumentPanel.status == PanelStatus.running.value,
                DocumentPanel.finished_at >= application.created_at,
            ),
        )
    ).all()
    if any(row.status == PanelStatus.running.value for row in panels):
        return False  # the CV's panel runs or waits its turn: the letter follows its end
    ended += [row.finished_at for row in panels if row.finished_at is not None]
    return not ended or now - max(ended) >= LETTER_START_GRACE


def _letter_follows(db: Session, application: Application, now: datetime) -> bool:
    """The posting's letter is still to follow its CV: the CV's last writing, a click that asked
    for both (`generate.LETTER_FOLLOWS`), is done, no writing of the letter began or ended since
    it began, and its end, or its hiring panel's, is less than LETTER_START_GRACE ago. The letter
    is created right after that end (`generate.start_letter`); until then, the letter rendered
    is the one written from the older CV."""
    cv = db.execute(
        sa.select(
            DocumentGeneration.created_at,
            DocumentGeneration.finished_at,
            DocumentGeneration.run_id,
            DocumentGeneration.status,
            DocumentGeneration.trigger,
            DocumentGeneration.estimate,
        )
        .join(Document, Document.id == DocumentGeneration.document_id)
        .where(
            DocumentGeneration.user_id == application.user_id,
            Document.user_id == application.user_id,
            Document.posting_id == application.posting_id,
            Document.scope == Scope.posting,
            Document.kind == Kind.cv,
            DocumentGeneration.mode == GenerationMode.posting,
        )
        .order_by(DocumentGeneration.created_at.desc(), DocumentGeneration.id.desc())
        .limit(1)
    ).first()
    if (
        cv is None
        or cv.status is not GenerationStatus.done
        or cv.trigger is not GenerationTrigger.click
        or not (cv.estimate or {}).get(generate.LETTER_FOLLOWS)
    ):
        return False
    letter = db.scalar(
        sa.select(sa.func.count())
        .select_from(DocumentGeneration)
        .join(Document, Document.id == DocumentGeneration.document_id)
        .where(
            DocumentGeneration.user_id == application.user_id,
            Document.user_id == application.user_id,
            Document.posting_id == application.posting_id,
            Document.scope == Scope.posting,
            Document.kind == Kind.letter,
            DocumentGeneration.mode == GenerationMode.posting,
            sa.or_(
                DocumentGeneration.created_at >= cv.created_at,
                DocumentGeneration.finished_at.is_(None),
                DocumentGeneration.finished_at >= cv.created_at,
            ),
        )
    )
    if letter:
        return False
    panels = db.scalars(
        sa.select(DocumentPanel.finished_at).where(
            DocumentPanel.user_id == application.user_id,
            DocumentPanel.source_run_id == cv.run_id,
        )
    ).all()
    ends = [at for at in (cv.finished_at, *panels) if at is not None]
    return bool(ends) and now - max(ends) < LETTER_START_GRACE


def _end(db: Session, application: Application, to: State, code: str, now: datetime) -> State:
    """The application ends `to` with `code`, and the state it ended in: `failed` after the
    person's Try again on a possible send (`submitted_at` kept) ends `submit_unknown` instead
    with the same code (issue #871, `states.STILL_UNKNOWN`): the earlier click may have sent it,
    so it never reads as a plain failure. After a click of the gate handed back to the apply
    agent (A41), an end that says nothing was sent is `submit_unknown` too
    (`hand_back.kept_unknown`)."""
    from app.apply import hand_back

    if (kept := hand_back.kept_unknown(db, application, to, code, now)) is not None:
        return kept
    if to is State.failed and application.submitted_at is not None:
        states.move(application, State.submit_unknown, now, still_unknown=True)
        application.error_code = code
        # A queued Try again's `needs` (retry) read as a wait on a state that ends the run.
        application.needs = None
        _event(db, application, State.submit_unknown.value, now, code=code, still_unknown=True)
        return State.submit_unknown
    states.move(application, to, now)
    application.error_code = code
    _event(db, application, "refused" if to is State.blocked else "ended", now, code=code)
    if to is State.failed:
        from app.apply import by_itself

        by_itself.woken(db, application, code, now)
    return to


@dataclass(frozen=True)
class DocumentsGo:
    """Step 2 goes on with these documents."""

    current: documents.Current


@dataclass(frozen=True)
class DocumentsWait:
    """Step 2 keeps the application `queued` with `needs` (`documents:<what is coming>`) for its
    `kind` document. A render wait (`needs` RENDERING) has its bound: `began`, when the fill
    began to wait on this render (the one of `revision`), None until it has (the first ask that
    sees it begins it at its `now`)."""

    needs: str
    kind: str
    began: datetime | None = None
    revision: int | None = None


@dataclass(frozen=True)
class DocumentsEnd:
    """Step 2 ends the application: `state` (`blocked` or `failed`) with `code`."""

    state: State
    code: str


def documents_step(
    db: Session, application: Application, now: datetime, *, manual: bool = False
) -> DocumentsGo | DocumentsWait | DocumentsEnd:
    """Step 2's decision at `now`, read only: go on, wait, or end (the module text's step 2).
    Writes nothing, so a caller that only looks (the tick) reads the same rule; `documents_of`
    writes what it decides."""
    current = documents.current(db, application.user_id, application.posting_id)
    asked = frozenset() if manual else _asked(db, application)
    if current.cv.version is None and current.cv.coming is None and not manual:
        return DocumentsEnd(State.blocked, NOT_WRITTEN if "cv" in asked else "no_documents")
    for kind, slot in (("cv", current.cv), ("letter", current.letter)):
        if slot.coming is None:
            continue
        needs = f"documents:{slot.coming}"
        if needs != RENDERING:
            return DocumentsWait(needs, kind)
        revision = _render_revision(db, application, kind)
        began = _render_wait_start(db, application, kind, revision)
        if began is not None and (now - began).total_seconds() >= RENDER_WAIT_S:
            return DocumentsEnd(State.failed, RENDERING_CODE)
        return DocumentsWait(needs, kind, began, revision)
    if "letter" in asked and current.letter.version is None and current.letter.coming is None:
        if _letter_gone(db, application, now):
            return DocumentsEnd(State.blocked, NOT_WRITTEN)
        return DocumentsWait(f"documents:{documents.WRITING}", "letter")
    if _letter_follows(db, application, now):
        return DocumentsWait(f"documents:{documents.WRITING}", "letter")
    return DocumentsGo(current)


def _documents_wait(
    db: Session, application: Application, step: DocumentsWait, now: datetime
) -> None:
    """Writes the wait `documents_step` decided: `needs`, and its `waiting` event (for a render,
    the one that begins its bound). Step 2 writes it, and the tick for an application it did not
    ask a fill for (`refresh`)."""
    if step.needs != RENDERING:
        _wait(db, application, step.needs, now, document=step.kind)
        return
    if step.began is None:
        _event(
            db,
            application,
            "waiting",
            now,
            needs=RENDERING,
            document=step.kind,
            attempt=application.attempt,
            revision=step.revision,
        )
        # `_wait` reads the last event next, and the sessions do not autoflush.
        db.flush()
    # The bound's event is this wait's single event. A second one here would move its
    # deadline when another waiting reason briefly took `needs`.
    application.needs = step.needs
    application.updated_at = now


def documents_of(
    db: Session, application: Application, now: datetime, *, manual: bool = False
) -> tuple[dict[str, bytes], str] | str:
    """Step 2: the PDFs to send by file name and the letter's text, with the versions recorded
    on the application (`document_versions`), or the code of why not yet or not at all
    (`blocked`, `failed`, `waiting_documents`; the application is written as `documents_step`
    decided). Shared with One click Apply's agent (A19, applier.py)."""
    step = documents_step(db, application, now, manual=manual)
    if isinstance(step, DocumentsEnd):
        return _end(db, application, step.state, step.code, now).value
    if isinstance(step, DocumentsWait):
        # Only the fill clears what it recorded: the tick's `refresh` also writes this wait.
        application.document_versions = {}
        _documents_wait(db, application, step, now)
        return "waiting_documents"
    user_id = application.user_id
    current = step.current
    versions: dict[str, Any] = {}
    pdfs: dict[str, bytes] = {}
    letter_text = ""
    for kind, slot, name in (("cv", current.cv, CV_NAME), ("letter", current.letter, LETTER_NAME)):
        if slot.version is None:
            continue
        data = documents.pdf(db, user_id, slot.version.version_id)
        if data is None:
            continue
        versions[kind] = _version_record(slot.version)
        pdfs[name] = data
        if kind == "letter":
            letter_text = _letter_text(db, user_id, slot.version.version_id)
    if CV_NAME not in pdfs and not manual:
        _end(db, application, State.blocked, "no_documents", now)
        return "blocked"
    application.document_versions = versions
    application.updated_at = now
    return pdfs, letter_text


def prepare(
    db: Session, application_id: uuid.UUID, now: datetime, *, manual: bool = False
) -> Plan | str:
    """Step 1 and 2: the plan of the fill, or the code of why there is none (the caller
    commits either way). `manual`: the plan of an Apply myself session (A9, apply/manual.py),
    which never apply only warns about (at the start) and which opens without a CV."""
    found = _locked(db, application_id)
    if found is None:
        return "gone"
    application, posting = found
    if application.state is not State.queued:
        return "not_queued"
    if (application.mode is Mode.manual) is not manual:
        return "manual" if not manual else "not_manual"
    user_id = application.user_id
    code = None
    if not manual:
        code = guardrails.never_apply(
            posting,
            _rules(db, user_id),
            swept=guardrails.swept_never_apply(db, user_id, posting.id),
            mode=full_auto.blocking_mode(application.mode),
        )
    if code is None:
        code = caps.linkedin_refusal(db, application, now)
    if code is not None:
        _end(db, application, State.blocked, code, now)
        return "blocked"

    known_adapter = adapter_for(
        application.form_url, stub_base=caps._setting("apply_stub_base_url")
    )
    if application.mode is Mode.full_auto and getattr(known_adapter, "review_only", False):
        full_auto.hand_over(db, application, "unsupported_source", now)
        if application.mode is Mode.full_auto:
            # A49: a score's item goes to the apply agent, unless it already was its item.
            return "to_assistant" if application.state is State.queued else application.state.value
    if application.mode is Mode.direct and getattr(known_adapter, "review_only", False):
        full_auto.hand_over(db, application, "review_only_site", now)

    found_documents = documents_of(db, application, now, manual=manual)
    if isinstance(found_documents, str):
        return found_documents
    pdfs, letter_text = found_documents

    profile = profile_service.get_profile(db, user_id, now)
    sections = {k: v for k, v in profile_service.sections_view(profile).items() if v}
    context = Context(
        user_id,
        sections,
        Posting.at(posting.location, posting.title),
        Documents(
            cv_path=CV_NAME,
            letter_path=LETTER_NAME if LETTER_NAME in pdfs else None,
            letter_text=letter_text or None,
        ),
        _bank(db, user_id),
        applied_before=_applied_before(db, user_id, posting.company, now),
    )
    person_rows = list(
        db.scalars(
            sa.select(ApplicationAnswer).where(
                ApplicationAnswer.application_id == application.id,
                ApplicationAnswer.user_id == user_id,
            )
        )
    )
    return Plan(
        user_id=user_id,
        application_id=application.id,
        form_url=application.form_url,
        context=context,
        sections=sections,
        posting_title=posting.title,
        posting_company=posting.company,
        posting_text=posting.posting_text or "",
        letter_text=letter_text,
        pdfs=pdfs,
        mode=application.mode,
        dry_run=application.dry_run,
        person_answers={
            r.field_key: ats_base.PersonAnswer(r.label, r.kind, tuple(r.options or ()), r.value)
            for r in person_rows
            if r.source is AnswerSource.person
        },
        person_shapes={
            r.field_key.removeprefix("designated:shape:"): r.value
            for r in person_rows
            if r.field_key.startswith("designated:shape:")
        },
        person_target=next(
            (r.value for r in person_rows if r.field_key == "designated:target"), ""
        ),
    )


def begin(db: Session, application_id: uuid.UUID, now: datetime, purpose: str = PURPOSE) -> bool:
    """`queued` to `filling` once the lease is held; False when the application moved since."""
    found = _locked(db, application_id)
    if found is None or found[0].state is not State.queued:
        return False
    application = found[0]
    states.move(application, State.filling, now)
    application.attempt += 1
    application.needs = None
    application.error_code = None
    _event(db, application, "lease", now, purpose=purpose, attempt=application.attempt)
    return True


def still_needs(db: Session, application_id: uuid.UUID, reason: str) -> bool:
    """The application still waits in Review first for the step `reason`: the person has not
    answered, approved, rejected or cancelled it in the app meanwhile."""
    application = db.execute(
        sa.select(Application).where(Application.id == application_id)
    ).scalar_one_or_none()
    return (
        application is not None
        and application.state is State.needs_person
        and application.needs == reason
        and application.mode in (Mode.review, Mode.direct)
    )


def resume(db: Session, application_id: uuid.UUID, reason: str, now: datetime) -> bool:
    """`needs_person` to `filling` once the step `reason` is gone from the page (the person took
    it in the live view); the attempt is the same. False when the application moved since."""
    found = _locked(db, application_id)
    if found is None:
        return False
    application = found[0]
    if application.state is not State.needs_person or application.needs != reason:
        return False
    states.move(application, State.filling, now)
    application.needs = None
    _event(db, application, "person_done", now, needs=reason)
    return True


def note(db: Session, application_id: uuid.UUID, kind: str, now: datetime, **data: Any) -> None:
    found = _locked(db, application_id)
    if found is not None:
        _event(db, found[0], kind, now, **data)


def _source(answer: Answer | Left, status: str) -> AnswerSource:
    if isinstance(answer, Left) or status not in FILLED:
        return AnswerSource.left
    head = answer.source.split(".", 1)[0]
    return {
        "identity": AnswerSource.identity,
        "documents": AnswerSource.document,
        "bank": AnswerSource.bank,
        "person": AnswerSource.person,
        "agent": AnswerSource.agent,
    }.get(head, AnswerSource.answers)  # answers.*, terms.*: the person's profile and rules


def _value(answer: Answer | Left, status: str) -> Any:
    if isinstance(answer, Left) or status not in FILLED:
        return None
    if answer.option is not None:
        return answer.option  # what the page shows, and what the gate (A6) refills and reads back
    value = answer.value
    return list(value) if isinstance(value, tuple) else value


def _answer_rows(
    application: Application, report: ats_base.Report, strategy: dict[str, Any] | None = None
) -> list[ApplicationAnswer]:
    rows: list[ApplicationAnswer] = []
    seen: set[str] = set()
    for outcome in report.outcomes:
        item = outcome.field
        if (
            item.key in seen
            or item.key.startswith("designated:")
            or ats_base.credential_outcome(outcome)
        ):
            continue  # a credential's box is the person's sign in, never a field
        seen.add(item.key)
        rows.append(
            ApplicationAnswer(
                application_id=application.id,
                user_id=application.user_id,
                field_key=item.key,
                label=item.label,
                kind=item.kind,
                options=list(item.options) or None,
                value=_value(outcome.answer, outcome.filled.status),
                source=_source(outcome.answer, outcome.filled.status),
                document_letter=(
                    item.kind in {"text", "textarea"}
                    and isinstance(outcome.answer, Answer)
                    and outcome.answer.source == "documents.letter_text"
                ),
                left_reason=outcome.filled.code if outcome.filled.status == "left" else None,
                required=item.required,
                approved=False,
            )
        )
    for i, skipped in enumerate(report.skipped):
        key = f"skipped:{i}:{ats_base.fold(skipped.label)}"[:500]
        if key in seen or skipped.credential:
            continue
        seen.add(key)
        rows.append(
            ApplicationAnswer(
                application_id=application.id,
                user_id=application.user_id,
                field_key=key,
                label=skipped.label,
                kind=skipped.role,
                value=None,
                source=AnswerSource.left,
                required=False,
                approved=False,
            )
        )
    if isinstance(report, forms.FormReport):
        marks = []
        if report.designated:
            marks.append(
                (
                    generic.SUBMIT_KEY,
                    "Submit button, clicked after your approval",
                    report.designated,
                )
            )
        elif (
            isinstance(report, generic.DeterministicReport)
            and report.needs_person == "required_left"
        ):
            marks.append(("designated:incomplete", "More application steps remain", "true"))
        # The Next buttons serve a designated submit, a wizard's resume and the known fallback's
        # replay: another fill stopped before them (at a sign in wall) keeps no step of its own.
        kept = report.steps if marks or strategy is not None else ()
        for i, name in enumerate(kept, start=1):
            marks.append((f"{generic.STEP_KEY}{i}", f"Step {i}: the button to the next step", name))
        for step, shape in getattr(report, "shapes", {}).items():
            marks.append(
                (f"designated:shape:{step}", f"Step {int(step) + 1}: field structure", shape)
            )
        if getattr(report, "target", ""):
            marks.append(("designated:target", "Application link from the job page", report.target))
        rows += [
            ApplicationAnswer(
                application_id=application.id,
                user_id=application.user_id,
                field_key=key,
                label=label,
                kind="designated",
                value=name,
                source=AnswerSource.identity
                if isinstance(report, generic.DeterministicReport)
                else AnswerSource.agent,
                required=False,
                approved=False,
            )
            for key, label, name in marks
        ]
    if strategy is not None:
        rows.append(
            ApplicationAnswer(
                application_id=application.id,
                user_id=application.user_id,
                field_key=fallback.KEY,
                label="Application form",
                kind="designated",
                value=strategy,
                source=AnswerSource.identity,
                required=False,
                approved=False,
            )
        )
    return rows


def _counts(report: ats_base.Report) -> dict[str, int]:
    counts = {"filled": 0, "unverified": 0, "failed": 0, "left": 0, "agent": 0}
    for outcome in report.outcomes:
        counts[outcome.filled.status] += 1
        if (
            isinstance(outcome.answer, Answer)
            and outcome.answer.source.startswith("agent.")
            and outcome.filled.status in FILLED
        ):
            counts["agent"] += 1
    counts["skipped"] = len(report.skipped)
    return counts


def _record_bank_use(
    db: Session,
    application: Application,
    rows: list[ApplicationAnswer],
    report: ats_base.Report,
    now: datetime,
) -> None:
    """Count a verified bank fill once per application field, including across refills."""
    verified = {o.field.key for o in report.outcomes if o.filled.status == "filled"}
    eligible = [
        row for row in rows if row.source is AnswerSource.bank and row.field_key in verified
    ]
    if not eligible:
        return
    counted = {
        data.get("field_key")
        for data in db.scalars(
            sa.select(ApplicationEvent.data).where(
                ApplicationEvent.application_id == application.id,
                ApplicationEvent.user_id == application.user_id,
                ApplicationEvent.kind == "saved_answer_used",
            )
        )
    }
    for row in eligible:
        if row.field_key in counted:
            continue
        key = db.execute(
            sa.update(AnswerBankEntry)
            .where(
                AnswerBankEntry.user_id == application.user_id,
                AnswerBankEntry.question_key == question_key(row.label),
            )
            .values(used_count=AnswerBankEntry.used_count + 1)
            .returning(AnswerBankEntry.question_key)
        ).scalar_one_or_none()
        if key is not None:
            _event(db, application, "saved_answer_used", now, field_key=row.field_key)
            counted.add(row.field_key)


# The hand overs that stay true across every fill of the application: the page keeps saying why.
LASTING_REASONS = ("email_review", "review_only_site", "unsupported_source")


def keep_reason(db: Session, application: Application) -> None:
    """ "Why it waits for you" reads `error_code` of a `ready` review item. A fill or a recovery
    clears it, so a hand over that holds whatever the fill finds (an e-mail posting, a review
    only site) is written back from its `sent_to_review` event."""
    if application.state is not State.ready or application.mode is not Mode.review:
        return
    if application.error_code is None:
        application.error_code = _lasting_reason(db, application)


def _lasting_reason(db: Session, application: Application) -> str | None:
    """The code of the latest `sent_to_review` event, when it is one of LASTING_REASONS."""
    code = db.execute(
        sa.select(ApplicationEvent.data["code"].astext)
        .where(
            ApplicationEvent.application_id == application.id,
            ApplicationEvent.user_id == application.user_id,
            ApplicationEvent.kind == "sent_to_review",
        )
        .order_by(ApplicationEvent.at.desc(), ApplicationEvent.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    return code if code in LASTING_REASONS else None


def finish(
    db: Session,
    application_id: uuid.UUID,
    result: Result,
    now: datetime,
    started: datetime,
    delays: Sequence[int] = (),
) -> str:
    """Step 5. Returns the state written, or `superseded` when the application left `filling`
    during the fill (the person cancelled it). A failure with retries left is `queued` again
    (`failures.after_failure`, `delays` the waits before each retry)."""
    found = _locked(db, application_id)
    if found is None:
        return "gone"
    application, posting = found
    if application.state is not State.filling:
        _event(db, application, "fill_superseded", now, state=application.state.value)
        return "superseded"
    if result.company_url:
        from app.apply.linkedin import follow_company

        return follow_company(db, application, posting, result.company_url, now)
    if result.to_assistant:
        from app.apply import assistant

        return assistant.take_over(db, application, now)
    # The person's own answers (A6, `gate.set_answer`) outlive a refill: the agent never
    # replaces them, for a field the form still has.
    mine = (
        db.execute(
            sa.select(ApplicationAnswer).where(
                ApplicationAnswer.application_id == application.id,
                ApplicationAnswer.user_id == application.user_id,
                ApplicationAnswer.source == AnswerSource.person,
            )
        )
        .scalars()
        .all()
    )
    theirs = {row.field_key: row for row in mine}
    db.execute(
        sa.delete(ApplicationAnswer).where(
            ApplicationAnswer.application_id == application.id,
            ApplicationAnswer.user_id == application.user_id,
        )
    )
    rows = _answer_rows(application, result.report, result.strategy)
    for row in rows:
        if row.field_key in theirs and not row.field_key.startswith(("skipped:", "designated:")):
            old = theirs[row.field_key]
            # A reused key on a changed form must not transfer the old field's allowance.
            same_shape = (row.label, row.kind, row.options, row.required) == (
                old.label,
                old.kind,
                old.options,
                old.required,
            )
            if same_shape:
                row.value, row.source = old.value, AnswerSource.person
                row.document_letter = bool(row.document_letter or old.document_letter)
                row.left_reason = None
    _record_bank_use(db, application, rows, result.report, now)
    db.add_all(rows)
    counts = _counts(result.report)
    _event(db, application, "filled", now, **counts)
    if result.shot is not None:
        kind = (
            ShotKind.before if result.state in (State.ready, State.needs_person) else ShotKind.error
        )
        shot = shots.store(db, application, kind, result.shot, now)
        _event(
            db,
            application,
            "screenshot",
            now,
            kind=kind.value,
            id=str(shot.id),
            bytes=len(result.shot),
        )
    else:
        _event(db, application, "screenshot_failed", now)
    application.cost = {**result.cost, "duration_s": round((now - started).total_seconds(), 3)}
    to, needs, retry = result.state, result.needs, {}
    if to is State.failed:
        to, retry = failures.after_failure(application, result.error, now, delays)
        needs = failures.RETRY if to is State.queued else None
    application.needs = needs
    application.error_code = result.error
    states.move(application, to, now)
    _event(
        db,
        application,
        "retry" if to is State.queued else to.value,
        now,
        needs=needs,
        code=result.error,
        dry_run=application.dry_run,
        **retry,
    )
    if result.state is State.needs_person or (result.state is State.ready and result.review_reason):
        # Full auto (A13a): what needs the person, a sign in wall included, is a review item.
        # One click Apply (owner, 2026-11-01): a stop the person clears in the live view keeps
        # the item direct, so it is sent by itself once they are done; a review reason does not.
        full_auto.hand_over(
            db,
            application,
            result.review_reason or result.needs,
            now,
            keep_direct=result.state is State.needs_person and not result.review_reason,
        )
    # The state after the hand over: a score's item handed to the apply agent is `queued` (A49).
    if result.review_reason and application.state is State.ready and application.error_code is None:
        application.error_code = result.review_reason
    keep_reason(db, application)
    filled_any = counts["filled"] + counts["unverified"] > 0
    if application.state in (State.ready, State.needs_person) and filled_any:
        if posting.status in STAGE_FROM:
            jobs_service.set_status(
                db,
                posting,
                JobStatus.staged,
                now,
                via="apply",
                extra={"application_id": str(application.id)},
            )
        else:
            _event(db, application, "posting_status_kept", now, status=posting.status.value)
    return application.state.value


def interrupt(
    db: Session, application_id: uuid.UUID, now: datetime, delays: Sequence[int] | None = None
) -> str:
    """A fill that could not end (cancelled by a stop or its timeout, or `finish` raised):
    `failed` with `interrupted` when the application is still `filling`, so it never stays
    there, or `queued` for its retry while one is left (A10a). Locks the application's row
    alone: the posting's may be the one held."""
    application = db.execute(
        sa.select(Application)
        .where(Application.id == application_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if application is None or application.state is not State.filling:
        return "superseded"
    waits = failures.retry_delays() if delays is None else delays
    to, retry = failures.after_failure(application, INTERRUPTED, now, waits)
    if to is State.failed or application.mode is Mode.direct:
        # One click Apply (A19): one Apply click gives at most one run, never a retry.
        return _end(db, application, State.failed, INTERRUPTED, now).value
    states.move(application, to, now)
    application.needs, application.error_code = failures.RETRY, INTERRUPTED
    _event(db, application, "retry", now, needs=failures.RETRY, code=INTERRUPTED, **retry)
    return to.value


def reset_interrupted(db: Session, now: datetime, delays: Sequence[int] | None = None) -> int:
    """At the worker's start no fill runs: every application left `filling` by a dead process
    ends `failed` with `interrupted`, or is queued for its retry. Apply myself's sessions use
    `manual.reset_interrupted`. Answers a count."""
    ids = (
        db.execute(
            sa.select(Application.id).where(
                Application.state == State.filling, Application.mode != Mode.manual
            )
        )
        .scalars()
        .all()
    )
    return sum(interrupt(db, application_id, now, delays) != "superseded" for application_id in ids)


def _in_db[T](sessions: sessionmaker[Session], step: Callable[[Session], T]) -> T:
    with sessions() as db:
        try:
            out = step(db)
            db.commit()
        except BaseException:
            db.rollback()
            raise
        return out


# --- the browser steps --------------------------------------------------------------------------


def _hosts(adapter: ats_base.Adapter | None, form_url: str) -> list[str]:
    hosts = list(adapter.hosts) if adapter is not None else []
    target = adapter.form_url(form_url) if adapter is not None else None
    host = urlsplit(target or form_url).hostname
    if host:
        hosts.append(host.lower())
    return list(dict.fromkeys(hosts))


def _needs(report: ats_base.Report) -> str | None:
    if report.needs_person:
        return report.needs_person
    for outcome in report.outcomes:
        if outcome.field.required and outcome.filled.status not in FILLED:
            return "required_left"
    return None


def _stopped(code: str, step: str = "") -> tuple[State, str | None, str | None]:
    """The state a stopped fill ends in: (state, needs, error). A step for the person (A4's
    `needs_person`, the step in `Report.needs_person`: captcha, signin, email_code) and a page
    the adapter cannot read as discovered need the person; a click the tool layer refused
    (`submit`, `danger`) and a tool's failure end `failed`."""
    if code == "posting_closed":
        return State.posting_closed, None, code
    if code == "needs_person":
        return (
            State.needs_person,
            step or code,
            "linkedin_paused" if step == "linkedin_paused" else None,
        )
    if code == "linkedin_paused":
        return State.needs_person, code, code
    if code in ("form_changed", "no_adapter", "snapshot_cut", *ats_base.PENDING_STEPS):
        return State.needs_person, code, None
    return State.failed, None, code or "failed"


async def _answer_left(
    services: Services,
    plan: Plan,
    adapter: ats_base.Adapter,
    tools: RunTools,
    report: ats_base.Report,
) -> dict[str, Any]:
    """The answer agent for what is left; accepted values typed in place. Returns its cost. A
    cover letter box the resolver left gets the letter's own text first, by code."""
    for index, answer in agent.letter_boxes(report.outcomes, plan.letter_text):
        if await _type(adapter, tools, report, index, answer):
            return {"agent": "not_run"}
    questions = agent.eligible(report.outcomes)
    if not questions:
        return {"agent": "none_needed"}
    if services.answer_agent is None:
        return {"agent": "skipped", "questions": len(questions)}
    request = agent.Request(
        user_id=str(plan.user_id),
        questions=tuple(questions),
        profile=agent.profile_for(plan.sections),
        posting_title=plan.posting_title,
        posting_company=plan.posting_company,
        posting_text=plan.posting_text,
        letter_text=plan.letter_text,
        flow=agent.application_flow(plan.application_id, plan.mode),
    )
    try:
        reply = await services.answer_agent(request)
    except Exception as exc:  # the model failing leaves its questions
        logger.warning("apply.agent_failed", extra={"error": type(exc).__name__})
        return {"agent": "failed", "questions": len(questions)}
    if reply.stopped in agent.NOT_RUN and not reply.proposals:
        # No credential, or the person's runs are all busy: as a run without the agent.
        return {"agent": "skipped", "questions": len(questions), "reason": reply.stopped}
    verdicts = agent.judge(
        questions,
        reply,
        agent.sources_of(plan.sections, plan.posting_title, plan.posting_company, plan.letter_text),
    )
    cost = {
        "agent": "stopped" if reply.stopped else "ran",
        **({"stopped": reply.stopped} if reply.stopped else {}),
        "questions": len(questions),
        "input_tokens": reply.input_tokens,
        "output_tokens": reply.output_tokens,
        "verdicts": {},
    }
    for verdict in verdicts:
        cost["verdicts"][verdict.code] = cost["verdicts"].get(verdict.code, 0) + 1
        if verdict.answer is None:
            continue
        index = next(i for i, o in enumerate(report.outcomes) if o.field.key == verdict.key)
        if await _type(adapter, tools, report, index, verdict.answer):
            break
    return cost


async def _type(
    adapter: ats_base.Adapter,
    tools: RunTools,
    report: ats_base.Report,
    index: int,
    answer: Answer,
) -> bool:
    """One value typed in place of a left field; True when the fill must stop there."""
    item = report.outcomes[index].field
    filled = await adapter.fill(tools, item, answer)
    report.outcomes[index] = ats_base.Outcome(item, answer, filled)
    if step := ats_base.step_of(filled):
        report.stopped, report.needs_person = "needs_person", step
        return True
    if filled.status == "failed" and filled.code in ats_base.STOPPING:
        report.stopped = filled.code
        return True
    return False


def _fallback_progress(session: "_FallbackSession") -> forms.FormReport:
    """The last established progress, without another read or a submit designation.

    A cancelled read cannot erase the earlier report. A completed preparation read replaces
    this page's evidence, retaining answers only for fields with the same key and structure.
    Closed wizard pages remain their original record.
    """
    outcomes = {outcome.field.key: outcome for outcome in session.closed}
    outcomes.update(
        (key, outcome)
        for key, outcome in session.outcomes.items()
        if generic._step_of(outcome.field) == session.adapter.step
    )
    outcomes.update(
        (item.key, session._outcome(item))
        for item in session.visible.values()
        if generic._step_of(item) == session.adapter.step
    )
    report = forms.FormReport(
        outcomes=list(outcomes.values()),
        skipped=list(dict.fromkeys(session.skipped)),
        steps=list(session.steps),
        stopped="form_changed",
        refused=dict(session.refused),
        addressed=session.addressed,
    )
    report.shapes = dict(getattr(session.adapter, "shapes", {}))
    return report


@dataclass
class _FallbackSession(forms.FormSession):
    """Retain current field evidence while the original attempt allowance is live."""

    visible: dict[str, ats_base.Field] = field(default_factory=dict)

    def remember(self, found: ats_base.Discovery) -> None:
        known, self.outcomes = self.outcomes, {}
        self.visible = {item.key: item for item in found.fields}
        for item in found.fields:
            outcome = known.get(item.key)
            old = outcome.field if outcome is not None else None
            if old is not None and (item.label, item.kind, item.options, item.required) == (
                old.label,
                old.kind,
                old.options,
                old.required,
            ):
                self.outcomes[item.key] = ats_base.Outcome(item, outcome.answer, outcome.filled)
        self.skipped += found.skipped

    def expired(self) -> bool:
        return self.deadline is not None and self.clock() >= self.deadline

    async def _read(self):
        if self.expired():
            self.stopped = "form_changed"
            return None, "The fill allowance has ended. Stop now."
        shapes = dict(getattr(self.adapter, "shapes", {}))
        found, problem = await super()._read()
        if found is not None:
            self.remember(found)
        else:
            self.adapter.shapes = shapes
        if self.expired():
            self.stopped = "form_changed"
            return None, "The fill allowance has ended. Stop now."
        return found, problem

    async def finish(self):
        if self.expired():
            return _fallback_progress(self)
        report = await super().finish()
        if self.expired():
            report.stopped = "form_changed"
            report.designated = report.designated_ref = ""
        return report


async def _drive_generic(
    services: Services,
    plan: Plan,
    adapter: generic.Generic,
    tools: RunTools,
    *,
    strategy: dict[str, Any] | None = None,
    previous_cost: dict[str, Any] | None = None,
    previous_report: ats_base.Report | None = None,
) -> Result:
    """An unknown form: the form agent in Review first and one click Apply, the apply agent in
    Full auto (A32, `_unknown`). Known fallback keeps its remaining allowance, original lease and
    gate checks; an unverified frame is handed to Review."""
    if strategy is None and (
        plan.mode not in (Mode.review, Mode.direct) or services.form_agent is None
    ):
        return await _unknown(plan, tools)
    adapter.person_answers = plan.person_answers
    factory = _FallbackSession if strategy is not None else forms.FormSession
    session = factory(adapter, tools, plan.context, str(plan.user_id))
    session.flow = agent.application_flow(plan.application_id, plan.mode)
    session.clock = lambda: services.clock().timestamp()
    session.deadline = plan.form_deadline
    review_reason = "frame_origin_unverified" if strategy and "frame" in strategy else None
    if strategy is not None:
        before = previous_cost or {}
        used = int(before.get("input_tokens", 0)) + int(before.get("output_tokens", 0))
        session.token_budget = max(0, agent.TOKEN_BUDGET - used)
        if before.get("stopped") == "token_budget":
            session.token_budget = 0
        adapter.person_shapes = plan.person_shapes
        if previous_report is not None:
            adapter.shapes = {
                **getattr(previous_report, "shapes", {}),
                **getattr(adapter, "shapes", {}),
            }
            session.steps = list(getattr(previous_report, "steps", ()))
            session.closed = [
                outcome
                for outcome in previous_report.outcomes
                if generic._step_of(outcome.field) < adapter.step
            ]
            session.outcomes = {
                outcome.field.key: outcome
                for outcome in previous_report.outcomes
                if generic._step_of(outcome.field) == adapter.step
            }
            session.skipped = list(previous_report.skipped)

        def stopped(state=State.needs_person, needs="form_changed", error=None):
            return Result(
                state,
                needs=needs,
                error=error,
                report=_fallback_progress(session),
                cost=before,
                strategy=strategy,
                review_reason=review_reason,
            )

        if services.form_agent is None:
            return stopped(needs="no_adapter")
        remaining = max(0.0, (session.deadline or session.clock()) - session.clock())
        if not session.token_budget or not remaining:
            return stopped()
        try:
            async with asyncio.timeout(remaining):
                if previous_report is not None:
                    # Keep known progress only where the current page has the exact same field.
                    # Refill it by code, so a model may skip an already filled field safely.
                    shapes = dict(getattr(adapter, "shapes", {}))
                    found, code = await adapter.read(tools)
                    if found is None or code or found.pending:
                        adapter.shapes = shapes
                        state, needs, error = _stopped(
                            code or "needs_person", found.pending if found else ""
                        )
                        return stopped(state, needs, error)
                    current = {item.key: item for item in found.fields}
                    session.remember(found)
                    for outcome in previous_report.outcomes:
                        if session.clock() >= session.deadline:
                            return stopped()
                        item = current.get(outcome.field.key)
                        old = outcome.field
                        if (
                            item is not None
                            and isinstance(outcome.answer, Answer)
                            and outcome.filled.status in FILLED
                            and (item.label, item.kind, item.options, item.required)
                            == (old.label, old.kind, old.options, old.required)
                        ):
                            filled = await adapter.fill(tools, item, outcome.answer)
                            if filled.status not in FILLED:
                                state, needs, error = _stopped(filled.code)
                                session.outcomes[item.key] = ats_base.Outcome(
                                    item, outcome.answer, filled
                                )
                                return stopped(state, needs, error)
                            session.outcomes[item.key] = ats_base.Outcome(
                                item, outcome.answer, filled
                            )
                if session.clock() >= session.deadline:
                    return stopped()
                report, cost = await forms.fill(services.form_agent, session)
        except TimeoutError:
            return stopped()
        cost["input_tokens"] = int(before.get("input_tokens", 0)) + cost.get("input_tokens", 0)
        cost["output_tokens"] = int(before.get("output_tokens", 0)) + cost.get("output_tokens", 0)
        cost["fallback"] = strategy["vendor"]
        report.shapes = adapter.shapes
        if session.expired():
            return Result(
                State.needs_person,
                needs="form_changed",
                report=report,
                cost=cost,
                strategy=strategy,
                review_reason=review_reason,
            )
    else:
        report, cost = await forms.fill(services.form_agent, session)
    shot = await shots.take(tools)
    if report.stopped:
        state, needs, error = _stopped(report.stopped, report.needs_person)
        return Result(
            state,
            needs=needs,
            error=error,
            report=report,
            shot=shot,
            cost=cost,
            strategy=strategy,
            review_reason=review_reason,
        )
    needs = _needs(report)
    if not report.designated:
        needs = "submit_not_designated"
    elif (lit := await generic.highlighted(tools, report.designated_ref, shot)) is None:
        needs = "submit_not_highlighted"
    else:
        shot = lit
    state = State.needs_person if needs else State.ready
    return Result(
        state,
        needs=needs,
        report=report,
        shot=shot,
        cost=cost,
        strategy=strategy,
        review_reason=review_reason,
    )


async def _unknown(plan: Plan, tools: RunTools) -> Result:
    """A page no adapter fills. Full auto hands it to the apply agent, whose run finds the form
    from a posting page as One click Apply's does, on Review first's lease: the gate clicks after
    Full auto's decision (A32, owner 2026-11-30). A rehearsal and the other modes need
    the person."""
    if plan.mode is Mode.full_auto and not plan.dry_run:
        return Result(State.queued, to_assistant=True)
    return Result(State.needs_person, needs="no_adapter", shot=await shots.take(tools))


async def _known_fallback(
    services: Services,
    plan: Plan,
    adapter: ats_base.Adapter,
    tools: RunTools,
    report: ats_base.Report | None = None,
    cost: dict[str, Any] | None = None,
) -> Result:
    """One attempt only, on the already open page. A changed submit readback never calls this."""
    stopped = Result(
        State.needs_person,
        needs="form_changed",
        report=report or ats_base.Report(),
        cost=cost or {},
    )
    if plan.fallback_used:
        return stopped
    plan.fallback_used = True
    shot = await tools.snapshot()
    if _card_asked(shot):
        return await _payment_asked(tools)
    if not shot.get("ok"):
        return stopped
    if pending := adapter.pending_step(str(shot.get("snapshot") or "")):
        return Result(State.needs_person, needs=pending, shot=await shots.take(tools))
    target = fallback.target(adapter, plan.form_url, str(shot.get("url") or ""))
    if target is None:
        return stopped
    frame = None
    root = ats_base.parse_snapshot(str(shot.get("snapshot") or ""))
    scope = ats_base.form_frame(root, generic.SUBMIT_NAMES | generic.NEXT_NAMES)
    frames = [node for node in root.walk() if node.role == "iframe"]
    if adapter.framed and scope is None:
        candidates = [
            node
            for node in frames
            if ats_base.discover_fields(node, generic.SUBMIT_NAMES | generic.NEXT_NAMES).fields
        ]
        scope = candidates[0] if len(candidates) == 1 else None
    if adapter.framed or scope is not None:
        if scope is None or scope not in frames or frames.index(scope) >= 100:
            return stopped
        frame = frames.index(scope)
    prepared = fallback.Generic(services.stub_base, known=adapter, frame=frame)
    prepared.step = len(getattr(report, "steps", ()))
    if prepared.step:
        # The replay starts at the original form and follows the recorded earlier Nexts.
        target = adapter.form_url(fallback.canonical_url(plan.form_url) or "") or target
        prepared.shapes = {
            key: value
            for key, value in getattr(adapter, "seen_shapes", {}).items()
            if int(key) < prepared.step
        }
    strategy = {"version": 1, "vendor": adapter.name, "form_url": plan.form_url, "target": target}
    if frame is not None:
        strategy["frame"] = frame
    return await _drive_generic(
        services,
        plan,
        prepared,
        tools,
        strategy=strategy,
        previous_cost=cost,
        previous_report=report,
    )


async def _drive(
    services: Services, plan: Plan, tools: RunTools, adapter: ats_base.Adapter | None = None
) -> Result:
    if plan.form_deadline is None:
        plan.form_deadline = services.clock().timestamp() + forms.APPLY_FORM.wall_time_s
    for name, data in plan.pdfs.items():
        put = await tools.put_file(name, data)
        if not put.get("ok"):
            return Result(State.failed, error=str(put.get("error") or "put_file_failed"))
    adapter = adapter or adapter_for(plan.form_url, stub_base=services.stub_base)
    if adapter is None:
        opened = await tools.navigate(plan.form_url)
        if not opened.get("ok"):
            return Result(State.failed, error=str(opened.get("error") or "failed"))
        shot = await tools.snapshot()
        if _card_asked(shot):
            return await _payment_asked(tools)
        if signin.walled(shot):  # a wall the hand off did not get past: never read as a form
            return Result(State.needs_person, needs="signin", shot=await shots.take(tools))
        adapter = adapter_for(
            plan.form_url, str(shot.get("snapshot") or ""), stub_base=services.stub_base
        )
        if adapter is None:
            return await _unknown(plan, tools)
        if isinstance(adapter, generic.Generic):
            return await _drive_generic(services, plan, adapter, tools)
    else:
        code = await adapter.open(tools, plan.form_url)
        if code == "company_site" and isinstance(adapter, generic.Deterministic):
            return Result(State.queued, company_url=getattr(adapter, "company_url", None))
        if code == "form_changed":
            return await _known_fallback(services, plan, adapter, tools)
        if code:
            state, needs, error = _stopped(code)
            return Result(state, needs=needs, error=error, shot=await shots.take(tools))
    return await _fill_on_page(services, plan, adapter, tools)


async def _fill_on_page(
    services: Services, plan: Plan, adapter: ats_base.Adapter, tools: RunTools
) -> Result:
    """The adapter's fill of the page shown, then the answer agent for what is left. A page
    that asks for a card ends here, before anything is typed."""
    if _card_asked(await tools.snapshot()):
        return await _payment_asked(tools)
    adapter.person_answers = plan.person_answers
    if isinstance(adapter, generic.Deterministic):
        if plan.person_target and getattr(adapter, "target", "") != plan.person_target:
            return Result(State.needs_person, needs="form_changed", shot=await shots.take(tools))
        adapter.person_shapes = plan.person_shapes
        if getattr(adapter, "_waiting_report", None) is None:
            adapter.seen_shapes = {}
    report = await adapter.fill_form(tools, plan.context)
    if isinstance(adapter, generic.Deterministic):
        report.shapes = adapter.seen_shapes
    cost: dict[str, Any] = {"agent": "not_run"}
    if not report.stopped and not isinstance(adapter, generic.Deterministic):
        cost = await _answer_left(services, plan, adapter, tools, report)
    if report.stopped == "form_changed":
        return await _known_fallback(services, plan, adapter, tools, report, cost)
    if report.stopped:
        state, needs, error = _stopped(report.stopped, report.needs_person)
    else:
        needs = _needs(report)
        state, error = (State.needs_person if needs else State.ready), None
    shot = await shots.take(tools)
    if isinstance(adapter, generic.Deterministic) and getattr(report, "designated_ref", ""):
        lit = await generic.highlighted(tools, report.designated_ref, shot)
        if lit is None:
            state, needs = State.needs_person, "submit_not_highlighted"
        else:
            shot = lit
    return Result(state, needs=needs, error=error, report=report, shot=shot, cost=cost)


def _card_asked(shot: dict[str, Any]) -> bool:
    return bool(shot.get("ok")) and failures.payment_page(str(shot.get("snapshot") or ""))


async def _payment_asked(tools: RunTools) -> Result:
    return Result(State.needs_person, needs=failures.PAYMENT, shot=await shots.take(tools))


async def _checked(result: Result, tools: _Watched) -> Result:
    """What the page says beside the adapter's reading (A10a). A step the person takes on the
    page (captcha, sign in, e-mail code, a card asked) is kept whatever the page's status; else
    a 404 page is a closed posting and a 5xx page a passing fault (retried). A card field or
    frame on the page after the fill asks for payment, whatever state the fill reached."""
    if result.needs in _ON_PAGE:
        return result
    if tools.status == 410 or (result.state is not State.ready and tools.status == 404):
        return replace(result, state=State.posting_closed, needs=None, error="posting_closed")
    if result.state is not State.ready and tools.status is not None and tools.status >= 500:
        return replace(result, state=State.failed, needs=None, error=failures.HTTP_5XX)
    if tools.status == 429:
        return replace(result, state=State.failed, needs=None, error=failures.HTTP_429)
    if tools.status == 403:
        return replace(result, state=State.needs_person, needs="forbidden", error=None)
    if result.state is State.posting_closed or result.error in failures.RETRYABLE:
        return result
    try:
        shot = await tools.snapshot()
    except BrowserError:
        return result
    if _card_asked(shot):
        return replace(result, state=State.needs_person, needs=failures.PAYMENT, error=None)
    return result


async def _guarded(work: Awaitable[Result], tools: _Watched) -> Result:
    """The fill then `_checked`; nothing either raises escapes, so nothing leaves it `filling`."""
    try:
        return await _checked(await work, tools)
    except BrowserError as exc:  # the lease ended under the fill, browserd went away
        return Result(State.failed, error=exc.code)
    except Exception as exc:  # never leave an application `filling`
        logger.error("apply.fill_crashed", extra={"error": type(exc).__name__})
        return Result(State.failed, error="internal_error")


async def _wait_for_person(
    services: Services,
    plan: Plan,
    adapter: ats_base.Adapter,
    tools: _Watched,
    started: datetime,
    reason: str,
    report: ats_base.Report | None = None,
) -> str:
    """Review first, a step on the page (`failures.WAIT_ON_PAGE`): the lease is kept while the
    person takes the step in the live view, at most `needs_person_wait_s` by the clock. Once the
    step is gone from the page the fill goes on at the same page; when the person acted in the
    app (answered, rejected, cancelled) or the time is up, the run ends and the application keeps
    its state."""
    application_id = plan.application_id
    if isinstance(adapter, generic.Deterministic) and isinstance(
        report, generic.DeterministicReport
    ):
        adapter._waiting_report = report
    wait_s = services.needs_person_wait_s or failures.needs_person_wait_s()
    try:
        waiting = await tools._apply_wait("begin", reason)
    except BrowserError:
        return State.needs_person.value
    deadline = services.clock() + timedelta(seconds=min(wait_s, waiting["wait_left_s"]))
    written = State.needs_person.value

    def db(step: Callable[[Session], Any]) -> Awaitable[Any]:
        return asyncio.to_thread(_in_db, services.sessions, step)

    await db(lambda s: note(s, application_id, "waiting_person", services.clock(), needs=reason))
    while True:
        await services.sleep(failures.WAIT_POLL_S)
        if services.clock() >= deadline:
            await db(lambda s: note(s, application_id, "person_not_back", services.clock()))
            return written
        if not await db(partial(still_needs, application_id=application_id, reason=reason)):
            return "person_acted"
        try:
            waiting = await tools._apply_wait("read")
            if not waiting.get("wait_left_s"):
                return written
            shot = await tools._person_snapshot()
        except BrowserError:
            return written  # the lease ended (its maximum, browserd gone): the item waits
        if not shot.get("ok") or adapter.pending_of(shot) == reason:
            continue
        if reason == "forbidden":

            class Passive:
                async def snapshot(self, current=shot):
                    return current

            # Discovery opens empty comboboxes. Inspect only this passive snapshot until
            # the browser wait and the database transition have both resumed the run.
            found, code = await adapter.read(Passive())
            if found is None or code or found.pending or found.cut or adapter.anchor_problem(found):
                continue
        try:
            await tools._apply_wait("resume")
        except BrowserError:
            return written
        went_on = partial(resume, application_id=application_id, reason=reason)
        if not await db(partial(went_on, now=services.clock())):
            return "person_acted"
        # The person reached this page in the live view, not by `navigate`: its status is unknown.
        tools.status = None
        result = await _guarded(_fill_on_page(services, plan, adapter, tools), tools)
        try:
            written = await db(
                partial(
                    finish,
                    application_id=application_id,
                    result=result,
                    now=services.clock(),
                    started=started,
                    delays=services.delays(),
                )
            )
        except Exception as exc:  # as in `fill`: the posting's row held, the store gone
            logger.error("apply.finish_failed", extra={"error": type(exc).__name__})
            now, delays = services.clock(), services.delays()
            return str(
                await db(partial(interrupt, application_id=application_id, now=now, delays=delays))
            )
        if written != State.needs_person.value or result.needs not in failures.WAIT_ON_PAGE:
            return written
        reason = result.needs
        if isinstance(adapter, generic.Deterministic) and isinstance(
            result.report, generic.DeterministicReport
        ):
            adapter._waiting_report = result.report
        try:
            await tools._apply_wait("begin", reason)
        except BrowserError:
            return written


async def fill(services: Services, application_id: uuid.UUID) -> str:
    """The job: one application's fill, from `queued` to `ready`, `needs_person` or an end.
    Returns a code for the log (no value of the person's)."""
    started = services.clock()
    plan = await asyncio.to_thread(
        _in_db, services.sessions, lambda db: prepare(db, application_id, started)
    )
    if isinstance(plan, str):
        return plan
    user = str(plan.user_id)
    adapter = adapter_for(plan.form_url, stub_base=services.stub_base)
    # Full auto never waits for a person (browser B12a's rule for a `full_auto` lease).
    purpose = FULL_AUTO_PURPOSE if plan.mode is Mode.full_auto else PURPOSE

    async def wait(needs: str, **data: Any) -> None:
        def step(db: Session) -> None:
            found = _locked(db, application_id)
            if found is not None and found[0].state is State.queued:
                _wait(db, found[0], needs, services.clock(), **data)

        await asyncio.to_thread(_in_db, services.sessions, step)

    try:
        acquired = await services.leases.acquire(
            user,
            purpose,
            True,
            hosts=_hosts(adapter, plan.form_url),
            submit_selectors=SUBMIT_SELECTORS,
            application_id=str(application_id),
        )
    except (BrowserError, StoreUnavailableError) as exc:
        code = exc.code if isinstance(exc, BrowserError) else "store_unavailable"
        await wait("browser_unavailable", code=code)
        return "lease_unavailable"
    if acquired.lease is None:
        place = acquired.waiting
        await wait("browser_queue", position=place.position if place else None)
        return "waiting_lease"
    lease_id = acquired.lease.lease_id
    if acquired.token is None:
        if getattr(acquired.lease, "state", None) == "waiting_person":
            await wait("browser_signin")
            return "waiting_person"
        # Ours, from a job that died: nothing can drive it. Let the next tick start a fresh one.
        await services.leases.release(user, lease_id, "apply_restart")
        return "lease_restarted"

    def interrupted(db: Session) -> str:
        return interrupt(db, application_id, services.clock(), services.delays())

    try:
        began = await asyncio.to_thread(
            _in_db,
            services.sessions,
            lambda db: begin(db, application_id, services.clock(), purpose),
        )
        if not began:
            return "not_queued"
        lease_tools: RunTools = services.tools_for(user, lease_id, acquired.token)
        if services.before_tool is not None:
            lease_tools = _Turned(lease_tools, services.before_tool)  # type: ignore[assignment]
        from app.apply.linkedin import watched

        tools = _Watched(
            watched(services, plan, signin.Tools(lease_tools, plan.form_url, adapter=adapter))
        )
        result = await _guarded(_drive(services, plan, tools, adapter), tools)
        if result.company_url:
            await services.leases.release(user, lease_id, "company_site")
        try:
            written = await asyncio.to_thread(
                _in_db,
                services.sessions,
                lambda db: finish(
                    db, application_id, result, services.clock(), started, services.delays()
                ),
            )
        except Exception as exc:  # the posting's row held past the lock timeout, the store gone
            logger.error("apply.finish_failed", extra={"error": type(exc).__name__})
            written = await asyncio.to_thread(_in_db, services.sessions, interrupted)
        if (
            written == State.needs_person.value
            and plan.mode in (Mode.review, Mode.direct)
            and result.needs in failures.WAIT_ON_PAGE
            and adapter is not None
            and (
                not isinstance(adapter, generic.Generic)
                or isinstance(adapter, generic.Deterministic)
            )
        ):
            written = await _wait_for_person(
                services, plan, adapter, tools, started, str(result.needs), result.report
            )
    except asyncio.CancelledError:
        # docker stop, or the job's timeout: the application never stays `filling`.
        if await asyncio.shield(signin.waiting(services.leases, user, lease_id)):
            await asyncio.shield(
                asyncio.to_thread(
                    _in_db,
                    services.sessions,
                    lambda db: finish(
                        db,
                        application_id,
                        Result(State.needs_person, needs="signin"),
                        services.clock(),
                        started,
                        services.delays(),
                    ),
                )
            )
        else:
            await asyncio.shield(asyncio.to_thread(_in_db, services.sessions, interrupted))
        raise
    finally:
        try:
            if await signin.waiting(services.leases, user, lease_id):
                from app.browser.later_handoff import bind_wait

                await bind_wait(services.leases, user, "application", application_id, lease_id)
            else:
                await services.leases.release(user, lease_id, "apply_fill_done")
        except (BrowserError, StoreUnavailableError):
            logger.warning("apply.release_failed", extra={"application_id": str(application_id)})
    logger.info("apply.filled", extra={"application_id": str(application_id), "state": written})
    return written


# --- the tick ----------------------------------------------------------------------------------


# What a queued application whose documents are ready waits for, written by the tick for those it
# does not ask a fill for: its turn of the person's browser, or the person's own sessions there.
BROWSER_LINE = "browser_line"
BROWSER_YOURS = "browser_yours"
LINE_NEEDS = (BROWSER_LINE, BROWSER_YOURS)

DocumentsStep = DocumentsGo | DocumentsWait | DocumentsEnd


def waiting_for_fill(
    now: datetime | None, delays: Sequence[int] | None = None
) -> sa.ColumnElement[bool]:
    """An application the tick reads: `queued`, not Apply myself, a retry (A10a) once its time
    came by `now` (None: the database's clock), its person's credential not waiting for the
    reset of a usage limit (agents A15: no lease is taken for a run that cannot start)."""
    from app.agents import limits

    return sa.and_(
        Application.state == State.queued,
        Application.mode != Mode.manual,
        ~failures.retry_waiting(now, failures.retry_delays() if delays is None else delays),
        ~limits.held(Application.user_id, now),
    )


def in_line(now: datetime | None) -> sa.ColumnElement[bool]:
    """The person's line for the browser as the tick last wrote it: waiting for a fill, `needs`
    not a documents wait. `turns` ranks the same line read fresh (the documents step goes on),
    and `refresh` gives a documents wait to those whose documents are coming and takes it off
    those whose documents are ready. One whose documents will not come keeps what it said until
    its fill, asked at once, ends it."""
    return sa.and_(
        waiting_for_fill(now), ~sa.func.coalesce(Application.needs, "").like("documents:%")
    )


@dataclass(frozen=True)
class InLine:
    """One application the tick read: its stored `needs`, the data of its last `waiting` event,
    and `step`, what `documents_step` answered (None when its documents could not be read)."""

    application_id: uuid.UUID
    user_id: uuid.UUID
    ats: str
    needs: str | None
    last_wait: dict[str, Any] | None
    step: DocumentsStep | None


@dataclass(frozen=True)
class Turns:
    """The fills the tick asks for (`due`), every application it read, oldest click first, and
    each person's slots (BROWSER_SLOTS, or fewer when an admin set it)."""

    due: list[uuid.UUID]
    line: list[InLine]
    slots: dict[uuid.UUID, int]


def _step_alone(db: Session, application: Application, now: datetime) -> DocumentsStep | None:
    """`documents_step`, in a savepoint so that one application whose documents cannot be read
    fails alone: None, and its own fill meets the failure."""
    try:
        with db.begin_nested():
            return documents_step(db, application, now)
    except Exception as exc:
        logger.warning(
            "apply.documents_step_failed",
            extra={"application_id": str(application.id), "error": type(exc).__name__},
        )
        return None


def _last_waits(
    db: Session, applications: Sequence[Application]
) -> dict[uuid.UUID, dict[str, Any]]:
    """The data of each application's last `waiting` event, as `_wait` compares it."""
    if not applications:
        return {}
    last = (
        sa.select(sa.func.max(ApplicationEvent.id))
        .where(
            ApplicationEvent.kind == "waiting",
            sa.tuple_(ApplicationEvent.application_id, ApplicationEvent.user_id).in_(
                {(a.id, a.user_id) for a in applications}
            ),
        )
        .group_by(ApplicationEvent.application_id)
    )
    rows = db.execute(
        sa.select(ApplicationEvent.application_id, ApplicationEvent.data).where(
            ApplicationEvent.id.in_(last)
        )
    ).all()
    return {application_id: data for application_id, data in rows}


def turns(
    db: Session,
    now: datetime | None = None,
    delays: Sequence[int] | None = None,
    slots: int = 1,
) -> Turns:
    """Every application waiting for a fill (`waiting_for_fill`), with step 2's decision on its
    documents read fresh (`documents_step`), and the fills to ask for. A person's free slots
    (BROWSER_SLOTS, two browsers at once, or the person's own browsers at once when an admin set
    fewer, 2026-11-07, less their fills that run, `filling`) go to their oldest applications whose
    documents are ready, oldest click first. One whose documents are waited for takes no turn:
    the tick writes its wait (`refresh`) and asks its fill at the first tick after they are ready.
    One whose documents will not come, or cannot be read, is asked at once and takes no slot: its
    fill ends it (or meets the failure) at step 1 or 2, before any lease. Each person's next in
    one tick, so one person's backlog never keeps another's out; oldest person's turn first,
    DUE_LIMIT after the ranking."""
    filling = (
        sa.select(Application.user_id, sa.func.count().label("fills"))
        .where(Application.state == State.filling)
        .group_by(Application.user_id)
        .subquery()
    )
    rows = db.execute(
        sa.select(
            Application,
            sa.func.coalesce(filling.c.fills, 0),
            sa.func.least(sa.func.coalesce(User.browsers_at_once, slots), slots),
        )
        .outerjoin(filling, filling.c.user_id == Application.user_id)
        .join(User, User.id == Application.user_id)
        .where(waiting_for_fill(now, delays))
        .order_by(Application.created_at, Application.id)
    ).all()
    at = now if now is not None else db.scalar(sa.select(sa.func.now()))
    last = _last_waits(db, [application for application, _, _ in rows])
    line: list[InLine] = []
    free: dict[uuid.UUID, int] = {}
    person_slots: dict[uuid.UUID, int] = {}
    due_ids: list[uuid.UUID] = []
    for application, fills, its_slots in rows:
        step = _step_alone(db, application, at)
        line.append(
            InLine(
                application.id,
                application.user_id,
                application.ats,
                application.needs,
                last.get(application.id),
                step,
            )
        )
        person_slots[application.user_id] = int(its_slots)
        left = free.setdefault(application.user_id, int(its_slots) - int(fills))
        if step is None or isinstance(step, DocumentsEnd):
            due_ids.append(application.id)
        elif isinstance(step, DocumentsGo) and left > 0:
            due_ids.append(application.id)
            free[application.user_id] = left - 1
    return Turns(due=due_ids[:DUE_LIMIT], line=line, slots=person_slots)


def due(
    db: Session,
    now: datetime | None = None,
    delays: Sequence[int] | None = None,
    slots: int = 1,
) -> list[uuid.UUID]:
    """The applications a fill should be asked for (`turns`)."""
    return turns(db, now, delays, slots).due


def _own_sessions(db: Session, user_ids: set[uuid.UUID]) -> dict[uuid.UUID, int]:
    """How many sessions of their own wait for each person among `user_ids` in their browser: the
    apply agent's asks (A25) and open Apply myself sessions (A9)."""
    if not user_ids:
        return {}
    from app.apply import applier, manual

    rows = db.execute(
        sa.select(Application.user_id, sa.func.count())
        .where(
            Application.user_id.in_(user_ids),
            sa.or_(
                sa.and_(
                    Application.needs == applier.WAITS,
                    Application.state.in_((State.needs_person, State.submitting)),
                ),
                sa.and_(
                    Application.mode == Mode.manual,
                    Application.state == State.filling,
                    sa.func.coalesce(Application.needs, "") != manual.ENDED,
                ),
            ),
        )
        .group_by(Application.user_id)
    ).all()
    return {user_id: int(count) for user_id, count in rows}


def _line(own: int, slots: int) -> str:
    """What a ready application waits for: the person's browser while their own sessions that
    wait for them take every one of their slots, else its turn."""
    return BROWSER_YOURS if own > 0 and own >= slots else BROWSER_LINE


def _tick_wait(
    needs: str | None,
    last_wait: dict[str, Any] | None,
    step: DocumentsStep | None,
    asked: bool,
    line: str | None,
) -> tuple[bool, DocumentsWait | str | None]:
    """Whether the tick writes one application it read, and what: a documents wait as step 2
    writes it, when `needs` or its `waiting` event would change or a render's bound has not
    begun; once its documents are ready, `line` when it was not asked (None for an e-mail
    application, which takes no browser), and no documents wait left when it was; no line on
    one whose documents will not come. Nothing when its documents could not be read."""
    if isinstance(step, DocumentsWait):
        if step.needs == RENDERING:
            return needs != step.needs or step.began is None, step
        event = {"needs": step.needs, "document": step.kind}
        return needs != step.needs or last_wait != event, step
    if isinstance(step, DocumentsEnd):
        return needs in LINE_NEEDS, None
    if isinstance(step, DocumentsGo):
        if asked:
            return (needs or "").startswith("documents:"), None
        return needs != line, line
    return False, None


def _refresh_one(db: Session, seen: InLine, asked: bool, line: str | None, now: datetime) -> bool:
    """Under the fill's locks, the wait of one application the tick read, decided again on its
    documents read there. Nothing when it moved since the tick read it (a fill, a Cancel, a retry
    wrote it: theirs is the true one) or when its wait is the same."""
    found = _locked(db, seen.application_id)
    if found is None:
        return False
    application = found[0]
    if (
        application.state is not State.queued
        or application.mode is Mode.manual
        or application.needs != seen.needs
    ):
        return False
    write, wanted = _tick_wait(
        application.needs, seen.last_wait, documents_step(db, application, now), asked, line
    )
    if not write:
        return False
    if isinstance(wanted, DocumentsWait):
        _documents_wait(db, application, wanted, now)
    elif wanted is None:
        application.needs = None
        application.updated_at = now
    else:
        _wait(db, application, wanted, now)
    return True


def refresh(sessions: sessionmaker[Session], now: datetime, turns_read: Turns) -> int:
    """What each application the tick read waits for, kept true at every tick (SPEC-apply, step
    1): its documents (`documents:<reason>`, the render's bound begun as step 2 begins it), else,
    when it was not asked, its turn of the browser (`browser_line`), or the person's own sessions
    that hold every slot of theirs (`browser_yours`). The fill writes what the ones asked wait for;
    the tick only takes a documents wait off them, and a line off one whose documents will not
    come. Each in its own transaction, so a lock held past its timeout skips that one until the
    next tick. Returns how many it wrote."""
    asked = set(turns_read.due)
    with sessions() as db:
        own = _own_sessions(db, {seen.user_id for seen in turns_read.line})
    written = 0
    for seen in turns_read.line:
        line = (
            None
            if seen.ats == "email"
            else _line(own.get(seen.user_id, 0), turns_read.slots[seen.user_id])
        )
        one_asked = seen.application_id in asked
        if not _tick_wait(seen.needs, seen.last_wait, seen.step, one_asked, line)[0]:
            continue
        with sessions() as db:
            try:
                written += _refresh_one(db, seen, one_asked, line, now)
                db.commit()
            except Exception as exc:  # the posting's row held past the lock timeout
                db.rollback()
                logger.warning(
                    "apply.wait_not_written",
                    extra={"application_id": str(seen.application_id), "error": type(exc).__name__},
                )
    return written
