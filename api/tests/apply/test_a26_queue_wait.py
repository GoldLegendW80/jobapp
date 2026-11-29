"""Apply A26 (issue #904): the tick gives a free slot of the person's browser to their oldest
application whose documents are ready, and writes what every other queued application waits for,
so the queue and the job page say it within one tick.

On a real Postgres with persons A and B (tests/apply/conftest.py), each with postings of their
own: a CV being written (a generation running, no version yet) or written (a version with its
PDF). Applications are inserted `queued` as an Apply click leaves them. The tick runs with a fake
arq pool that records the jobs it queues and the clock the test gives; a fill runs on FakeLeases.
No renderer, no browser, no model.
"""

from __future__ import annotations

import asyncio
import inspect
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app import worker
from app.apply import run
from app.apply.models import Application, ApplicationEvent, Mode, State
from app.documents import generate, store
from app.documents.models import (
    Author,
    DocumentGeneration,
    FitResult,
    GenerationMode,
    GenerationStatus,
    GenerationTrigger,
    GenerationWait,
    Kind,
    Origin,
    RenderState,
)
from tests.apply import a1_support
from tests.apply.a5_support import FakeLeases, run_ashby
from tests.apply.conftest import AT, Person, add_posting
from tests.apply.test_a5_run import application, fill, services
from tests.apply.test_a6_gate import stub
from tests.apply.test_a13_full_auto import api
from tests.documents.conftest import load
from tests.identity.api_helpers import Api

__all__ = ["api", "stub"]

SECOND = timedelta(seconds=1)
TICK = timedelta(seconds=30)


def form_url(stub: str) -> str:
    return stub + "/ashby/example-robotics/applied-ai-engineer/application"


def bare_posting(db: Session, person: Person) -> uuid.UUID:
    """A posting of the person's with no document. The caller commits."""
    return db.execute(
        sa.text(
            "INSERT INTO jobs (user_id, slug, company, title, url, location, posting_text) "
            "VALUES (:u, :s, 'Example Logistics', 'Robotics Engineer', :url, 'Paris, France', "
            "'Example Logistics moves parcels with robots.') RETURNING id"
        ),
        {
            "u": person.user_id,
            "s": f"example-logistics-{uuid.uuid4().hex[:8]}",
            "url": f"https://jobs.example.org/{uuid.uuid4().hex[:8]}",
        },
    ).scalar_one()


def writing(
    db: Session,
    person: Person,
    at: datetime = AT,
    status: GenerationStatus = GenerationStatus.running,
    reason: GenerationWait | None = None,
) -> uuid.UUID:
    """A posting whose CV is being written since `at`, with no version yet."""
    posting = bare_posting(db, person)
    document = store.get_or_create(db, person.user_id, posting, Kind.cv, at=at)
    generate.create(
        db,
        document,
        GenerationMode.posting,
        GenerationTrigger.click,
        None,
        {},
        1000,
        at=at,
        status=status,
        wait_reason=reason,
    )
    db.commit()
    return posting


def written(db: Session, person: Person, posting: uuid.UUID, at: datetime) -> None:
    """The CV's writing ends at `at`: its generation done, version 1 with its PDF."""
    document = store.get_or_create(db, person.user_id, posting, Kind.cv, at=at)
    db.execute(
        sa.update(DocumentGeneration)
        .where(DocumentGeneration.document_id == document.id)
        .values(status=GenerationStatus.done, finished_at=at)
    )
    store.save_draft(
        db,
        person.user_id,
        document.id,
        load("written/cv_typical.json"),
        document.draft_revision,
        Author.user,
        at=at,
    )
    made, _ = store.snapshot(db, person.user_id, document.id, Origin.edited, at=at)
    store.attach_pdf(
        db,
        person.user_id,
        document.id,
        made.number,
        a1_support.PDF,
        fit=FitResult.one_page,
        fit_step=0,
        pages=1,
    )
    db.commit()


def ready_posting(db: Session, person: Person, stub: str) -> uuid.UUID:
    posting, _ = add_posting(db, person.user_id, f"{form_url(stub)}?posting={uuid.uuid4().hex}")
    db.commit()
    return posting


