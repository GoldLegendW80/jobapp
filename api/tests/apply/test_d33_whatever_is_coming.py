"""Documents D33, review of #909 round 2: the documents step waits while anything newer than the
latest drawn version of a document is coming (being written, on the hiring panel, waiting on the
person, being drawn), and the gate answers `documents_changed` meanwhile. When what was coming
ends without a newer drawn version, the latest drawn one is sent. An `auto` generation left from
before D29 never starts, so it is not coming.

On a real Postgres with person A's posting (tests/apply/conftest.py), whose CV and letter have a
drawn version 1. A test opens a generation of a document the way the documents module stores
one (a click's "Make it fit", a "Write", one waiting for a credential, an automatic one left by
D10), a running hiring panel, or a render, and moves it by hand the way its job does. Each ask
is `run.prepare` or, in One click Apply, `applier.prepare`, at a time the test gives. No model,
no renderer, no browser.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app.apply import gate, run, service
from app.apply.models import Mode, State
from app.documents import freeze as documents
from app.documents import generate, store
from app.documents.models import (
    DocumentGeneration,
    DocumentPanel,
    GenerationMode,
    GenerationStatus,
    GenerationTrigger,
    GenerationWait,
    Kind,
    PanelStatus,
    RenderState,
)
from tests.apply import a1_support
from tests.apply.conftest import AT, Person
from tests.apply.test_356_render_wait import (
    NAMES,
    PDF_2,
    SECOND,
    ask,
    document_of,
    land,
    second_version,
    set_render,
    waits,
)
from tests.apply.test_a5_run import application, started
from tests.apply.test_a6_gate import approve, frozen, ready

BOUND = timedelta(seconds=run.RENDER_WAIT_S)
WRITING = f"documents:{documents.WRITING}"


def open_writing(
    db: Session,
    person: Person,
    kind: Kind,
    status: GenerationStatus = GenerationStatus.queued,
    *,
    mode: GenerationMode = GenerationMode.shorten,
    trigger: GenerationTrigger = GenerationTrigger.click,
    reason: GenerationWait | None = None,
    estimate: dict[str, object] | None = None,
) -> uuid.UUID:
    """A generation of the posting's `kind` over its drawn version, as the documents module
    stores it. Its id."""
    made = store.create_generation(
        db,
        person.user_id,
        document_of(db, person, kind).id,
        mode,
        trigger,
        at=AT - timedelta(minutes=1),
        estimate=estimate or {},
        token_ceiling=0,
        status=status,
        wait_reason=reason,
    )
    db.commit()
    return made.id


def end_writing(db: Session, generation_id: uuid.UUID, status: GenerationStatus) -> None:
    db.execute(
        sa.update(DocumentGeneration)
        .where(DocumentGeneration.id == generation_id)
        .values(status=status, wait_reason=None, finished_at=AT)
    )
    db.commit()


def open_panel(db: Session, person: Person) -> None:
    """The hiring panel runs on the CV's version 1."""
    db.add(
        DocumentPanel(
            user_id=person.user_id,
            document_id=document_of(db, person, Kind.cv).id,
            kind="cv",
            status=PanelStatus.running.value,
            reviewed_version=1,
        )
    )
    db.commit()


def failed_render(db: Session, person: Person) -> None:
    document_id = second_version(db, person, Kind.cv, RenderState.queued)
    set_render(db, document_id, RenderState.idle, "render_failed")


def step(factory: sessionmaker[Session], application_id: uuid.UUID, now: object) -> object:
    with factory() as session:
        return run.documents_step(session, application(session, application_id), now)  # type: ignore[arg-type]


Setup = Callable[[Session, Person], object]
GO = run.DocumentsGo
LOST = run.DocumentsEnd(State.failed, run.RENDERING_CODE)

