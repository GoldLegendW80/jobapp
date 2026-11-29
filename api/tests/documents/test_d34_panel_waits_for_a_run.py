"""Documents D34: a run of the hiring panel that the person's runs leave no room for waits for a
free one, within A13's bound, and the documents tick leaves an open panel the runs that free up
(panel.py, "The person's runs"; SPEC-documents.md, "The hiring panel"). On the agents runtime
with the fake backend, a real Postgres and an injected clock: nine postings' documents asked
together for one person, four runs at once; one posting alone; the person's runs held past the
bound; a job cancelled while a run waits; the rebuild's writer waiting; the tick's order.

The production case (2026-11-29): 9 applications started together, the CV writers of the other
postings held the person's four runs, and 6 of the 9 CVs' panels failed within 0.3 s with every
reviewer missing `busy`."""

from __future__ import annotations

import asyncio
import dataclasses
import uuid
from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app import queue as queues
from app import worker
from app.agents import runner, runs
from app.agents.models import AgentRun, RunStatus
from app.documents import generate, panel, store, tick, writer_cv
from app.documents.models import (
    Document,
    DocumentGeneration,
    DocumentPanel,
    GenerationMode,
    GenerationStatus,
    GenerationTrigger,
    Kind,
)
from tests.documents.store_support import AT, add_posting, engine, factory, migrated_url
from tests.documents.test_panel_runtime import SCREEN_TWICE, with_panel
from tests.documents.writer_support import CEILING, ESTIMATE, POSTING, Person, person, start

__all__ = ["engine", "factory", "migrated_url"]

MODEL = "claude-sonnet-5-5"


class Clock:
    """The job's clock: it moves `step` on every read, or stands."""

    def __init__(self, at: datetime, step: timedelta = timedelta(0)) -> None:
        self.at, self.step = at, step

    def __call__(self) -> datetime:
        self.at += self.step
        return self.at


class Pauses:
    """Stands for `panel._pause`, the wait between two reads of the person's count: records each
    pause, its time and how many runs pause at once; `hold` keeps each one until the test lets it
    go, else it only yields."""

    def __init__(self, clock: Clock | None = None, *, hold: bool = False) -> None:
        self.clock, self.hold = clock, hold
        self.count = self.inside = self.most = 0
        self.at: list[datetime] = []
        self.seconds: set[float] = set()
        self.waiting: asyncio.Queue[asyncio.Event] = asyncio.Queue()

    async def __call__(self, seconds: float) -> None:
        self.count += 1
        self.seconds.add(seconds)
        self.inside += 1
        self.most = max(self.most, self.inside)
        if self.clock is not None:
            self.at.append(self.clock.at)
        try:
            if self.hold:
                go = asyncio.Event()
                await self.waiting.put(go)
                await go.wait()
            else:
                await asyncio.sleep(0)
        finally:
            self.inside -= 1


def _who(factory: sessionmaker[Session], migrated_url: str, email: str) -> Person:
    """A person with the panel on and no pace of the agents queue (as the journeys' stacks)."""
    who = with_panel(person(factory, migrated_url, email))
    settings = who.settings.model_copy(update={"agents_starts_per_minute": 0})
    return dataclasses.replace(who, settings=settings)


def _on(who: Person, clock: Clock) -> Any:
    return dataclasses.replace(who.context(), clock=clock)


def _postings(who: Person, count: int) -> list[uuid.UUID]:
    with who.factory() as db:
        made = [add_posting(db, who.user, POSTING) for _ in range(count)]
        db.commit()
        return made


def _ask(who: Person, posting: uuid.UUID) -> uuid.UUID:
    """An Apply's click on a posting with no documents (apply/likes.py `ask_documents`): its CV's
    generation `queued` for the tick, the letter to follow. Returns the generation."""
    with who.factory() as db:
        store.lock_posting(db, who.user, posting)
        document = store.get_or_create(db, who.user, posting, Kind.cv, at=AT)
        made = generate.create(
            db,
            document,
            GenerationMode.posting,
            GenerationTrigger.click,
            None,
            {**ESTIMATE, generate.LETTER_FOLLOWS: True},
            CEILING,
            at=AT,
        )
        db.commit()
        return made.id


