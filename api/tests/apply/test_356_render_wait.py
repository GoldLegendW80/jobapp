"""Issue #356 (from the review of PR #346) and documents D33: the apply run waits for a CV or a
letter whose first version is still rendering, and that wait has a bound (`run.RENDER_WAIT_S`).
A document that has a rendered version sends its latest one: a newer version still rendering is
not waited for, and a version an older release approved gives no precedence (owner, 2026-11-29:
no approval of a version).

On a real Postgres with person A's posting (tests/apply/conftest.py): its CV and letter have a
rendered version 1. A test writes version 2 without its PDF, or a CV and a letter of another
posting whose first version has none, marks a version approved the way an older release did
(`approved_at` set by hand, nothing writes it now), and moves the document's render state by
hand the way the render job does: `queued`, `rendering`, then `idle` with the PDF stored, or
`idle` with an error code. Each ask is `run.prepare` in its own transaction at a time the test
gives, as the tick's `apply_fill` runs it. No renderer, no browser, no model.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app.apply import gate, run, service
from app.apply.models import Application, Mode, State
from app.documents import freeze as documents
from app.documents import render_job, store
from app.documents.models import (
    Author,
    Document,
    DocumentVersion,
    FitResult,
    Kind,
    Origin,
    RenderState,
)
from tests.apply import a1_support
from tests.apply.a5_support import FakeAgent, FakeLeases, run_ashby
from tests.apply.conftest import AT, Person
from tests.apply.test_a5_run import application, events, fill, services, started, why_answer
from tests.documents.conftest import load

PDF_2 = b"%PDF-1.7\n" + bytes(reversed(range(256))) + b"\n%%EOF\n"
RENDERING = {"needs": "documents:rendering", "attempt": 0}
SECOND = timedelta(seconds=1)
CONTENT = {Kind.cv: "written/cv_typical.json", Kind.letter: "written/letter_typical.json"}


def ask(
    factory: sessionmaker[Session],
    application_id: uuid.UUID,
    now: datetime,
    *,
    manual: bool = False,
) -> object:
    """One ask of the tick: steps 1 and 2 of the fill in their own transaction."""
    with factory() as session:
        out = run.prepare(session, application_id, now, manual=manual)
        session.commit()
    return out


def document_of(db: Session, person: Person, kind: Kind) -> Document:
    (found,) = [
        d for d in store.posting_documents(db, person.user_id, person.posting_id) if d.kind is kind
    ]
    return found


def set_render(
    db: Session, document_id: uuid.UUID, state: RenderState, error: str | None = None
) -> None:
    db.execute(
        sa.update(Document)
        .where(Document.id == document_id)
        .values(render_state=state, render_error=error)
    )
    db.commit()
    db.expire_all()


def approved_before(db: Session, document_id: uuid.UUID, number: int) -> None:
    """The version as an older release left it after the person's Approve."""
    db.execute(
        sa.update(DocumentVersion)
        .where(DocumentVersion.document_id == document_id, DocumentVersion.number == number)
        .values(approved_at=AT)
    )
    db.commit()


def second_version(
    db: Session, person: Person, kind: Kind, state: RenderState = RenderState.rendering
) -> uuid.UUID:
    """Version 2 of the posting's `kind`, without its PDF, the document's render `state`. Its
    document's id."""
    document = document_of(db, person, kind)
    draft = {**document.draft, "headline": "Second headline"}
    store.save_draft(
        db, person.user_id, document.id, draft, document.draft_revision, Author.user, at=AT
    )
    made, _ = store.snapshot(db, person.user_id, document.id, Origin.edited, at=AT)
    assert made.number == 2
    db.commit()
    set_render(db, document.id, state)
    return document.id


def land(db: Session, person: Person, document_id: uuid.UUID, number: int = 2) -> None:
    """The render of version `number` stores its PDF and the document goes back to idle."""
    store.attach_pdf(
        db, person.user_id, document_id, number, PDF_2, fit=FitResult.one_page, fit_step=0, pages=1
    )
    db.commit()
    set_render(db, document_id, RenderState.idle)


