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
import uuid
from datetime import datetime, timedelta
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


def tick(factory: sessionmaker[Session], now: datetime) -> list[uuid.UUID]:
    pool = Pool()
    asyncio.run(worker.apply_tick({"sessions": factory, "redis": pool, "clock": lambda: now}))
    return pool.fills


# --- what the tick reads is what step 2 does --------------------------------------------------


def _scenario(
    db: Session, person: Person, stub: str, name: str
) -> tuple[uuid.UUID, datetime, tuple[str, str] | None, str]:
    """An application in the documents state `name`, the time to read it at, the wait the
    tick must read, and what step 2 answers."""
    url = form_url(stub)
    start = AT + timedelta(hours=1)
    if name == "written":
        return (
            queued_on(db, person, ready_posting(db, person, stub), start, url),
            start,
            None,
            "plan",
        )
    if name == "none":
        return queued_on(db, person, bare_posting(db, person), start, url), start, None, "blocked"
    if name == "writing":
        posting = writing(db, person)
        wait = ("documents:writing", "cv")
        return queued_on(db, person, posting, start, url), start, wait, "waiting_documents"
    if name == "credential":
        posting = writing(
            db, person, status=GenerationStatus.waiting, reason=GenerationWait.credential
        )
        wait = ("documents:credential", "cv")
        return queued_on(db, person, posting, start, url), start, wait, "waiting_documents"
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
            return app_id, start, ("documents:rendering", "cv"), "waiting_documents"
        db.add(
            ApplicationEvent(
                application_id=app_id,
                user_id=person.user_id,
                at=start,
                kind="waiting",
                data={"needs": run.RENDERING, "document": "cv", "attempt": 0},
            )
        )
        db.commit()
        return app_id, start + timedelta(seconds=run.RENDER_WAIT_S), None, "failed"
    # A letter the click asked for, after its CV's writing ended at `start` + 1 s.
    posting = writing(db, person, at=start)
    app_id = queued_on(db, person, posting, start, url)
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
        later = start + run.LETTER_START_GRACE
        return app_id, later, ("documents:writing", "letter"), "waiting_documents"
    return app_id, start + SECOND + run.LETTER_START_GRACE, None, "blocked"


@pytest.mark.parametrize(
    "name",
    [
        "written",
        "none",
        "writing",
        "credential",
        "rendering",
        "rendering_past_bound",
        "letter_coming",
        "letter_never_began",
    ],
)
def test_the_documents_the_tick_reads_are_those_step_2_waits_for(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str, name: str
) -> None:
    app_id, now, wait, answer = _scenario(db, person_a, stub, name)
    with factory() as session:
        found = session.get(Application, app_id)
        assert found is not None
        assert run.documents_wait(session, found, now) == wait
        out = run.prepare(session, app_id, now)
        assert (out if isinstance(out, str) else "plan") == answer
        if wait is not None:
            assert found.needs == wait[0]
        session.rollback()
    # Read only: nothing of the application moved.
    assert application(db, app_id).needs is None
    assert due(factory, now) == ([] if wait is not None else [app_id])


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
    # The one asked: its fill writes its wait (here behind the lease the ask holds).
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
    # The other one is still read; the broken one counts as ready, so its own turn meets it.
    assert read.due == [ids[0]]
    assert [seen.waits for seen in read.line] == [None, ("documents:writing", "cv")]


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