# One document (the CV, version 1 drawn and filled): what `documents.current` answers, then what
# the step decides one second after the first ask and what the gate answers. A wait is its
# `needs`; the PR body's table names this test for each row.
ROWS: dict[str, tuple[Setup, str | None, object, str | None]] = {
    "drawn_nothing_coming": (lambda db, p: None, None, GO, None),
    "writing_queued": (
        lambda db, p: open_writing(db, p, Kind.cv),
        documents.WRITING,
        WRITING,
        "documents_changed",
    ),
    "writing_running": (
        lambda db, p: open_writing(db, p, Kind.cv, GenerationStatus.running),
        documents.WRITING,
        WRITING,
        "documents_changed",
    ),
    "on_the_panel": (open_panel, documents.WRITING, WRITING, "documents_changed"),
    "render_queued": (
        lambda db, p: second_version(db, p, Kind.cv, RenderState.queued),
        documents.RENDERING,
        run.RENDERING,
        "documents_changed",
    ),
    "render_running": (
        lambda db, p: second_version(db, p, Kind.cv, RenderState.rendering),
        documents.RENDERING,
        run.RENDERING,
        "documents_changed",
    ),
    "writing_waits_on_the_person": (
        lambda db, p: open_writing(
            db,
            p,
            Kind.cv,
            GenerationStatus.waiting,
            mode=GenerationMode.posting,
            reason=GenerationWait.credential,
        ),
        "credential",
        "documents:credential",
        "documents_changed",
    ),
    "auto_left_waiting": (
        lambda db, p: open_writing(
            db,
            p,
            Kind.cv,
            GenerationStatus.waiting,
            mode=GenerationMode.posting,
            trigger=GenerationTrigger.auto,
            reason=GenerationWait.daily_ceiling,
        ),
        None,
        GO,
        None,
    ),
    "auto_left_queued": (
        lambda db, p: open_writing(
            db, p, Kind.cv, mode=GenerationMode.posting, trigger=GenerationTrigger.auto
        ),
        None,
        GO,
        None,
    ),
    "writing_failed": (
        lambda db, p: end_writing(db, open_writing(db, p, Kind.cv), GenerationStatus.failed),
        None,
        GO,
        None,
    ),
    "writing_stopped": (
        lambda db, p: end_writing(db, open_writing(db, p, Kind.cv), GenerationStatus.cancelled),
        None,
        GO,
        None,
    ),
    "render_failed": (failed_render, None, GO, None),
    "lost_render_past_its_bound": (
        lambda db, p: second_version(db, p, Kind.cv, RenderState.queued),
        documents.RENDERING,
        LOST,
        "documents_changed",
    ),
}


@pytest.mark.parametrize("row", list(ROWS))
def test_one_rule_for_one_document(
    db: Session, factory: sessionmaker[Session], person_a: Person, row: str
) -> None:
    setup, coming, decided, code = ROWS[row]
    app_id = started(db, person_a)
    assert isinstance(ask(factory, app_id, AT), run.Plan)  # version 1 filled
    setup(db, person_a)
    now = documents.current(db, person_a.user_id, person_a.posting_id)
    assert now.cv.coming == coming
    assert now.cv.version is not None or row == "on_the_panel"

    if decided is LOST:
        assert ask(factory, app_id, AT + SECOND) == "waiting_documents"
        assert step(factory, app_id, AT + SECOND + BOUND) == LOST
    else:
        out = step(factory, app_id, AT + SECOND)
        if decided is GO:
            assert isinstance(out, run.DocumentsGo)
            assert out.current.cv.version is not None
            assert out.current.cv.version.number == 1
        else:
            assert isinstance(out, run.DocumentsWait)
            assert (out.needs, out.kind, out.began) == (decided, "cv", None)
    assert gate.documents_code(db, application(db, app_id)) == code


def test_no_version_and_none_coming_ends_as_today(
    db: Session, person_a: Person, factory: sessionmaker[Session], forms_base_url: str
) -> None:
    posting = db.execute(
        sa.text(
            "INSERT INTO jobs (user_id, slug, company, title, url, location, posting_text) "
            "VALUES (:u, 'example-freight-planner', 'Example Freight', 'Planner', :url, "
            "'Paris, France', 'Example Freight plans routes.') RETURNING id"
        ),
        {"u": person_a.user_id, "url": forms_base_url + "/ashby/example-freight/planner"},
    ).scalar_one()
    app_id = service.start(db, person_a.user_id, posting, Mode.review, False, now=AT).application.id
    assert step(factory, app_id, AT) == run.DocumentsEnd(State.blocked, "no_documents")