def queued_on(
    db: Session,
    person: Person,
    posting: uuid.UUID,
    created: datetime,
    url: str,
    *,
    mode: Mode = Mode.direct,
    state: State = State.queued,
    needs: str | None = None,
) -> uuid.UUID:
    """An application as the Apply click leaves it, created at `created`."""
    found = Application(
        user_id=person.user_id,
        posting_id=posting,
        mode=mode,
        dry_run=False,
        state=state,
        ats="ashby",
        form_url=url,
        canonical_key=f"a26-{uuid.uuid4().hex}",
        needs=needs,
        created_at=created,
        updated_at=created,
    )
    db.add(found)
    db.commit()
    return found.id


def due(factory: sessionmaker[Session], now: datetime, slots: int = 1) -> list[uuid.UUID]:
    with factory() as session:
        return run.due(session, now, slots=slots)


def needs_of(db: Session, ids: list[uuid.UUID]) -> list[str | None]:
    db.expire_all()
    return [application(db, app_id).needs for app_id in ids]


class Pool:
    """arq's pool as the tick uses it: the fills it queues, by application."""

    def __init__(self) -> None:
        self.fills: list[uuid.UUID] = []

    async def enqueue_job(self, name: str, *args: Any, **kwargs: Any) -> str:
        if name == "apply_fill":
            self.fills.append(uuid.UUID(args[0]))
        return "job"

    async def delete(self, *args: Any) -> None:
        return None


def tick(factory: sessionmaker[Session], now: datetime, slots: int = 1) -> list[uuid.UUID]:
    pool = Pool()
    ctx = {
        "sessions": factory,
        "redis": pool,
        "clock": lambda: now,
        "settings": SimpleNamespace(browser_slots=slots),
    }
    asyncio.run(worker.apply_tick(ctx))
    return pool.fills


def last_wait(session: Session, app_id: uuid.UUID) -> dict[str, Any] | None:
    session.flush()
    return session.scalars(
        sa.select(ApplicationEvent.data)
        .where(ApplicationEvent.application_id == app_id, ApplicationEvent.kind == "waiting")
        .order_by(ApplicationEvent.id.desc())
        .limit(1)
    ).first()


# --- the tick and the fill decide the same ---------------------------------------------------


def _scenario(db: Session, person: Person, stub: str, name: str) -> tuple[uuid.UUID, datetime]:
    """An application in the documents state `name`, and the time to read it at."""
    url = form_url(stub)
    start = AT + timedelta(hours=1)
    if name == "written":
        return queued_on(db, person, ready_posting(db, person, stub), start, url), start
    if name == "none":
        return queued_on(db, person, bare_posting(db, person), start, url), start
    if name == "writing_failed":
        posting = writing(db, person, status=GenerationStatus.failed)
        return queued_on(db, person, posting, start, url, needs="documents:writing"), start
    if name == "writing":
        return queued_on(db, person, writing(db, person), start, url), start
    if name == "credential":
        posting = writing(
            db, person, status=GenerationStatus.waiting, reason=GenerationWait.credential
        )
        return queued_on(db, person, posting, start, url), start
    if name in ("rendering", "rendering_past_bound"):
        posting = bare_posting(db, person)
        document = store.get_or_create(db, person.user_id, posting, Kind.cv, at=AT)
        store.save_draft(
            db,
            person.user_id,
            document.id,
            load("written/cv_typical.json"),
            document.draft_revision,
            Author.user,
            at=AT,
        )
        store.snapshot(db, person.user_id, document.id, Origin.edited, at=AT)
        document.render_state = RenderState.queued
        db.commit()
        app_id = queued_on(db, person, posting, start, url)
        if name == "rendering":
            return app_id, start
        waited(db, person, app_id, start, {"needs": run.RENDERING, "document": "cv", "attempt": 0})
        return app_id, start + timedelta(seconds=run.RENDER_WAIT_S)
    # A letter the click asked for, after its CV's writing ended at `start` + 1 s, the CV's wait
    # written by an earlier turn.
    posting = writing(db, person, at=start)
    app_id = queued_on(db, person, posting, start, url, needs="documents:writing")
    waited(db, person, app_id, start, {"needs": "documents:writing", "document": "cv"})
    db.add(
        ApplicationEvent(
            application_id=app_id,
            user_id=person.user_id,
            at=start,
            kind="documents_asked",
            data={"kinds": ["cv", "letter"]},
        )
    )
    db.commit()
    written(db, person, posting, start + SECOND)
    if name == "letter_coming":
        return app_id, start + run.LETTER_START_GRACE
    return app_id, start + SECOND + run.LETTER_START_GRACE


