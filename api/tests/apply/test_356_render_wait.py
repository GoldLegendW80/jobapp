"""Issue #356 (from the review of PR #346) and documents D33: a document sends its latest
rendered version, and a version an older release approved gives no precedence (owner,
2026-11-29: no approval of a version). While a render of a CV or a letter is queued or running,
for its first version or a newer one (a save, a restore, the hiring panel's rebuild), the apply
run waits for it rather than fill the older one, the gate refuses an approval meanwhile, and
that wait has a bound (`run.RENDER_WAIT_S`).

On a real Postgres with person A's posting (tests/apply/conftest.py): its CV and letter have a
rendered version 1. A test writes version 2 without its PDF, or a CV and a letter of another
posting whose first version has none, marks a version approved the way an older release did
(`approved_at` set by hand, nothing writes it now), and moves the document's render state by
hand the way the render job does: `queued`, `rendering`, then `idle` with the PDF stored, or
`idle` with an error code. Two tests start from the real writers instead: the hiring panel's
run (tests/documents/test_panel.py, fake model calls) and a save through the documents' route.
Each ask is `run.prepare` (or, in One click Apply, `applier.prepare`) in its own transaction at
a time the test gives, as the tick's `apply_fill` runs it. No renderer, no browser, no model.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta

import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.apply import applier, gate, run, service
from app.apply.models import Application, Mode, State
from app.documents import freeze as documents
from app.documents import panel, render_job, store
from app.documents.models import (
    Author,
    Document,
    DocumentVersion,
    FitResult,
    Kind,
    Origin,
    RenderState,
)
from app.jobs.models import Job
from tests.apply import a1_support
from tests.apply.a5_support import FakeAgent, FakeLeases, run_ashby
from tests.apply.conftest import AT, Person
from tests.apply.test_a5_run import application, events, fill, services, started, why_answer
from tests.apply.test_a6_gate import _password, approve, frozen, ready
from tests.apply.test_a13_full_auto import HOUR, filled, job, reviewed, turn_on
from tests.apply.test_a24_cancel import api_app  # noqa: F401  (api_app: the fixture)
from tests.documents.conftest import load
from tests.documents.test_panel import FIXED_HEADLINE, Fakes, written_cv
from tests.documents.test_tick import World
from tests.identity.api_helpers import Api

PDF_2 = b"%PDF-1.7\n" + bytes(reversed(range(256))) + b"\n%%EOF\n"
RENDERING = {"needs": "documents:rendering", "attempt": 0}
SECOND = timedelta(seconds=1)
CONTENT = {Kind.cv: "written/cv_typical.json", Kind.letter: "written/letter_typical.json"}
NAMES = {Kind.cv: run.CV_NAME, Kind.letter: run.LETTER_NAME}
EDITED = "Agents for warehouse operations, edited just before Apply"


def ask(
    factory: sessionmaker[Session],
    application_id: uuid.UUID,
    now: datetime,
    *,
    manual: bool = False,
    mode: Mode = Mode.review,
) -> object:
    """One ask of the tick: steps 1 and 2 of the fill in their own transaction; in One click
    Apply (`direct`), the apply agent's own steps before its lease (`applier.prepare`)."""
    with factory() as session:
        if mode is Mode.direct:
            out: object = applier.prepare(session, application_id, now)
        else:
            out = run.prepare(session, application_id, now, manual=manual)
        session.commit()
    return out


def sent_cv(out: object) -> bytes:
    """The CV's PDF a ready ask hands on: the fill's plan, or the apply agent's brief."""
    assert isinstance(out, run.Plan | applier.Brief), out
    return out.pdfs[run.CV_NAME]


def document_of(db: Session, person: Person, kind: Kind) -> Document:
    (found,) = [
        d for d in store.posting_documents(db, person.user_id, person.posting_id) if d.kind is kind
    ]
    return found