@pytest.mark.parametrize("mode", [Mode.review, Mode.direct])
@pytest.mark.parametrize("writer", [GenerationMode.shorten, GenerationMode.posting])
def test_a_writing_over_a_drawn_version_is_waited_for_then_its_version_sent(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    mode: Mode,
    writer: GenerationMode,
) -> None:
    """ "Make it fit" or a "Write" of the CV over version 1, then Apply: queued, then running, the
    run waits (`documents:writing`), then for the render, then sends version 2."""
    app_id = started(db, person_a, mode)
    generation = open_writing(db, person_a, Kind.cv, mode=writer)
    assert ask(factory, app_id, AT, mode=mode) == "waiting_documents"
    db.execute(
        sa.update(DocumentGeneration)
        .where(DocumentGeneration.id == generation)
        .values(status=GenerationStatus.running)
    )
    db.commit()
    assert ask(factory, app_id, AT + 30 * SECOND, mode=mode) == "waiting_documents"
    assert application(db, app_id).document_versions == {}
    assert waits(db, app_id) == [({"needs": WRITING, "document": "cv"}, AT)]

    end_writing(db, generation, GenerationStatus.done)
    document_id = second_version(db, person_a, Kind.cv, RenderState.queued)
    assert ask(factory, app_id, AT + 60 * SECOND, mode=mode) == "waiting_documents"
    assert application(db, app_id).needs == run.RENDERING
    land(db, person_a, document_id)
    out = ask(factory, app_id, AT + 90 * SECOND, mode=mode)
    assert getattr(out, "pdfs", {}).get(run.CV_NAME) == PDF_2
    assert application(db, app_id).document_versions["cv"]["number"] == 2


@pytest.mark.parametrize("mode", [Mode.review, Mode.direct])
@pytest.mark.parametrize("end", [GenerationStatus.failed, GenerationStatus.cancelled])
def test_a_writing_that_ends_without_a_version_sends_the_latest_drawn_one(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    mode: Mode,
    end: GenerationStatus,
) -> None:
    app_id = started(db, person_a, mode)
    generation = open_writing(db, person_a, Kind.cv, GenerationStatus.running)
    assert ask(factory, app_id, AT, mode=mode) == "waiting_documents"
    end_writing(db, generation, end)
    out = ask(factory, app_id, AT + SECOND, mode=mode)
    assert getattr(out, "pdfs", {}).get(run.CV_NAME) == a1_support.PDF
    assert application(db, app_id).document_versions["cv"]["number"] == 1


def test_an_approve_given_during_a_writing_is_refused(
    db: Session, factory: sessionmaker[Session], person_a: Person, forms_base_url: str
) -> None:
    app_id = ready(db, factory, person_a, forms_base_url)
    open_writing(db, person_a, Kind.letter, GenerationStatus.running)
    decision = approve(factory, person_a, app_id)
    assert (decision.passed, decision.code, decision.state) == (
        False,
        "documents_changed",
        State.ready,
    )
    assert frozen(db, person_a.cv_version_id, person_a.letter_version_id) == [None, None]


def write_both_then_cv_drawn(db: Session, person: Person) -> None:
    """A "Write" of both: the CV's writing is done at AT and its version 2 drawn; the letter
    that follows it is not created yet (`generate.start_letter` runs right after)."""
    generation = open_writing(
        db,
        person,
        Kind.cv,
        GenerationStatus.running,
        mode=GenerationMode.posting,
        estimate={generate.LETTER_FOLLOWS: True},
    )
    end_writing(db, generation, GenerationStatus.done)
    land(db, person, second_version(db, person, Kind.cv, RenderState.queued))


@pytest.mark.parametrize("mode", [Mode.review, Mode.direct])
def test_the_letter_written_again_after_its_cv_is_waited_for_then_both_new_versions_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person, mode: Mode
) -> None:
    app_id = started(db, person_a, mode)
    write_both_then_cv_drawn(db, person_a)
    assert ask(factory, app_id, AT + SECOND, mode=mode) == "waiting_documents"
    letter = open_writing(db, person_a, Kind.letter, mode=GenerationMode.posting)
    assert ask(factory, app_id, AT + 2 * SECOND, mode=mode) == "waiting_documents"
    assert waits(db, app_id) == [({"needs": WRITING, "document": "letter"}, AT + SECOND)]
    end_writing(db, letter, GenerationStatus.done)
    land(db, person_a, second_version(db, person_a, Kind.letter, RenderState.queued))
    out = ask(factory, app_id, AT + 3 * SECOND, mode=mode)
    pdfs = getattr(out, "pdfs", {})
    assert (pdfs.get(NAMES[Kind.cv]), pdfs.get(NAMES[Kind.letter])) == (PDF_2, PDF_2)


def test_a_letter_that_never_follows_its_cv_holds_nothing_past_the_grace(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = started(db, person_a)
    write_both_then_cv_drawn(db, person_a)
    grace = AT + run.LETTER_START_GRACE
    assert ask(factory, app_id, grace - SECOND) == "waiting_documents"
    out = ask(factory, app_id, grace)
    assert isinstance(out, run.Plan)
    assert out.pdfs[run.LETTER_NAME] == a1_support.PDF