def waited(
    db: Session, person: Person, app_id: uuid.UUID, at: datetime, data: dict[str, Any]
) -> None:
    """A `waiting` event an earlier turn wrote."""
    db.add(
        ApplicationEvent(
            application_id=app_id, user_id=person.user_id, at=at, kind="waiting", data=data
        )
    )
    db.commit()


@pytest.mark.parametrize(
    ("name", "decided"),
    [
        ("written", "plan"),
        ("none", "blocked"),
        ("writing_failed", "blocked"),
        ("writing", "waiting_documents"),
        ("credential", "waiting_documents"),
        ("rendering", "waiting_documents"),
        ("rendering_past_bound", "failed"),
        ("letter_coming", "waiting_documents"),
        ("letter_never_began", "blocked"),
    ],
)
def test_the_tick_and_the_fill_decide_the_same(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    name: str,
    decided: str,
) -> None:
    """The tick calls step 2's own decision (`run.documents_step`): it asks a fill for every
    application step 2 goes on with or ends, and writes the wait of every other one as step 2
    writes it (its `needs` and its `waiting` event)."""
    app_id, now = _scenario(db, person_a, stub, name)
    with factory() as session:  # what the fill's steps 1 and 2 decide and write, rolled back
        out = run.prepare(session, app_id, now)
        found = session.get(Application, app_id)
        assert found is not None
        by_the_fill = (found.needs, last_wait(session, app_id))
        session.rollback()
    assert (out if isinstance(out, str) else "plan") == decided
    asked = tick(factory, now)
    assert asked == ([] if decided == "waiting_documents" else [app_id])
    if decided == "waiting_documents":
        with factory() as session:
            assert (application(session, app_id).needs, last_wait(session, app_id)) == (by_the_fill)
    else:
        assert application(db, app_id).needs not in run.LINE_NEEDS


# --- the turn goes to a ready one, oldest click first -----------------------------------------


def test_a_free_slot_goes_to_the_oldest_ready_one_and_people_still_take_turns(
    db: Session, factory: sessionmaker[Session], person_a: Person, person_b: Person, stub: str
) -> None:
    url = form_url(stub)
    first = writing(db, person_a)
    a = [
        queued_on(db, person_a, first, AT, url),
        queued_on(db, person_a, ready_posting(db, person_a, stub), AT + SECOND, url),
        queued_on(db, person_a, ready_posting(db, person_a, stub), AT + 2 * SECOND, url),
    ]
    b = [queued_on(db, person_b, ready_posting(db, person_b, stub), AT + 3 * SECOND, url)]
    now = AT + timedelta(minutes=1)
    # A's first click waits for its CV: it takes no turn, A's next ready one does, and B has theirs.
    assert due(factory, now) == [a[1], b[0]]
    assert due(factory, now, slots=2) == [a[1], a[2], b[0]]
    # Its CV written: the oldest click goes first again.
    written(db, person_a, first, now)
    assert due(factory, now + TICK) == [a[0], b[0]]