def first_version(
    db: Session, person: Person, posting: uuid.UUID, kind: Kind, state: RenderState
) -> uuid.UUID:
    """Version 1 of the posting's `kind`, without its PDF, the render `state`. Its document."""
    document = store.get_or_create(db, person.user_id, posting, kind, at=AT)
    store.save_draft(
        db,
        person.user_id,
        document.id,
        load(CONTENT[kind]),
        document.draft_revision,
        Author.user,
        at=AT,
    )
    store.snapshot(db, person.user_id, document.id, Origin.edited, at=AT)
    db.commit()
    set_render(db, document.id, state)
    return document.id


def bare_application(
    db: Session, person: Person, url: str, state: RenderState, mode: Mode = Mode.review
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """Another posting of the person whose CV has one version, without its PDF, approved the way
    an older release did, and no letter. The application started on it, the CV's document id
    and the posting's id."""
    posting = db.execute(
        sa.text(
            "INSERT INTO jobs (user_id, slug, company, title, url, location, posting_text) "
            "VALUES (:u, :s, 'Example Logistics', 'Robotics Software Engineer', :url, "
            "'Paris, France', 'Example Logistics moves parcels with robots.') RETURNING id"
        ),
        {"u": person.user_id, "s": f"example-logistics-{uuid.uuid4().hex[:8]}", "url": url},
    ).scalar_one()
    document_id = first_version(db, person, posting, Kind.cv, state)
    approved_before(db, document_id, 1)
    started_on = service.start(db, person.user_id, posting, Mode.review, False, now=AT)
    application_id = started_on.application.id
    if mode is not Mode.review:
        db.execute(sa.update(Application).where(Application.id == application_id).values(mode=mode))
        db.commit()
    return application_id, document_id, posting


def waits(db: Session, application_id: uuid.UUID) -> list[tuple[dict[str, object], object]]:
    return [(e.data, e.at) for e in events(db, application_id) if e.kind == "waiting"]


def ended(db: Session, application_id: uuid.UUID) -> Application:
    found = application(db, application_id)
    assert found.state is State.failed
    assert found.error_code == "documents_rendering"
    assert found.document_versions == {}
    (last,) = [e for e in events(db, application_id) if e.kind == "ended"]
    assert last.data == {"code": "documents_rendering"}
    return found


@pytest.fixture
def bound() -> timedelta:
    return timedelta(seconds=run.RENDER_WAIT_S)


@pytest.fixture
def other_url(forms_base_url: str) -> str:
    return forms_base_url + "/ashby/example-logistics/robotics-software-engineer/application"


# --- the documents' side: the latest rendered version, whatever was approved -------------------


@pytest.mark.parametrize("approved", [None, 1, 2])
def test_current_answers_the_latest_rendered_version_whatever_was_approved(
    db: Session, person_a: Person, approved: int | None
) -> None:
    document_id = second_version(db, person_a, Kind.cv, RenderState.queued)
    if approved is not None:
        approved_before(db, document_id, approved)
    now = documents.current(db, person_a.user_id, person_a.posting_id)
    assert now.cv.version is not None
    assert (now.cv.version.number, now.cv.coming) == (1, documents.RENDERING)
    land(db, person_a, document_id)
    after = documents.current(db, person_a.user_id, person_a.posting_id)
    assert after.cv.version is not None
    assert (after.cv.version.number, after.cv.coming) == (2, None)


# --- a newer version still rendering is not waited for -------------------------------------------


@pytest.mark.parametrize("state", list(RenderState))
@pytest.mark.parametrize("approved", [None, 1, 2])
def test_which_version_the_run_takes(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    state: RenderState,
    approved: int | None,
) -> None:
    """The rule as a table: version 1 rendered, version 2 without its PDF, the CV's render state
    and which version an older release approved. Every row sends version 1, the latest one
    rendered, at once."""
    app_id = started(db, person_a)
    document_id = second_version(db, person_a, Kind.cv, state)
    if approved is not None:
        approved_before(db, document_id, approved)
    out = ask(factory, app_id, AT)
    assert isinstance(out, run.Plan)
    assert out.pdfs[run.CV_NAME] == a1_support.PDF
    sent = application(db, app_id).document_versions["cv"]
    assert sent["number"] == 1
    assert "approved" not in sent
    assert waits(db, app_id) == []


@pytest.mark.parametrize("kind", [Kind.cv, Kind.letter])
def test_the_run_sends_the_newer_rendered_version_over_one_approved_before(
    db: Session, factory: sessionmaker[Session], person_a: Person, kind: Kind
) -> None:
    app_id = started(db, person_a)
    document_id = second_version(db, person_a, kind)
    approved_before(db, document_id, 1)
    land(db, person_a, document_id)
    plan = ask(factory, app_id, AT)
    assert isinstance(plan, run.Plan)
    assert plan.pdfs[run.CV_NAME if kind is Kind.cv else run.LETTER_NAME] == PDF_2
    assert application(db, app_id).document_versions[kind.value]["number"] == 2


def test_the_fill_places_the_latest_rendered_version_while_a_newer_one_renders(
    db: Session, factory: sessionmaker[Session], person_a: Person, forms_base_url: str
) -> None:
    app_id = started(db, person_a)
    second_version(db, person_a, Kind.cv)
    leases, form = FakeLeases(), run_ashby()
    svc = services(factory, form, leases, FakeAgent(why_answer), stub_base=forms_base_url)
    assert fill(svc, app_id) == "ready"
    assert form.placed[run.CV_NAME] == a1_support.PDF
    assert application(db, app_id).document_versions["cv"]["number"] == 1


def test_the_gate_refuses_a_fill_once_a_newer_version_is_rendered(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """The fill took version 1. While version 2 renders, version 1 is still what the documents
    send and the gate lets it go; once version 2 is rendered the filled one is stale, whichever
    an older release approved."""
    app_id = started(db, person_a)
    assert isinstance(ask(factory, app_id, AT), run.Plan)
    document_id = second_version(db, person_a, Kind.cv)
    approved_before(db, document_id, 1)
    assert gate.documents_code(db, application(db, app_id)) is None
    land(db, person_a, document_id)
    assert gate.documents_code(db, application(db, app_id)) == "documents_changed"


# --- a render that fails ends the wait ----------------------------------------------------------


@pytest.mark.parametrize("error", render_job.ERRORS)
def test_a_failed_first_render_of_the_only_cv_is_no_documents(
    db: Session, factory: sessionmaker[Session], person_a: Person, other_url: str, error: str
) -> None:
    app_id, document_id, _ = bare_application(db, person_a, other_url, RenderState.rendering)
    assert ask(factory, app_id, AT) == "waiting_documents"
    set_render(db, document_id, RenderState.idle, error)
    assert ask(factory, app_id, AT + timedelta(seconds=30)) == "blocked"
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.blocked, "no_documents")


def test_a_first_render_that_lands_is_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person, other_url: str
) -> None:
    app_id, document_id, _ = bare_application(db, person_a, other_url, RenderState.queued)
    assert ask(factory, app_id, AT) == "waiting_documents"
    assert application(db, app_id).needs == "documents:rendering"
    land(db, person_a, document_id, 1)
    plan = ask(factory, app_id, AT + timedelta(seconds=30))
    assert isinstance(plan, run.Plan)
    assert plan.pdfs[run.CV_NAME] == PDF_2