def _hold(who: Person, count: int, agent: str = writer_cv.NAME) -> list[uuid.UUID]:
    """`count` runs of the person queued, as the CV writers of other postings the tick started."""
    with who.factory() as db:
        made = [runs.create_run(db, who.user, agent, None, {}, MODEL, AT).id for _ in range(count)]
        db.commit()
        return made


def _end(who: Person, run_id: uuid.UUID) -> None:
    with who.factory() as db:
        assert runs.fail_queued(db, run_id, "ended", AT)
        db.commit()


def _active(who: Person) -> int:
    with who.factory() as db:
        return runs.count_active(db, who.user)


def _written(who: Person) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """The posting's CV written on the runtime: (its document, its writer run, its panel)."""
    document, _, run = start(who, "documents_cv_valid")
    asyncio.run(runner.execute(who.context(), run, may_wait=True, paced=True))
    [job] = [job for job in who.queue.jobs if job["function"] == panel.FUNCTION]
    return document, run, uuid.UUID(job["args"][0])


def _panels(who: Person) -> list[DocumentPanel]:
    with who.factory() as db:
        found = list(
            db.scalars(
                sa.select(DocumentPanel)
                .where(DocumentPanel.user_id == who.user)
                .order_by(DocumentPanel.created_at)
            )
        )
        for one in found:
            db.expunge(one)
        return found


def _panel(who: Person, panel_id: uuid.UUID) -> DocumentPanel:
    [found] = [one for one in _panels(who) if one.id == panel_id]
    return found


def _panel_runs(who: Person) -> list[AgentRun]:
    with who.factory() as db:
        found = list(
            db.scalars(
                sa.select(AgentRun).where(
                    AgentRun.user_id == who.user, AgentRun.agent.in_(panel.AGENT_NAMES)
                )
            )
        )
        for one in found:
            db.expunge(one)
        return found


def _generations(who: Person, **where: Any) -> list[DocumentGeneration]:
    with who.factory() as db:
        query = sa.select(DocumentGeneration).where(DocumentGeneration.user_id == who.user)
        for name, value in where.items():
            query = query.where(getattr(DocumentGeneration, name) == value)
        found = list(db.scalars(query.order_by(DocumentGeneration.created_at)))
        for one in found:
            db.expunge(one)
        return found


def _reviewed(found: DocumentPanel) -> set[str]:
    return {key for key, value in (found.reviews or {}).items() if "missing" not in value}


def _tick(who: Person, clock: Callable[[], datetime]) -> list[uuid.UUID]:
    return tick.tick(who.factory, clock(), who.settings, [who.user])


# --- the worker ---------------------------------------------------------------------------


async def _worker(who: Person, clock: Clock) -> None:
    """The worker for one person until nothing is left: the agents queue's jobs in the order
    they were queued, at most `worker.MAX_AGENT_RUNS` at once as arq runs them, and the
    documents tick after the end of every job (the cron runs every minute; here as often as it
    can, so it would take every run that frees up if it might)."""
    context = _on(who, clock)
    seen = 0
    queued: deque[dict[str, Any]] = deque()
    running: set[asyncio.Task[Any]] = set()

    async def one(job: dict[str, Any]) -> None:
        what = uuid.UUID(job["args"][0])
        if job["function"] == "run_agent":
            await runner.execute(context, what, may_wait=True, paced=True)
        else:
            assert job["function"] == panel.FUNCTION
            await panel.job(context, what)

    async def tick_once() -> None:
        started = await asyncio.to_thread(_tick, who, clock)
        await tick.send(who.queue, started)
        for turn in await asyncio.to_thread(panel.turns, who.factory, clock()):
            await panel.enqueue(who.queue, turn, turn=True)

    await tick_once()
    while True:
        queued.extend(job for job in who.queue.jobs[seen:] if job["queue"] == queues.AGENTS)
        seen = len(who.queue.jobs)
        while queued and len(running) < worker.MAX_AGENT_RUNS:
            running.add(asyncio.create_task(one(queued.popleft())))
        if not running:
            await tick_once()
            if len(who.queue.jobs) == seen:
                return
            continue
        ended, running = await asyncio.wait(running, return_when=asyncio.FIRST_COMPLETED)
        for task in ended:
            task.result()
        await tick_once()