def set_render(
    db: Session, document_id: uuid.UUID, state: RenderState, error: str | None = None
) -> None:
    # A render asked for is of the draft's revision, as `render_job.mark_queued` writes it.
    revision = (
        Document.draft_revision if state is not RenderState.idle else Document.render_revision
    )
    db.execute(
        sa.update(Document)
        .where(Document.id == document_id)
        .values(render_state=state, render_error=error, render_revision=revision)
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
    """The waits, without the render's revision (`revisions` reads it)."""
    return [
        ({k: v for k, v in e.data.items() if k != "revision"}, e.at)
        for e in events(db, application_id)
        if e.kind == "waiting"
    ]


def revisions(db: Session, application_id: uuid.UUID) -> list[object]:
    """The render revision of each render wait, in order."""
    return [
        e.data.get("revision")
        for e in events(db, application_id)
        if e.kind == "waiting" and e.data.get("needs") == run.RENDERING
    ]


def edit_and_queue(db: Session, person: Person, kind: Kind, number: int) -> uuid.UUID:
    """The person saves an edit: version `number` without its PDF and its render queued at the
    new draft revision, as the documents' route does (`render_job.mark_edited`)."""
    document = document_of(db, person, kind)
    draft = {**document.draft, "headline": f"Headline of version {number}"}
    store.save_draft(
        db, person.user_id, document.id, draft, document.draft_revision, Author.user, at=AT
    )
    made, _ = store.snapshot(db, person.user_id, document.id, Origin.edited, at=AT)
    assert made.number == number
    render_job.mark_edited(db, person.user_id, document.id)
    db.commit()
    db.expire_all()
    return document.id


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


def test_current_says_when_a_newer_version_is_being_drawn(
    db: Session, person_a: Person, other_url: str
) -> None:
    """`Slot.coming` is `rendering` while a render is queued or running over a drawn version, or
    before the first; a render that fails ends it."""
    document_id = second_version(db, person_a, Kind.cv, RenderState.rendering)
    now = documents.current(db, person_a.user_id, person_a.posting_id)
    assert (now.cv.coming, now.letter.coming) == (documents.RENDERING, None)
    set_render(db, document_id, RenderState.idle, "render_failed")
    after = documents.current(db, person_a.user_id, person_a.posting_id)
    assert after.cv.version is not None
    assert (after.cv.version.number, after.cv.coming) == (1, None)
    _, _, posting = bare_application(db, person_a, other_url, RenderState.queued)
    first = documents.current(db, person_a.user_id, posting)
    assert (first.cv.version, first.cv.coming) == (None, documents.RENDERING)


# --- a newer version being drawn is waited for ---------------------------------------------------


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
    and which version an older release approved. A render queued or running makes the run wait,
    whatever was approved; idle (no render in flight, or one that failed), the run sends
    version 1, the latest one rendered, at once."""
    app_id = started(db, person_a)
    document_id = second_version(db, person_a, Kind.cv, state)
    if approved is not None:
        approved_before(db, document_id, approved)
    out = ask(factory, app_id, AT)
    if state is not RenderState.idle:
        assert out == "waiting_documents"
        found = application(db, app_id)
        assert (found.state, found.needs, found.document_versions) == (
            State.queued,
            "documents:rendering",
            {},
        )
        assert waits(db, app_id) == [({**RENDERING, "document": "cv"}, AT)]
        return
    assert isinstance(out, run.Plan)
    assert out.pdfs[run.CV_NAME] == a1_support.PDF
    sent = application(db, app_id).document_versions["cv"]
    assert sent["number"] == 1
    assert "approved" not in sent
    assert waits(db, app_id) == []


@pytest.mark.parametrize("mode", [Mode.review, Mode.direct])
@pytest.mark.parametrize("kind", [Kind.cv, Kind.letter])
@pytest.mark.parametrize("state", [RenderState.queued, RenderState.rendering])
def test_the_run_waits_while_a_newer_version_is_drawn_then_fills_it(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    mode: Mode,
    kind: Kind,
    state: RenderState,
) -> None:
    app_id = started(db, person_a, mode)
    document_id = second_version(db, person_a, kind, state)
    for later in (0, 30):  # the tick asks twice: one event, not two
        assert ask(factory, app_id, AT + timedelta(seconds=later), mode=mode) == (
            "waiting_documents"
        )
    found = application(db, app_id)
    assert (found.state, found.needs) == (State.queued, "documents:rendering")
    assert found.document_versions == {}
    assert waits(db, app_id) == [({**RENDERING, "document": kind.value}, AT)]

    land(db, person_a, document_id)
    out = ask(factory, app_id, AT + timedelta(seconds=60), mode=mode)
    assert isinstance(out, run.Plan | applier.Brief)
    assert out.pdfs[NAMES[kind]] == PDF_2
    assert application(db, app_id).document_versions[kind.value]["number"] == 2


def test_the_step_decides_without_writing_and_documents_of_writes_it(
    db: Session, factory: sessionmaker[Session], person_a: Person, bound: timedelta
) -> None:
    """`run.documents_step` is the wait's decision for a caller that only looks: before the
    first ask it says the bound has not begun, after it when it began, and at the bound the end;
    it writes nothing, and the application stays queued until `documents_of` acts."""
    app_id = started(db, person_a)
    second_version(db, person_a, Kind.cv, RenderState.rendering)
    revision = document_of(db, person_a, Kind.cv).render_revision
    assert revision is not None
    with factory() as session:
        found = session.get(Application, app_id)
        assert found is not None
        assert run.documents_step(session, found, AT) == run.DocumentsWait(
            run.RENDERING, "cv", None, revision
        )
        assert (list(session.new), list(session.dirty)) == ([], [])
    assert waits(db, app_id) == []

    assert ask(factory, app_id, AT + SECOND) == "waiting_documents"
    with factory() as session:
        found = session.get(Application, app_id)
        assert found is not None
        later = AT + SECOND + bound
        assert run.documents_step(session, found, later - SECOND) == run.DocumentsWait(
            run.RENDERING, "cv", AT + SECOND, revision
        )
        assert run.documents_step(session, found, later) == run.DocumentsEnd(
            State.failed, run.RENDERING_CODE
        )
        assert (list(session.new), list(session.dirty)) == ([], [])
    assert application(db, app_id).state is State.queued
    assert waits(db, app_id) == [({**RENDERING, "document": "cv"}, AT + SECOND)]
    assert revisions(db, app_id) == [revision]


@pytest.mark.parametrize("mode", [Mode.review, Mode.direct])
def test_the_fill_waits_for_the_hiring_panels_rebuilt_version_then_sends_it(
    factory: sessionmaker[Session],
    migrated_url: str,
    forms_base_url: str,
    mode: Mode,
) -> None:
    """The panel stores its rebuilt version 2 without a PDF and closes `done` while that version's
    render is still queued: the fill waits for it, never sends version 1, then sends version 2."""
    world = World(factory, migrated_url, "e2e-apply-panel@example.org")
    posting = world.posting(70)
    document, panel_id, _ = written_cv(world, posting)
    url = forms_base_url + "/ashby/example-corp/platform-engineer/application"
    with world.factory() as db:
        db.execute(
            sa.update(Job).where(Job.id == posting).values(url=url, location="Paris, France")
        )
        store.attach_pdf(
            db, world.user, document, 1, a1_support.PDF, fit=FitResult.one_page, fit_step=0, pages=1
        )
        db.execute(sa.update(Document).where(Document.id == document).values(render_state="idle"))
        db.commit()
        app_id = service.start(db, world.user, posting, mode, False, now=AT).application.id
    assert ask(factory, app_id, AT, mode=mode) == "waiting_documents"  # the panel runs
    assert asyncio.run(panel.run(Fakes(world).steps(), panel_id)) == "done"
    with world.factory() as db:
        rebuilt = db.scalar(
            sa.select(DocumentVersion).where(
                DocumentVersion.document_id == document, DocumentVersion.number == 2
            )
        )
        assert rebuilt is not None
        assert (rebuilt.origin, rebuilt.pdf_sha256) == (Origin.panel, None)
        assert db.get(Document, document).render_state is RenderState.queued

    assert ask(factory, app_id, AT + timedelta(seconds=30), mode=mode) == "waiting_documents"
    with world.factory() as db:
        found = db.get(Application, app_id)
        assert found is not None
        assert (found.needs, found.document_versions) == ("documents:rendering", {})
        store.attach_pdf(
            db, world.user, document, 2, PDF_2, fit=FitResult.one_page, fit_step=0, pages=1
        )
        db.execute(sa.update(Document).where(Document.id == document).values(render_state="idle"))
        db.commit()
    assert sent_cv(ask(factory, app_id, AT + timedelta(seconds=60), mode=mode)) == PDF_2
    with world.factory() as db:
        found = db.get(Application, app_id)
        assert found is not None
        assert found.document_versions["cv"]["number"] == 2
        assert db.get(DocumentVersion, rebuilt.id).content["headline"] == FIXED_HEADLINE


@pytest.mark.parametrize("mode", [Mode.review, Mode.direct])
def test_an_edit_then_apply_at_once_waits_for_the_edit_then_sends_it(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    api_app: FastAPI,  # noqa: F811
    mode: Mode,
) -> None:
    """The person saves the CV through the documents' route and clicks Apply before its page is
    drawn: the fill waits through the render's `queued` and `rendering` (the version snapshotted),
    then sends the edit, never the version before it."""
    _password(factory, person_a)
    document = document_of(db, person_a, Kind.cv)
    with TestClient(api_app, follow_redirects=False) as client:
        api = Api(client)
        token = api.login_token(person_a.email)
        shown = api.get(f"/api/documents/{document.id}", token=token).json()
        saved = api.request(
            "PUT",
            f"/api/documents/{document.id}/draft",
            token=token,
            json={**load(CONTENT[Kind.cv]), "headline": EDITED},
            headers={"If-Match": str(shown["draft_revision"])},
        )
        assert saved.status_code == 200, saved.text
    db.expire_all()
    assert document_of(db, person_a, Kind.cv).render_state is RenderState.queued
    app_id = started(db, person_a, mode)
    assert ask(factory, app_id, AT, mode=mode) == "waiting_documents"

    made, _ = store.snapshot(db, person_a.user_id, document.id, Origin.edited, at=AT)
    assert (made.number, made.content["headline"]) == (2, EDITED)
    db.commit()
    set_render(db, document.id, RenderState.rendering)
    assert ask(factory, app_id, AT + timedelta(seconds=30), mode=mode) == "waiting_documents"
    assert application(db, app_id).document_versions == {}

    land(db, person_a, document.id)
    assert sent_cv(ask(factory, app_id, AT + timedelta(seconds=60), mode=mode)) == PDF_2
    assert application(db, app_id).document_versions["cv"]["number"] == 2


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


def test_the_fill_never_places_the_older_version_while_a_newer_one_is_drawn(
    db: Session, factory: sessionmaker[Session], person_a: Person, forms_base_url: str
) -> None:
    app_id = started(db, person_a)
    document_id = second_version(db, person_a, Kind.cv)
    leases, form = FakeLeases(), run_ashby()
    svc = services(factory, form, leases, FakeAgent(why_answer), stub_base=forms_base_url)
    assert fill(svc, app_id) == "waiting_documents"
    assert (leases.acquired, form.placed) == ([], {})

    land(db, person_a, document_id)
    assert fill(svc, app_id) == "ready"
    assert form.placed[run.CV_NAME] == PDF_2
    assert application(db, app_id).document_versions["cv"]["number"] == 2


@pytest.mark.parametrize("state", [RenderState.queued, RenderState.rendering])
def test_the_gate_refuses_a_fill_while_a_newer_version_is_drawn_and_once_it_is(
    db: Session, factory: sessionmaker[Session], person_a: Person, state: RenderState
) -> None:
    """The fill took version 1. While version 2's render is queued or running the filled one may
    be stale, whichever an older release approved: refused. A render that fails leaves version 1
    the latest drawn, so the gate lets it go; a render that lands makes it stale for good."""
    app_id = started(db, person_a)
    assert isinstance(ask(factory, app_id, AT), run.Plan)
    document_id = second_version(db, person_a, Kind.cv, state)
    approved_before(db, document_id, 1)
    assert gate.documents_code(db, application(db, app_id)) == "documents_changed"
    set_render(db, document_id, RenderState.idle, "render_failed")
    assert gate.documents_code(db, application(db, app_id)) is None
    set_render(db, document_id, state)
    assert gate.documents_code(db, application(db, app_id)) == "documents_changed"
    land(db, person_a, document_id)
    assert gate.documents_code(db, application(db, app_id)) == "documents_changed"


@pytest.mark.parametrize("state", [RenderState.queued, RenderState.rendering])
def test_an_approve_given_while_a_newer_version_is_drawn_is_refused(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    forms_base_url: str,
    state: RenderState,
) -> None:
    app_id = ready(db, factory, person_a, forms_base_url)
    second_version(db, person_a, Kind.cv, state)
    decision = approve(factory, person_a, app_id)
    assert (decision.passed, decision.code, decision.state) == (
        False,
        "documents_changed",
        State.ready,
    )
    assert frozen(db, person_a.cv_version_id, person_a.letter_version_id) == [None, None]


@pytest.mark.parametrize("state", [RenderState.queued, RenderState.rendering])
def test_a_full_auto_decision_taken_while_a_newer_version_is_drawn_goes_to_the_queue(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    forms_base_url: str,
    state: RenderState,
) -> None:
    turn_on(db, person_a)
    app_id = filled(db, factory, person_a, forms_base_url)
    second_version(db, person_a, Kind.letter, state)
    written, form = job(factory, forms_base_url, app_id, AT + HOUR)
    assert (written, form.gate_clicks) == ("documents_changed", [])
    reviewed(db, app_id, "documents_changed")
    assert frozen(db, person_a.cv_version_id, person_a.letter_version_id) == [None, None]


# --- a render that fails ends the wait ----------------------------------------------------------


@pytest.mark.parametrize("error", render_job.ERRORS)
def test_a_render_that_fails_lets_the_run_send_the_latest_rendered_version(
    db: Session, factory: sessionmaker[Session], person_a: Person, error: str
) -> None:
    """The render job puts a failed render back to `idle` with its code: version 2 has no PDF and
    nothing is coming, so `documents.current` answers the latest rendered one."""
    app_id = started(db, person_a)
    document_id = second_version(db, person_a, Kind.cv)
    assert ask(factory, app_id, AT) == "waiting_documents"
    set_render(db, document_id, RenderState.idle, error)
    plan = ask(factory, app_id, AT + timedelta(seconds=30))
    assert isinstance(plan, run.Plan)
    assert plan.pdfs[run.CV_NAME] == a1_support.PDF
    assert application(db, app_id).document_versions["cv"]["number"] == 1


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
def test_a_newer_render_that_never_ends_fails_the_application_at_the_bound(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    state: RenderState,
    mode: Mode,
    bound: timedelta,
) -> None:
    """Version 1 is drawn all along: at the bound the application ends `failed`, version 1 not
    sent in its place."""
    app_id = started(db, person_a)
    db.execute(sa.update(Application).where(Application.id == app_id).values(mode=mode))
    second_version(db, person_a, Kind.cv, state)
    is_manual = mode is Mode.manual
    assert ask(factory, app_id, AT, manual=is_manual) == "waiting_documents"
    assert ask(factory, app_id, AT + bound - SECOND, manual=is_manual) == "waiting_documents"
    assert application(db, app_id).state is State.queued
    assert waits(db, app_id) == [({**RENDERING, "document": "cv"}, AT)]

    assert ask(factory, app_id, AT + bound, manual=is_manual) == "failed"
    ended(db, app_id)
    assert ask(factory, app_id, AT + bound + SECOND, manual=is_manual) == "not_queued"
    assert app_id not in run.due(db)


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


# --- each render's hour starts with that render (review of #909, round 2) -----------------------


def went_on(factory: sessionmaker[Session], application_id: uuid.UUID, now: datetime) -> None:
    """Step 2 went on and the fill now waits for the browser, as `fill` writes it."""
    with factory() as session:
        run._wait(session, application(session, application_id), "browser_queue", now, position=2)
        session.commit()


@pytest.mark.parametrize("mode", [Mode.review, Mode.direct])
def test_a_render_asked_after_step_2_went_on_has_its_own_hour(
    db: Session, factory: sessionmaker[Session], person_a: Person, mode: Mode, bound: timedelta
) -> None:
    """Version 2's render is waited for at AT, lands, and the run goes on; two hours later the
    person saves an edit while the application still waits for the browser. That render (a new
    revision) is waited for from its own first ask, not failed for the hour of the first one."""
    app_id = started(db, person_a, mode)
    document_id = second_version(db, person_a, Kind.cv, RenderState.queued)
    assert ask(factory, app_id, AT, mode=mode) == "waiting_documents"
    land(db, person_a, document_id)
    assert sent_cv(ask(factory, app_id, AT + 30 * SECOND, mode=mode)) == PDF_2

    later = AT + 2 * bound
    edit_and_queue(db, person_a, Kind.cv, 3)
    assert ask(factory, app_id, later, mode=mode) == "waiting_documents"
    assert ask(factory, app_id, later + bound - SECOND, mode=mode) == "waiting_documents"
    assert application(db, app_id).state is State.queued
    assert waits(db, app_id) == [
        ({**RENDERING, "document": "cv"}, AT),
        ({**RENDERING, "document": "cv"}, later),
    ]
    first, second = revisions(db, app_id)
    assert first != second
    assert ask(factory, app_id, later + bound, mode=mode) == "failed"
    ended(db, app_id)


def test_a_render_of_the_same_draft_after_step_2_went_on_has_its_own_hour(
    db: Session, factory: sessionmaker[Session], person_a: Person, bound: timedelta
) -> None:
    """A render that failed, then the run went on to wait for the browser; hours later a Render
    click asks again for the same draft revision. Step 2 went on in between, so it is another
    render, with its own hour."""
    app_id = started(db, person_a)
    document_id = second_version(db, person_a, Kind.cv, RenderState.queued)
    assert ask(factory, app_id, AT) == "waiting_documents"
    set_render(db, document_id, RenderState.idle, "render_failed")
    assert isinstance(ask(factory, app_id, AT + SECOND), run.Plan)
    went_on(factory, app_id, AT + 2 * SECOND)

    later = AT + 2 * bound
    render_job.mark_queued(db, person_a.user_id, document_id, bounded=False)
    db.commit()
    assert ask(factory, app_id, later) == "waiting_documents"
    assert ask(factory, app_id, later + bound - SECOND) == "waiting_documents"
    first, second = revisions(db, app_id)
    assert first == second
    assert ask(factory, app_id, later + bound) == "failed"
    ended(db, app_id)


def test_a_lost_render_sent_again_keeps_its_hour(
    db: Session, factory: sessionmaker[Session], person_a: Person, bound: timedelta
) -> None:
    """The render's job is lost and `resend_queued` sends the same revision again (the row only
    stays `queued`), a Render click asks for it again, and the letter's needs come and go: the
    hour that began at the first ask is kept."""
    app_id = started(db, person_a)
    document_id = second_version(db, person_a, Kind.cv, RenderState.queued)
    assert ask(factory, app_id, AT) == "waiting_documents"
    _, fresh = render_job.mark_queued(db, person_a.user_id, document_id, bounded=False)
    db.commit()
    assert fresh is False
    with factory() as session:
        run._wait(session, application(session, app_id), "documents:writing", AT + SECOND)
        session.commit()
    assert ask(factory, app_id, AT + bound - SECOND) == "waiting_documents"
    assert ask(factory, app_id, AT + bound) == "failed"
    assert len(revisions(db, app_id)) == 1
    ended(db, app_id)