# --- a render that never ends: the bound ---------------------------------------------------------


def test_the_bound_outlasts_two_render_jobs_at_their_ceiling() -> None:
    assert run.RENDER_WAIT_S >= 2 * render_job.JOB_TIMEOUT_S


@pytest.mark.parametrize("state", [RenderState.queued, RenderState.rendering])
@pytest.mark.parametrize("mode", [Mode.review, Mode.manual])
def test_a_first_render_that_never_ends_fails_the_application_at_the_bound(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    other_url: str,
    state: RenderState,
    mode: Mode,
    bound: timedelta,
) -> None:
    app_id, _, _ = bare_application(db, person_a, other_url, state, mode)
    is_manual = mode is Mode.manual
    assert ask(factory, app_id, AT, manual=is_manual) == "waiting_documents"
    assert ask(factory, app_id, AT + bound - SECOND, manual=is_manual) == "waiting_documents"
    assert application(db, app_id).state is State.queued
    assert waits(db, app_id) == [({**RENDERING, "document": "cv"}, AT)]

    assert ask(factory, app_id, AT + bound, manual=is_manual) == "failed"
    ended(db, app_id)
    # Ended: the tick asks no more, nothing was chosen, nothing was placed.
    assert ask(factory, app_id, AT + bound + SECOND, manual=is_manual) == "not_queued"
    assert app_id not in run.due(db)