def _every_panel_reviewed(who: Person, postings: int) -> list[DocumentPanel]:
    found = _panels(who)
    assert sorted(one.kind for one in found) == ["cv"] * postings + ["letter"] * postings
    for one in found:
        assert (one.status, one.failed) == ("done", []), (one.kind, one.failed, one.reviews)
        assert _reviewed(one) == {role.key for role in panel.ROLES}
        assert one.rebuilt_version == 2
    assert not any(one.status is not RunStatus.done for one in _panel_runs(who))
    return found


def test_nine_postings_asked_together_every_panel_ends_with_its_reviews(
    factory: sessionmaker[Session], migrated_url: str
) -> None:
    """Acceptance 1. Nine postings' CV and letter asked together, the person's four runs at once:
    the tick starts four CV writers, then, each CV's panel open, a writer only in the fourth
    run; every CV's panel and every letter's panel ends with its seven reviews, none missing
    `busy`, none failing `reviews`, and each posting's CV is reviewed before its letter is
    written."""
    who = _who(factory, migrated_url, "e2e-d34-bulk@example.org")
    postings = _postings(who, 9)
    asked = [_ask(who, posting) for posting in postings]
    assert runs.ACTIVE_PER_USER == 4
    clock = Clock(AT + timedelta(minutes=5), step=timedelta(milliseconds=10))

    asyncio.run(_worker(who, clock))

    reviewed = {one.document_id: one for one in _every_panel_reviewed(who, len(postings))}
    assert {one.id for one in _generations(who, status=GenerationStatus.done)} >= set(asked)
    with factory() as db:
        documents = db.execute(
            sa.select(Document.id, Document.posting_id, Document.kind).where(
                Document.user_id == who.user, Document.posting_id.in_(postings)
            )
        ).all()
    cv_of = {row.posting_id: row.id for row in documents if row.kind == Kind.cv}
    letters = [row for row in documents if row.kind == Kind.letter]
    assert len(letters) == len(postings)
    for row in letters:
        [written] = _generations(who, document_id=row.id, mode=GenerationMode.posting)
        assert reviewed[cv_of[row.posting_id]].finished_at <= written.created_at
    assert _active(who) == 0