def test_none_is_starved_when_every_one_is_ready(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    url = form_url(stub)
    ids = [
        queued_on(db, person_a, ready_posting(db, person_a, stub), AT + i * SECOND, url)
        for i in range(5)
    ]
    now, order = AT + timedelta(minutes=1), []
    for _ in ids:
        [next_one] = due(factory, now)
        order.append(next_one)
        with factory() as other:  # its fill runs, then ends ready
            other.execute(
                sa.update(Application).where(Application.id == next_one).values(state=State.filling)
            )
            other.commit()
            assert due(factory, now) == []
            other.execute(
                sa.update(Application).where(Application.id == next_one).values(state=State.ready)
            )
            other.commit()
        now += TICK
    assert order == ids
    assert due(factory, now) == []


def test_the_lease_comes_one_tick_at_most_after_the_last_document_ends(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    posting = writing(db, person_a)
    app_id = queued_on(db, person_a, posting, AT, form_url(stub))
    first = AT + TICK
    assert tick(factory, first) == []
    assert application(db, app_id).needs == "documents:writing"
    ended = first + timedelta(seconds=7)
    written(db, person_a, posting, ended)
    # The next tick, at most one tick after the end, asks its fill, which takes the free browser.
    assert tick(factory, first + TICK) == [app_id]
    leases = FakeLeases()
    fill(services(factory, run_ashby(), leases, stub_base=stub), app_id)
    assert [lease["application_id"] for lease in leases.acquired] == [str(app_id)]
    assert application(db, app_id).state is not State.queued


# --- what every queued application says, whatever holds the browser --------------------------


def test_nine_applications_each_say_what_they_wait_for_within_one_tick(
    api: Api, db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    url = form_url(stub)
    # One fill holds the browser and waits for the person (A25's ask).
    holder = queued_on(
        db,
        person_a,
        ready_posting(db, person_a, stub),
        AT - timedelta(minutes=5),
        url,
        state=State.needs_person,
        needs="agent_waits",
    )
    postings = [writing(db, person_a) if i % 2 == 0 else None for i in range(9)]
    nine = [
        queued_on(
            db,
            person_a,
            posting or ready_posting(db, person_a, stub),
            AT + i * SECOND,
            url,
            needs="documents:writing",  # left by an earlier turn, minutes old
        )
        for i, posting in enumerate(postings)
    ]
    now = AT + timedelta(minutes=10)
    assert tick(factory, now) == [nine[1]]
    # The one asked keeps no documents wait; its fill writes its own (here behind the lease the
    # ask holds).
    assert needs_of(db, nine[:2]) == ["documents:writing", None]
    fill(services(factory, run_ashby(), FakeLeases(waiting=1), stub_base=stub), nine[1])
    writes = "documents:writing"
    yours = run.BROWSER_YOURS
    assert needs_of(db, nine) == [
        writes, "browser_queue", writes, yours, writes, yours, writes, yours, writes
    ]  # fmt: skip
    # Two CVs end: within one tick both say so, and the oldest click is asked first.
    written(db, person_a, postings[0], now + SECOND)
    written(db, person_a, postings[2], now + SECOND)
    assert tick(factory, now + TICK) == [nine[0]]
    fill(services(factory, run_ashby(), FakeLeases(waiting=1), stub_base=stub), nine[0])
    assert needs_of(db, nine) == [
        "browser_queue", yours, yours, yours, writes, yours, writes, yours, writes
    ]  # fmt: skip
    # The person answers: the browser is theirs to take in turn, each at its place in the line.
    with factory() as other:
        other.execute(
            sa.update(Application).where(Application.id == holder).values(state=State.cancelled)
        )
        other.commit()
    assert tick(factory, now + 2 * TICK) == [nine[0]]
    line = run.BROWSER_LINE
    assert needs_of(db, nine)[1:] == [line, line, line, writes, line, writes, line, writes]
    token = api.login_token(person_a.email)
    items = api.get("/api/apply/queue", token=token).json()["items"]
    said = {uuid.UUID(item["id"]): (item["needs"], item["place"]) for item in items}
    assert [said[app_id] for app_id in nine[1:]] == [
        (line, 2), (line, 3), (line, 4), (writes, None), (line, 5), (writes, None), (line, 6),
        (writes, None),
    ]  # fmt: skip


def test_a_wait_written_meanwhile_by_another_is_kept(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    url = form_url(stub)
    first = queued_on(db, person_a, ready_posting(db, person_a, stub), AT, url)
    second = queued_on(db, person_a, ready_posting(db, person_a, stub), AT + SECOND, url)
    now = AT + timedelta(minutes=1)
    with factory() as session:
        read = run.turns(session, now)
    assert read.due == [first]
    # Between the tick's read and its write, a retry of the second one is written.
    with factory() as other:
        other.execute(sa.update(Application).where(Application.id == second).values(needs="retry"))
        other.commit()
    assert run.refresh(factory, now, read) == 0
    assert needs_of(db, [first, second]) == [None, "retry"]


def test_one_application_whose_documents_cannot_be_read_fails_alone(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = form_url(stub)
    broken = ready_posting(db, person_a, stub)
    ids = [
        queued_on(db, person_a, broken, AT, url),
        queued_on(db, person_a, writing(db, person_a), AT + SECOND, url),
    ]
    current = run.documents.current

    def failing(session: Session, user_id: uuid.UUID, posting_id: uuid.UUID) -> Any:
        if posting_id == broken:
            session.execute(sa.text("SELECT 1 / 0"))
        return current(session, user_id, posting_id)

    monkeypatch.setattr(run.documents, "current", failing)
    with factory() as session:
        read = run.turns(session, AT + timedelta(minutes=1))
    # The other one is still read; the broken one is asked without a slot, so its own fill
    # meets the failure and the person's next ready one is not kept out.
    assert read.due == [ids[0]]
    assert [seen.step for seen in read.line] == [None, run.DocumentsWait("documents:writing", "cv")]


def test_an_open_apply_myself_session_holds_the_browser_and_an_email_application_needs_none(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    url = form_url(stub)
    queued_on(
        db,
        person_a,
        ready_posting(db, person_a, stub),
        AT - SECOND,
        url,
        mode=Mode.manual,
        state=State.filling,
    )
    ids = [
        queued_on(db, person_a, ready_posting(db, person_a, stub), AT + i * SECOND, url)
        for i in range(3)
    ]
    with factory() as other:
        other.execute(sa.update(Application).where(Application.id == ids[2]).values(ats="email"))
        other.commit()
    # The session counts as a fill of the person's: no turn while it is open.
    assert tick(factory, AT + TICK) == []
    # The e-mail one is not told it waits for a browser; the others wait behind the session.
    assert needs_of(db, ids) == [run.BROWSER_YOURS, run.BROWSER_YOURS, None]


# --- the render's own hour, an end, two slots, an e-mail application --------------------------


def test_the_letters_render_after_the_cvs_begins_its_own_hour_at_the_tick(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    """The CV's render wait wrote `documents:rendering`; the letter's render followed with no
    tick in between. The tick begins the letter's hour, so a lost render ends the application."""
    posting = bare_posting(db, person_a)
    written(db, person_a, posting, AT)
    letter = store.get_or_create(db, person_a.user_id, posting, Kind.letter, at=AT)
    store.save_draft(
        db,
        person_a.user_id,
        letter.id,
        load("written/letter_typical.json"),
        letter.draft_revision,
        Author.user,
        at=AT,
    )
    store.snapshot(db, person_a.user_id, letter.id, Origin.edited, at=AT)
    letter.render_state = RenderState.queued
    revision = letter.render_revision
    db.commit()
    app_id = queued_on(db, person_a, posting, AT, form_url(stub), needs=run.RENDERING)
    waited(db, person_a, app_id, AT, {"needs": run.RENDERING, "document": "cv", "attempt": 0})
    start = AT + timedelta(minutes=5)
    assert tick(factory, start) == []
    with factory() as session:
        assert last_wait(session, app_id) == {
            "needs": run.RENDERING,
            "document": "letter",
            "attempt": 0,
            "revision": revision,
        }
    hour = start + timedelta(seconds=run.RENDER_WAIT_S)
    assert tick(factory, hour - SECOND) == []
    assert tick(factory, hour) == [app_id]
    svc = services(factory, run_ashby(), leases := FakeLeases(), stub_base=stub)
    svc.clock.now = hour  # type: ignore[attr-defined]
    assert fill(svc, app_id) == "failed"
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.failed, run.RENDERING_CODE)
    assert leases.acquired == []


def test_the_tick_never_empties_the_versions_a_fill_recorded_after_its_read(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    """The fill's go recorded the CV's version; a letter's writing began; `refresh` writes the
    wait and leaves what the fill sends."""
    posting = bare_posting(db, person_a)
    written(db, person_a, posting, AT)
    app_id = queued_on(db, person_a, posting, AT, form_url(stub), needs="documents:writing")
    now = AT + TICK
    with factory() as session:
        read = run.turns(session, now)
    assert read.due == [app_id]
    with factory() as session:
        plan = run.prepare(session, app_id, now)
        session.commit()
    assert not isinstance(plan, str)
    letter = store.get_or_create(db, person_a.user_id, posting, Kind.letter, at=now)
    generate.create(
        db,
        letter,
        GenerationMode.posting,
        GenerationTrigger.click,
        None,
        {},
        1000,
        at=now,
        status=GenerationStatus.running,
    )
    db.commit()
    run.refresh(factory, now, read)
    found = application(db, app_id)
    db.refresh(found)
    assert found.needs == "documents:writing"
    assert set(found.document_versions) == {"cv"}


def test_no_path_of_the_tick_assigns_the_versions() -> None:
    for function in (run.turns, run.refresh, run._tick_wait, run._refresh_one, run._documents_wait):
        assert "document_versions" not in inspect.getsource(function), function.__name__


@pytest.mark.parametrize("posting_of", ["none", "writing_failed"])
def test_an_application_whose_documents_will_not_come_is_asked_at_once_without_a_slot(
    api: Api,
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    posting_of: str,
) -> None:
    url = form_url(stub)
    # The person's only slot is taken by a fill that runs.
    queued_on(
        db, person_a, ready_posting(db, person_a, stub), AT - SECOND, url, state=State.filling
    )
    posting = (
        bare_posting(db, person_a)
        if posting_of == "none"
        else writing(db, person_a, status=GenerationStatus.failed)
    )
    # A line left by an earlier tick, before its CV went.
    ends = queued_on(db, person_a, posting, AT, url, needs=run.BROWSER_LINE)
    later = queued_on(db, person_a, ready_posting(db, person_a, stub), AT + SECOND, url)
    assert tick(factory, AT + TICK) == [ends]
    assert needs_of(db, [ends, later]) == [None, run.BROWSER_LINE]
    # Its fill ends it at step 2, before any lease: no turn of the browser.
    leases = FakeLeases()
    assert fill(services(factory, run_ashby(), leases, stub_base=stub), ends) == "blocked"
    found = application(db, ends)
    assert (found.state, found.error_code) == (State.blocked, "no_documents")
    assert leases.acquired == []
    items = api.get("/api/apply/queue", token=api.login_token(person_a.email)).json()["items"]
    assert {uuid.UUID(item["id"]): item["place"] for item in items}[later] == 1


def test_with_two_slots_the_line_waits_for_the_persons_own_sessions_only_when_they_take_both(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    url = form_url(stub)
    queued_on(
        db,
        person_a,
        ready_posting(db, person_a, stub),
        AT - timedelta(minutes=5),
        url,
        state=State.needs_person,
        needs="agent_waits",
    )
    ready = [
        queued_on(db, person_a, ready_posting(db, person_a, stub), AT + i * SECOND, url)
        for i in range(4)
    ]
    now = AT + timedelta(minutes=10)
    assert tick(factory, now, slots=2) == ready[:2]
    # The first begins filling in the second browser, the second waits behind the lease.
    with factory() as other:
        other.execute(
            sa.update(Application).where(Application.id == ready[0]).values(state=State.filling)
        )
        other.commit()
    fill(services(factory, run_ashby(), FakeLeases(waiting=1), stub_base=stub), ready[1])
    assert tick(factory, now + TICK, slots=2) == [ready[1]]
    # One session of their own waits for the person, the other browser still fills the line.
    assert needs_of(db, ready[2:]) == [run.BROWSER_LINE, run.BROWSER_LINE]
    # A second one waits for them too: both browsers are the person's own sessions.
    with factory() as other:
        other.execute(
            sa.update(Application)
            .where(Application.id == ready[0])
            .values(state=State.needs_person, needs="agent_waits")
        )
        other.commit()
    assert tick(factory, now + 2 * TICK, slots=2) == [ready[1], ready[2]]
    assert needs_of(db, ready[3:]) == [run.BROWSER_YOURS]


def test_an_email_application_whose_documents_are_ready_says_so_and_holds_its_place(
    api: Api, db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    url = form_url(stub)
    holder = queued_on(
        db, person_a, ready_posting(db, person_a, stub), AT - SECOND, url, state=State.filling
    )
    posting = writing(db, person_a)
    mail = queued_on(db, person_a, posting, AT, url)
    with factory() as other:
        other.execute(sa.update(Application).where(Application.id == mail).values(ats="email"))
        other.commit()
    later = queued_on(db, person_a, ready_posting(db, person_a, stub), AT + SECOND, url)
    token = api.login_token(person_a.email)

    def places() -> dict[uuid.UUID, int | None]:
        items = api.get("/api/apply/queue", token=token).json()["items"]
        return {uuid.UUID(item["id"]): item["place"] for item in items}

    now = AT + TICK
    assert tick(factory, now) == []
    assert needs_of(db, [mail, later]) == ["documents:writing", run.BROWSER_LINE]
    assert places()[later] == 1
    written(db, person_a, posting, now + SECOND)
    assert tick(factory, now + TICK) == []
    # Its documents are ready: no documents wait any more, and it goes before the later one.
    assert needs_of(db, [mail, later]) == [None, run.BROWSER_LINE]
    assert places()[later] == 2
    with factory() as other:
        other.execute(
            sa.update(Application).where(Application.id == holder).values(state=State.ready)
        )
        other.commit()
    assert tick(factory, now + 2 * TICK) == [mail]