def test_needs_changes_do_not_refresh_the_same_render_wait(
    db: Session, factory: sessionmaker[Session], person_a: Person, other_url: str, bound: timedelta
) -> None:
    app_id, _, _ = bare_application(db, person_a, other_url, RenderState.rendering)
    assert ask(factory, app_id, AT) == "waiting_documents"
    db.execute(sa.update(Application).where(Application.id == app_id).values(needs="retry"))
    db.commit()
    assert ask(factory, app_id, AT + SECOND) == "waiting_documents"
    assert ask(factory, app_id, AT + bound) == "failed"
    assert waits(db, app_id) == [({**RENDERING, "document": "cv"}, AT)]
    ended(db, app_id)
    # Ended: the tick asks no more, nothing was chosen, nothing was placed.
    assert ask(factory, app_id, AT + bound + SECOND) == "not_queued"
    assert app_id not in run.due(db)


def test_each_render_waited_for_has_its_own_bound(
    db: Session, factory: sessionmaker[Session], person_a: Person, other_url: str, bound: timedelta
) -> None:
    """The CV's first version renders for 50 minutes, then the letter's: the letter's wait
    counts from its own start, not from the CV's."""
    app_id, cv, posting = bare_application(db, person_a, other_url, RenderState.rendering)
    assert ask(factory, app_id, AT) == "waiting_documents"
    later = AT + timedelta(minutes=50)
    land(db, person_a, cv, 1)
    first_version(db, person_a, posting, Kind.letter, RenderState.rendering)
    assert ask(factory, app_id, later) == "waiting_documents"
    assert ask(factory, app_id, later + bound - SECOND) == "waiting_documents"
    assert waits(db, app_id) == [
        ({**RENDERING, "document": "cv"}, AT),
        ({**RENDERING, "document": "letter"}, later),
    ]
    assert ask(factory, app_id, later + bound) == "failed"
    ended(db, app_id)


def test_a_genuinely_new_attempt_starts_a_new_bound(
    db: Session, factory: sessionmaker[Session], person_a: Person, other_url: str, bound: timedelta
) -> None:
    """Only an attempt actually begun, not a changed status or lease restart, gets a new hour."""
    app_id, _, _ = bare_application(db, person_a, other_url, RenderState.rendering)
    assert ask(factory, app_id, AT) == "waiting_documents"
    db.execute(
        sa.update(Application).where(Application.id == app_id).values(needs="retry", attempt=1)
    )
    db.commit()
    again = AT + 2 * bound
    assert ask(factory, app_id, again) == "waiting_documents"
    assert waits(db, app_id) == [
        ({**RENDERING, "document": "cv"}, AT),
        ({**RENDERING, "document": "cv", "attempt": 1}, again),
    ]
    assert ask(factory, app_id, again + bound - SECOND) == "waiting_documents"
    assert ask(factory, app_id, again + bound) == "failed"
    ended(db, app_id)