def test_one_posting_alone_never_waits(
    factory: sessionmaker[Session], migrated_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Acceptance 4. One posting's documents with no other run: the tick starts its CV at once,
    and no run of its two panels waits for a free run (`_pause` is never called), so the time it
    takes is what it was."""
    who = _who(factory, migrated_url, "e2e-d34-alone@example.org")
    pauses = Pauses()
    monkeypatch.setattr(panel, "_pause", pauses)
    _ask(who, who.posting)
    clock = Clock(AT + timedelta(minutes=5), step=timedelta(milliseconds=10))

    asyncio.run(_worker(who, clock))

    _every_panel_reviewed(who, 1)
    assert pauses.count == 0


# --- the wait -----------------------------------------------------------------------------


async def _paused(job: asyncio.Task[str], pauses: Pauses) -> asyncio.Event | None:
    """The next pause of the job, held; None when the job ended first."""
    getting = asyncio.ensure_future(pauses.waiting.get())
    await asyncio.wait({job, getting}, return_when=asyncio.FIRST_COMPLETED)
    if getting.done():
        return getting.result()
    getting.cancel()
    return None


async def _drive(
    job: asyncio.Task[str], pauses: Pauses, each: Callable[[], None]
) -> tuple[str, int]:
    """Run the job; at each pause `each()` (the test's move), then the pause goes on. Returns
    the job's answer and how many pauses there were."""
    seen = 0
    while (go := await _paused(job, pauses)) is not None:
        seen += 1
        await asyncio.to_thread(each)
        go.set()
    return job.result(), seen


def test_a_panel_finding_the_runs_all_active_waits_and_the_tick_leaves_it_the_freed_runs(
    factory: sessionmaker[Session], migrated_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The person's four runs held by other postings' writers when the panel starts: its
    reviewers wait one at a time, and at each wait one writer ends and the tick runs with a
    click queued: the tick starts nothing (the writers left hold the fourth run), the freed run
    goes to the panel, which ends with its seven reviews."""
    who = _who(factory, migrated_url, "e2e-d34-wait@example.org")
    _, _, panel_id = _written(who)
    [other] = _postings(who, 1)
    click = _ask(who, other)
    holders = deque(_hold(who, runs.ACTIVE_PER_USER))
    clock = Clock(AT + timedelta(minutes=5))
    pauses = Pauses(hold=True)
    monkeypatch.setattr(panel, "_pause", pauses)
    ticks: list[list[uuid.UUID]] = []

    def each() -> None:
        _end(who, holders.popleft())
        ticks.append(_tick(who, clock))

    async def scenario() -> tuple[str, int]:
        job = asyncio.create_task(panel.job(_on(who, clock), panel_id, scripts=SCREEN_TWICE))
        return await _drive(job, pauses, each)

    status, waited = asyncio.run(scenario())
    assert status == "done"
    found = _panel(who, panel_id)
    assert _reviewed(found) == {role.key for role in panel.ROLES}
    assert (found.screen_before, found.screen_after, found.rebuilt_version) == ("REJECT", "PASS", 2)
    assert waited >= 1
    assert pauses.most == 1  # one run of the job waits at a time, the others in the process
    assert pauses.seconds == {who.context().cancel_poll_s}
    assert ticks
    assert all(started == [] for started in ticks)
    [queued] = _generations(who, id=click)
    assert (queued.status, queued.run_id) == (GenerationStatus.queued, None)
    assert holders  # a writer of another posting still holds the fourth run


def test_runs_held_past_the_bound_leave_the_reviewers_missing_and_the_letter_follows(
    factory: sessionmaker[Session], migrated_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Acceptance 2. The person's runs stay all active: the first reviewer waits, never for a try
    past `waits_s` after the job's start, then every reviewer is missing `busy` as before, the
    panel fails `reviews` and ends, and the CV's letter follows (queued for the tick, the runs
    being all active)."""
    who = _who(factory, migrated_url, "e2e-d34-bound@example.org")
    document, _, panel_id = _written(who)
    _hold(who, runs.ACTIVE_PER_USER)
    clock = Clock(AT + timedelta(minutes=5), step=timedelta(seconds=1))
    pauses = Pauses(clock)
    monkeypatch.setattr(panel, "_pause", pauses)
    began = clock.at + clock.step  # the job's first read of the clock: its start

    assert asyncio.run(panel.job(_on(who, clock), panel_id)) == "failed"

    found = _panel(who, panel_id)
    assert (found.status, found.failed) == ("failed", ["reviews"])
    assert found.reviews == {role.key: {"missing": "busy"} for role in panel.ROLES}
    assert _panel_runs(who) == []
    assert pauses.count > 0
    bound = began + timedelta(seconds=panel.waits_s(who.settings))
    assert max(pauses.at) < bound
    assert found.started_at is not None
    assert found.finished_at is not None
    assert found.finished_at <= found.started_at + timedelta(seconds=panel.JOB_TIMEOUT_S)
    [letter] = [
        one for one in _generations(who, mode=GenerationMode.posting) if one.document_id != document
    ]
    assert (letter.status, letter.run_id) == (GenerationStatus.queued, None)
    assert _active(who) == runs.ACTIVE_PER_USER


def test_a_job_cancelled_while_a_reviewer_waits_holds_no_run_and_the_tick_closes_it(
    factory: sessionmaker[Session], migrated_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Acceptance 3, the wait. Cancelled (arq's timeout, a deploy) while its first reviewer waits:
    the job created no run, the person's runs are the four that held them, the panel is left to
    the tick, which closes it, and the CV's letter follows."""
    who = _who(factory, migrated_url, "e2e-d34-cancel@example.org")
    document, _, panel_id = _written(who)
    _hold(who, runs.ACTIVE_PER_USER)
    clock = Clock(AT + timedelta(minutes=5))
    pauses = Pauses(hold=True)
    monkeypatch.setattr(panel, "_pause", pauses)

    async def scenario() -> None:
        job = asyncio.create_task(panel.job(_on(who, clock), panel_id))
        assert await _paused(job, pauses) is not None  # its first reviewer waits
        job.cancel()
        with pytest.raises(asyncio.CancelledError):
            await job

    asyncio.run(scenario())
    assert _panel_runs(who) == []
    assert _active(who) == runs.ACTIVE_PER_USER
    assert _panel(who, panel_id).pending == panel.PENDING_CLOSE
    _tick(who, clock)
    found = _panel(who, panel_id)
    assert (found.status, found.failed) == ("failed", ["panel_error"])
    [letter] = [
        one for one in _generations(who, mode=GenerationMode.posting) if one.document_id != document
    ]
    assert letter.status is GenerationStatus.queued


def test_a_job_cancelled_as_a_waiting_reviewer_s_run_is_written_fails_that_run(
    factory: sessionmaker[Session], migrated_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Acceptance 3, the try. A run is freed, the waiting reviewer writes its run and the job is
    cancelled before that write returns: the run is failed at once as stopped, so no queued run
    holds one of the person's runs."""
    who = _who(factory, migrated_url, "e2e-d34-cancel-write@example.org")
    _, _, panel_id = _written(who)
    holders = _hold(who, runs.ACTIVE_PER_USER)
    clock = Clock(AT + timedelta(minutes=5))
    pauses = Pauses(hold=True)
    monkeypatch.setattr(panel, "_pause", pauses)
    create_run = runs.create_run

    async def scenario() -> None:
        loop = asyncio.get_running_loop()
        job = asyncio.create_task(panel.job(_on(who, clock), panel_id))

        def written_then_cancelled(*args: Any, **kwargs: Any) -> AgentRun:
            made = create_run(*args, **kwargs)
            loop.call_soon_threadsafe(job.cancel)
            return made

        go = await _paused(job, pauses)
        assert go is not None
        await asyncio.to_thread(_end, who, holders[0])
        monkeypatch.setattr(runs, "create_run", written_then_cancelled)
        go.set()
        with pytest.raises(asyncio.CancelledError):
            await job

    asyncio.run(scenario())
    [written] = _panel_runs(who)
    assert (written.status, written.error) == (RunStatus.failed, runs.STOPPED)
    assert _active(who) == runs.ACTIVE_PER_USER - 1


def test_the_merge_and_the_screen_after_wait_for_a_free_run_too(
    factory: sessionmaker[Session], migrated_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The person's runs are all taken when the merge is due, and again when the screen after
    is due: each waits for a free run and runs, and the panel ends whole."""
    who = _who(factory, migrated_url, "e2e-d34-merge@example.org")
    _, _, panel_id = _written(who)
    screen = panel.ROLE_OF["screen"].agent
    hold_at = {panel.MERGE_AGENT: 1, screen: 2}  # the merge's first try, the screen after's
    tries: dict[str, int] = {}
    holders: deque[uuid.UUID] = deque()
    create_run = runs.create_run

    def taken_first(db: Session, user_id: uuid.UUID, agent: str, *args: Any, **kwargs: Any) -> Any:
        tries[agent] = tries.get(agent, 0) + 1
        if hold_at.get(agent) == tries[agent]:
            holders.extend(_hold(who, runs.ACTIVE_PER_USER - runs.count_active(db, user_id)))
        return create_run(db, user_id, agent, *args, **kwargs)

    monkeypatch.setattr(runs, "create_run", taken_first)
    clock = Clock(AT + timedelta(minutes=5))
    pauses = Pauses(hold=True)
    monkeypatch.setattr(panel, "_pause", pauses)

    async def scenario() -> tuple[str, int]:
        job = asyncio.create_task(panel.job(_on(who, clock), panel_id, scripts=SCREEN_TWICE))
        return await _drive(job, pauses, lambda: _end(who, holders.popleft()))

    assert asyncio.run(scenario()) == ("done", 2)
    found = _panel(who, panel_id)
    assert (found.screen_after, found.failed, found.rebuilt_version) == ("PASS", [], 2)
    ended = {(one.agent, one.status) for one in _panel_runs(who)}
    assert {(panel.MERGE_AGENT, RunStatus.done), (screen, RunStatus.done)} <= ended
    assert len(_panel_runs(who)) == len(panel.ROLES) + 2


# --- the rebuild's writer -----------------------------------------------------------------


def _held_at_the_rebuild(
    who: Person, monkeypatch: pytest.MonkeyPatch, then: Callable[[], None] = lambda: None
) -> list[uuid.UUID]:
    """At the rebuild's first try, the person's four runs are taken (by other postings'
    writers), then `then()`. Returns the runs that hold them, filled in at that moment."""
    holders: list[uuid.UUID] = []
    real = panel._start_rebuild

    def start_rebuild(*args: Any, **kwargs: Any) -> uuid.UUID | str:
        if not holders:
            holders.extend(_hold(who, runs.ACTIVE_PER_USER))
            then()
        return real(*args, **kwargs)

    monkeypatch.setattr(panel, "_start_rebuild", start_rebuild)
    return holders


def test_the_rebuild_s_writer_waits_for_a_free_run_and_its_tries_write_nothing(
    factory: sessionmaker[Session], migrated_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The merge is stored and the person's runs are all taken when the rebuild is due: its
    writer waits, a run frees, and it starts; the try refused writes no generation, so the
    document has one rebuild of mode `panel`, the panel's version 2."""
    who = _who(factory, migrated_url, "e2e-d34-rebuild@example.org")
    document, _, panel_id = _written(who)
    holders = _held_at_the_rebuild(who, monkeypatch)
    clock = Clock(AT + timedelta(minutes=5))
    pauses = Pauses(hold=True)
    monkeypatch.setattr(panel, "_pause", pauses)

    async def scenario() -> tuple[str, int]:
        job = asyncio.create_task(panel.job(_on(who, clock), panel_id, scripts=SCREEN_TWICE))
        return await _drive(job, pauses, lambda: _end(who, holders[0]))

    assert asyncio.run(scenario()) == ("done", 1)
    found = _panel(who, panel_id)
    assert (found.rebuilt_version, found.failed) == (2, [])
    rebuilds = _generations(who, mode=GenerationMode.panel)
    assert [(one.document_id, one.status) for one in rebuilds] == [
        (document, GenerationStatus.done)
    ]


def test_a_rebuild_with_no_free_run_past_the_bound_is_rebuild_busy_and_writes_nothing(
    factory: sessionmaker[Session], migrated_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Past the bound, the rebuild's writer finding the runs all active is `rebuild_busy` as
    before, at once: the first version stays the document, and no generation of mode `panel` is
    written for a try that could not start."""
    who = _who(factory, migrated_url, "e2e-d34-rebuild-bound@example.org")
    document, _, panel_id = _written(who)
    clock = Clock(AT + timedelta(minutes=5))
    pauses = Pauses()
    monkeypatch.setattr(panel, "_pause", pauses)

    def past_the_bound() -> None:
        clock.at += timedelta(seconds=panel.waits_s(who.settings) + 1)

    _held_at_the_rebuild(who, monkeypatch, past_the_bound)

    assert asyncio.run(panel.job(_on(who, clock), panel_id, scripts=SCREEN_TWICE)) == "failed"
    found = _panel(who, panel_id)
    assert (found.failed, found.rebuilt_version) == (["rebuild_busy"], None)
    assert _reviewed(found) == {role.key for role in panel.ROLES}
    assert pauses.count == 0
    assert _generations(who, mode=GenerationMode.panel) == []
    with factory() as db:
        assert [v.number for v in store.versions(db, who.user, document)] == [1]


# --- the tick's order ---------------------------------------------------------------------


def test_the_tick_starts_a_click_beside_an_open_panel_only_in_the_fourth_run(
    factory: sessionmaker[Session], migrated_url: str
) -> None:
    """`panel.tick_may_start`: while a panel of the person is to run (here waiting its turn), a
    click's writer starts only when no run of the person is active beside the panel's own (its
    reviewers, its merge, its rebuild's writer), one at a time; with no panel to run, up to the
    person's limit as before."""
    who = _who(factory, migrated_url, "e2e-d34-order@example.org")
    document, _, panel_id = _written(who)
    postings = _postings(who, 4)
    for posting in postings:
        _ask(who, posting)
    clock = Clock(AT + timedelta(minutes=5))

    [holder] = _hold(who, 1)
    assert _tick(who, clock) == []  # the writer of another posting holds the fourth run
    _end(who, holder)
    reviewers = _hold(who, 2, agent=panel.ROLE_OF["screen"].agent)
    with factory() as db:
        rebuild = generate.create(
            db,
            store.get(db, who.user, document),
            GenerationMode.panel,
            GenerationTrigger.click,
            None,
            {},
            CEILING,
            at=AT,
        )
        generate.start(db, rebuild, at=AT, settings=who.settings)
        db.commit()
    assert _active(who) == 3  # the panel's own: two reviewers and the rebuild's writer
    [first] = _tick(who, clock)  # the fourth run, one writer
    assert _active(who) == runs.ACTIVE_PER_USER
    for one in reviewers:
        _end(who, one)
    assert _tick(who, clock) == []  # a writer runs beside the panel: no second one
    with factory() as db:
        db.execute(
            sa.update(DocumentPanel).where(DocumentPanel.id == panel_id).values(status="done")
        )
        db.commit()
    assert len(_tick(who, clock)) == 2  # no panel to run: up to the limit, as before
    assert _active(who) == runs.ACTIVE_PER_USER
    assert first not in reviewers


def test_the_tick_reads_the_runs_beside_a_panel_under_the_person_s_run_lock(
    factory: sessionmaker[Session], migrated_url: str
) -> None:
    """Two sessions: once the tick has read the runs beside the person's panel, the person's run
    lock (`create_run`'s) is held until the tick's commit, so no run of the panel or of anyone
    is created between the tick's read and its writer's start."""
    who = _who(factory, migrated_url, "e2e-d34-order-lock@example.org")
    _written(who)

    def held_elsewhere() -> bool:
        with factory() as other:
            key = runs._lock_key(who.user)
            taken = other.scalar(sa.select(sa.func.pg_try_advisory_xact_lock(key)))
            other.rollback()
            return not taken

    assert not held_elsewhere()
    with factory() as db:
        assert panel.tick_may_start(db, who.user)
        assert held_elsewhere()
        db.commit()
    assert not held_elsewhere()
